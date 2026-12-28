# Copyright 2018-2022 Camptocamp SA
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html).

from odoo import fields, models


class MailTrackingValue(models.Model):
    _inherit = "mail.tracking.value"

    old_value_ids = fields.Json("Old Value Ids", readonly=True)
    new_value_ids = fields.Json("New Value Ids", readonly=True)
