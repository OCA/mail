# Copyright 2026 AhaSend B.V.
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

import logging

from odoo import api, fields, models
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)

WEBHOOK_PATH = "/mail/tracking/ahasend"

# The events the Odoo webhook listens to
WEBHOOK_EVENTS = (
    "on_delivered",
    "on_transient_error",
    "on_failed",
    "on_bounced",
    "on_suppressed",
    "on_opened",
    "on_clicked",
    "on_unsubscribed",
    "on_complained",
    # An unsubscribe with the AhaSend link, or a spam complaint
    "on_suppression_created",
)


class IrMailServer(models.Model):
    _inherit = "ir.mail_server"

    ahasend_webhook_id = fields.Char(
        string="AhaSend webhook ID",
        groups="base.group_system",
        readonly=True,
        copy=False,
    )
    ahasend_webhook_secret = fields.Char(
        string="AhaSend webhook secret",
        groups="base.group_system",
        copy=False,
        help="Filled in when you connect tracking from Odoo. When you create "
        "the webhook in the AhaSend dashboard instead, copy its secret here.",
    )
    ahasend_webhook_url = fields.Char(
        string="AhaSend webhook endpoint URL",
        compute="_compute_ahasend_webhook_url",
        groups="base.group_system",
        help="The address AhaSend sends the tracking events of this mail server to.",
    )

    def _compute_ahasend_webhook_url(self):
        base_url = self._ahasend_base_url()
        for server in self:
            server.ahasend_webhook_url = (
                f"{base_url}{WEBHOOK_PATH}/{self.env.cr.dbname}/{server.id}"
                if server.id
                else False
            )

    def _ahasend_domains_changed(self):
        """Make the tracking webhook follow the sending domains."""
        res = super()._ahasend_domains_changed()
        for server in self.filtered("ahasend_webhook_id"):
            server._ahasend_request(
                "PUT",
                f"/webhooks/{server.ahasend_webhook_id}",
                json=server._ahasend_webhook_scope(),
            )
        return res

    def _ahasend_webhook_scope(self):
        domains = self._ahasend_domains()
        if domains:
            return {"scope": "scoped", "domains": domains}
        return {"scope": "global"}

    @api.ondelete(at_uninstall=False)
    def _unlink_except_ahasend_webhook(self):
        if self.filtered("ahasend_webhook_id"):
            raise UserError(
                self.env._(
                    "Disconnect tracking first: the mail server has a webhook "
                    "in AhaSend."
                )
            )

    def action_ahasend_register_webhook(self):
        """Create the AhaSend webhook that feeds Odoo's mail tracking."""
        self.ensure_one()
        if self.ahasend_webhook_id:
            raise UserError(
                self.env._("Tracking is already connected. Disconnect it first.")
            )
        body = {
            "name": f"Odoo mail tracking ({self.env.cr.dbname})",
            "url": f"{self._ahasend_public_url(WEBHOOK_PATH)}/{self.id}",
            "enabled": True,
            **self._ahasend_webhook_scope(),
            **dict.fromkeys(WEBHOOK_EVENTS, True),
        }
        webhook = self._ahasend_request("POST", "/webhooks", json=body)
        self.write(
            {
                "ahasend_webhook_id": webhook.get("id"),
                "ahasend_webhook_secret": webhook.get("secret"),
            }
        )
        _logger.info("AhaSend: registered webhook %s", webhook.get("id"))
        return True

    def action_ahasend_unregister_webhook(self):
        """Delete the AhaSend webhook that Odoo registered."""
        for server in self.filtered("ahasend_webhook_id"):
            # A webhook that someone deleted in AhaSend is gone already
            server._ahasend_delete(f"/webhooks/{server.ahasend_webhook_id}")
            server.write({"ahasend_webhook_id": False, "ahasend_webhook_secret": False})
        return True

    def action_ahasend_sync(self):
        """Fetch the AhaSend status of the recent emails of this mail server."""
        self._ahasend_check_admin()
        self.ensure_one()
        result = self.env["mail.tracking.email"]._ahasend_sync(self)
        message = self.env._(
            "Checked %(checked)s emails of the last %(days)s day(s): "
            "%(updated)s got a new status.",
            checked=result["checked"],
            days=result["days"],
            updated=result["updated"],
        )
        if not result["complete"]:
            message = self.env._(
                "%s The sync stopped before it was done. Run it again later.",
                message,
            )
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": self.env._("Sync from AhaSend"),
                "message": message,
                "type": "success" if result["complete"] else "warning",
                "sticky": not result["complete"],
            },
        }
