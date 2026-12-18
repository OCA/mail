# Copyright 2026 AhaSend B.V.
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

import json
from unittest.mock import patch

from lxml import etree

from odoo import fields
from odoo.exceptions import AccessError, UserError
from odoo.modules.neutralize import neutralize_database
from odoo.tests import new_test_user, tagged
from odoo.tools import mute_logger

from odoo.addons.base.tests.common import BaseCommon
from odoo.addons.mail_ahasend.tests.common import REQUEST

from ..models import mail_tracking_email
from .common import (
    MESSAGE_ID,
    RECIPIENT,
    configure,
    create_tracking,
    json_response,
    payload,
    sign,
)


@tagged("post_install", "-at_install")
class TestAhaSend(BaseCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        configure(cls.env)
        cls.mail, cls.tracking = create_tracking(cls.env)
        cls.tracking_model = cls.env["mail.tracking.email"]
        cls.api = cls.env["ahasend.api"]
        cls.partner = cls.env["res.partner"].create(
            {"name": "Recipient", "email": RECIPIENT}
        )

    def _process(self, event_type, event_id="msg_1", **data):
        return self.tracking_model._ahasend_event_process(
            payload(event_type, **data), event_id
        )

    # Signature

    def test_verify_valid_signature(self):
        body = json.dumps(payload("message.delivered")).encode()
        headers = sign(body)
        self.assertTrue(
            self.api._ahasend_webhook_verify(
                headers["webhook-id"],
                headers["webhook-timestamp"],
                headers["webhook-signature"],
                body,
            )
        )

    def test_verify_without_secret(self):
        self.env["ir.config_parameter"].sudo().set_param("ahasend.webhook_secret", "")
        body = b"{}"
        headers = sign(body)
        self.assertFalse(
            self.api._ahasend_webhook_verify(
                headers["webhook-id"],
                headers["webhook-timestamp"],
                headers["webhook-signature"],
                body,
            )
        )

    # Events

    def test_delivered(self):
        event = self._process(
            "message.delivered",
            delivery_attempt={"smtp_code": 250, "response": "OK"},
        )
        self.assertEqual(event.event_type, "delivered")
        self.assertEqual(event.ahasend_event_id, "msg_1")
        self.assertEqual(self.tracking.state, "delivered")

    def test_duplicate_delivery_is_ignored(self):
        self._process("message.delivered")
        self.assertFalse(self._process("message.delivered"))
        self.assertEqual(
            len(self.tracking.tracking_event_ids.filtered("ahasend_event_id")), 1
        )

    def test_hard_bounce_marks_partner(self):
        event = self._process(
            "message.bounced",
            delivery_attempt={
                "smtp_code": 550,
                "enhanced_status_code": "5.1.1",
                "classification": "InvalidRecipient",
                "response": "User unknown",
            },
        )
        self.assertEqual(event.event_type, "hard_bounce")
        self.assertEqual(event.error_type, "InvalidRecipient")
        self.assertEqual(event.error_description, "User unknown")
        self.assertEqual(self.tracking.state, "bounced")
        self.assertEqual(self.tracking.bounce_type, "InvalidRecipient")
        self.assertTrue(self.partner.email_bounced)

    def test_failed_is_soft_bounce(self):
        event = self._process("message.failed")
        self.assertEqual(event.event_type, "soft_bounce")
        self.assertEqual(self.tracking.state, "soft-bounced")
        self.assertFalse(self.partner.email_bounced)

    def test_suppressed_is_reject(self):
        event = self._process("message.suppressed")
        self.assertEqual(event.event_type, "reject")
        self.assertEqual(self.tracking.state, "rejected")

    def test_complaint_is_spam(self):
        event = self._process("message.complained")
        self.assertEqual(event.event_type, "spam")
        self.assertEqual(self.tracking.state, "spam")

    def test_unsubscribe(self):
        event = self._process("message.unsubscribed")
        self.assertEqual(event.event_type, "unsub")

    def _suppression(self, **data):
        values = {
            "account_id": "4cdd7bdd-294e-4762-892f-83d40abf5a87",
            "origin": "recipient",
            "recipient": RECIPIENT,
            "reason": "Unsubscribed",
            "sending_domain": "example.com",
        }
        values.update(data)
        return {"type": "suppression.created", "data": values}

    def _blacklisted(self):
        return self.env["mail.blacklist"].search([("email", "=", RECIPIENT)])

    def test_unsubscribe_in_ahasend_reaches_the_blacklist(self):
        self.assertFalse(self._blacklisted())
        self.assertTrue(
            self.tracking_model._ahasend_suppression_process(self._suppression())
        )
        # Odoo's mailings skip the address from now on
        self.assertTrue(self._blacklisted())
        # A repeat changes nothing
        self.assertTrue(
            self.tracking_model._ahasend_suppression_process(self._suppression())
        )
        self.assertEqual(len(self._blacklisted()), 1)

    def test_spam_complaint_reaches_the_blacklist(self):
        self.tracking_model._ahasend_suppression_process(
            self._suppression(reason="FBL Complaint Report")
        )
        self.assertTrue(self._blacklisted())

    def test_other_suppressions_do_not_reach_the_blacklist(self):
        process = self.tracking_model._ahasend_suppression_process
        # A bounce, and a suppression that someone added
        self.assertFalse(process(self._suppression(origin="system")))
        self.assertFalse(process(self._suppression(origin="api")))
        self.assertFalse(process(self._suppression(recipient="")))
        self.assertFalse(process(payload("message.delivered")))
        # Another sending domain than the one of this database
        self.env["ir.config_parameter"].sudo().set_param(
            "ahasend.domain", "other.example.com"
        )
        self.assertFalse(process(self._suppression()))
        self.assertFalse(self._blacklisted())

    def test_open_and_click(self):
        self._process("message.delivered", event_id="msg_1")
        opened = self._process(
            "message.opened", event_id="msg_2", ip="192.0.2.1", user_agent="Mail"
        )
        self.assertEqual(opened.event_type, "open")
        self.assertEqual(opened.ip, "192.0.2.1")
        clicked = self._process(
            "message.clicked", event_id="msg_3", url="https://example.com"
        )
        self.assertEqual(clicked.url, "https://example.com")
        self.assertEqual(self.tracking.state, "opened")

    def test_bot_open_is_ignored(self):
        self.assertFalse(self._process("message.opened", is_bot=True))

    def test_late_deferral_is_ignored(self):
        self._process("message.delivered", event_id="msg_1")
        self.assertFalse(self._process("message.transient_error", event_id="msg_2"))
        self.assertEqual(self.tracking.state, "delivered")

    def test_late_delivered_after_open_is_ignored(self):
        self._process("message.opened", event_id="msg_1")
        self.assertFalse(self._process("message.delivered", event_id="msg_2"))
        self.assertEqual(self.tracking.state, "opened")

    def test_deferral(self):
        event = self._process(
            "message.transient_error",
            delivery_attempt={"smtp_code": 421, "response": "Try later"},
        )
        self.assertEqual(event.event_type, "deferral")
        self.assertEqual(self.tracking.state, "deferred")

    def test_unknown_message_is_ignored(self):
        self.assertFalse(
            self._process("message.delivered", message_id_header="<other@example>")
        )

    def test_other_recipient_is_ignored(self):
        self.assertFalse(
            self._process("message.delivered", recipient="someone@example.com")
        )

    def test_unknown_event_type_is_ignored(self):
        self.assertFalse(self._process("message.reception"))
        self.assertFalse(self._process("suppression.created"))

    def test_event_timestamp(self):
        event = self._process("message.delivered")
        self.assertEqual(str(event.time), "2026-11-25 09:50:16")

    # Manual check

    def test_manual_check(self):
        answer = {
            "object": "list",
            "data": [
                {
                    "id": "019a0c3e-aaaa",
                    "status": "Delivered",
                    "recipient": RECIPIENT,
                    "message_id": MESSAGE_ID,
                    "delivered_at": "2026-11-25T09:50:16Z",
                }
            ],
        }
        with patch(REQUEST, return_value=json_response(answer)) as request:
            self.tracking.action_manual_check_ahasend()
        _method, url = request.call_args.args
        self.assertTrue(url.endswith("/messages"))
        self.assertEqual(
            request.call_args.kwargs["params"]["message_id_header"], MESSAGE_ID
        )
        self.assertEqual(self.tracking.state, "delivered")
        # A second check of the same status adds nothing
        with patch(REQUEST, return_value=json_response(answer)):
            self.tracking.action_manual_check_ahasend()
        self.assertEqual(
            len(self.tracking.tracking_event_ids.filtered("ahasend_event_id")), 1
        )

    def test_manual_check_after_the_webhook(self):
        """The status a webhook already reported is not recorded twice."""
        self._process("message.delivered")
        answer = {
            "data": [
                {
                    "id": "019a0c3e-aaaa",
                    "status": "Delivered",
                    "recipient": RECIPIENT,
                    "message_id": MESSAGE_ID,
                    "delivered_at": "2026-11-25T09:50:16Z",
                }
            ]
        }
        with patch(REQUEST, return_value=json_response(answer)):
            self.tracking.action_manual_check_ahasend()
        delivered = self.tracking.tracking_event_ids.filtered(
            lambda event: event.event_type == "delivered"
        )
        self.assertEqual(len(delivered), 1)

    def test_manual_check_not_found(self):
        with (
            patch(REQUEST, return_value=json_response({"data": []})),
            self.assertRaises(UserError),
        ):
            self.tracking.action_manual_check_ahasend()

    def test_manual_check_uses_its_own_record(self):
        # AhaSend answers with another spelling of the Message-ID: the status
        # still lands on the record that was checked
        answer = {
            "data": [
                {
                    "id": "019a0c3e-cccc",
                    "status": "Delivered",
                    "recipient": RECIPIENT,
                    "message_id": "<another-spelling@odoo.example.com>",
                }
            ]
        }
        with patch(REQUEST, return_value=json_response(answer)):
            self.tracking.action_manual_check_ahasend()
        self.assertEqual(self.tracking.state, "delivered")

    def test_manual_check_is_for_administrators(self):
        user = new_test_user(self.env, "ahasend-user", groups="base.group_user")
        with patch(REQUEST) as request, self.assertRaises(AccessError):
            self.tracking.with_user(user).action_manual_check_ahasend()
        request.assert_not_called()

    # Sync

    def _message(self, status="Delivered", message_id=MESSAGE_ID, recipient=RECIPIENT):
        return {
            "id": f"019a0c3e-{status}-{recipient}",
            "status": status,
            "recipient": recipient,
            "message_id": message_id,
            "delivered_at": "2026-11-25T09:50:16Z",
        }

    def _sync_request(self, retention=30, pages=None, account_status=200):
        """Answer the account and message calls of a sync.

        :param pages: the pages of the message list, each a list of messages
        """
        pages = pages or [[self._message()]]

        def answer(method, url, **kwargs):
            if not url.endswith("/messages"):
                return json_response(
                    {
                        "message": "Forbidden",
                        "message_data_retention": 0,
                        "message_metadata_retention": retention,
                    },
                    status=account_status,
                )
            params = kwargs["params"]
            if "message_id_header" in params:
                return json_response({"object": "list", "data": pages[0]})
            index = int(params.get("after") or 0)
            more = index + 1 < len(pages)
            pagination = {"has_more": more}
            if more:
                pagination["next_cursor"] = str(index + 1)
            return json_response(
                {"object": "list", "data": pages[index], "pagination": pagination}
            )

        return patch(REQUEST, side_effect=answer)

    def _recent(self):
        self.tracking.write({"state": "sent", "time": fields.Datetime.now()})

    def test_sync(self):
        self._recent()
        settings = self.env["res.config.settings"].create({})
        with self._sync_request() as request:
            action = settings.action_ahasend_sync()
        self.assertEqual(self.tracking.state, "delivered")
        self.assertEqual(action["tag"], "display_notification")
        self.assertIn("last 2 days", action["params"]["message"])
        self.assertEqual(action["params"]["type"], "success")
        urls = [call.args[1] for call in request.call_args_list]
        self.assertTrue(any(url.endswith("/messages") for url in urls))

    def test_sync_follows_metadata_retention(self):
        with self._sync_request(retention=1):
            self.assertEqual(self.tracking_model._ahasend_sync()["days"], 1)

    def test_sync_without_data_retention(self):
        # The account answer of _sync_request has a data retention of 0:
        # the status of a message is metadata, so the sync still runs
        self._recent()
        with self._sync_request():
            result = self.tracking_model._ahasend_sync()
        self.assertEqual(result["days"], 2)
        self.assertEqual(self.tracking.state, "delivered")

    def test_sync_without_account_scope(self):
        self._recent()
        with self._sync_request(account_status=403):
            result = self.tracking_model._ahasend_sync()
        self.assertEqual(result["days"], 2)
        self.assertEqual(self.tracking.state, "delivered")

    def test_sync_account_error(self):
        with self._sync_request(account_status=500), self.assertRaises(UserError):
            self.tracking_model._ahasend_sync()

    def test_sync_skips_final_states(self):
        # Also the emails this database sent before the test
        self.tracking_model.search([]).state = "bounced"
        with self._sync_request() as request:
            result = self.tracking_model._ahasend_sync()
        self.assertEqual(result["checked"], 0)
        self.assertTrue(result["complete"])
        self.assertEqual(request.call_count, 1)

    def test_sync_reads_the_message_list_for_many_emails(self):
        self._recent()
        other = "other@example.com"
        _mail, tracking_other = create_tracking(self.env, recipient=other)
        tracking_other.write({"state": "sent", "time": fields.Datetime.now()})
        pages = [
            [self._message(message_id="<mail-of-another-system@example.com>")],
            [self._message("Bounced", recipient=other.upper())],
            [self._message()],
        ]
        with (
            patch.object(mail_tracking_email, "SYNC_LOOKUPS", 1),
            self._sync_request(pages=pages) as request,
        ):
            result = self.tracking_model._ahasend_sync()
        self.assertEqual(self.tracking.state, "delivered")
        self.assertEqual(tracking_other.state, "bounced")
        self.assertEqual(result["updated"], 2)
        self.assertTrue(result["complete"])
        lists = [
            call.kwargs["params"]
            for call in request.call_args_list
            if call.args[1].endswith("/messages")
        ]
        self.assertEqual(len(lists), 3)
        self.assertNotIn("message_id_header", lists[0])
        self.assertIn("from_time", lists[0])
        self.assertIn("Delivered", lists[0]["status"])

    def test_sync_stops_at_the_page_limit(self):
        self._recent()
        pages = [[self._message()], [], []]
        with (
            patch.object(mail_tracking_email, "SYNC_LOOKUPS", 0),
            patch.object(mail_tracking_email, "SYNC_PAGES", 2),
            mute_logger(mail_tracking_email.__name__),
            self._sync_request(pages=pages),
        ):
            result = self.tracking_model._ahasend_sync()
        self.assertFalse(result["complete"])
        self.assertEqual(self.tracking.state, "delivered")

    def test_sync_keeps_what_it_found_when_ahasend_stops(self):
        self._recent()
        calls = []

        def answer(method, url, **kwargs):
            calls.append(url)
            if not url.endswith("/messages"):
                return json_response({"message_metadata_retention": 30})
            if len(calls) > 2:
                return json_response({"message": "Too many requests"}, status=429)
            return json_response(
                {
                    "data": [self._message()],
                    "pagination": {"has_more": True, "next_cursor": "1"},
                }
            )

        settings = self.env["res.config.settings"].create({})
        with (
            patch.object(mail_tracking_email, "SYNC_LOOKUPS", 0),
            mute_logger(mail_tracking_email.__name__),
            patch(REQUEST, side_effect=answer),
        ):
            action = settings.action_ahasend_sync()
        self.assertEqual(self.tracking.state, "delivered")
        self.assertEqual(action["params"]["type"], "warning")
        self.assertIn("Run it again", action["params"]["message"])

    def test_sync_error_on_the_first_call(self):
        self._recent()
        answers = [
            json_response({"message_metadata_retention": 30}),
            json_response({"message": "Too many requests"}, status=429),
        ]
        with patch(REQUEST, side_effect=answers), self.assertRaises(UserError):
            self.tracking_model._ahasend_sync()

    # Contacts

    def test_check_suppressed(self):
        answer = {"data": [{"email": RECIPIENT, "reason": "Hard bounce"}]}
        with patch(REQUEST, return_value=json_response(answer)):
            self.partner.action_ahasend_check_suppressed()
        self.assertTrue(self.partner.email_bounced)
        with patch(REQUEST, return_value=json_response({"data": []})):
            self.partner.action_ahasend_check_suppressed()
        self.assertFalse(self.partner.email_bounced)

    def test_suppress_and_unsuppress(self):
        self.env["ir.config_parameter"].sudo().set_param(
            "ahasend.domain", "example.com"
        )
        # Taken before the call: the end date is counted from a later moment,
        # so a second passing in between cannot make it a day short
        before = fields.Datetime.now()
        with patch(REQUEST, return_value=json_response({"data": []})) as request:
            self.partner.action_ahasend_suppress()
        self.assertEqual(request.call_args.args[0], "POST")
        body = request.call_args.kwargs["json"]
        self.assertEqual(body["domain"], "example.com")
        # AhaSend refuses a suppression without an end date
        expires_at = fields.Datetime.to_datetime(
            body["expires_at"].replace("T", " ").replace("Z", "")
        )
        self.assertEqual((expires_at - before).days, 365)
        self.assertTrue(body["expires_at"].endswith("Z"))
        self.assertTrue(self.partner.email_bounced)
        with patch(REQUEST, return_value=json_response(None)) as request:
            self.partner.action_ahasend_unsuppress()
        self.assertEqual(request.call_args.args[0], "DELETE")
        self.assertFalse(self.partner.email_bounced)

    def test_suppression_days(self):
        self.env["ir.config_parameter"].sudo().set_param(
            "ahasend.suppression_days", "30"
        )
        before = fields.Datetime.now()
        with patch(REQUEST, return_value=json_response({"data": []})) as request:
            self.partner.action_ahasend_suppress()
        expires_at = fields.Datetime.to_datetime(
            request.call_args.kwargs["json"]["expires_at"]
            .replace("T", " ")
            .replace("Z", "")
        )
        self.assertEqual((expires_at - before).days, 30)

    def test_suppression_reason_is_plain_text(self):
        reason = '<a href="https://example.com/x">click</a>'
        answer = {"data": [{"email": RECIPIENT, "reason": reason}]}
        with patch(REQUEST, return_value=json_response(answer)):
            self.partner.action_ahasend_check_suppressed()
        body = self.partner.message_ids[0].body
        self.assertNotIn("<a ", body)
        self.assertIn("&lt;a href", body)

    def test_contact_actions_are_for_administrators(self):
        users = [
            new_test_user(self.env, "ahasend-user", groups="base.group_user"),
            new_test_user(self.env, "ahasend-portal", groups="base.group_portal"),
        ]
        for user in users:
            partner = self.partner.with_user(user)
            for action in (
                partner.action_ahasend_check_suppressed,
                partner.action_ahasend_suppress,
                partner.action_ahasend_unsuppress,
            ):
                with patch(REQUEST) as request, self.assertRaises(AccessError):
                    action()
                request.assert_not_called()
        self.assertFalse(self.partner.email_bounced)

    def test_suppress_without_email(self):
        partner = self.env["res.partner"].create({"name": "No email"})
        with self.assertRaises(UserError):
            partner.action_ahasend_suppress()

    # Settings

    def test_settings_are_in_the_emails_block(self):
        arch = self.env["res.config.settings"].get_view(view_type="form")["arch"]
        tree = etree.fromstring(arch)
        self.assertTrue(
            tree.xpath("//block[@id='emails']/setting[@id='mail_tracking_ahasend']")
        )
        # Sync is in the toolbox, the last of the AhaSend boxes
        toolbox = tree.xpath(
            "//block[@id='emails']/setting[@id='mail_ahasend_toolbox']"
        )
        self.assertTrue(toolbox)
        self.assertTrue(toolbox[0].xpath(".//button[@name='action_ahasend_sync']"))
        self.assertFalse(
            toolbox[0].xpath("following-sibling::setting[starts-with(@id, 'mail_')]")
        )

    def test_register_and_unregister_webhook(self):
        self.env["ir.config_parameter"].sudo().set_param(
            "ahasend.webhooks_base_url", "https://odoo.example.com"
        )
        settings = self.env["res.config.settings"].create({})
        created = {"id": "wh-1", "secret": "aha-whsec-new"}
        with patch(REQUEST, return_value=json_response(created)) as request:
            settings.action_ahasend_register_webhook()
        body = request.call_args.kwargs["json"]
        self.assertEqual(
            body["url"],
            f"https://odoo.example.com/mail/tracking/ahasend/{self.env.cr.dbname}",
        )
        self.assertTrue(body["on_bounced"])
        self.assertEqual(body["scope"], "global")
        icp = self.env["ir.config_parameter"].sudo()
        self.assertEqual(icp.get_param("ahasend.webhook_id"), "wh-1")
        self.assertEqual(icp.get_param("ahasend.webhook_secret"), "aha-whsec-new")
        settings = self.env["res.config.settings"].create({})
        with patch(REQUEST, return_value=json_response(None)) as request:
            settings.action_ahasend_unregister_webhook()
        self.assertEqual(request.call_args.args[0], "DELETE")
        self.assertFalse(icp.get_param("ahasend.webhook_id"))

    def test_register_webhook_for_the_sending_domain(self):
        icp = self.env["ir.config_parameter"].sudo()
        icp.set_param("ahasend.webhooks_base_url", "https://odoo.example.com")
        icp.set_param("ahasend.domain", "example.com")
        settings = self.env["res.config.settings"].create({})
        created = {"id": "wh-1", "secret": "aha-whsec-new"}
        with patch(REQUEST, return_value=json_response(created)) as request:
            settings.action_ahasend_register_webhook()
        body = request.call_args.kwargs["json"]
        self.assertEqual(body["scope"], "scoped")
        self.assertEqual(body["domains"], self.api._ahasend_domains())
        self.assertIn("example.com", body["domains"])

    def test_webhook_follows_the_sending_domains(self):
        icp = self.env["ir.config_parameter"].sudo()
        # A webhook for all domains needs no change
        icp.set_param("ahasend.webhook_id", "wh-1")
        with patch(REQUEST, return_value=json_response({})) as request:
            self.api._ahasend_domains_changed()
        request.assert_not_called()
        icp.set_param("ahasend.domain", "example.com")
        with patch(REQUEST, return_value=json_response({})) as request:
            self.api._ahasend_domains_changed()
        self.assertEqual(request.call_args.args[0], "PUT")
        self.assertTrue(request.call_args.args[1].endswith("/webhooks/wh-1"))
        self.assertEqual(
            request.call_args.kwargs["json"], {"domains": self.api._ahasend_domains()}
        )
        # Without a webhook there is nothing to update
        icp.set_param("ahasend.webhook_id", False)
        with patch(REQUEST, return_value=json_response({})) as request:
            self.api._ahasend_domains_changed()
        request.assert_not_called()

    def test_unregister_webhook_that_is_gone(self):
        icp = self.env["ir.config_parameter"].sudo()
        icp.set_param("ahasend.webhook_id", "wh-1")
        settings = self.env["res.config.settings"].create({})
        answer = json_response({"message": "Not found"}, status=404)
        with patch(REQUEST, return_value=answer):
            settings.action_ahasend_unregister_webhook()
        self.assertFalse(icp.get_param("ahasend.webhook_id"))
        self.assertFalse(icp.get_param("ahasend.webhook_secret"))

    def test_neutralize_removes_webhook(self):
        icp = self.env["ir.config_parameter"].sudo()
        icp.set_param("ahasend.webhook_id", "wh-1")
        # The neutralization runs SQL: write the pending changes first
        self.env.flush_all()
        neutralize_database(self.env.cr)
        self.env.invalidate_all()
        self.assertFalse(icp.get_param("ahasend.webhook_id"))
        self.assertFalse(icp.get_param("ahasend.webhook_secret"))

    def test_webhook_url(self):
        self.env["ir.config_parameter"].sudo().set_param(
            "ahasend.webhooks_base_url", "https://odoo.example.com"
        )
        settings = self.env["res.config.settings"].create({})
        self.assertEqual(
            settings.mail_tracking_ahasend_webhook_url,
            f"https://odoo.example.com/mail/tracking/ahasend/{self.env.cr.dbname}",
        )

    def test_register_webhook_needs_https(self):
        self.env["ir.config_parameter"].sudo().set_param(
            "ahasend.webhooks_base_url", "http://localhost:8069"
        )
        settings = self.env["res.config.settings"].create({})
        with self.assertRaises(UserError):
            settings.action_ahasend_register_webhook()

    def test_cannot_turn_off_while_connected(self):
        icp = self.env["ir.config_parameter"].sudo()
        # Another installed AhaSend module may be connected in this database
        for key in ("ahasend.webhook_id", "ahasend.route_id"):
            icp.set_param(key, False)
        icp.set_param("ahasend.enabled", True)
        icp.set_param("ahasend.webhook_id", "connected-id")
        settings = self.env["res.config.settings"].create(
            {"mail_ahasend_enabled": False}
        )
        with self.assertRaisesRegex(UserError, "delivery tracking"):
            settings.execute()
        result = settings._onchange_mail_ahasend_enabled()
        self.assertTrue(settings.mail_ahasend_enabled)
        self.assertIn("delivery tracking", result["warning"]["message"])
        # Once disconnected, AhaSend can be turned off
        icp.set_param("ahasend.webhook_id", False)
        settings = self.env["res.config.settings"].create(
            {"mail_ahasend_enabled": False}
        )
        settings.execute()
        self.assertFalse(icp.get_param("ahasend.enabled"))
