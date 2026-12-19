# Copyright 2026 AhaSend B.V.
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

import base64
import hashlib
import hmac
import logging
import time

import requests

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError

_logger = logging.getLogger(__name__)

API_URL = "https://api.ahasend.com"
TIMEOUT = 10
SENDING_HOST = "send.ahasend.com"
SENDING_PORT = 587
# The connection encryption of the mail server, as Odoo names it
SENDING_ENCRYPTION = "starttls_strict"
# Deliveries older or newer than this many seconds are refused
WEBHOOK_TOLERANCE = 5 * 60
# The resources whose scopes end in :all or :{domain}
DOMAIN_SCOPED_RESOURCES = ("messages", "smtp-credentials", "webhooks")
# The scope action of each HTTP method
SCOPE_ACTIONS = {"GET": "read", "DELETE": "delete"}


class AhaSendError(UserError):
    """An error answer of the AhaSend API, with its HTTP ``status``."""

    def __init__(self, message, status, detail=""):
        super().__init__(message)
        self.status = status
        self.detail = detail


class IrMailServer(models.Model):
    _inherit = "ir.mail_server"

    ahasend_account_id = fields.Char(
        string="AhaSend account ID",
        groups="base.group_system",
    )
    ahasend_api_key = fields.Char(
        string="AhaSend secret key",
        groups="base.group_system",
        help="Secret key of an AhaSend API key. The scopes it needs depend "
        "on the AhaSend features you use; the setup guide lists them.",
    )
    ahasend_credential_id = fields.Char(
        string="AhaSend SMTP credential ID",
        groups="base.group_system",
        readonly=True,
        copy=False,
        help="The SMTP credential that Odoo created in AhaSend for this mail server.",
    )

    @api.ondelete(at_uninstall=False)
    def _unlink_except_ahasend_connected(self):
        if self.filtered("ahasend_credential_id"):
            raise UserError(
                self.env._(
                    "Disconnect sending from AhaSend first: the mail server "
                    "has an SMTP credential in AhaSend."
                )
            )

    @api.model
    def _ahasend_servers(self):
        """Return the mail servers that hold an AhaSend account.

        Also an archived one: the mail server of the settings holds the
        account while Odoo sends through another server.
        """
        return (
            self.sudo()
            .with_context(active_test=False)
            .search([("ahasend_account_id", "!=", False)], order="sequence, id")
        )

    @api.model
    def _ahasend_settings_server(self, raise_if_missing=False):
        """Return the mail server that the AhaSend settings show and change:
        the first one with an AhaSend account.
        """
        server = self._ahasend_servers()[:1]
        if raise_if_missing and not server:
            raise UserError(
                self.env._("Set the AhaSend API key and account ID in the settings.")
            )
        return server

    @api.model
    def _ahasend_server_for(self, email_from, servers=None):
        """Return the AhaSend mail server that sends the email of a sender.

        The first server whose FROM filter covers the sender; else the first
        AhaSend server, when there is one.

        :param servers: the AhaSend servers, when the caller has them already
        """
        servers = self._ahasend_servers() if servers is None else servers
        for server in servers:
            if server.from_filter and server._match_from_filter(
                email_from or "", server.from_filter
            ):
                return server
        return servers[:1]

    @api.model
    def _ahasend_check_admin(self):
        """The actions that call AhaSend use the API key: admins only."""
        if not (self.env.su or self.env.user.has_group("base.group_system")):
            raise AccessError(
                self.env._("Only an administrator can use AhaSend from Odoo.")
            )

    def write(self, vals):
        if "from_filter" not in vals:
            return super().write(vals)
        before = {server.id: server._ahasend_domains() for server in self}
        res = super().write(vals)
        changed = self.filtered(
            lambda server: server.ahasend_account_id
            and server._ahasend_domains() != before[server.id]
        )
        if changed:
            changed._ahasend_domains_changed()
        return res

    def _ahasend_domains_changed(self):
        """Called when the domains of these AhaSend servers changed.

        A module that created an object in AhaSend that is limited to the
        sending domains, such as a webhook, updates it here.
        """
        return True

    def _ahasend_domains(self):
        """Return the sending domains in the FROM filter of this server.

        An empty list means all domains of the AhaSend account.
        """
        self.ensure_one()
        parts = [part.strip().lower() for part in (self.from_filter or "").split(",")]
        return [part for part in parts if part and "@" not in part]

    def _ahasend_request(self, method, path, params=None, json=None):
        """Call the AhaSend Management API with the API key of this server.

        :param path: path after ``/v2/accounts/{account_id}``
        :return: the decoded JSON answer, or ``{}`` for an empty answer
        :raise AhaSendError: when AhaSend answers an error status
        """
        self.ensure_one()
        server = self.sudo()
        if not server.ahasend_api_key or not server.ahasend_account_id:
            raise UserError(
                self.env._(
                    "Set the AhaSend account ID and secret key on the mail server %s.",
                    self.display_name,
                )
            )
        try:
            response = requests.request(
                method,
                f"{API_URL}/v2/accounts/{server.ahasend_account_id}{path}",
                params=params,
                json=json,
                headers={
                    "Authorization": f"Bearer {server.ahasend_api_key}",
                    "Accept": "application/json",
                },
                timeout=TIMEOUT,
            )
        except requests.RequestException as error:
            _logger.warning("AhaSend API request failed: %s", error)
            raise UserError(
                self.env._("AhaSend could not be reached: %s", error)
            ) from error
        try:
            data = response.json() if response.content else {}
        except ValueError:
            data = None
        if response.status_code >= 400:
            message = (isinstance(data, dict) and data.get("message")) or response.text
            raise AhaSendError(
                self._ahasend_error_message(
                    method, path, response.status_code, message
                ),
                response.status_code,
                message,
            )
        if not isinstance(data, dict):
            raise UserError(
                self.env._("AhaSend gave an answer Odoo cannot read: %s", response.text)
            )
        return data

    @api.model
    def _ahasend_scope(self, method, path):
        """Return the API key scope that a call needs, or False when unknown.

        :param path: path after ``/v2/accounts/{account_id}``
        """
        resource = path.strip("/").split("/")[0]
        action = SCOPE_ACTIONS.get(method.upper(), "write")
        if not resource:
            return "accounts:read" if action == "read" else False
        if resource in DOMAIN_SCOPED_RESOURCES:
            return f"{resource}:{action}:all"
        if resource == "domains":
            return "domains:delete:all" if action == "delete" else f"domains:{action}"
        if resource == "suppressions":
            return f"suppressions:{action}"
        return False

    @api.model
    def _ahasend_error_message(self, method, path, status, message):
        """Explain an error answer of AhaSend in words an administrator acts on."""
        if status == 401:
            return self.env._(
                "AhaSend does not accept the API key. Check the account ID and "
                "the secret key of the AhaSend account."
            )
        if status == 403 and "ip allow list" in (message or "").lower():
            return self.env._(
                "AhaSend refused the request from this server: the API key only "
                "works from the IP addresses in its IP allow list. Add the "
                "address of this server to the key, or ask the person who "
                "manages the key in AhaSend."
            )
        if status == 403:
            scope = self._ahasend_scope(method, path)
            if scope:
                return self.env._(
                    "The AhaSend API key may not do this: it needs the %(scope)s "
                    "permission. Edit the key in the AhaSend dashboard, under "
                    "Account Settings, API Keys, and add the permission.",
                    scope=scope,
                )
            return self.env._(
                "The AhaSend API key may not do this (%(message)s). Check its "
                "permissions in the AhaSend dashboard, under Account Settings, "
                "API Keys.",
                message=message,
            )
        return self.env._(
            "AhaSend answered %(status)s: %(message)s",
            status=status,
            message=message,
        )

    def _ahasend_delete(self, path, params=None):
        """Delete an AhaSend object. One that is already gone counts as deleted.

        :return: False when AhaSend no longer had the object
        """
        try:
            self._ahasend_request("DELETE", path, params=params)
        except AhaSendError as error:
            if error.status == 403:
                objects = {
                    "webhooks": self.env._("the webhook"),
                    "smtp-credentials": self.env._("the SMTP credential"),
                    "suppressions": self.env._("the suppression"),
                }
                raise AhaSendError(
                    self.env._(
                        "%(message)s Or delete %(object)s in the AhaSend "
                        "dashboard yourself and click the button again: Odoo "
                        "counts one that is gone as deleted.",
                        message=error.args[0],
                        object=objects.get(
                            path.strip("/").split("/")[0], self.env._("it")
                        ),
                    ),
                    error.status,
                    error.detail,
                ) from error
            if error.status != 404:
                raise
            return False
        return True

    def _ahasend_domain_get(self, domain):
        """Return a domain of the AhaSend account.

        :return: the domain as AhaSend describes it, or False when the
            account has no such domain
        """
        try:
            return self._ahasend_request("GET", f"/domains/{domain}")
        except AhaSendError as error:
            if error.status != 404:
                raise
            return False

    @api.model
    def _ahasend_base_url(self):
        return (self.get_base_url() or "").rstrip("/")

    @api.model
    def _ahasend_public_url(self, path):
        """Return the public address of ``path`` for this database.

        :raise UserError: when the Odoo URL is not a public https:// address
        """
        base_url = self._ahasend_base_url()
        if not base_url.startswith("https://"):
            raise UserError(
                self.env._(
                    "AhaSend can only call a public https:// address. Set the "
                    "web.base.url system parameter of Odoo to that address."
                )
            )
        return f"{base_url}{path}/{self.env.cr.dbname}"

    @api.model
    def _ahasend_signature_valid(self, secret, webhook_id, timestamp, signature, body):
        """Check a signed AhaSend delivery.

        AhaSend signs ``{webhook-id}.{webhook-timestamp}.{raw body}`` with
        HMAC-SHA256, keyed with the literal UTF-8 bytes of the secret, and sends
        the result as ``v1,<base64>``. Several signatures can be sent, separated
        by spaces.

        :param body: the raw request body as bytes
        :return: True when the delivery is authentic and recent
        """
        if not secret or not webhook_id or not timestamp or not signature:
            return False
        try:
            sent_at = int(timestamp)
        except ValueError:
            return False
        if abs(time.time() - sent_at) > WEBHOOK_TOLERANCE:
            return False
        signed = b".".join([webhook_id.encode(), timestamp.encode(), body])
        expected = base64.b64encode(
            hmac.new(secret.encode(), signed, hashlib.sha256).digest()
        ).decode()
        for candidate in signature.split(" "):
            version, _sep, value = candidate.partition(",")
            if version == "v1" and hmac.compare_digest(
                value.encode(), expected.encode()
            ):
                return True
        return False

    def action_ahasend_create_credential(self):
        """Create an SMTP credential in AhaSend and fill in the connection.

        The credential only sends from the domains in the FROM filter; with
        an empty filter it sends from all domains of the account.
        """
        self.ensure_one()
        if self.ahasend_credential_id:
            raise UserError(
                self.env._("This mail server already has an AhaSend credential.")
            )
        domains = self._ahasend_domains()
        body = {
            "name": f"Odoo ({self.env.cr.dbname})",
            "scope": "scoped" if domains else "global",
        }
        if domains:
            body["domains"] = domains
        credential = self._ahasend_request("POST", "/smtp-credentials", json=body)
        self.write(
            {
                "smtp_host": SENDING_HOST,
                "smtp_port": SENDING_PORT,
                "smtp_encryption": SENDING_ENCRYPTION,
                "smtp_authentication": "login",
                "smtp_user": credential.get("username"),
                "smtp_pass": credential.get("password"),
                "ahasend_credential_id": credential.get("id"),
            }
        )
        _logger.info("AhaSend: created SMTP credential for %s", self.display_name)
        return True

    def action_ahasend_delete_credential(self):
        """Delete the SMTP credential that Odoo created in AhaSend."""
        for server in self.filtered("ahasend_credential_id"):
            server._ahasend_delete(f"/smtp-credentials/{server.ahasend_credential_id}")
            server.write(
                {"smtp_user": False, "smtp_pass": False, "ahasend_credential_id": False}
            )
        return True
