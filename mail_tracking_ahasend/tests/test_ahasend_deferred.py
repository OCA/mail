# Copyright 2026 AhaSend B.V.
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from freezegun import freeze_time

from odoo import fields
from odoo.tests import tagged
from odoo.tools.mail import generate_tracking_message_id

from odoo.addons.base.tests.common import BaseCommon
from odoo.addons.mail_ahasend.tests.common import REQUEST
from odoo.addons.queue_job.exception import RetryableJobError
from odoo.addons.queue_job.tests.common import trap_jobs

from ..models import mail_tracking_email
from .common import (
    MESSAGE_ID,
    ODOO_MESSAGE_ID,
    RECIPIENT,
    configure,
    create_tracking,
    json_response,
    payload,
)

NOW = datetime(2026, 11, 25, 10, 0, 0)


def at(event_type, timestamp, **data):
    """Return the payload of an event that happened at ``timestamp``."""
    values = payload(event_type, **data)
    values["timestamp"] = timestamp
    return values


@tagged("post_install", "-at_install")
class TestAhaSendDeferred(BaseCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        configure(cls.env)
        cls.mail, cls.tracking = create_tracking(cls.env)
        cls.tracking_model = cls.env["mail.tracking.email"]
        cls.partner = cls.env["res.partner"].create(
            {"name": "Recipient", "email": RECIPIENT}
        )

    def _uncommitted(self, event_type="message.delivered", **data):
        """Return an event for an email of this database that has no tracking."""
        data.setdefault("message_id_header", ODOO_MESSAGE_ID)
        return payload(event_type, **data)

    def _set(self, key, value):
        self.env["ir.config_parameter"].sudo().set_param(key, value)

    # Classification

    def test_maybe_ours(self):
        maybe_ours = self.tracking_model._ahasend_event_maybe_ours
        self.assertTrue(maybe_ours(self._uncommitted()))
        # The mark that Odoo itself puts in its Message-IDs
        self.assertTrue(
            maybe_ours(
                self._uncommitted(
                    message_id_header=generate_tracking_message_id("message-notify")
                )
            )
        )
        # An event without an account is not told apart by account
        self.assertTrue(maybe_ours(self._uncommitted(account_id=None)))

    def test_other_account_is_not_ours(self):
        self.assertFalse(
            self.tracking_model._ahasend_event_maybe_ours(
                self._uncommitted(account_id="0b5d3f4e-0000-4000-8000-000000000000")
            )
        )

    def test_without_account_setting(self):
        self._set("ahasend.account_id", False)
        self.assertTrue(
            self.tracking_model._ahasend_event_maybe_ours(
                self._uncommitted(account_id="0b5d3f4e-0000-4000-8000-000000000000")
            )
        )

    def test_sending_domain(self):
        maybe_ours = self.tracking_model._ahasend_event_maybe_ours
        self._set("ahasend.domain", "example.com")
        self.assertTrue(maybe_ours(self._uncommitted()))
        self.assertTrue(
            maybe_ours(self._uncommitted(**{"from": "Shop <a@Example.COM>"}))
        )
        self.assertFalse(maybe_ours(self._uncommitted(**{"from": "a@other.example"})))
        self.assertFalse(maybe_ours(self._uncommitted(**{"from": ""})))
        self.assertFalse(maybe_ours(self._uncommitted(**{"from": "not an address"})))

    def test_all_domains_of_the_account(self):
        # Without a sending domain, any sender may be this database
        self.assertTrue(
            self.tracking_model._ahasend_event_maybe_ours(
                self._uncommitted(**{"from": "a@other.example"})
            )
        )

    def test_message_id_of_another_system_is_not_ours(self):
        maybe_ours = self.tracking_model._ahasend_event_maybe_ours
        self.assertFalse(maybe_ours(payload("message.delivered")))
        self.assertFalse(maybe_ours(self._uncommitted(message_id_header="")))

    def test_without_recipient_is_not_ours(self):
        maybe_ours = self.tracking_model._ahasend_event_maybe_ours
        self.assertFalse(maybe_ours(self._uncommitted(recipient="")))
        self.assertFalse(maybe_ours(self._uncommitted(recipient="nobody")))

    # Holding an event

    def test_webhook_event_is_held(self):
        event = self._uncommitted()
        with freeze_time(NOW), trap_jobs() as trap:
            result = self.tracking_model._ahasend_event_process(
                event, "msg_1", defer=True
            )
        self.assertFalse(result)
        trap.assert_jobs_count(1)
        trap.assert_enqueued_job(
            self.tracking_model._ahasend_event_deferred,
            args=(event, "msg_1", NOW),
            properties={"eta": 10, "identity_key": "ahasend:msg_1"},
        )

    def test_held_event_is_applied_once_committed(self):
        with trap_jobs() as trap:
            self.tracking_model._ahasend_event_process(
                self._uncommitted(), "msg_1", defer=True
            )
            # The transaction of the email commits
            _mail, tracking = create_tracking(self.env, message_id=ODOO_MESSAGE_ID)
            trap.perform_enqueued_jobs()
        self.assertEqual(tracking.state, "delivered")
        self.assertIn("msg_1", tracking.tracking_event_ids.mapped("ahasend_event_id"))

    def test_events_that_are_not_held(self):
        process = self.tracking_model._ahasend_event_process
        with trap_jobs() as trap:
            # Mail of another system
            process(payload("message.delivered"), "msg_1", defer=True)
            self._set("ahasend.domain", "example.com")
            process(
                self._uncommitted(**{"from": "a@other.example"}), "msg_2", defer=True
            )
            # The sync and the job never hold an event
            process(self._uncommitted(), "msg_3")
            # The cheap checks come first
            process(self._uncommitted("message.reception"), "msg_4", defer=True)
            process(
                self._uncommitted("message.opened", is_bot=True), "msg_5", defer=True
            )
        trap.assert_jobs_count(0)

    def test_processed_event_is_not_held(self):
        self.tracking_model._ahasend_event_process(
            payload("message.delivered"), "msg_1"
        )
        with trap_jobs() as trap:
            self.tracking_model._ahasend_event_process(
                self._uncommitted(), "msg_1", defer=True
            )
        trap.assert_jobs_count(0)

    def test_job_channel(self):
        function = self.env["queue.job.function"].search(
            [("name", "=", "<mail.tracking.email>._ahasend_event_deferred")]
        )
        self.assertEqual(function.channel, "root.ahasend")
        self.assertEqual(function.channel_id.removal_interval, 1)

    # The job

    def _run_job(self, event, received_at, event_id="msg_1"):
        return self.tracking_model._ahasend_event_deferred(event, event_id, received_at)

    def test_job_applies_the_event(self):
        _mail, tracking = create_tracking(self.env, message_id=ODOO_MESSAGE_ID)
        self._run_job(self._uncommitted(), fields.Datetime.now())
        self.assertEqual(tracking.state, "delivered")
        events = tracking.tracking_event_ids.filtered("ahasend_event_id")
        self.assertEqual(events.mapped("ahasend_event_id"), ["msg_1"])
        # A second run of the same event adds nothing
        self._run_job(self._uncommitted(), fields.Datetime.now())
        self.assertEqual(
            tracking.tracking_event_ids.filtered("ahasend_event_id"), events
        )

    def test_job_waits_longer_each_time(self):
        received_at = NOW - timedelta(seconds=10)
        waits = []
        for age in (10, 20, 40, 80, 3600, 7199):
            with (
                freeze_time(received_at + timedelta(seconds=age)),
                self.assertRaises(RetryableJobError) as error,
            ):
                self._run_job(self._uncommitted(), received_at)
            self.assertTrue(error.exception.ignore_retry)
            waits.append(error.exception.seconds)
        self.assertEqual(waits, [10, 20, 40, 80, 600, 600])
        # The first try comes before the first wait
        with (
            freeze_time(received_at + timedelta(seconds=2)),
            self.assertRaises(RetryableJobError) as error,
        ):
            self._run_job(self._uncommitted(), received_at)
        self.assertEqual(error.exception.seconds, 10)

    def test_job_gives_up_after_the_window(self):
        with freeze_time(NOW):
            result = self._run_job(self._uncommitted(), NOW - timedelta(hours=2))
        self.assertIn("dropped", result)
        self.assertFalse(
            self.env["mail.tracking.event"].search([("ahasend_event_id", "=", "msg_1")])
        )

    def test_window_parameter(self):
        self._set("ahasend.deferred_event_hours", "0.5")
        self.assertEqual(self.tracking_model._ahasend_deferred_event_hours(), 0.5)
        with freeze_time(NOW):
            self.assertIn(
                "dropped",
                self._run_job(self._uncommitted(), NOW - timedelta(minutes=30)),
            )
        self._set("ahasend.deferred_event_hours", "two")
        self.assertEqual(self.tracking_model._ahasend_deferred_event_hours(), 2)
        self._set("ahasend.deferred_event_hours", "3")
        with freeze_time(NOW), self.assertRaises(RetryableJobError):
            self._run_job(self._uncommitted(), NOW - timedelta(hours=2))

    # Order

    def _process(self, event_type, timestamp, event_id, **data):
        return self.tracking_model._ahasend_event_process(
            at(event_type, timestamp, **data), event_id
        )

    def test_late_delivered_after_open(self):
        self._process("message.opened", "2026-11-25T09:52:00Z", "msg_1")
        # STALE_STATES drops it
        self.assertFalse(
            self._process("message.delivered", "2026-11-25T09:50:00Z", "msg_2")
        )
        self.assertEqual(self.tracking.state, "opened")

    def test_late_delivered_after_bounce(self):
        self._process("message.bounced", "2026-11-25T09:52:00Z", "msg_1")
        event = self._process("message.delivered", "2026-11-25T09:50:00Z", "msg_2")
        self.assertEqual(event.event_type, "delivered")
        self.assertEqual(self.tracking.state, "bounced")

    def test_late_open_after_unsubscribe(self):
        self._process("message.delivered", "2026-11-25T09:50:00Z", "msg_1")
        self._process("message.unsubscribed", "2026-11-25T09:55:00Z", "msg_2")
        event = self._process("message.opened", "2026-11-25T09:52:00Z", "msg_3")
        self.assertEqual(event.event_type, "open")
        self.assertEqual(self.tracking.state, "unsub")

    def test_late_bounce_keeps_its_effects(self):
        self._process("message.delivered", "2026-11-25T09:52:00Z", "msg_1")
        event = self._process("message.bounced", "2026-11-25T09:50:00Z", "msg_2")
        self.assertEqual(event.event_type, "hard_bounce")
        self.assertEqual(self.tracking.state, "delivered")
        self.assertTrue(self.partner.email_bounced)

    def test_events_in_order(self):
        self._process("message.delivered", "2026-11-25T09:50:00Z", "msg_1")
        self._process("message.opened", "2026-11-25T09:52:00Z", "msg_2")
        self.assertEqual(self.tracking.state, "opened")
        self._process("message.complained", "2026-11-25T09:55:00Z", "msg_3")
        self.assertEqual(self.tracking.state, "spam")

    def test_event_without_timestamp_is_applied(self):
        self._process("message.bounced", "2026-11-25T09:52:00Z", "msg_1")
        self._process("message.delivered", None, "msg_2")
        self.assertEqual(self.tracking.state, "delivered")

    def test_sent_event_does_not_count(self):
        # The sent event has the time of Odoo's clock, which can be ahead
        self.tracking.event_create(
            "sent",
            {"timestamp": datetime(2026, 11, 25, 10, tzinfo=timezone.utc).timestamp()},
        )
        self._process("message.delivered", "2026-11-25T09:50:00Z", "msg_1")
        self.assertEqual(self.tracking.state, "delivered")

    # Scheduled sync

    def _recent(self, state="sent"):
        # Also the emails this database sent before the test
        self.tracking_model.search([]).state = "bounced"
        self.tracking.write({"state": state, "time": fields.Datetime.now()})

    def _answer(self, method, url, **kwargs):
        if not url.endswith("/messages"):
            return json_response({"message_metadata_retention": 30})
        return json_response(
            {
                "data": [
                    {
                        "id": "019a0c3e-cron",
                        "status": "Bounced",
                        "recipient": RECIPIENT,
                        "message_id": MESSAGE_ID,
                        "delivered_at": "2026-11-25T09:50:16Z",
                    }
                ]
            }
        )

    def test_cron(self):
        self._recent("deferred")
        cron = self.env.ref("mail_tracking_ahasend.ir_cron_ahasend_sync")
        self.assertEqual(cron.model_id.model, "mail.tracking.email")
        self.assertEqual((cron.interval_number, cron.interval_type), (1, "hours"))
        # What the cron runs, in the transaction of the test
        with patch(REQUEST, side_effect=self._answer):
            cron.ir_actions_server_id.run()
        self.assertEqual(self.tracking.state, "bounced")

    def test_cron_checks_emails_without_news(self):
        self._recent("delivered")
        with patch(REQUEST, side_effect=self._answer) as request:
            self.tracking_model._ahasend_sync_cron()
        # Only the account was read
        self.assertEqual(request.call_count, 1)
        self.assertEqual(self.tracking.state, "delivered")

    def test_cron_without_ahasend(self):
        self._recent()
        for key in ("ahasend.webhook_secret", "ahasend.api_key", "ahasend.enabled"):
            self._set(key, False)
            with patch(REQUEST) as request:
                self.tracking_model._ahasend_sync_cron()
            request.assert_not_called()
        self.assertEqual(self.tracking.state, "sent")

    def test_cron_logs_an_error_of_ahasend(self):
        self._recent()
        answer = json_response({"message": "Internal error"}, status=500)
        with (
            patch(REQUEST, return_value=answer),
            self.assertLogs(mail_tracking_email.__name__, "WARNING") as logs,
        ):
            self.tracking_model._ahasend_sync_cron()
        self.assertIn("scheduled sync failed", logs.output[0])
        self.assertEqual(self.tracking.state, "sent")
