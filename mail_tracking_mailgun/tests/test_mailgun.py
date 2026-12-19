# Copyright 2016 Tecnativa - Antonio Espinosa
# Copyright 2017 Tecnativa - David Vidal
# Copyright 2021 Tecnativa - Jairo Llopis
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

import json
from contextlib import contextmanager, suppress
from copy import deepcopy
from unittest.mock import patch

from freezegun import freeze_time
from werkzeug.exceptions import NotAcceptable

from odoo.exceptions import MissingError, UserError, ValidationError
from odoo.tests import Form
from odoo.tools import mute_logger

from odoo.addons.base.tests.common import BaseCommon

from ..controllers.main import MailTrackingController
from ..wizards.res_config_settings import WEBHOOK_EVENTS

try:
    from odoo.addons.http_routing.tests.common import MockRequest
except ImportError:
    MockRequest = None


_packagepath = "odoo.addons.mail_tracking_mailgun"


@freeze_time("2016-08-12 17:00:00", tick=True)
class TestMailgun(BaseCommon):
    _test_user_groups = ("base.group_system",)

    def mail_send(self):
        mail = self.env["mail.mail"].create(
            {
                "author_id": self._test_user.partner_id.id,
                "subject": "Test subject",
                "email_from": "from@example.com",
                "email_to": self.recipient,
                "body_html": "<p>This is a test message</p>",
                "message_id": "<test-id@f187c54734e8>",
            }
        )
        mail.send()
        # Search tracking created
        tracking_email = self.env["mail.tracking.email"].search(
            [("mail_id", "=", mail.id)]
        )
        if not tracking_email:
            # In test mode, mail._send() returns early (IrMailServer._disable_send()),
            # so _prepare_outgoing_list is never called and tracking emails are not
            # automatically created. Create the tracking email manually.
            tracking_email = (
                self.env["mail.tracking.email"]
                .sudo()
                .create(mail._tracking_email_prepare({"email_to": [self.recipient]}))
            )
        return mail, tracking_email

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.recipient = "to@example.com"
        cls.mail, cls.tracking_email = cls.mail_send(cls)
        cls.domain = "example.com"
        # Configure Mailgun through GUI
        cf = Form(cls.env["res.config.settings"])
        cf.mail_tracking_mailgun_enabled = True
        cf.mail_tracking_mailgun_api_key = (
            cf.mail_tracking_mailgun_webhook_signing_key
        ) = cf.mail_tracking_mailgun_validation_key = (
            "key-12345678901234567890123456789012"
        )
        cf.mail_tracking_mailgun_domain = False
        config = cf.save()
        # Done this way as `hr_expense` adds this field again as readonly, and thus Form
        # doesn't process it correctly
        # Catchall + Alias
        cls.alias_domain = cls.env["mail.alias.domain"].create(
            {"catchall_alias": "TheCatchall", "name": cls.domain}
        )
        config.execute()
        cls.token = "f1349299097a51b9a7d886fcb5c2735b426ba200ada6e9e149"
        cls.timestamp = "1471021089"
        cls.signature = (
            "4fb6d4dbbe10ce5d620265dcd7a3c0b8ca0dede1433103891bc1ae4086e9d5b2"
        )
        cls.event = {
            "log-level": "info",
            "id": "oXAVv5URCF-dKv8c6Sa7T",
            "timestamp": 1471021089.0,
            "message": {
                "headers": {
                    "to": "test@test.com",
                    "message-id": "test-id@f187c54734e8",
                    "from": "Mr. Odoo <mrodoo@odoo.com>",
                    "subject": "This is a test",
                },
            },
            "event": "delivered",
            "recipient": "to@example.com",
            "user-variables": {
                "odoo_db": cls.env.cr.dbname,
                "tracking_email_id": cls.tracking_email.id,
            },
        }
        cls.metadata = {
            "ip": "127.0.0.1",
            "user_agent": False,
            "os_family": False,
            "ua_family": False,
        }
        cls.partner = cls.env["res.partner"].create(
            {"name": "Mr. Odoo", "email": "mrodoo@example.com"}
        )
        cls.MailTrackingController = MailTrackingController()

    def setUp(self):
        super().setUp()
        self.event = deepcopy(self.event)
        self.response = {"items": [self.event]}

    @contextmanager
    def _request_mock(self, reset_replay_cache=True):
        # HACK https://github.com/odoo/odoo/pull/78424
        if MockRequest is None:
            self.skipTest("MockRequest not found, sorry")
        if reset_replay_cache:
            with suppress(AttributeError):
                del self.env.registry._mail_tracking_mailgun_processed_tokens
        # Imitate Mailgun JSON request
        mock = MockRequest(self.env)
        with mock as request:
            request.dispatcher.jsonrequest = {
                "signature": {
                    "timestamp": self.timestamp,
                    "token": self.token,
                    "signature": self.signature,
                },
                "event-data": self.event,
            }
            request.params = {"db": self.env.cr.dbname}
            request.session.db = self.env.cr.dbname
            yield request

    def event_search(self, event_type):
        event = self.env["mail.tracking.event"].search(
            [
                ("tracking_email_id", "=", self.tracking_email.id),
                ("event_type", "=", event_type),
            ]
        )
        self.assertTrue(event)
        return event

    def test_no_api_key(self):
        self.env["ir.config_parameter"].set_str("mailgun.apikey", "")
        with self.assertRaises(ValidationError):
            self.env["mail.tracking.email"]._mailgun_values()

    def test_no_domain(self):
        # Avoid pre-existing domains
        self.env["mail.alias"].search(
            [("alias_domain_id", "!=", False)]
        ).alias_domain_id = False
        self.env["mail.alias.domain"].search([]).unlink()
        with self.assertRaises(ValidationError):
            self.env["mail.tracking.email"]._mailgun_values()
        # Now we set an specific domain for Mailgun:
        # i.e: we configure new EU zone without loosing old domain statistics
        self.env["ir.config_parameter"].set_str("mailgun.domain", "eu.example.com")
        self.test_event_delivered()

    @mute_logger("odoo.addons.mail_tracking_mailgun.models.mail_tracking_email")
    def test_bad_signature(self):
        self.signature = "bad_signature"
        with self._request_mock(), self.assertRaises(NotAcceptable):
            self.MailTrackingController.mail_tracking_mailgun_webhook()

    @mute_logger("odoo.addons.mail_tracking_mailgun.models.mail_tracking_email")
    def test_bad_event_type(self):
        old_events = self.tracking_email.tracking_event_ids
        self.event.update({"event": "bad_event"})
        with self._request_mock():
            self.MailTrackingController.mail_tracking_mailgun_webhook()
        self.assertFalse(self.tracking_email.tracking_event_ids - old_events)

    def test_bad_ts(self):
        self.timestamp = "7a"  # Now time will be used instead
        self.signature = (
            "06cc05680f6e8110e59b41152b2d1c0f1045d755ef2880ff922344325c89a6d4"
        )
        with self._request_mock(), self.assertRaises(ValueError):
            self.MailTrackingController.mail_tracking_mailgun_webhook()

    @mute_logger("odoo.addons.mail_tracking_mailgun.models.mail_tracking_email")
    def test_tracking_not_found(self):
        self.event.update(
            {
                "event": "delivered",
                "message": {
                    "headers": {
                        "to": "else@test.com",
                        "message-id": "test-id-else@f187c54734e8",
                        "from": "Mr. Odoo <mrodoo@odoo.com>",
                        "subject": "This is a bad test",
                    },
                },
                "user-variables": {
                    "odoo_db": self.env.cr.dbname,
                    "tracking_email_id": -1,
                },
            }
        )
        with self._request_mock(), self.assertRaises(MissingError):
            self.MailTrackingController.mail_tracking_mailgun_webhook()

    def test_tracking_wrong_db(self):
        self.event["user-variables"]["odoo_db"] = f"{self.env.cr.dbname}_nope"
        with self._request_mock(), self.assertLogs(level="ERROR") as log_catcher:
            self.MailTrackingController.mail_tracking_mailgun_webhook()
        self.assertIn(
            f"Mailgun: event for DB {self.env.cr.dbname}_nope "
            f"received in DB {self.env.cr.dbname}",
            log_catcher.output[0],
        )

    def test_tracking_not_odoo_event(self):
        self.event["user-variables"].pop("odoo_db")
        with self._request_mock(), self.assertLogs(level="DEBUG") as log_catcher:
            self.MailTrackingController.mail_tracking_mailgun_webhook()
        self.assertIn("Mailgun: dropping not Odoo event", log_catcher.output[-1:][0])

    # https://documentation.mailgun.com/en/latest/user_manual.html#tracking-deliveries
    def test_event_delivered(self):
        self.event.update({"event": "delivered"})
        with self._request_mock():
            self.MailTrackingController.mail_tracking_mailgun_webhook()
        events = self.event_search("delivered")
        for event in events:
            self.assertAlmostEqual(event.timestamp, float(self.timestamp), 5)
            self.assertEqual(event.recipient, self.recipient)

    # https://documentation.mailgun.com/en/latest/user_manual.html#tracking-opens
    def test_event_opened(self):
        ip = "127.0.0.1"
        user_agent = "Odoo Test/8.0 Gecko Firefox/11.0"
        os_family = "Linux"
        ua_family = "Firefox"
        ua_type = "browser"
        self.event.update(
            {
                "event": "opened",
                "city": "Mountain View",
                "country": "US",
                "region": "CA",
                "client-name": ua_family,
                "client-os": os_family,
                "client-type": ua_type,
                "device-type": "desktop",
                "ip": ip,
                "user-agent": user_agent,
            }
        )
        with self._request_mock():
            self.MailTrackingController.mail_tracking_mailgun_webhook()
        event = self.event_search("open")
        self.assertAlmostEqual(event.timestamp, float(self.timestamp), 5)
        self.assertEqual(event.recipient, self.recipient)
        self.assertEqual(event.ip, ip)
        self.assertEqual(event.user_agent, user_agent)
        self.assertEqual(event.os_family, os_family)
        self.assertEqual(event.ua_family, ua_family)
        self.assertEqual(event.ua_type, ua_type)
        self.assertEqual(event.mobile, False)
        self.assertEqual(event.user_country_id.code, "US")

    # https://documentation.mailgun.com/en/latest/user_manual.html#tracking-clicks
    def test_event_clicked(self):
        ip = "127.0.0.1"
        user_agent = "Odoo Test/8.0 Gecko Firefox/11.0"
        os_family = "Linux"
        ua_family = "Firefox"
        ua_type = "browser"
        url = "https://odoo-community.org"
        self.event.update(
            {
                "event": "clicked",
                "city": "Mountain View",
                "country": "US",
                "region": "CA",
                "client-name": ua_family,
                "client-os": os_family,
                "client-type": ua_type,
                "device-type": "tablet",
                "ip": ip,
                "user-agent": user_agent,
                "url": url,
            }
        )
        with self._request_mock():
            self.MailTrackingController.mail_tracking_mailgun_webhook()
        event = self.event_search("click")
        self.assertAlmostEqual(event.timestamp, float(self.timestamp), 5)
        self.assertEqual(event.recipient, self.recipient)
        self.assertEqual(event.ip, ip)
        self.assertEqual(event.user_agent, user_agent)
        self.assertEqual(event.os_family, os_family)
        self.assertEqual(event.ua_family, ua_family)
        self.assertEqual(event.ua_type, ua_type)
        self.assertEqual(event.mobile, True)
        self.assertEqual(event.url, url)

    # https://documentation.mailgun.com/en/latest/user_manual.html#tracking-unsubscribes
    def test_event_unsubscribed(self):
        ip = "127.0.0.1"
        user_agent = "Odoo Test/8.0 Gecko Firefox/11.0"
        os_family = "Linux"
        ua_family = "Firefox"
        ua_type = "browser"
        self.event.update(
            {
                "event": "unsub",
                "city": "Mountain View",
                "country": "US",
                "region": "CA",
                "client-name": ua_family,
                "client-os": os_family,
                "client-type": ua_type,
                "device-type": "mobile",
                "ip": ip,
                "user-agent": user_agent,
            }
        )
        with self._request_mock():
            self.MailTrackingController.mail_tracking_mailgun_webhook()
        event = self.event_search("unsub")
        self.assertAlmostEqual(event.timestamp, float(self.timestamp), 5)
        self.assertEqual(event.recipient, self.recipient)
        self.assertEqual(event.ip, ip)
        self.assertEqual(event.user_agent, user_agent)
        self.assertEqual(event.os_family, os_family)
        self.assertEqual(event.ua_family, ua_family)
        self.assertEqual(event.ua_type, ua_type)
        self.assertEqual(event.mobile, True)

    # https://documentation.mailgun.com/en/latest/user_manual.html#tracking-spam-complaints
    def test_event_complained(self):
        self.event.update({"event": "complained"})
        with self._request_mock():
            self.MailTrackingController.mail_tracking_mailgun_webhook()
        event = self.event_search("spam")
        self.assertAlmostEqual(event.timestamp, float(self.timestamp), 5)
        self.assertEqual(event.recipient, self.recipient)
        self.assertEqual(event.error_type, "spam")

    # https://documentation.mailgun.com/en/latest/user_manual.html#tracking-bounces
    def test_event_failed(self):
        code = 550
        error = (
            "5.1.1 The email account does not exist.\n"
            "5.1.1 double-checking the recipient's email address"
        )
        notification = "Please, check recipient's email address"
        self.event.update(
            {
                "event": "failed",
                "delivery-status": {
                    "attempt-no": 1,
                    "code": code,
                    "description": notification,
                    "message": error,
                    "session-seconds": 0.0,
                },
                "severity": "permanent",
            }
        )
        with self._request_mock():
            self.MailTrackingController.mail_tracking_mailgun_webhook()
        event = self.event_search("hard_bounce")
        self.assertAlmostEqual(event.timestamp, float(self.timestamp), 5)
        self.assertEqual(event.recipient, self.recipient)
        self.assertEqual(event.error_type, str(code))
        self.assertEqual(event.error_description, error)
        self.assertEqual(event.error_details, notification)

    def test_event_rejected(self):
        reason = "hardfail"
        description = "Not delivering to previously bounced address"
        self.event.update(
            {
                "event": "rejected",
                "reject": {"reason": reason, "description": description},
            }
        )
        with self._request_mock():
            self.MailTrackingController.mail_tracking_mailgun_webhook()
        event = self.event_search("reject")
        self.assertAlmostEqual(event.timestamp, float(self.timestamp), 5)
        self.assertEqual(event.recipient, self.recipient)
        self.assertEqual(event.error_type, "rejected")
        self.assertEqual(event.error_description, reason)
        self.assertEqual(event.error_details, description)

    @patch(f"{_packagepath}.models.res_partner.requests")
    def test_email_validity(self, mock_request):
        self.partner.email_bounced = False
        mock_request.get.return_value.apparent_encoding = "ascii"
        mock_request.get.return_value.status_code = 200
        mock_request.get.return_value.json.return_value = {
            "is_valid": True,
            "mailbox_verification": "true",
        }
        self.partner.email = "info@tecnativa.com"
        self.assertFalse(self.partner.email_bounced)
        self.partner.email = "xoxoxoxo@tecnativa.com"
        # Not a valid mailbox
        mock_request.get.return_value.json.return_value = {
            "is_valid": True,
            "mailbox_verification": "false",
        }
        with self.assertRaises(UserError):
            self.partner.check_email_validity()
        self.partner.with_context(mailgun_auto_check=True).check_email_validity()
        self.assertTrue(self.partner.email_bounced)
        self.partner.email_bounced = False
        # Not a valid mail address
        mock_request.get.return_value.json.return_value = {
            "is_valid": False,
            "mailbox_verification": "false",
        }
        with self.assertRaises(UserError):
            self.partner.check_email_validity()
        # If we autocheck, the mail will be bounced
        self.partner.with_context(mailgun_auto_check=True).check_email_validity()
        self.assertTrue(self.partner.email_bounced)
        # Unable to fully validate
        mock_request.get.return_value.json.return_value = {
            "is_valid": True,
            "mailbox_verification": "unknown",
        }
        with self.assertRaises(UserError):
            self.partner.check_email_validity()

    @patch(f"{_packagepath}.models.res_partner.requests")
    def test_email_validity_exceptions(self, mock_request):
        mock_request.get.return_value.status_code = 404
        with self.assertRaises(UserError):
            self.partner.check_email_validity()
        self.env["ir.config_parameter"].set_str("mailgun.validation_key", "")
        with self.assertRaises(UserError):
            self.partner.check_email_validity()

    @patch(f"{_packagepath}.models.res_partner.requests")
    def test_incomplete_validation_response(self, mock_request):
        auto_partner = self.partner.with_context(mailgun_auto_check=True)
        self.partner.email_bounced = False
        mock_request.get.return_value.status_code = 503
        auto_partner.check_email_validity()
        mock_request.get.return_value.json.assert_not_called()
        mock_request.get.return_value.status_code = 200
        mock_request.get.return_value.json.return_value = {"is_valid": True}
        with self.assertRaises(UserError):
            self.partner.check_email_validity()
        auto_partner.check_email_validity()
        self.assertFalse(self.partner.email_bounced)

    @patch(f"{_packagepath}.models.res_partner.requests")
    def test_bounced(self, mock_request):
        self.partner.email_bounced = True
        mock_request.get.return_value.status_code = 404
        self.partner.check_email_bounced()
        self.assertFalse(self.partner.email_bounced)
        mock_request.get.return_value.status_code = 200
        self.partner.check_email_bounced()
        self.assertTrue(self.partner.email_bounced)
        self.partner.email_bounced = False
        self.env["ir.config_parameter"].set_str("mailgun.domain", "mg.example.com")
        mock_request.post.return_value.status_code = 200
        self.partner.force_set_bounced()
        self.assertEqual(
            mock_request.post.call_args.args[0],
            "https://api.mailgun.net/v3/mg.example.com/bounces",
        )
        self.assertTrue(self.partner.email_bounced)
        self.partner.force_set_bounced()
        self.assertTrue(self.partner.email_bounced)
        mock_request.post.return_value.status_code = 503
        self.partner.force_set_bounced()
        self.assertTrue(self.partner.email_bounced)
        self.partner.check_email_bounced()
        self.assertTrue(self.partner.email_bounced)
        mock_request.delete.return_value.status_code = 200
        self.partner.force_unset_bounced()
        self.assertFalse(self.partner.email_bounced)

    def test_email_bounced_set(self):
        message_number = len(self.partner.message_ids) + 1
        self.partner._email_bounced_set("test_error", False)
        self.assertEqual(len(self.partner.message_ids), message_number)
        self.partner.email = ""
        self.partner._email_bounced_set("test_error", False)
        self.assertEqual(len(self.partner.message_ids), message_number)

    @patch(f"{_packagepath}.models.mail_tracking_email.requests")
    def test_manual_check(self, mock_request):
        mock_request.get.return_value.json.return_value = self.response
        mock_request.get.return_value.status_code = 200
        self.tracking_email.action_manual_check_mailgun()
        event = self.env["mail.tracking.event"].search(
            [("mailgun_id", "=", self.response["items"][0]["id"])]
        )
        self.assertTrue(event)
        self.assertEqual(event.event_type, self.response["items"][0]["event"])

    @patch(f"{_packagepath}.models.mail_tracking_email.requests")
    def test_manual_check_exceptions(self, mock_request):
        mock_request.get.return_value.status_code = 404
        with self.assertRaises(UserError):
            self.tracking_email.action_manual_check_mailgun()
        mock_request.get.return_value.status_code = 200
        mock_request.get.return_value.json.return_value = {}
        with self.assertRaises(UserError):
            self.tracking_email.action_manual_check_mailgun()

    def test_tracking_headers(self):
        tracking_id = str(self.tracking_email.id)
        headers = self.env["ir.mail_server"]._tracking_headers_add(
            tracking_id, {"X-Custom": "keep"}
        )
        self.assertEqual(headers["X-Custom"], "keep")
        self.assertEqual(headers["X-Odoo-MailTracking-ID"], tracking_id)
        self.assertEqual(
            json.loads(headers["X-Mailgun-Variables"]),
            {"odoo_db": self.env.cr.dbname, "tracking_email_id": tracking_id},
        )

    @patch(f"{_packagepath}.wizards.res_config_settings.requests")
    def test_register_webhooks(self, http):
        params = self.env["ir.config_parameter"]
        params.set_str("mailgun.domain", "mg.example.com")
        params.set_str("mailgun.api_url", "https://api.eu.example.com/v3")
        params.set_str("mailgun.webhooks_domain", "https://odoo.example.com")
        params.set_int("mailgun.timeout", 17)
        self.env["res.config.settings"].mail_tracking_mailgun_register_webhooks()
        callback = f"https://odoo.example.com/mail/tracking/mailgun/all?db={self.env.cr.dbname}"
        self.assertCountEqual(
            [request.kwargs["data"]["id"] for request in http.post.call_args_list],
            WEBHOOK_EVENTS,
        )
        for request in http.post.call_args_list:
            self.assertEqual(
                request.args[0],
                "https://api.eu.example.com/v3/domains/mg.example.com/webhooks",
            )
            self.assertEqual(request.kwargs["data"]["url"], [callback])
            self.assertEqual(request.kwargs["timeout"], 17)
            self.assertEqual(
                request.kwargs["auth"], ("api", params.get_str("mailgun.apikey"))
            )
        self.assertEqual(
            http.post.return_value.raise_for_status.call_count, len(WEBHOOK_EVENTS)
        )

    @patch(f"{_packagepath}.wizards.res_config_settings.requests")
    def test_unregister_webhooks(self, http):
        self.env["ir.config_parameter"].set_str("mailgun.domain", "mg.example.com")
        endpoint = "https://api.mailgun.net/v3/domains/mg.example.com/webhooks"
        http.get.return_value.json.return_value = {
            "webhooks": {
                "delivered": {
                    "urls": ["https://one.example.com", "https://two.example.com"]
                },
                "clicked": {"url": "https://old.example.com"},
            }
        }
        self.env["res.config.settings"].mail_tracking_mailgun_unregister_webhooks()
        http.get.return_value.raise_for_status.assert_called_once_with()
        self.assertEqual(http.get.call_args.args[0], endpoint)
        self.assertCountEqual(
            [request.args[0] for request in http.delete.call_args_list],
            [f"{endpoint}/delivered", f"{endpoint}/clicked"],
        )
        self.assertEqual(http.delete.return_value.raise_for_status.call_count, 2)

    def test_replayed_webhook(self):
        with self._request_mock():
            self.MailTrackingController.mail_tracking_mailgun_webhook()
            with self.assertRaises(NotAcceptable):
                self.MailTrackingController.mail_tracking_mailgun_webhook()
        self.assertEqual(len(self.event_search("delivered")), 1)

    def test_expired_webhook(self):
        with self._request_mock(), self.assertRaisesRegex(ValidationError, "too old"):
            self.MailTrackingController._mail_tracking_mailgun_webhook_verify(
                str(int(self.timestamp) - 600), self.token, self.signature
            )
        self.assertFalse(self.tracking_email.tracking_event_ids.filtered("mailgun_id"))

    def test_duplicate_event(self):
        self.tracking_email._mailgun_event_process(self.event, {})
        existing = self.event_search("delivered")
        duplicate = self.tracking_email._mailgun_event_process(self.event, {})
        self.assertEqual(duplicate, existing)
        self.assertEqual(len(self.event_search("delivered")), 1)

    def test_invalid_event_timestamp(self):
        metadata = self.tracking_email._mailgun_metadata(
            "delivered", dict(self.event, timestamp="invalid"), {}
        )
        self.assertNotIn("timestamp", metadata)
        self.assertEqual(metadata["recipient"], self.recipient)

    def test_bounce_notification_from_webhook(self):
        messages = self.partner.message_ids
        self.partner.sudo()._email_bounced_set("Mailbox unavailable", False)
        notification = self.partner.message_ids - messages
        self.assertEqual(len(notification), 1)
        self.assertIn("Mailbox unavailable", notification.body)

    def test_webhook_without_signing_key_warns(self):
        self.env["ir.config_parameter"].set_str("mailgun.webhook_signing_key", "")
        with (
            self._request_mock(),
            self.assertLogs(
                f"{_packagepath}.controllers.main", level="WARNING"
            ) as logs,
        ):
            self.MailTrackingController.mail_tracking_mailgun_webhook()
        self.assertIn("mailgun.webhook_signing_key", logs.output[0])
        self.assertEqual(len(self.event_search("delivered")), 1)
