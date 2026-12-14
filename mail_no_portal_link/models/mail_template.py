# Copyright 2026 Open Eye Development <https://openeyedev.eu>.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).

from odoo import fields, models

# Context key set while a template is created/updated: Odoo then renders the
# template fields on the first record of the model to validate them
# (_check_can_be_rendered), which must NOT be taken as "this body will be
# posted on that record".
SKIP_MARKER_CONTEXT_KEY = "mail_no_portal_link_skip_marker"


class MailTemplate(models.Model):
    _inherit = "mail.template"

    include_portal_link = fields.Selection(
        selection=[
            ("default", "Default (from general settings)"),
            ("include", "Include portal link"),
            ("no_include", "Do not include portal link"),
        ],
        string="Portal link",
        default="default",
        help="Whether the portal access button (link to the customer portal, "
        "possibly signed with an access token) is included in notification "
        "emails sent with this template. 'Default' follows the global "
        "setting (Settings > General Settings > Emails).",
    )

    def _check_can_be_rendered(self, fnames=None, render_options=None):
        # validation renders must not be taken as "this body will be posted
        # on that record"
        self = self.with_context(**{SKIP_MARKER_CONTEXT_KEY: True})
        return super()._check_can_be_rendered(
            fnames=fnames, render_options=render_options
        )

    def _render_field(self, field, res_ids, *args, **kwargs):
        values = super()._render_field(field, res_ids, *args, **kwargs)
        if (
            field == "body_html"
            and len(res_ids) == 1
            and self.model
            and not self.env.context.get(SKIP_MARKER_CONTEXT_KEY)
        ):
            # remember which template rendered the body of this record, so
            # that a message posted right after (e.g. invoice "Send" button,
            # which calls message_post directly) applies this template's
            # "Portal link" setting; see mail.thread._mail_portal_link_suppressed
            marker_model = self.env["mail.no.portal.link.marker"].sudo()
            marker = marker_model.search(
                [("res_model", "=", self.model), ("res_id", "=", res_ids[0])],
                limit=1,
            )
            if marker:
                marker.template_id = self.id
            else:
                marker_model.create(
                    {
                        "res_model": self.model,
                        "res_id": res_ids[0],
                        "template_id": self.id,
                    }
                )
        return values
