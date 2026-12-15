# Copyright 2026 glueckkanja AG
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
from contextlib import contextmanager
from unittest.mock import patch

from odoo.exceptions import AccessError
from odoo.tests import new_test_user

from odoo.addons.base.tests.common import BaseCommon
from odoo.addons.mail.models.mail_activity import MailActivity as CoreMailActivity
from odoo.addons.mail_activity_restrict.models.mail_activity import SKIP_RESTRICT_KEY

RESTRICT_ERROR = "only the assigned user"


class TestMailActivityRestrict(BaseCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.activity_type_unrestricted = cls.env["mail.activity.type"].create(
            {"name": "Unrestricted Activity"}
        )
        cls.activity_type_restricted = cls.env["mail.activity.type"].create(
            {"name": "Restricted Activity", "can_write_restrict": True}
        )
        # Both users may edit the partner, so only this module can refuse them
        groups = "base.group_user,base.group_partner_manager"
        cls.user_assigned = new_test_user(cls.env, login="assigned", groups=groups)
        cls.user_other = new_test_user(cls.env, login="other", groups=groups)

    def _schedule(self, activity_type, user=None):
        partner = self.partner.with_user(user) if user else self.partner
        return partner.activity_schedule(
            activity_type_id=activity_type.id, user_id=self.user_assigned.id
        )

    @contextmanager
    def _write_on_notify(self):
        # like mail_activity_reminder: write on the activity while notifying
        core_action_notify = CoreMailActivity.action_notify

        def action_notify_writing(activities):
            res = core_action_notify(activities)
            activities.write({"note": "Notified"})
            return res

        with patch.object(
            CoreMailActivity,
            "action_notify",
            autospec=True,
            side_effect=action_notify_writing,
        ) as action_notify:
            yield action_notify

    def test_unrestricted_other_user_can_edit(self):
        activity = self._schedule(self.activity_type_unrestricted)
        activity_other = activity.with_user(self.user_other)
        self.assertTrue(activity_other.can_write)
        activity_other.write({"summary": "Changed by other"})
        self.assertEqual(activity.summary, "Changed by other")

    def test_restricted_other_user_refused(self):
        # other user may create it for the assignee, then is out
        with self._write_on_notify() as action_notify:
            activity = self._schedule(self.activity_type_restricted, self.user_other)
        action_notify.assert_called()
        self.assertIn("Notified", str(activity.note))
        activity_other = activity.with_user(self.user_other)
        self.assertFalse(activity_other.can_write)
        with self.assertRaisesRegex(AccessError, RESTRICT_ERROR):
            activity_other.write({"summary": "Changed by other"})
        with self.assertRaisesRegex(AccessError, RESTRICT_ERROR):
            activity_other.write({"user_id": self.user_other.id})
        with self.assertRaisesRegex(AccessError, RESTRICT_ERROR):
            activity_other.with_context(**{SKIP_RESTRICT_KEY: True}).write(
                {"summary": "Changed by other"}
            )
        with self.assertRaisesRegex(AccessError, RESTRICT_ERROR):
            activity_other.action_done()
        with self.assertRaisesRegex(AccessError, RESTRICT_ERROR):
            activity_other.action_cancel()
        with self.assertRaisesRegex(AccessError, RESTRICT_ERROR):
            activity_other.unlink()
        self.assertEqual(self.partner.activity_ids, activity)

    def test_restricted_assigned_user_edit_and_done(self):
        activity = self._schedule(self.activity_type_restricted)
        activity_assigned = activity.with_user(self.user_assigned)
        self.assertTrue(activity_assigned.can_write)
        activity_assigned.write({"summary": "Changed by assignee"})
        activity_assigned.action_done()
        self.assertFalse(self.partner.activity_ids)
        self.assertEqual(
            self.partner.message_ids[0].mail_activity_type_id,
            self.activity_type_restricted,
        )

    def test_restricted_assigned_user_hands_over(self):
        activity = self._schedule(self.activity_type_restricted)
        with self._write_on_notify() as action_notify:
            activity.with_user(self.user_assigned).write(
                {"user_id": self.user_other.id}
            )
        action_notify.assert_called()
        self.assertEqual(activity.user_id, self.user_other)
        self.assertIn("Notified", str(activity.note))
        with self.assertRaisesRegex(AccessError, RESTRICT_ERROR):
            activity.with_user(self.user_assigned).write({"summary": "Take it back"})
        # core still asks for write access on the document
        user_employee = new_test_user(self.env, login="employee")
        activity.with_user(self.user_other).write({"user_id": user_employee.id})
        with self.assertRaises(AccessError) as error:
            activity.with_user(user_employee).write({"user_id": self.user_other.id})
        self.assertNotIn(RESTRICT_ERROR, str(error.exception))
