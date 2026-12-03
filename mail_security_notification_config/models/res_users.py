from odoo import models
from odoo.tools.translate import code_translations

SECURITY_NOTIFICATION_SUBJECTS = [
    ("mail", "Security Update: Login Changed", "security_notify_login"),
    ("mail", "Security Update: Password Changed", "security_notify_password"),
    ("mail", "Security Update: Email Changed", "security_notify_email"),
    (
        "auth_totp_mail",
        "Security Update: 2FA Activated",
        "security_notify_totp_activated",
    ),
    (
        "auth_totp_mail",
        "Security Update: 2FA Deactivated",
        "security_notify_totp_deactivated",
    ),
    (
        "auth_totp_mail",
        "Security Update: Device Added",
        "security_notify_device_added",
    ),
    (
        "auth_totp_mail",
        "Security Update: Device Removed",
        "security_notify_device_removed",
    ),
]


class ResUsers(models.Model):
    _inherit = "res.users"

    def _get_security_notification_field(self, subject):
        lang = self.env.lang or "en_US"
        for module, source, field_name in SECURITY_NOTIFICATION_SUBJECTS:
            if subject == source:
                return field_name
            if lang != "en_US":
                translations = code_translations.get_python_translations(module, lang)
                if subject == translations.get(source, source):
                    return field_name
        return False

    def _notify_security_setting_update(
        self, subject, content, mail_values=None, **kwargs
    ):
        field_name = self._get_security_notification_field(subject)
        users = self
        if field_name:
            users = self.filtered(lambda user: user.company_id[field_name])
        if not users:
            return
        return super(ResUsers, users)._notify_security_setting_update(
            subject, content, mail_values=mail_values, **kwargs
        )
