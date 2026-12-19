# Copyright 2026 AhaSend B.V.
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

from datetime import timedelta
from unittest.mock import patch

from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import tagged
from odoo.tools import mute_logger

from odoo.addons.base.tests.common import BaseCommon
from odoo.addons.mail_ahasend.tests.common import REQUEST, json_response

from ..models import mail_tracking_email
from .common import MESSAGE_ID, RECIPIENT, create_tracking, payload, tracking_server

MODEL = "odoo.addons.mail_tracking_ahasend.models.mail_tracking_email"
MESSAGE = {
    "id": "019a0c3e-aaaa",
    "status": "Delivered",
    "recipient": RECIPIENT,
    "message_id": MESSAGE_ID,
    "delivered_at": "2026-11-25T09:50:16Z",
}


@tagged("post_install", "-at_install")
class TestMailTrackingAhaSendEdgeCases(BaseCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.server = tracking_server(cls.env)
        cls.mail, cls.tracking = create_tracking(cls.env)
        cls.tracking_model = cls.env["mail.tracking.email"]
        cls.partner = cls.env["res.partner"].create(
            {"name": "Recipient", "email": RECIPIENT}
        )

    def _process(self, event_type, event_id, **data):
        return self.tracking_model._ahasend_event_process(
            payload(event_type, **data), event_id, server=self.server
        )

    def test_events_that_are_ignored(self):
        self.assertFalse(self._process("message.reception", "msg_1"))
        # Mail of another system on the account
        other = {"message_id_header": "<other-system@example.com>"}
        self.assertFalse(self._process("message.delivered", "msg_2", **other))
        self.assertFalse(self.tracking_model._ahasend_find_tracking(False, RECIPIENT))
        process = self.tracking_model._ahasend_suppression_process
        self.assertFalse(process(payload("message.delivered"), self.server))
        no_recipient = {"type": "suppression.created", "data": {"origin": "recipient"}}
        self.assertFalse(process(no_recipient, self.server))
        self.assertFalse(mail_tracking_email._parse_timestamp(None))
        self.assertFalse(mail_tracking_email._parse_timestamp("yesterday"))

    def test_error_details_of_each_event(self):
        suppressed = self._process("message.suppressed", "msg_1")
        self.assertEqual(suppressed.error_type, "suppressed")
        failed = self._process("message.failed", "msg_2")
        self.assertEqual(failed.error_type, "failed")
        spam = self._process("message.complained", "msg_3")
        self.assertEqual(spam.error_type, "spam")

    def test_older_event_leaves_the_state(self):
        self._process("message.opened", "msg_1")
        late = payload("message.bounced")
        late["timestamp"] = "2026-11-25T09:00:00Z"
        self.tracking_model._ahasend_event_process(late, "msg_2", server=self.server)
        self.assertEqual(self.tracking.state, "opened")
        self.assertEqual(len(self.tracking.tracking_event_ids), 2)

    def test_manual_check_without_an_answer(self):
        with patch(REQUEST, return_value=json_response({"data": []})):
            with self.assertRaises(UserError):
                self.tracking.action_manual_check_ahasend()
        # A status Odoo does not track, and one a webhook reported already
        self.tracking._ahasend_status_process({**MESSAGE, "status": "Queued"})
        self._process("message.delivered", "msg_1")
        self.tracking._ahasend_status_process(MESSAGE)
        self.assertEqual(len(self.tracking.tracking_event_ids), 1)
        self.env["ir.mail_server"]._ahasend_servers().write(
            {"ahasend_webhook_secret": False, "ahasend_account_id": False}
        )
        with self.assertRaises(UserError):
            self.tracking._ahasend_server()
        with self.assertRaises(UserError):
            self.partner.action_ahasend_suppress()

    @mute_logger(MODEL)
    def test_sync_that_stops_early(self):
        self.tracking.write({"state": "sent", "time": fields.Datetime.now()})
        _mail, second = create_tracking(self.env, message_id="<second@example.com>")
        second.write({"state": "sent", "time": fields.Datetime.now()})
        trackings = self.tracking | second
        refused = json_response({"message": "no"}, status=403)
        down = json_response({"message": "down"}, status=500)
        # The key cannot read the account, and AhaSend fails on the second email
        answers = [refused, json_response({"data": []}), down]
        with patch(REQUEST, side_effect=answers):
            action = self.server.action_ahasend_sync()
        self.assertIn("stopped", action["params"]["message"])
        with patch(REQUEST, return_value=down), self.assertRaises(UserError):
            trackings._ahasend_sync_lookup()
        with patch(REQUEST, return_value=down), self.assertRaises(UserError):
            self.tracking_model._ahasend_sync_days(self.server)
        # The list: an error on the first page, on a later page, too many pages
        since = fields.Datetime.now() - timedelta(days=1)
        with patch(REQUEST, return_value=down), self.assertRaises(UserError):
            trackings._ahasend_sync_list(self.server, since)
        more = {"data": [], "pagination": {"has_more": True, "next_cursor": "1"}}
        with patch(REQUEST, side_effect=[json_response(more), down]):
            self.assertFalse(trackings._ahasend_sync_list(self.server, since))
        with (
            patch(REQUEST, return_value=json_response(more)),
            patch(f"{MODEL}.SYNC_PAGES", 2),
            patch(f"{MODEL}.SYNC_LOOKUPS", 1),
        ):
            result = self.tracking_model._ahasend_sync(self.server)
        self.assertFalse(result["complete"])
        with patch(REQUEST, return_value=down):
            self.tracking_model._ahasend_sync_cron()

    def test_settings_and_contacts(self):
        settings = self.env["res.config.settings"].create({})
        self.assertIn(f"/{self.server.id}", settings.mail_tracking_ahasend_webhook_url)
        with patch(REQUEST, return_value=json_response({"data": []})):
            self.assertEqual(
                settings.action_ahasend_sync()["tag"], "display_notification"
            )
        self.server.ahasend_webhook_id = "wh-1"
        with self.assertRaises(UserError):
            self.server.action_ahasend_register_webhook()
        self.assertIn("delivery tracking", settings._mail_ahasend_connections())
        with patch(REQUEST, return_value=json_response(None)):
            settings.action_ahasend_unregister_webhook()
        self.assertFalse(self.server.ahasend_webhook_id)
        # All domains of the account, and a contact without an address
        self.server.from_filter = False
        with patch(REQUEST, return_value=json_response({})) as request:
            self.partner.action_ahasend_suppress()
            # AhaSend has no suppression: the bounce mark goes
            self.partner.action_ahasend_check_suppressed()
        self.assertNotIn("domain", request.call_args.kwargs["params"])
        self.assertFalse(self.partner.email_bounced)
        self.partner.email = False
        with self.assertRaises(UserError):
            self.partner.action_ahasend_suppress()
