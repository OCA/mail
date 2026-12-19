# Copyright 2026 AhaSend B.V.
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

import base64
import hashlib
import hmac
import logging
import time
from collections import namedtuple

import requests

from odoo import api, models
from odoo.exceptions import AccessError, UserError

_logger = logging.getLogger(__name__)

DEFAULT_API_URL = "https://api.ahasend.com"
DEFAULT_TIMEOUT = 10
# Webhooks older or newer than this many seconds are refused
WEBHOOK_TOLERANCE = 5 * 60

AhaSendParameters = namedtuple(
    "AhaSendParameters",
    (
        "api_key",
        "account_id",
        "api_url",
        "domain",
        "webhooks_base_url",
        "timeout",
    ),
)


# The resources whose scopes end in :all or :{domain}
DOMAIN_SCOPED_RESOURCES = ("messages", "routes", "smtp-credentials", "webhooks")
# The scope action of each HTTP method
SCOPE_ACTIONS = {"GET": "read", "DELETE": "delete"}


class AhaSendError(UserError):
    """An error answer of the AhaSend API.

    ``status`` is the HTTP status of the answer, so a caller can treat one
    status differently: a 404 on a delete, for example. ``detail`` is the
    message AhaSend gave.

    The web client shows the error like a UserError: the module registers
    this class with its error dialogs (static/src/js/ahasend_error.esm.js).
    """

    def __init__(self, message, status, detail=""):
        super().__init__(message)
        self.status = status
        self.detail = detail


class AhaSendApi(models.AbstractModel):
    _name = "ahasend.api"
    _description = "AhaSend API helper"

    @api.model
    def _ahasend_values(self):
        """Read the AhaSend settings from the system parameters."""
        icp = self.env["ir.config_parameter"].sudo()
        try:
            timeout = int(icp.get_param("ahasend.timeout", DEFAULT_TIMEOUT))
        except ValueError:
            timeout = DEFAULT_TIMEOUT
        return AhaSendParameters(
            api_key=icp.get_param("ahasend.api_key") or False,
            account_id=icp.get_param("ahasend.account_id") or False,
            api_url=(icp.get_param("ahasend.api_url") or DEFAULT_API_URL).rstrip("/"),
            domain=icp.get_param("ahasend.domain") or False,
            webhooks_base_url=(
                icp.get_param("ahasend.webhooks_base_url")
                or icp.get_param("web.base.url")
                or ""
            ).rstrip("/"),
            timeout=timeout,
        )

    @api.model
    def _ahasend_domains(self):
        """Return the sending domains that this database uses in AhaSend.

        An empty list means all domains of the account. A module that sends
        from a domain of its own adds it, so that the webhook and the
        credentials that Odoo creates cover that domain too.
        """
        domain = self._ahasend_values().domain
        return [domain] if domain else []

    @api.model
    def _ahasend_domains_changed(self):
        """Called when the sending domains of this database changed.

        A module that created an object in AhaSend that is limited to the
        sending domains, such as a webhook, updates it here.
        """
        return True

    @api.model
    def _ahasend_check_admin(self):
        """Refuse a user who is no administrator.

        The actions that call AhaSend use the API key of the database. Their
        buttons are shown to administrators only, and this keeps other users
        from calling the methods behind them directly.
        """
        if not (self.env.su or self.env.user.has_group("base.group_system")):
            raise AccessError(
                self.env._("Only an administrator can use AhaSend from Odoo.")
            )

    @api.model
    def _ahasend_request(self, method, path, params=None, json=None, api_key=None):
        """Call the AhaSend Management API.

        :param path: path after ``/v2/accounts/{account_id}``
        :param api_key: an API key to use instead of the one of the settings,
            such as a read-only key that a module keeps for itself
        :return: the decoded JSON answer, or ``{}`` for an empty answer
        :raise AhaSendError: when AhaSend answers an error status
        """
        values = self._ahasend_values()
        if api_key:
            values = values._replace(api_key=api_key)
        if not values.api_key or not values.account_id:
            raise UserError(
                self.env._("Set the AhaSend API key and account ID in the settings.")
            )
        url = f"{values.api_url}/v2/accounts/{values.account_id}{path}"
        try:
            response = requests.request(
                method,
                url,
                params=params,
                json=json,
                headers={
                    "Authorization": f"Bearer {values.api_key}",
                    "Accept": "application/json",
                },
                timeout=values.timeout,
            )
        except requests.RequestException as error:
            _logger.warning("AhaSend API request failed: %s", error)
            raise UserError(
                self.env._("AhaSend could not be reached: %s", error)
            ) from error
        if response.status_code >= 400:
            try:
                message = response.json().get("message") or response.text
            except ValueError:
                message = response.text
            raise AhaSendError(
                self._ahasend_error_message(
                    method, path, response.status_code, message
                ),
                response.status_code,
                message,
            )
        if not response.content:
            return {}
        return response.json()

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
        if resource in ("suppressions", "api-keys"):
            return f"{resource}:{action}"
        return False

    @api.model
    def _ahasend_error_message(self, method, path, status, message):
        """Explain an error answer of AhaSend in words an administrator acts on."""
        if status == 401:
            return self.env._(
                "AhaSend does not accept the API key. Check the account ID and "
                "the secret key in the AhaSend settings."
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

    @api.model
    def _ahasend_delete(self, path):
        """Delete an AhaSend object. One that is already gone counts as deleted.

        :return: False when AhaSend no longer had the object
        """
        try:
            self._ahasend_request("DELETE", path)
        except AhaSendError as error:
            if error.status == 403:
                objects = {
                    "webhooks": self.env._("the webhook"),
                    "routes": self.env._("the route"),
                    "smtp-credentials": self.env._("the SMTP credential"),
                    "api-keys": self.env._("the API key"),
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

    @api.model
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
    def _ahasend_public_url(self, path):
        """Return the public address of this database for ``path``.

        :raise UserError: when the Odoo URL is not a public https:// address
        """
        base_url = self._ahasend_values().webhooks_base_url
        if not base_url.startswith("https://"):
            raise UserError(
                self.env._(
                    "AhaSend can only call a public https:// address. Set the "
                    "Odoo URL in the AhaSend settings."
                )
            )
        return f"{base_url}{path}/{self.env.cr.dbname}"

    @api.model
    def _ahasend_signature_valid(self, secret, webhook_id, timestamp, signature, body):
        """Check a signed AhaSend delivery (webhook or inbound route).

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
            if version == "v1" and hmac.compare_digest(value, expected):
                return True
        return False
