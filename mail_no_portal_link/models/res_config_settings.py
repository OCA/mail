# Copyright 2026 Open Eye Development <https://openeyedev.eu>.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).

from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    portal_link_default = fields.Selection(
        selection=[
            ("default_no_include", "Default No Portal Link"),
            ("default_include", "Default Show Portal Link"),
        ],
        string="Portal link in notification emails",
        help="Default behavior for the portal access button in notification "
        "emails sent to portal users and shared customers. This can be "
        "overridden per mail template with the 'Portal link' field.",
        default="default_include",
        required=True,
        config_parameter="mail_no_portal_link.portal_link_default",
    )
