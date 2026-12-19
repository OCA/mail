# Copyright 2026 AhaSend B.V.
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

import time
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import requests

from odoo.exceptions import UserError
from odoo.tests import TransactionCase
from odoo.tools import mute_logger

from ..controllers.main import ahasend_dispatch
from ..models.ir_mail_server import AhaSendError
from .common import ACCOUNT_ID, REQUEST, ahasend_server, json_response, sign

MAIN = "odoo.addons.mail_ahasend.controllers.main"


class TestAhaSendMailServer(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.server = ahasend_server(cls.env)

    def test_request_uses_the_account_of_the_server(self):
        other = ahasend_server(
            self.env, ahasend_account_id="other", ahasend_api_key="aha-sk-other"
        )
        with patch(REQUEST, return_value=json_response({"ok": 1})) as request:
            self.assertEqual(self.server._ahasend_request("GET", "/x"), {"ok": 1})
            other._ahasend_request("GET", "/x")
        first, second = request.call_args_list
        self.assertIn(f"/v2/accounts/{ACCOUNT_ID}/x", first.args[1])
        self.assertEqual(first.kwargs["headers"]["Authorization"], "Bearer aha-sk-test")
        self.assertIn("/v2/accounts/other/x", second.args[1])
        self.assertEqual(
            second.kwargs["headers"]["Authorization"], "Bearer aha-sk-other"
        )

    def test_request_error(self):
        answer = json_response({"message": "no such domain"}, status=404)
        with patch(REQUEST, return_value=answer), self.assertRaises(AhaSendError) as e:
            self.server._ahasend_request("GET", "/domains/x")
        self.assertEqual(e.exception.status, 404)
        self.server.ahasend_api_key = False
        with self.assertRaises(UserError):
            self.server._ahasend_request("GET", "/x")

    def test_error_messages(self):
        message = self.server._ahasend_error_message
        self.assertIn("API key", message("GET", "/", 401, ""))
        self.assertIn("allow list", message("GET", "/", 403, "IP allow list"))
        self.assertIn("webhooks:write:all", message("PUT", "/webhooks/1", 403, ""))
        self.assertIn(
            "suppressions:delete", message("DELETE", "/suppressions", 403, "")
        )
        self.assertIn("domains:read", message("GET", "/domains/x", 403, ""))
        self.assertIn("accounts:read", message("GET", "", 403, ""))
        self.assertIn("(nope)", message("GET", "/other", 403, "nope"))
        self.assertIn("500", message("GET", "/", 500, "boom"))

    @mute_logger("odoo.addons.mail_ahasend.models.ir_mail_server")
    def test_unreadable_answers(self):
        with patch(REQUEST, side_effect=requests.ConnectionError("down")):
            with self.assertRaises(UserError):
                self.server._ahasend_request("GET", "/x")
        page = json_response(None, status=502)
        page.content, page.text = b"<html>", "<html>"
        page.json.side_effect = ValueError
        with patch(REQUEST, return_value=page), self.assertRaises(AhaSendError):
            self.server._ahasend_request("GET", "/x")
        with patch(REQUEST, return_value=json_response([1])):
            with self.assertRaises(UserError):
                self.server._ahasend_request("GET", "/x")
        # Refused deletes say how to go on; a missing domain is no error
        with patch(REQUEST, return_value=json_response({}, status=403)):
            with self.assertRaisesRegex(AhaSendError, "the webhook"):
                self.server._ahasend_delete("/webhooks/1")
        with patch(REQUEST, return_value=json_response({}, status=404)):
            self.assertFalse(self.server._ahasend_domain_get("x.example"))

    def test_server_for_sender(self):
        other = ahasend_server(self.env, from_filter="other.example")
        find = self.env["ir.mail_server"]._ahasend_server_for
        self.assertEqual(find("Me <me@other.example>"), other)
        self.assertEqual(find("me@example.com"), self.server)
        self.assertEqual(find("me@elsewhere.example"), self.server)

    def test_credential(self):
        created = {"id": "cred-1", "username": "user", "password": "secret"}
        with patch(REQUEST, return_value=json_response(created)) as request:
            self.server.action_ahasend_create_credential()
        self.assertEqual(request.call_args.kwargs["json"]["domains"], ["example.com"])
        self.assertEqual(self.server.smtp_user, "user")
        self.assertEqual(self.server.smtp_pass, "secret")
        self.assertEqual(self.server.ahasend_credential_id, "cred-1")
        with self.assertRaises(UserError):
            self.server.action_ahasend_create_credential()
        with self.assertRaises(UserError):
            self.server.unlink()
        # Another error than "gone" stops the delete
        with patch(REQUEST, return_value=json_response({}, status=500)):
            with self.assertRaises(AhaSendError):
                self.server.action_ahasend_delete_credential()
            with self.assertRaises(AhaSendError):
                self.server._ahasend_domain_get("example.com")
        # A credential that is gone in AhaSend counts as deleted
        with patch(REQUEST, return_value=json_response({}, status=404)):
            self.server.action_ahasend_delete_credential()
        self.assertFalse(self.server.ahasend_credential_id)
        self.assertFalse(self.server.smtp_pass)
        # Without a FROM filter the credential sends from all domains
        self.server.from_filter = False
        with patch(REQUEST, return_value=json_response(created)) as request:
            self.server.action_ahasend_create_credential()
        self.assertEqual(request.call_args.kwargs["json"]["scope"], "global")

    def test_servers_without_an_account(self):
        plain = self.env["ir.mail_server"].create(
            {"name": "Plain", "smtp_host": "smtp.example.com"}
        )
        plain.from_filter = "example.org"
        self.assertNotIn(plain, plain._ahasend_servers())
        plain._ahasend_servers().write({"ahasend_account_id": False})
        with self.assertRaises(UserError):
            plain._ahasend_settings_server(raise_if_missing=True)
        self.env["ir.config_parameter"].set_param("web.base.url", "http://localhost")
        with self.assertRaises(UserError):
            plain._ahasend_public_url("/x")

    def test_signature(self):
        valid = self.server._ahasend_signature_valid
        body = b'{"type": "message.delivered"}'

        def check(headers, secret="s3cret"):
            return valid(
                secret,
                headers["webhook-id"],
                headers["webhook-timestamp"],
                headers["webhook-signature"],
                body,
            )

        self.assertTrue(check(sign(body, "s3cret")))
        self.assertFalse(check(sign(body, "another")))
        self.assertFalse(check(sign(body, "s3cret", timestamp=time.time() - 3600)))
        self.assertFalse(check(sign(body, "s3cret"), secret=False))

    def _dispatch(self, body, headers, server_id, db=None):
        """Call ahasend_dispatch as a route of another AhaSend module does."""
        dbname = self.env.cr.dbname
        request = MagicMock()
        request.db = dbname
        request.env.side_effect = lambda user: self.env(user=user)
        request.httprequest.get_data.return_value = body
        request.httprequest.headers = headers
        request.make_response.side_effect = lambda text, headers, status: (
            SimpleNamespace(status_code=status)
        )
        handler = MagicMock()
        with patch(f"{MAIN}.request", request):
            response = ahasend_dispatch(
                db or dbname,
                lambda env: (
                    (server := env["ir.mail_server"].browse(server_id).exists()),
                    server.ahasend_api_key,
                ),
                handler,
            )
        return response.status_code, handler

    def test_dispatch(self):
        # Any secret field of the server signs: the API key stands in here
        body = b'{"type": "message.delivered"}'
        status, handler = self._dispatch(
            body, sign(body, "aha-sk-test"), self.server.id
        )
        self.assertEqual(status, 200)
        server, payload, delivery_id = handler.call_args.args
        self.assertEqual(server, self.server)
        self.assertEqual(payload, {"type": "message.delivered"})
        self.assertEqual(delivery_id, "msg_test_1")
        with self.assertLogs(MAIN, level="WARNING"):
            status, handler = self._dispatch(
                body, sign(body, "another"), self.server.id
            )
        self.assertEqual(status, 401)
        handler.assert_not_called()
        status, handler = self._dispatch(body, sign(body, "aha-sk-test"), 0)
        self.assertEqual(status, 404)
        for bad in (b"{", b"[1]"):
            status, handler = self._dispatch(
                bad, sign(bad, "aha-sk-test"), self.server.id
            )
            self.assertEqual(status, 400)
        status, handler = self._dispatch(
            body, sign(body, "aha-sk-test"), self.server.id, db="another"
        )
        self.assertEqual(status, 404)
        self.assertFalse(
            self.server._ahasend_signature_valid("s", "id", "soon", "v1,x", body)
        )
