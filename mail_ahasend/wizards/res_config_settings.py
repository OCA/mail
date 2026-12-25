# Copyright 2026 AhaSend B.V.
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

import logging

from odoo import fields, models
from odoo.exceptions import UserError

from ..models.ir_mail_server import (
    SENDING_ENCRYPTION,
    SENDING_HOST,
    SENDING_PORT,
    AhaSendError,
)

SENDING_SERVER_NAME = "AhaSend"

_logger = logging.getLogger(__name__)


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    mail_ahasend_account_id = fields.Char(
        string="AhaSend account ID",
    )
    mail_ahasend_api_key = fields.Char(
        string="AhaSend secret key",
        help="Secret key of an AhaSend API key. The scopes it needs depend "
        "on the AhaSend features you use; the setup guide lists them.",
    )
    mail_ahasend_domain = fields.Char(
        string="AhaSend sending domain",
        help="Limit the webhook and the suppression actions to this sending "
        "domain. Leave empty for all domains of the account.",
    )
    mail_ahasend_url_is_public = fields.Boolean(
        string="Odoo URL is public",
        compute="_compute_mail_ahasend_url_is_public",
    )
    mail_ahasend_sending_credential_id = fields.Char(
        string="AhaSend sending credential ID",
        readonly=True,
    )

    def _compute_mail_ahasend_url_is_public(self):
        """Tell whether AhaSend can reach the base URL of this Odoo."""
        url = self.env["ir.mail_server"]._ahasend_base_url()
        for settings in self:
            settings.mail_ahasend_url_is_public = url.startswith("https://")

    def get_values(self):
        res = super().get_values()
        # The account is kept on its mail server, so that a database can
        # hold several AhaSend accounts: the settings show the first one
        server = self.env["ir.mail_server"]._ahasend_settings_server()
        res.update(
            mail_ahasend_account_id=server.ahasend_account_id,
            mail_ahasend_api_key=server.ahasend_api_key,
            mail_ahasend_domain=server.from_filter,
            mail_ahasend_sending_credential_id=server.ahasend_credential_id,
        )
        return res

    def set_values(self):
        server = self.env["ir.mail_server"]._ahasend_settings_server()
        if server.ahasend_credential_id:
            stored_domain = (server.from_filter or "").strip().lower()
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
            if not (settings.mail_ahasend_account_id or "").strip():
                connections = settings._mail_ahasend_connections()
                if connections:
                    raise UserError(
                        settings._mail_ahasend_disconnect_first(connections)
                    )
        for settings in self:
            settings._mail_ahasend_server_write()
        return super().set_values()

    def _mail_ahasend_server_write(self):
        """Keep the AhaSend account of the settings on its mail server.

        The first save with an account creates the mail server, archived:
        Odoo sends through it once sending is connected.
        """
        self.ensure_one()
        server = self.env["ir.mail_server"]._ahasend_settings_server()
        values = {
            "ahasend_account_id": (self.mail_ahasend_account_id or "").strip(),
            "ahasend_api_key": (self.mail_ahasend_api_key or "").strip(),
            "from_filter": (self.mail_ahasend_domain or "").strip().lower(),
        }
        if server and not values["ahasend_account_id"]:
            # AhaSend is no longer used: the server Odoo made for it goes
            if server.active:
                server.write({"ahasend_account_id": False, "ahasend_api_key": False})
            else:
                server.unlink()
        elif server:
            server.write(
                {
                    key: value or False
                    for key, value in values.items()
                    if (server[key] or "") != value
                }
            )
        elif values["ahasend_account_id"]:
            self.env["ir.mail_server"].sudo().create(
                {
                    "name": SENDING_SERVER_NAME,
                    "smtp_host": SENDING_HOST,
                    "smtp_port": SENDING_PORT,
                    "smtp_encryption": SENDING_ENCRYPTION,
                    "active": False,
                    **values,
                }
            )

    def _mail_ahasend_endpoint(self, path):
        """Return the address of ``path`` for this database."""
        base_url = self.env["ir.mail_server"]._ahasend_base_url()
        return f"{base_url}{path}/{self.env.cr.dbname}" if base_url else False

    def _mail_ahasend_connections(self):
        """Return the names of the features that Odoo connected in AhaSend.

        Modules that create a webhook, a route or the like in AhaSend add
        theirs, so that AhaSend cannot be turned off while they are active.
        """
        server = self.env["ir.mail_server"]._ahasend_settings_server()
        if server.ahasend_credential_id:
            return [self.env._("sending")]
        return []

    def _mail_ahasend_sending_domain_check(self, server, domain):
        """Stop when AhaSend cannot send from the sending domain."""
        try:
            info = server._ahasend_domain_get(domain)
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
        sending domain, and turns on the mail server that uses it.
        """
        self.ensure_one()
        self.execute()
        server = self.env["ir.mail_server"]._ahasend_settings_server(
            raise_if_missing=True
        )
        if server.ahasend_credential_id:
            raise UserError(
                self.env._("Sending is already connected. Disconnect it first.")
            )
        domains = server._ahasend_domains()
        if not domains:
            raise UserError(
                self.env._(
                    "Fill in the sending domain first: the mail server sends "
                    "from that domain only."
                )
            )
        for domain in domains:
            self._mail_ahasend_sending_domain_check(server, domain)
        server.action_ahasend_create_credential()
        server.active = True
        return {"type": "ir.actions.client", "tag": "reload"}

    def action_ahasend_disconnect_sending(self):
        """Delete the SMTP credential and stop sending through AhaSend."""
        self.ensure_one()
        server = self.env["ir.mail_server"]._ahasend_settings_server()
        # A credential that someone deleted in AhaSend is gone already
        server.action_ahasend_delete_credential()
        server.active = False
        return {"type": "ir.actions.client", "tag": "reload"}

    def _mail_ahasend_disconnect_first(self, connections):
        return self.env._(
            "Disconnect %(features)s first. Turning AhaSend off would leave "
            "them active in your AhaSend account.",
            features=", ".join(connections),
        )
