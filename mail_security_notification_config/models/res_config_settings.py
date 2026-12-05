from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    security_notify_login = fields.Boolean(
        related="company_id.security_notify_login",
        readonly=False,
    )
    security_notify_password = fields.Boolean(
        related="company_id.security_notify_password",
        readonly=False,
    )
    security_notify_email = fields.Boolean(
        related="company_id.security_notify_email",
        readonly=False,
    )
    security_notify_totp_activated = fields.Boolean(
        related="company_id.security_notify_totp_activated",
        readonly=False,
    )
    security_notify_totp_deactivated = fields.Boolean(
        related="company_id.security_notify_totp_deactivated",
        readonly=False,
    )
    security_notify_device_added = fields.Boolean(
        related="company_id.security_notify_device_added",
        readonly=False,
    )
    security_notify_device_removed = fields.Boolean(
        related="company_id.security_notify_device_removed",
        readonly=False,
    )
