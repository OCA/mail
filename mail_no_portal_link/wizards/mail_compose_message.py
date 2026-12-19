# Copyright 2026 Open Eye Development <https://openeyedev.eu>.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).

from odoo import models

from ..models.mail_thread import MARKER_MODEL, TEMPLATE_CONTEXT_KEY


class MailComposeMessage(models.TransientModel):
    _inherit = "mail.compose.message"

    def _action_send_mail_comment(self, res_ids):
        if self.template_id:
            # Propagate the template used to post the message, so that the
            # notification emails can apply the template's "Portal link"
            # setting (see mail.thread._mail_portal_link_suppressed).
            self = self.with_context(**{TEMPLATE_CONTEXT_KEY: self.template_id.id})
        elif self.model:
            # no template: drop any render marker left by a template preview,
            # so the global default applies
            self.env[MARKER_MODEL].sudo().search(
                [("res_model", "=", self.model), ("res_id", "in", list(res_ids))]
            ).unlink()
        return super()._action_send_mail_comment(res_ids)
