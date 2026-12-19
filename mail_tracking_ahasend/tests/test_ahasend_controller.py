# Copyright 2026 AhaSend B.V.
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

import json

from odoo.tests import HttpCase, tagged
from odoo.tools import mute_logger

from .common import ODOO_MESSAGE_ID, configure, create_tracking, payload, sign


@tagged("post_install", "-at_install")
class TestAhaSendController(HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        configure(cls.env)
        cls.mail, cls.tracking = create_tracking(cls.env)
        cls.url = f"/mail/tracking/ahasend/{cls.env.cr.dbname}"

    def _post(self, body, headers):
        return self.url_open(
            self.url,
            data=body,
            headers=dict(headers, **{"Content-Type": "application/json"}),
        )

    def test_webhook_delivered(self):
        body = json.dumps(payload("message.delivered")).encode()
        response = self._post(body, sign(body, webhook_id="msg_http_1"))
        self.assertEqual(response.status_code, 200)
        self.env.invalidate_all()
        self.assertEqual(self.tracking.state, "delivered")
        self.assertIn(
            "msg_http_1", self.tracking.tracking_event_ids.mapped("ahasend_event_id")
        )

    def _jobs(self, webhook_id):
        return self.env["queue.job"].search(
            [("identity_key", "=", f"ahasend:{webhook_id}")]
        )

    def test_webhook_for_mail_of_another_system(self):
        body = json.dumps(
            payload("message.delivered", message_id_header="<other@example.com>")
        ).encode()
        response = self._post(body, sign(body, webhook_id="msg_http_other"))
        self.assertEqual(response.status_code, 200)
        self.env.invalidate_all()
        self.assertFalse(self._jobs("msg_http_other"))
        self.assertFalse(
            self.env["mail.tracking.event"].search(
                [("ahasend_event_id", "=", "msg_http_other")]
            )
        )

    def test_webhook_before_the_commit(self):
        event = payload("message.delivered", message_id_header=ODOO_MESSAGE_ID)
        body = json.dumps(event).encode()
        response = self._post(body, sign(body, webhook_id="msg_http_held"))
        self.assertEqual(response.status_code, 200)
        self.env.invalidate_all()
        job = self._jobs("msg_http_held")
        self.assertEqual(len(job), 1)
        self.assertEqual(job.method_name, "_ahasend_event_deferred")
        self.assertEqual(job.channel, "root.ahasend")
        self.assertEqual(job.args[:2], [event, "msg_http_held"])
        # AhaSend delivers the same event again: still one job
        response = self._post(body, sign(body, webhook_id="msg_http_held"))
        self.assertEqual(response.status_code, 200)
        self.env.invalidate_all()
        self.assertEqual(len(self._jobs("msg_http_held")), 1)

    def test_webhook_suppression(self):
        body = json.dumps(
            {
                "type": "suppression.created",
                "data": {
                    "origin": "recipient",
                    "recipient": "unsubscribed@example.com",
                    "reason": "Unsubscribed",
                    "sending_domain": "example.com",
                },
            }
        ).encode()
        response = self._post(body, sign(body, webhook_id="msg_http_2"))
        self.assertEqual(response.status_code, 200)
        self.env.invalidate_all()
        self.assertTrue(
            self.env["mail.blacklist"].search(
                [("email", "=", "unsubscribed@example.com")]
            )
        )

    @mute_logger("odoo.addons.mail_ahasend.controllers.main")
    def test_webhook_bad_signature(self):
        body = json.dumps(payload("message.delivered")).encode()
        headers = sign(body)
        headers["webhook-signature"] = "v1,bm90LXZhbGlk"
        response = self._post(body, headers)
        self.assertEqual(response.status_code, 401)
        self.env.invalidate_all()
        self.assertNotEqual(self.tracking.state, "delivered")

    def test_webhook_while_turned_off(self):
        self.env["ir.config_parameter"].sudo().set_param("ahasend.enabled", False)
        body = json.dumps(payload("message.delivered")).encode()
        response = self._post(body, sign(body, webhook_id="msg_http_off"))
        self.assertEqual(response.status_code, 403)
        self.env.invalidate_all()
        self.assertNotEqual(self.tracking.state, "delivered")

    def test_webhook_invalid_json(self):
        body = b"not json"
        response = self._post(body, sign(body))
        self.assertEqual(response.status_code, 400)

    def test_webhook_unknown_database(self):
        body = b"{}"
        response = self.url_open(
            "/mail/tracking/ahasend/no-such-database",
            data=body,
            headers=sign(body),
        )
        self.assertEqual(response.status_code, 404)
