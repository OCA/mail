# Copyright 2026 AhaSend B.V.
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

import logging

from odoo import api, fields, models
from odoo.exceptions import UserError

from ..models.ahasend_api import AhaSendError
from ..models.ir_mail_server import (
    SENDING_ENCRYPTION,
    SENDING_HOST,
    SENDING_PORT,
    SENDING_SERVER_NAME,
)

_logger = logging.getLogger(__name__)


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    mail_ahasend_enabled = fields.Boolean(
        string="Connect Odoo to AhaSend",
        config_parameter="ahasend.enabled",
    )
    mail_ahasend_account_id = fields.Char(
        string="AhaSend account ID",
        config_parameter="ahasend.account_id",
    )
    mail_ahasend_api_key = fields.Char(
        string="AhaSend secret key",
        config_parameter="ahasend.api_key",
        help="Secret key of an AhaSend API key. The scopes it needs depend "
        "on the AhaSend features you use; the setup guide lists them.",
    )
    mail_ahasend_domain = fields.Char(
        string="AhaSend sending domain",
        config_parameter="ahasend.domain",
        help="Limit the webhook and the suppression actions to this sending "
        "domain. Leave empty for all domains of the account.",
    )
    mail_ahasend_base_url = fields.Char(
        string="Odoo URL for AhaSend",
        config_parameter="ahasend.webhooks_base_url",
        help="The public https:// address AhaSend sends events and email to. "
        "Filled in with the base URL of this Odoo; change it when AhaSend "
        "must reach Odoo on another address.",
    )
    mail_ahasend_url_is_inferred = fields.Boolean(
        string="Odoo URL is the base URL",
        compute="_compute_mail_ahasend_url_is_inferred",
    )
    mail_ahasend_url_is_public = fields.Boolean(
        string="Odoo URL is public",
        compute="_compute_mail_ahasend_url_is_public",
    )
    mail_ahasend_sending_credential_id = fields.Char(
        string="AhaSend sending credential ID",
        config_parameter="ahasend.sending_credential_id",
        readonly=True,
    )

    @api.depends("mail_ahasend_base_url")
    def _compute_mail_ahasend_url_is_public(self):
        for settings in self:
            settings.mail_ahasend_url_is_public = bool(
                settings.mail_ahasend_base_url
                and settings.mail_ahasend_base_url.startswith("https://")
            )

    def _compute_mail_ahasend_url_is_inferred(self):
        """Tell whether the Odoo URL needs no attention, so the form hides it.

        That is when AhaSend can reach the address: the base URL of this
        Odoo, or the address in the system parameter
        ``ahasend.webhooks_base_url`` when one is set.
        """
        icp = self.env["ir.config_parameter"].sudo()
        url = icp.get_param("ahasend.webhooks_base_url") or icp.get_param(
            "web.base.url"
        )
        inferred = bool(url and url.startswith("https://"))
        for settings in self:
            settings.mail_ahasend_url_is_inferred = inferred

    @api.onchange("mail_ahasend_enabled")
    def _onchange_mail_ahasend_enabled(self):
        if self.mail_ahasend_enabled:
            return
        connections = self._mail_ahasend_connections()
        if connections:
            self.mail_ahasend_enabled = True
            return {
                "warning": {
                    "title": self.env._("AhaSend is still connected"),
                    "message": self._mail_ahasend_disconnect_first(connections),
                }
            }

    def get_values(self):
        res = super().get_values()
        icp = self.env["ir.config_parameter"].sudo()
        res["mail_ahasend_base_url"] = icp.get_param(
            "ahasend.webhooks_base_url"
        ) or icp.get_param("web.base.url")
        return res

    def set_values(self):
        icp = self.env["ir.config_parameter"].sudo()
        if icp.get_param("ahasend.sending_credential_id"):
            stored_domain = (icp.get_param("ahasend.domain") or "").strip().lower()
            for settings in self:
                domain = (settings.mail_ahasend_domain or "").strip().lower()
                if domain != stored_domain:
                    raise UserError(
                        self.env._(
                            "Disconnect sending from AhaSend before you "
                            "change the sending domain: the mail server only "
                            "sends from %(domain)s.",
                            domain=stored_domain,
                        )
                    )
        for settings in self:
            if not settings.mail_ahasend_enabled:
                connections = settings._mail_ahasend_connections()
                if connections:
                    raise UserError(
                        settings._mail_ahasend_disconnect_first(connections)
                    )
        # Store the Odoo URL only when it differs from the base URL, so a
        # later change of the base URL is followed.
        base_url = self.env["ir.config_parameter"].sudo().get_param("web.base.url")
        for settings in self:
            url = settings.mail_ahasend_base_url
            if url and base_url and url.rstrip("/") == base_url.rstrip("/"):
                settings.mail_ahasend_base_url = False
        return super().set_values()

    def _mail_ahasend_endpoint(self, path):
        """Return the address of ``path`` for this database, as shown."""
        self.ensure_one()
        if not self.mail_ahasend_base_url:
            return False
        base_url = self.mail_ahasend_base_url.rstrip("/")
        return f"{base_url}{path}/{self.env.cr.dbname}"

    def _mail_ahasend_connections(self):
        """Return the names of the features that Odoo connected in AhaSend.

        Modules that create a webhook, a route or the like in AhaSend add
        theirs, so that AhaSend cannot be turned off while they are active.
        """
        icp = self.env["ir.config_parameter"].sudo()
        if icp.get_param("ahasend.sending_credential_id"):
            return [self.env._("sending")]
        return []

    def _mail_ahasend_sending_domain_check(self, domain):
        """Stop when AhaSend cannot send from the sending domain."""
        api_helper = self.env["ahasend.api"]
        try:
            info = api_helper._ahasend_domain_get(domain)
        except AhaSendError as error:
            if error.status != 403:
                raise
            # The API key cannot read domains: AhaSend itself refuses the
            # email of a domain that is not ready
            return
        if not info:
            raise UserError(
                self.env._(
                    "Your AhaSend account has no domain %(domain)s. Add it in "
                    "AhaSend and verify its DNS records first.",
                    domain=domain,
                )
            )
        if not info.get("dns_valid"):
            raise UserError(
                self.env._(
                    "The DNS records of %(domain)s are not verified yet. "
                    "Finish the DNS setup in AhaSend first.",
                    domain=domain,
                )
            )
        if info.get("paused"):
            raise UserError(
                self.env._(
                    "AhaSend paused sending from %(domain)s. The domain's "
                    "page in AhaSend shows the reason.",
                    domain=domain,
                )
            )

    def action_ahasend_connect_sending(self):
        """Send the email of this database through AhaSend.

        Creates an SMTP credential in AhaSend that only sends from the
        sending domain, and the outgoing mail server that uses it.
        """
        self.ensure_one()
        self.execute()
        icp = self.env["ir.config_parameter"].sudo()
        if icp.get_param("ahasend.sending_credential_id"):
            raise UserError(
                self.env._("Sending is already connected. Disconnect it first.")
            )
        api_helper = self.env["ahasend.api"]
        domain = (api_helper._ahasend_values().domain or "").strip().lower()
        if not domain:
            raise UserError(
                self.env._(
                    "Fill in the sending domain first: the mail server sends "
                    "from that domain only."
                )
            )
        self._mail_ahasend_sending_domain_check(domain)
        credential = api_helper._ahasend_request(
            "POST",
            "/smtp-credentials",
            json={
                "name": f"Odoo ({self.env.cr.dbname})",
                "scope": "scoped",
                "domains": [domain],
            },
        )
        server = (
            self.env["ir.mail_server"]
            .sudo()
            .create(
                {
                    "name": SENDING_SERVER_NAME,
                    "smtp_host": SENDING_HOST,
                    "smtp_port": SENDING_PORT,
                    "smtp_encryption": SENDING_ENCRYPTION,
                    "smtp_authentication": "login",
                    "smtp_user": credential.get("username"),
                    "smtp_pass": credential.get("password"),
                    "from_filter": domain,
                }
            )
        )
        icp.set_param("ahasend.sending_credential_id", credential.get("id"))
        icp.set_param("ahasend.sending_server_id", server.id)
        _logger.info("AhaSend: connected sending from %s", domain)
        return {"type": "ir.actions.client", "tag": "reload"}

    def action_ahasend_disconnect_sending(self):
        """Delete the SMTP credential and the mail server Odoo made."""
        self.ensure_one()
        icp = self.env["ir.config_parameter"].sudo()
        credential_id = icp.get_param("ahasend.sending_credential_id")
        server = self.env["ir.mail_server"]._ahasend_sending_server(archived=True)
        if credential_id:
            # A credential that someone deleted in AhaSend is gone already
            self.env["ahasend.api"]._ahasend_delete(
                f"/smtp-credentials/{credential_id}"
            )
            _logger.info("AhaSend: deleted SMTP credential %s", credential_id)
        server.unlink()
        icp.set_param("ahasend.sending_credential_id", False)
        icp.set_param("ahasend.sending_server_id", False)
        return {"type": "ir.actions.client", "tag": "reload"}

    def _mail_ahasend_disconnect_first(self, connections):
        return self.env._(
            "Disconnect %(features)s first. Turning AhaSend off would leave "
            "them active in your AhaSend account.",
            features=", ".join(connections),
        )
