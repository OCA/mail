# Copyright 2026 AhaSend B.V.
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import UserError

# A suppression made from Odoo lasts this many days: AhaSend needs an end
# date for each suppression.
SUPPRESSION_DAYS = 365


class ResPartner(models.Model):
    _inherit = "res.partner"

    @api.model
    def _ahasend_targets(self):
        """Return the (mail server, sending domain) pairs that suppressions
        are kept for. The domain is False for all domains of the account.
        """
        servers = self.env["ir.mail_server"]._ahasend_servers()
        if not servers:
            raise UserError(
                self.env._("No outgoing mail server holds an AhaSend account.")
            )
        return [
            (server, domain)
            for server in servers
            for domain in server._ahasend_domains() or [False]
        ]

    def _ahasend_suppressions(self):
        """Return the AhaSend suppressions of the partner's email address."""
        self.ensure_one()
        suppressions = []
        for server, domain in self._ahasend_targets():
            params = {"email": self.email_normalized or self.email, "limit": 100}
            if domain:
                params["domain"] = domain
            result = server._ahasend_request("GET", "/suppressions", params=params)
            suppressions += result.get("data") or []
        return suppressions

    def _ahasend_suppression_expires_at(self):
        """Return the end date of a new suppression, in RFC 3339 format."""
        expires_at = fields.Datetime.now() + timedelta(days=SUPPRESSION_DAYS)
        return expires_at.strftime("%Y-%m-%dT%H:%M:%SZ")

    def _ahasend_require_email(self):
        missing = self.filtered(lambda partner: not partner.email)
        if missing:
            raise UserError(
                self.env._(
                    "These contacts have no email address: %s",
                    ", ".join(missing.mapped("display_name")),
                )
            )

    def action_ahasend_check_suppressed(self):
        """Mark the partner as bounced when AhaSend suppresses the address."""
        self.env["ir.mail_server"]._ahasend_check_admin()
        self._ahasend_require_email()
        for partner in self:
            suppressions = partner._ahasend_suppressions()
            if suppressions:
                reasons = ", ".join(
                    filter(None, (item.get("reason") for item in suppressions))
                )
                partner.email_bounced = True
                # Plain text: the reason and the address come from outside
                partner.message_post(
                    body=self.env._(
                        "AhaSend suppresses %(email)s. Reason: %(reason)s",
                        email=partner.email,
                        reason=reasons or self.env._("unknown"),
                    )
                )
            elif partner.email_bounced:
                partner.email_bounced = False
                partner.message_post(
                    body=self.env._(
                        "AhaSend does not suppress %s. The bounce mark is removed.",
                        partner.email,
                    )
                )
        return True

    def action_ahasend_suppress(self):
        """Add the partner's address to the AhaSend suppressions."""
        self.env["ir.mail_server"]._ahasend_check_admin()
        self._ahasend_require_email()
        targets = self._ahasend_targets()
        expires_at = self._ahasend_suppression_expires_at()
        for partner in self:
            for server, domain in targets:
                body = {
                    "email": partner.email_normalized or partner.email,
                    "reason": self.env._("Suppressed from Odoo"),
                    "expires_at": expires_at,
                }
                if domain:
                    body["domain"] = domain
                server._ahasend_request("POST", "/suppressions", json=body)
            partner.email_bounced = True
            partner.message_post(
                body=self.env._(
                    "%s was added to the AhaSend suppressions.", partner.email
                )
            )
        return True

    def action_ahasend_unsuppress(self):
        """Remove the partner's address from the AhaSend suppressions."""
        self.env["ir.mail_server"]._ahasend_check_admin()
        self._ahasend_require_email()
        targets = self._ahasend_targets()
        for partner in self:
            for server, domain in targets:
                params = {"email": partner.email_normalized or partner.email}
                if domain:
                    params["domain"] = domain
                # A suppression that is gone already counts as removed
                server._ahasend_delete("/suppressions", params=params)
            partner.email_bounced = False
            partner.message_post(
                body=self.env._(
                    "%s was removed from the AhaSend suppressions.", partner.email
                )
            )
        return True
