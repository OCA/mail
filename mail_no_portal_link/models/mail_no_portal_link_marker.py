# Copyright 2026 Open Eye Development <https://openeyedev.eu>.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).

from odoo import fields, models


class MailNoPortalLinkMarker(models.Model):
    """Remembers which mail template last rendered the body of a record.

    Used to apply the template's "Portal link" setting when the record is
    then notified by email through a flow that calls ``message_post``
    directly, without the mail composer (e.g. the invoice "Send" button).
    Markers are deleted once the record has been notified.
    """

    _name = "mail.no.portal.link.marker"
    _description = "Mail No Portal Link Render Marker"

    res_model = fields.Char(required=True, index=True)
    res_id = fields.Integer(required=True, index=True)
    template_id = fields.Many2one("mail.template", required=True, ondelete="cascade")
