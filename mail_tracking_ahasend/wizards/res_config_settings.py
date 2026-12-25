# Copyright 2026 AhaSend B.V.
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

from odoo import fields, models

from ..models.ir_mail_server import WEBHOOK_PATH


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    mail_tracking_ahasend_webhook_secret = fields.Char(
        string="AhaSend webhook secret",
        help="Filled in when you connect tracking from Odoo. When you create "
        "the webhook in the AhaSend dashboard instead, copy its secret here.",
    )
    mail_tracking_ahasend_webhook_id = fields.Char(
        string="AhaSend webhook ID",
        readonly=True,
    )
    mail_tracking_ahasend_webhook_url = fields.Char(
        string="AhaSend webhook endpoint URL",
        compute="_compute_mail_tracking_ahasend_webhook_url",
        help="The address AhaSend sends tracking events to. Connect tracking "
        "registers it; when you create the webhook in the AhaSend dashboard, "
        "use it as the endpoint URL.",
    )

    def _compute_mail_tracking_ahasend_webhook_url(self):
        server = self.env["ir.mail_server"]._ahasend_settings_server()
        for settings in self:
            url = settings._mail_ahasend_endpoint(WEBHOOK_PATH)
            settings.mail_tracking_ahasend_webhook_url = (
                f"{url}/{server.id}" if url and server else False
            )

    def get_values(self):
        res = super().get_values()
        server = self.env["ir.mail_server"]._ahasend_settings_server()
        res.update(
            mail_tracking_ahasend_webhook_id=server.ahasend_webhook_id,
            mail_tracking_ahasend_webhook_secret=server.ahasend_webhook_secret,
        )
        return res

    def _mail_ahasend_server_write(self):
        if not (self.mail_ahasend_account_id or "").strip():
            return super()._mail_ahasend_server_write()
        res = super()._mail_ahasend_server_write()
        server = self.env["ir.mail_server"]._ahasend_settings_server()
        secret = (self.mail_tracking_ahasend_webhook_secret or "").strip()
        if server and (server.ahasend_webhook_secret or "") != secret:
            server.ahasend_webhook_secret = secret or False
        return res

    def action_ahasend_register_webhook(self):
        """Create the AhaSend webhook that feeds Odoo's mail tracking."""
        self.ensure_one()
        self.execute()
        self.env["ir.mail_server"]._ahasend_settings_server(
            raise_if_missing=True
        ).action_ahasend_register_webhook()
        return {"type": "ir.actions.client", "tag": "reload"}

    def action_ahasend_unregister_webhook(self):
        """Delete the AhaSend webhook that Odoo registered."""
        self.ensure_one()
        self.env[
            "ir.mail_server"
        ]._ahasend_settings_server().action_ahasend_unregister_webhook()
        return {"type": "ir.actions.client", "tag": "reload"}

    def action_ahasend_sync(self):
        """Fetch the AhaSend status of the recent emails."""
        self.ensure_one()
        return (
            self.env["ir.mail_server"]
            ._ahasend_settings_server(raise_if_missing=True)
            .action_ahasend_sync()
        )

    def _mail_ahasend_connections(self):
        connections = super()._mail_ahasend_connections()
        if self.env["ir.mail_server"]._ahasend_settings_server().ahasend_webhook_id:
            connections.append(self.env._("delivery tracking"))
        return connections
