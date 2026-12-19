# Copyright 2026 AhaSend B.V.
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

import json
from datetime import timedelta
from unittest.mock import patch

from freezegun import freeze_time

from odoo import fields
from odoo.exceptions import AccessError, UserError
from odoo.tests import HttpCase, new_test_user, tagged
from odoo.tools import mute_logger

from odoo.addons.base.tests.common import BaseCommon
from odoo.addons.mail_ahasend.tests.common import ACCOUNT_ID, REQUEST, json_response
from odoo.addons.queue_job.exception import RetryableJobError
from odoo.addons.queue_job.tests.common import trap_jobs

from .common import (
    MESSAGE_ID,
    ODOO_MESSAGE_ID,
    RECIPIENT,
    create_tracking,
    payload,
    sign,
    tracking_server,
)

NOW = fields.Datetime.to_datetime("2026-11-25 10:00:00")
MESSAGE = {
    "id": "019a0c3e-aaaa",
    "status": "Delivered",
    "recipient": RECIPIENT,
    "message_id": MESSAGE_ID,
    "delivered_at": "2026-11-25T09:50:16Z",
}


@tagged("post_install", "-at_install")
class TestMailTrackingAhaSend(BaseCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.server = tracking_server(cls.env)
        cls.mail, cls.tracking = create_tracking(cls.env)
        cls.tracking_model = cls.env["mail.tracking.email"]
        cls.partner = cls.env["res.partner"].create(
            {"name": "Recipient", "email": RECIPIENT}
        )

    def _process(self, event_type, event_id="msg_1", **data):
        return self.tracking_model._ahasend_event_process(
            payload(event_type, **data), event_id, server=self.server
        )

    # Events

    def test_delivered_once(self):
        event = self._process("message.delivered")
        self.assertEqual(event.event_type, "delivered")
        self.assertEqual(self.tracking.state, "delivered")
        # AhaSend repeats a delivery that Odoo did not answer in time
        self.assertFalse(self._process("message.delivered"))

    def test_hard_bounce_marks_partner(self):
        event = self._process(
            "message.bounced",
            delivery_attempt={
                "classification": "InvalidRecipient",
                "response": "User unknown",
            },
        )
        self.assertEqual(event.event_type, "hard_bounce")
        self.assertEqual(self.tracking.state, "bounced")
        self.assertTrue(self.partner.email_bounced)

    def test_open_and_click(self):
        self.assertFalse(self._process("message.opened", is_bot=True))
        self._process("message.opened", event_id="msg_2", ip="192.0.2.1")
        clicked = self._process(
            "message.clicked", event_id="msg_3", url="https://example.com"
        )
        self.assertEqual(clicked.url, "https://example.com")
        self.assertEqual(self.tracking.state, "opened")

    def test_late_event_does_not_move_the_state_back(self):
        self._process("message.delivered", event_id="msg_1")
        self.assertFalse(self._process("message.transient_error", event_id="msg_2"))
        self.assertEqual(self.tracking.state, "delivered")

    def test_suppression_reaches_the_blacklist(self):
        event = {
            "type": "suppression.created",
            "data": {
                "origin": "recipient",
                "recipient": RECIPIENT,
                "reason": "Unsubscribed",
                "sending_domain": "example.com",
            },
        }
        blacklist = self.env["mail.blacklist"]
        process = self.tracking_model._ahasend_suppression_process
        # A bounce, or the domain of another mail server
        bounce = {**event, "data": {**event["data"], "origin": "bounce"}}
        self.assertFalse(process(bounce, self.server))
        other = tracking_server(self.env, from_filter="other.example")
        self.assertFalse(process(event, other))
        self.assertFalse(blacklist.search([("email", "=", RECIPIENT)]))
        self.assertTrue(process(event, self.server))
        self.assertTrue(blacklist.search([("email", "=", RECIPIENT)]))

    # Events that arrive before the email is committed

    def test_maybe_ours(self):
        maybe_ours = self.tracking_model._ahasend_event_maybe_ours
        ours = payload("message.delivered", message_id_header=ODOO_MESSAGE_ID)
        self.assertTrue(maybe_ours(ours, self.server))
        for change in (
            {"account_id": "another-account"},
            {"from": "from@other.example"},
            {"message_id_header": "<other-system@example.com>"},
        ):
            other = payload("message.delivered", **{**ours["data"], **change})
            self.assertFalse(maybe_ours(other, self.server), change)

    def test_event_is_held_until_the_email_is_committed(self):
        event = payload("message.delivered", message_id_header=ODOO_MESSAGE_ID)
        with trap_jobs() as trap:
            self.assertFalse(
                self.tracking_model._ahasend_event_process(
                    event, "msg_1", server=self.server
                )
            )
            trap.assert_jobs_count(1)
            _mail, tracking = create_tracking(self.env, message_id=ODOO_MESSAGE_ID)
            trap.perform_enqueued_jobs()
        self.assertEqual(tracking.state, "delivered")

    def test_held_event_waits_and_gives_up(self):
        event = payload("message.delivered", message_id_header=ODOO_MESSAGE_ID)
        run = self.tracking_model._ahasend_event_deferred
        with (
            freeze_time(NOW),
            self.assertRaises(RetryableJobError) as error,
        ):
            run(event, "msg_1", NOW - timedelta(seconds=40))
        self.assertEqual(error.exception.seconds, 40)
        with freeze_time(NOW):
            self.assertIn("dropped", run(event, "msg_1", NOW - timedelta(hours=2)))

    # Status from the API

    def test_manual_check(self):
        answer = json_response({"data": [MESSAGE]})
        with patch(REQUEST, return_value=answer) as request:
            self.tracking.action_manual_check_ahasend()
        self.assertEqual(
            request.call_args.kwargs["params"]["message_id_header"], MESSAGE_ID
        )
        self.assertEqual(self.tracking.state, "delivered")
        user = new_test_user(self.env, login="ahasend-user")
        with self.assertRaises(AccessError):
            self.tracking.with_user(user).action_manual_check_ahasend()
        with self.assertRaises(AccessError):
            self.server.with_user(user).action_ahasend_sync()

    def _sync_answer(self, method, url, **kwargs):
        if url.endswith("/messages"):
            return json_response({"data": [MESSAGE]})
        return json_response({"message_metadata_retention": 30})

    def test_sync_uses_the_account_of_the_mail_server(self):
        other = tracking_server(
            self.env, from_filter="other.example", ahasend_account_id="other"
        )
        self.tracking.write({"state": "sent", "time": fields.Datetime.now()})
        # The email was sent from example.com: the other server has none
        with patch(REQUEST, side_effect=self._sync_answer) as request:
            other.action_ahasend_sync()
        self.assertEqual(self.tracking.state, "sent")
        self.assertTrue(all("/accounts/other" in c.args[1] for c in request.mock_calls))
        with patch(REQUEST, side_effect=self._sync_answer) as request:
            action = self.server.action_ahasend_sync()
        self.assertEqual(self.tracking.state, "delivered")
        self.assertEqual(action["params"]["type"], "success")
        self.assertIn(f"/accounts/{ACCOUNT_ID}", request.call_args.args[1])

    def test_sync_reads_the_message_list_page_by_page(self):
        self.tracking.state = "sent"
        pages = [
            {
                "data": [{**MESSAGE, "message_id": "<other-system@example.com>"}],
                "pagination": {"has_more": True, "next_cursor": "1"},
            },
            {"data": [{**MESSAGE, "status": "Bounced"}], "pagination": {}},
        ]

        def answer(method, url, params=None, **kwargs):
            return json_response(pages[int(params.get("after") or 0)])

        with patch(REQUEST, side_effect=answer) as request:
            complete = self.tracking._ahasend_sync_list(self.server, NOW)
        self.assertTrue(complete)
        self.assertEqual(request.call_count, 2)
        self.assertEqual(self.tracking.state, "bounced")

    def test_cron_syncs_servers_with_tracking(self):
        self.tracking.write({"state": "sent", "time": fields.Datetime.now()})
        self.server.ahasend_webhook_secret = False
        with patch(REQUEST, side_effect=self._sync_answer) as request:
            self.tracking_model._ahasend_sync_cron()
        request.assert_not_called()
        self.server.ahasend_webhook_secret = "aha-whsec"
        with patch(REQUEST, side_effect=self._sync_answer):
            self.tracking_model._ahasend_sync_cron()
        self.assertEqual(self.tracking.state, "delivered")

    # Contacts

    def test_suppress_and_unsuppress(self):
        with patch(REQUEST, return_value=json_response({})) as request:
            self.partner.action_ahasend_suppress()
        body = request.call_args.kwargs["json"]
        self.assertEqual(body["domain"], "example.com")
        self.assertTrue(body["expires_at"].endswith("Z"))
        self.assertTrue(self.partner.email_bounced)
        # A suppression that is gone in AhaSend counts as removed
        with patch(REQUEST, return_value=json_response({}, status=404)) as request:
            self.partner.action_ahasend_unsuppress()
        self.assertEqual(request.call_args.args[0], "DELETE")
        self.assertFalse(self.partner.email_bounced)
        answer = {"data": [{"email": RECIPIENT, "reason": "Hard bounce"}]}
        with patch(REQUEST, return_value=json_response(answer)):
            self.partner.action_ahasend_check_suppressed()
        self.assertTrue(self.partner.email_bounced)

    # Webhook of a mail server

    def test_register_and_unregister_webhook(self):
        self.server.ahasend_webhook_secret = False
        self.env["ir.config_parameter"].sudo().set_param(
            "web.base.url", "https://odoo.example.com"
        )
        created = {"id": "wh-1", "secret": "aha-whsec-new"}
        with patch(REQUEST, return_value=json_response(created)) as request:
            self.server.action_ahasend_register_webhook()
        body = request.call_args.kwargs["json"]
        self.assertEqual(body["url"], self.server.ahasend_webhook_url)
        self.assertTrue(body["url"].endswith(f"/{self.server.id}"))
        self.assertEqual(body["domains"], ["example.com"])
        self.assertEqual(self.server.ahasend_webhook_secret, "aha-whsec-new")
        with self.assertRaises(UserError):
            self.server.unlink()
        # The webhook follows the sending domain, also to and from all domains
        with patch(REQUEST, return_value=json_response({})) as request:
            self.server.from_filter = False
            self.server.from_filter = "news.example.com"
        self.assertEqual(
            [call.kwargs["json"] for call in request.call_args_list],
            [{"scope": "global"}, {"scope": "scoped", "domains": ["news.example.com"]}],
        )
        # A webhook that is gone in AhaSend counts as deleted
        with patch(REQUEST, return_value=json_response({}, status=404)):
            self.server.action_ahasend_unregister_webhook()
        self.assertFalse(self.server.ahasend_webhook_id)

    def test_settings_connect_tracking_of_their_mail_server(self):
        self.server.ahasend_webhook_secret = False
        self.env["ir.config_parameter"].sudo().set_param(
            "web.base.url", "https://odoo.example.com"
        )
        self.assertEqual(
            self.env["ir.mail_server"]._ahasend_settings_server(), self.server
        )
        settings = self.env["res.config.settings"].create({})
        created = {"id": "wh-1", "secret": "aha-whsec-new"}
        with patch(REQUEST, return_value=json_response(created)):
            settings.action_ahasend_register_webhook()
        self.assertEqual(self.server.ahasend_webhook_secret, "aha-whsec-new")
        settings = self.env["res.config.settings"].create({})
        self.assertEqual(
            settings.mail_tracking_ahasend_webhook_url,
            self.server.ahasend_webhook_url,
        )
        self.assertIn("delivery tracking", settings._mail_ahasend_connections())
        # The webhook follows the sending domain
        with patch(REQUEST, return_value=json_response({})) as request:
            self.server.from_filter = "other.example"
        self.assertEqual(
            request.call_args.kwargs["json"],
            {"scope": "scoped", "domains": ["other.example"]},
        )


@tagged("post_install", "-at_install")
class TestMailTrackingAhaSendController(HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.server = tracking_server(cls.env)
        cls.mail, cls.tracking = create_tracking(cls.env)

    def _post(self, body, headers, server_id=None):
        server_id = server_id or self.server.id
        return self.url_open(
            f"/mail/tracking/ahasend/{self.env.cr.dbname}/{server_id}",
            data=body,
            headers=dict(headers, **{"Content-Type": "application/json"}),
        )

    def test_webhook(self):
        body = json.dumps(payload("message.delivered")).encode()
        response = self._post(body, sign(body, webhook_id="msg_http_1"))
        self.assertEqual(response.status_code, 200)
        self.env.invalidate_all()
        self.assertEqual(self.tracking.state, "delivered")
        suppression = {
            "type": "suppression.created",
            "data": {
                "origin": "recipient",
                "recipient": RECIPIENT,
                "sending_domain": "example.com",
            },
        }
        body = json.dumps(suppression).encode()
        self._post(body, sign(body, webhook_id="msg_http_2"))
        self.env.invalidate_all()
        self.assertTrue(self.env["mail.blacklist"].search([("email", "=", RECIPIENT)]))

    @mute_logger("odoo.addons.mail_ahasend.controllers.main")
    def test_webhook_is_refused(self):
        body = json.dumps(payload("message.delivered")).encode()
        # The secret of another mail server
        other = tracking_server(self.env, ahasend_webhook_secret="aha-whsec-other")
        response = self._post(body, sign(body), server_id=other.id)
        self.assertEqual(response.status_code, 401)
        response = self._post(body, sign(body), server_id=other.id + 1000)
        self.assertEqual(response.status_code, 404)
        self.env.invalidate_all()
        self.assertNotEqual(self.tracking.state, "delivered")
