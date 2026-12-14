# Copyright 2026 Open Eye Development <https://openeyedev.eu>.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).

from odoo import fields, models


class MailNoPortalLinkTest(models.Model):
    """Test model combining mail.thread and portal.mixin, like e.g. sale orders.

    Only registered when tests are enabled (see the module __init__.py).
    """

    _name = "mail.no.portal.link.test"
    _description = "Mail No Portal Link Test"
    _inherit = ["mail.thread", "portal.mixin"]

    name = fields.Char(required=True)
    partner_id = fields.Many2one("res.partner")
