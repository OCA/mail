# Copyright 2026 AhaSend B.V.
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

import logging

from odoo import api, models

_logger = logging.getLogger(__name__)


class AhaSendApi(models.AbstractModel):
    _inherit = "ahasend.api"

    @api.model
    def _ahasend_webhook_verify(self, webhook_id, timestamp, signature, body):
        """Check a delivery of the tracking webhook against its secret."""
        secret = (
            self.env["ir.config_parameter"].sudo().get_param("ahasend.webhook_secret")
        )
        return self._ahasend_signature_valid(
            secret, webhook_id, timestamp, signature, body
        )

    @api.model
    def _ahasend_domains_changed(self):
        """Make the tracking webhook follow the sending domains.

        A webhook for all domains of the account needs no change.
        """
        res = super()._ahasend_domains_changed()
        webhook_id = (
            self.env["ir.config_parameter"].sudo().get_param("ahasend.webhook_id")
        )
        domains = self._ahasend_domains()
        if webhook_id and domains:
            self._ahasend_request(
                "PUT", f"/webhooks/{webhook_id}", json={"domains": domains}
            )
            _logger.info(
                "AhaSend: webhook %s now covers %s", webhook_id, ", ".join(domains)
            )
        return res
