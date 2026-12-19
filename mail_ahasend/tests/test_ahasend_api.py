# Copyright 2026 AhaSend B.V.
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

import time
from unittest.mock import patch

from odoo.exceptions import AccessError, UserError
from odoo.tests import new_test_user, tagged

from odoo.addons.base.tests.common import BaseCommon

from ..models.ahasend_api import AhaSendError
from .common import ACCOUNT_ID, REQUEST, configure, json_response, sign

SECRET = "aha-whsec-test-secret"


@tagged("post_install", "-at_install")
class TestAhaSendApi(BaseCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        configure(cls.env)
        cls.api = cls.env["ahasend.api"]

    def _valid(self, headers, body, secret=SECRET, signature=None):
        return self.api._ahasend_signature_valid(
            secret,
            headers["webhook-id"],
            headers["webhook-timestamp"],
            signature or headers["webhook-signature"],
            body,
        )

    # Signature

    def test_valid_signature(self):
        body = b'{"type": "message.delivered"}'
        self.assertTrue(self._valid(sign(body, SECRET), body))

    def test_one_of_several_signatures(self):
        body = b"{}"
        headers = sign(body, SECRET)
        signature = "v1,bm90LXZhbGlk " + headers["webhook-signature"]
        self.assertTrue(self._valid(headers, body, signature=signature))

    def test_tampered_body(self):
        self.assertFalse(self._valid(sign(b'{"a": 1}', SECRET), b'{"a": 2}'))

    def test_old_timestamp(self):
        body = b"{}"
        headers = sign(body, SECRET, timestamp=time.time() - 3600)
        self.assertFalse(self._valid(headers, body))

    def test_wrong_secret(self):
        body = b"{}"
        self.assertFalse(self._valid(sign(body, "aha-whsec-other"), body))

    def test_no_secret(self):
        body = b"{}"
        self.assertFalse(self._valid(sign(body, SECRET), body, secret=False))

    # Management API

    def test_request(self):
        with patch(REQUEST, return_value=json_response({"data": []})) as request:
            result = self.api._ahasend_request("GET", "/suppressions")
        self.assertEqual(result, {"data": []})
        self.assertEqual(
            request.call_args.args[1],
            f"https://api.ahasend.com/v2/accounts/{ACCOUNT_ID}/suppressions",
        )
        self.assertEqual(
            request.call_args.kwargs["headers"]["Authorization"], "Bearer aha-sk-test"
        )

    def test_request_with_another_key(self):
        with patch(REQUEST, return_value=json_response({})) as request:
            self.api._ahasend_request("GET", "/messages", api_key="aha-sk-read")
        self.assertEqual(
            request.call_args.kwargs["headers"]["Authorization"], "Bearer aha-sk-read"
        )

    def test_request_error(self):
        answer = json_response({"message": "Server error"}, status=500)
        with (
            patch(REQUEST, return_value=answer),
            self.assertRaisesRegex(UserError, "AhaSend answered 500: Server error"),
        ):
            self.api._ahasend_request("GET", "/suppressions")

    def test_request_error_unauthorized(self):
        answer = json_response({"message": "Unauthorized"}, status=401)
        with (
            patch(REQUEST, return_value=answer),
            self.assertRaisesRegex(UserError, "does not accept the API key"),
        ):
            self.api._ahasend_request("GET", "/suppressions")

    def test_request_error_names_missing_scope(self):
        answer = json_response(
            {"message": "api key does not have sufficient permissions"}, status=403
        )
        with (
            patch(REQUEST, return_value=answer),
            self.assertRaisesRegex(
                UserError, "needs the webhooks:write:all permission"
            ),
        ):
            self.api._ahasend_request("POST", "/webhooks", json={})

    def test_request_error_ip_allow_list(self):
        answer = json_response(
            {"message": "Request rejected by the API key IP allow list"}, status=403
        )
        with (
            patch(REQUEST, return_value=answer),
            self.assertRaisesRegex(UserError, "IP allow list"),
        ):
            self.api._ahasend_request("GET", "/messages")

    def test_scope(self):
        for method, path, scope in (
            ("POST", "/webhooks", "webhooks:write:all"),
            ("DELETE", "/webhooks/wh-1", "webhooks:delete:all"),
            ("POST", "/routes", "routes:write:all"),
            ("POST", "/smtp-credentials", "smtp-credentials:write:all"),
            ("GET", "/messages", "messages:read:all"),
            ("GET", "/domains/example.com", "domains:read"),
            ("PUT", "/domains/example.com", "domains:write"),
            ("POST", "/suppressions", "suppressions:write"),
            ("DELETE", "/suppressions/a@example.com", "suppressions:delete"),
            ("POST", "/api-keys", "api-keys:write"),
            ("DELETE", "/api-keys/key-1", "api-keys:delete"),
            ("GET", "", "accounts:read"),
            ("GET", "/unknown", False),
        ):
            self.assertEqual(self.api._ahasend_scope(method, path), scope, path)

    def test_request_error_has_status(self):
        answer = json_response({"message": "Forbidden"}, status=403)
        with patch(REQUEST, return_value=answer), self.assertRaises(AhaSendError) as e:
            self.api._ahasend_request("GET", "")
        self.assertEqual(e.exception.status, 403)

    def test_delete(self):
        with patch(REQUEST, return_value=json_response(None)) as request:
            self.assertTrue(self.api._ahasend_delete("/webhooks/wh-1"))
        self.assertEqual(request.call_args.args[0], "DELETE")

    def test_delete_of_missing_object(self):
        answer = json_response({"message": "Not found"}, status=404)
        with patch(REQUEST, return_value=answer):
            self.assertFalse(self.api._ahasend_delete("/webhooks/wh-1"))

    def test_delete_without_scope(self):
        answer = json_response({"message": "Forbidden"}, status=403)
        with patch(REQUEST, return_value=answer), self.assertRaises(AhaSendError) as e:
            self.api._ahasend_delete("/webhooks/wh-1")
        self.assertEqual(e.exception.status, 403)
        self.assertIn("webhooks:delete:all", e.exception.args[0])
        self.assertIn(
            "delete the webhook in the AhaSend dashboard", e.exception.args[0]
        )

    def test_delete_error(self):
        answer = json_response({"message": "Server error"}, status=500)
        with patch(REQUEST, return_value=answer), self.assertRaises(AhaSendError):
            self.api._ahasend_delete("/webhooks/wh-1")

    def test_admin_only(self):
        self.api._ahasend_check_admin()
        admin = new_test_user(self.env, "ahasend-admin", groups="base.group_system")
        self.api.with_user(admin)._ahasend_check_admin()
        for login, groups in (
            ("ahasend-user", "base.group_user"),
            ("ahasend-portal", "base.group_portal"),
        ):
            user = new_test_user(self.env, login, groups=groups)
            with self.assertRaises(AccessError):
                self.api.with_user(user)._ahasend_check_admin()

    def test_request_without_settings(self):
        self.env["ir.config_parameter"].sudo().set_param("ahasend.api_key", "")
        with self.assertRaises(UserError):
            self.api._ahasend_request("GET", "/suppressions")

    def test_public_url(self):
        icp = self.env["ir.config_parameter"].sudo()
        icp.set_param("ahasend.webhooks_base_url", "https://odoo.example.com/")
        self.assertEqual(
            self.api._ahasend_public_url("/mail/test"),
            f"https://odoo.example.com/mail/test/{self.env.cr.dbname}",
        )
        icp.set_param("ahasend.webhooks_base_url", "http://localhost:8069")
        with self.assertRaises(UserError):
            self.api._ahasend_public_url("/mail/test")
