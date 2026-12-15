# Copyright 2026 glueckkanja AG
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

"""Tests for mail_activity_restrict."""

from contextlib import contextmanager
from unittest.mock import patch

from odoo.exceptions import AccessError
from odoo.tests import TransactionCase, new_test_user

from odoo.addons.mail.models.mail_activity import MailActivity as CoreMailActivity

from ..models.mail_activity import SKIP_RESTRICT_KEY

RESTRICT_ERROR = "only the assigned user can modify activities of this type"


class TestMailActivityRestrict(TransactionCase):
    """Test access restrictions on mail.activity."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.partner = cls.env["res.partner"].create({"name": "Test Partner"})
        cls.partner_model = cls.env["ir.model"]._get("res.partner")

        cls.activity_type_unrestricted = cls.env["mail.activity.type"].create(
            {
                "name": "Unrestricted Activity",
                "can_write_restrict": False,
            }
        )
        cls.activity_type_restricted = cls.env["mail.activity.type"].create(
            {
                "name": "Restricted Activity",
                "can_write_restrict": True,
            }
        )
        cls.user_assigned = new_test_user(
            cls.env,
            login="user_assigned@example.com",
            name="Assigned User",
            groups="base.group_user",
        )
        # Write access on res.partner makes core mail grant write on the
        # activities of that partner, so this user is only ever stopped by
        # this module.
        cls.user_manager = new_test_user(
            cls.env,
            login="user_manager@example.com",
            name="Document Manager",
            groups="base.group_user,base.group_partner_manager",
        )
        cls.user_other = new_test_user(
            cls.env,
            login="user_other@example.com",
            name="Other User",
            groups="base.group_user",
        )

    @classmethod
    def _create_activity(cls, activity_type, user, env=None):
        return (env or cls.env)["mail.activity"].create(
            {
                "activity_type_id": activity_type.id,
                "res_model_id": cls.partner_model.id,
                "res_id": cls.partner.id,
                "user_id": user.id,
                "summary": activity_type.name,
                "date_deadline": "2026-12-31",
            }
        )

    @contextmanager
    def _patch_action_notify_writing(self):
        """Write on the activities while core notifies the new assignee.

        Modules such as mail_activity_reminder do this in ``action_notify``,
        which core calls as the creator or previous assignee.
        """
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

    def test_create_restricted_for_another_user_written_on_notify(self):
        """Writes on the new activity while notifying the assignee are allowed.

        The creator is no longer allowed to modify the activity by then, but
        creating it must not fail.
        """
        with self._patch_action_notify_writing() as action_notify:
            activity = self._create_activity(
                self.activity_type_restricted,
                self.user_assigned,
                env=self.env(user=self.user_manager),
            )

        action_notify.assert_called()
        self.assertEqual(activity.user_id, self.user_assigned)
        self.assertIn("Notified", str(activity.note))
        # the skip is limited to create: the creator still cannot write
        with self.assertRaisesRegex(AccessError, RESTRICT_ERROR):
            activity.write({"summary": "Nope"})

    def test_restricted_activity_assigned_user_can_reassign(self):
        """The assigned user may hand a restricted activity over.

        The assignee here is the user with document write access, because
        core subscribes the new assignee to the document on reassignment.
        """
        activity = self._create_activity(
            self.activity_type_restricted, self.user_manager
        )

        activity.with_user(self.user_manager).write({"user_id": self.user_assigned.id})

        self.assertEqual(activity.user_id, self.user_assigned)

    def test_restricted_activity_reassign_written_on_notify(self):
        """Writes on the activity while notifying the new assignee are allowed."""
        activity = self._create_activity(
            self.activity_type_restricted, self.user_manager
        )

        with self._patch_action_notify_writing() as action_notify:
            activity.with_user(self.user_manager).write(
                {"user_id": self.user_assigned.id}
            )

        action_notify.assert_called()
        self.assertEqual(activity.user_id, self.user_assigned)
        self.assertIn("Notified", str(activity.note))
        # after handing it over, the previous assignee is out
        with self.assertRaisesRegex(AccessError, RESTRICT_ERROR):
            activity.with_user(self.user_manager).write({"summary": "Take it back"})

    def test_restricted_activity_creator_cannot_reassign(self):
        """The creator cannot take a restricted activity away from its assignee."""
        activity = self._create_activity(
            self.activity_type_restricted,
            self.user_assigned,
            env=self.env(user=self.user_manager),
        )

        with self.assertRaisesRegex(AccessError, RESTRICT_ERROR):
            activity.with_user(self.user_manager).write(
                {"user_id": self.user_manager.id}
            )

    def test_restricted_activity_skip_flag_from_client_is_ignored(self):
        """The context key cannot be used to switch the restriction off."""
        activity = self._create_activity(
            self.activity_type_restricted, self.user_assigned
        )

        with self.assertRaisesRegex(AccessError, RESTRICT_ERROR):
            activity.with_user(self.user_manager).with_context(
                **{SKIP_RESTRICT_KEY: True}
            ).write({"summary": "Nope"})

    def test_restricted_activity_reassign_keeps_core_document_check(self):
        """Reassigning still needs the document rights core asks for.

        Core subscribes the new assignee to the document, which requires write
        access on it. This module must not lift that check.
        """
        for activity_type in (
            self.activity_type_unrestricted,
            self.activity_type_restricted,
        ):
            with self.subTest(activity_type=activity_type.name):
                activity = self._create_activity(activity_type, self.user_assigned)

                with self.assertRaises(AccessError):
                    activity.with_user(self.user_assigned).write(
                        {"user_id": self.user_other.id}
                    )

    def test_unrestricted_activity_assigned_user_can_write(self):
        """Unrestricted activities keep the assignee's default write behavior."""
        activity = self._create_activity(
            self.activity_type_unrestricted, self.user_assigned
        )

        activity.with_user(self.user_assigned).write(
            {"summary": "Updated by Assigned User"}
        )

        self.assertEqual(activity.summary, "Updated by Assigned User")

    def test_restricted_activity_assigned_user_can_write(self):
        """Assigned users may still edit restricted activities."""
        activity = self._create_activity(
            self.activity_type_restricted, self.user_assigned
        )

        activity.with_user(self.user_assigned).write(
            {"summary": "Updated by Assigned User"}
        )

        self.assertEqual(activity.summary, "Updated by Assigned User")

    def test_restricted_activity_other_user_cannot_write(self):
        """Non-assigned users cannot edit restricted activities."""
        activity = self._create_activity(
            self.activity_type_restricted, self.user_assigned
        )

        with self.assertRaises(AccessError):
            activity.with_user(self.user_other).write(
                {"summary": "Updated by Other User"}
            )

    def test_restricted_activity_other_user_cannot_mark_done(self):
        """Restricted activities also block mark done for other users."""
        activity = self._create_activity(
            self.activity_type_restricted, self.user_assigned
        )

        with self.assertRaises(AccessError):
            activity.with_user(self.user_other).action_done()

    def test_restricted_activity_assigned_user_can_mark_done(self):
        """Assigned users may mark restricted activities as done."""
        activity = self._create_activity(
            self.activity_type_restricted, self.user_assigned
        )
        activity_id = activity.id

        activity.with_user(self.user_assigned).action_done()

        self.assertFalse(self.env["mail.activity"].browse(activity_id).exists())

    def test_restrict_field_default_value(self):
        """The restriction flag defaults to False."""
        activity_type = self.env["mail.activity.type"].create(
            {
                "name": "Default Activity Type",
            }
        )
        self.assertFalse(activity_type.can_write_restrict)

    def test_restrict_field_can_be_toggled(self):
        """The restriction flag can be toggled."""
        activity_type = self.env["mail.activity.type"].create(
            {
                "name": "Toggleable Activity Type",
                "can_write_restrict": False,
            }
        )
        self.assertFalse(activity_type.can_write_restrict)

        # Toggle on
        activity_type.write({"can_write_restrict": True})
        self.assertTrue(activity_type.can_write_restrict)

        # Toggle off
        activity_type.write({"can_write_restrict": False})
        self.assertFalse(activity_type.can_write_restrict)
