# Copyright 2024 Dixmit
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

from odoo import models


class ResPartner(models.Model):
    _name = "res.partner"
    _inherit = ["mail.thread.phone", "res.partner"]

    def _whatsapp_get_partner(self):
        return self

    def _phone_get_number_fields(self):
        """This method returns the fields to use to find the number to use to
        send an SMS on a record."""
        result = set(super()._phone_get_number_fields())
        result.add("phone")
        return list(result)

    def _whatsapp_set_gateway_token(self, gateway, token):
        """Link the partner to ``token`` on ``gateway``.

        A partner can only have one configuration per gateway. When the
        partner already has one with another number (the phone was changed),
        it is updated instead of creating a second one.
        """
        self.ensure_one()
        gateway_channel = self.env["res.partner.gateway.channel"].search(
            [("partner_id", "=", self.id), ("gateway_id", "=", gateway.id)],
            limit=1,
        )
        if not gateway_channel:
            return self.env["res.partner.gateway.channel"].create(
                {
                    "partner_id": self.id,
                    "gateway_id": gateway.id,
                    "gateway_token": token,
                }
            )
        if gateway_channel.gateway_token != token:
            gateway_channel.gateway_token = token
        return gateway_channel
