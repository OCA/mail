# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl.html).

from odoo import fields

from odoo.addons.mail.tests.common import MailCommon, mail_new_test_user


class TestMailActivityReminderLayout(MailCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.user_email = mail_new_test_user(
            cls.env,
            login="reminder_email",
            name="Reminder Email",
            email="reminder.email@test.example.com",
            groups="base.group_user",
            notification_type="email",
        )
        cls.activity_type = cls.env["mail.activity.type"].create(
            {"name": "Activity Type", "reminders": "0"}
        )
        cls.partner = cls.env["res.partner"].create({"name": "Test Partner"})

    def test_reminder_uses_light_layout(self):
        with self.mock_mail_gateway():
            activity = self.env["mail.activity"].create(
                {
                    "summary": "Call the customer",
                    "activity_type_id": self.activity_type.id,
                    "res_model_id": self.env["ir.model"]._get_id("res.partner"),
                    "res_id": self.partner.id,
                    "date_deadline": fields.Date.today(),
                    "user_id": self.user_email.id,
                }
            )
        # Only the mails of the reminder are collected by the second mock
        with self.mock_mail_gateway():
            activity.action_remind()
        self.assertEqual(len(self._new_mails), 1)
        self.assertEqual(self._new_mails.recipient_ids, self.user_email.partner_id)
        body = self._new_mails.body_html
        self.assertIn("Call the customer", body)
        # Header of mail.mail_notification_light, with the model description
        self.assertIn("Your Activity", body)
        self.assertEqual(
            self._new_mails.mail_message_id.email_layout_xmlid,
            "mail.mail_notification_light",
        )
