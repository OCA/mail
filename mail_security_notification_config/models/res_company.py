from odoo import fields, models


class ResCompany(models.Model):
    _inherit = "res.company"

    security_notify_login = fields.Boolean(
        string="Notify Login Change",
        default=True,
    )
    security_notify_password = fields.Boolean(
        string="Notify Password Change",
        default=True,
    )
    security_notify_email = fields.Boolean(
        string="Notify Email Change",
        default=True,
    )
    security_notify_totp_activated = fields.Boolean(
        string="Notify 2FA Activation",
        default=True,
    )
    security_notify_totp_deactivated = fields.Boolean(
        string="Notify 2FA Deactivation",
        default=True,
    )
    security_notify_device_added = fields.Boolean(
        string="Notify Trusted Device Added",
        default=True,
    )
    security_notify_device_removed = fields.Boolean(
        string="Notify Trusted Device Removed",
        default=True,
    )
