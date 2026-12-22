from datetime import datetime, timedelta

from odoo.tests import tagged, users

from odoo.addons.auth_totp.controllers.home import TRUSTED_DEVICE_AGE
from odoo.addons.mail.tests.common import MailCommon, mail_new_test_user


@tagged("-at_install", "post_install")
class TestSecurityNotification(MailCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.user_employee.company_id

    def _security_mails(self, subject):
        return self._new_mails.filtered(lambda mail: mail.subject == subject)

    def _write_and_count(self, vals, subject):
        with self.mock_mail_gateway():
            self.env.user.write(vals)
        return len(self._security_mails(subject))

    def test_settings_default_enabled(self):
        settings = self.env["res.config.settings"].create({})
        self.assertTrue(settings.security_notify_password)
        self.assertTrue(self.company.security_notify_login)
        self.assertTrue(self.company.security_notify_device_removed)

    def test_settings_save_on_company(self):
        settings = self.env["res.config.settings"].create(
            {"security_notify_password": False}
        )
        settings.execute()
        self.assertFalse(self.env.company.security_notify_password)

    @users("employee")
    def test_password_notification(self):
        subject = "Security Update: Password Changed"
        self.assertEqual(self._write_and_count({"password": "newpassword"}, subject), 1)
        self.company.sudo().security_notify_password = False
        self.assertEqual(
            self._write_and_count({"password": "newpassword2"}, subject), 0
        )

    @users("employee")
    def test_password_disabled_keeps_login_and_email(self):
        self.company.sudo().security_notify_password = False
        with self.mock_mail_gateway():
            self.env.user.write(
                {
                    "login": "newlogin",
                    "password": "newpassword",
                    "email": "new.employee@example.com",
                }
            )
        self.assertEqual(len(self._security_mails("Security Update: Login Changed")), 1)
        self.assertEqual(len(self._security_mails("Security Update: Email Changed")), 1)
        self.assertFalse(self._security_mails("Security Update: Password Changed"))

    @users("employee")
    def test_login_notification(self):
        subject = "Security Update: Login Changed"
        self.company.sudo().security_notify_login = False
        self.assertEqual(self._write_and_count({"login": "newlogin"}, subject), 0)

    @users("employee")
    def test_email_notification(self):
        subject = "Security Update: Email Changed"
        self.company.sudo().security_notify_email = False
        vals = {"email": "new.employee@example.com"}
        self.assertEqual(self._write_and_count(vals, subject), 0)

    @users("employee")
    def test_totp_notification(self):
        self.company.sudo().write(
            {
                "security_notify_totp_activated": False,
                "security_notify_totp_deactivated": False,
            }
        )
        activated = "Security Update: 2FA Activated"
        deactivated = "Security Update: 2FA Deactivated"
        self.assertEqual(self._write_and_count({"totp_secret": "test"}, activated), 0)
        self.assertEqual(self._write_and_count({"totp_secret": False}, deactivated), 0)

    @users("employee")
    def test_trusted_device_notification(self):
        self.company.sudo().write(
            {
                "security_notify_device_added": False,
                "security_notify_device_removed": False,
            }
        )
        with self.mock_mail_gateway():
            self.env["auth_totp.device"].sudo()._generate(
                "trusted_device_chrome",
                "Chrome on Windows",
                datetime.now() + timedelta(seconds=TRUSTED_DEVICE_AGE),
            )
        self.assertFalse(self._security_mails("Security Update: Device Added"))
        with self.mock_mail_gateway():
            self.env["auth_totp.device"].flush_model()
            self.env.user.sudo(False)._revoke_all_devices()
        self.assertFalse(self._security_mails("Security Update: Device Removed"))

    def test_translated_subject(self):
        self.env["res.lang"]._activate_lang("th_TH")
        self.company.security_notify_password = False
        user = self.user_employee.with_context(lang="th_TH")
        with self.mock_mail_gateway():
            user.write({"password": "newpassword"})
        self.assertFalse(self._new_mails)
        self.company.security_notify_password = True
        with self.mock_mail_gateway():
            user.write({"password": "newpassword2"})
        self.assertEqual(
            self._new_mails.mapped("subject"),
            ["อัปเดตความปลอดภัย: เปลี่ยนรหัสผ่านแล้ว"],
        )

    def test_multi_company_users(self):
        other_company = self.env["res.company"].create({"name": "Other Company"})
        other_user = mail_new_test_user(
            self.env,
            login="other_employee",
            email="other.employee@example.com",
            company_id=other_company.id,
            company_ids=[(6, 0, other_company.ids)],
        )
        self.company.security_notify_password = False
        with self.mock_mail_gateway():
            (self.user_employee | other_user).write({"password": "newpassword"})
        mails = self._security_mails("Security Update: Password Changed")
        self.assertEqual(mails.mapped("email_to"), [other_user.email_formatted])

    def test_portal_user_change_password(self):
        portal_user = mail_new_test_user(
            self.env,
            login="portal_user",
            password="portal_user_password",
            email="portal.user@example.com",
            groups="base.group_portal",
        )
        portal_user.company_id.security_notify_password = False
        with self.mock_mail_gateway():
            portal_user.with_user(portal_user).change_password(
                "portal_user_password", "portal_user_new_password"
            )
        self.assertFalse(self._security_mails("Security Update: Password Changed"))
