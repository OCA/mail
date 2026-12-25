# Copyright 2026 AhaSend B.V.
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

from unittest.mock import patch

from odoo.exceptions import UserError
from odoo.tests import TransactionCase

from .common import ACCOUNT_ID, REQUEST, json_response


class TestAhaSendSettings(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env["ir.mail_server"]._ahasend_servers().unlink()

    def _settings(self, **values):
        settings = self.env["res.config.settings"].create(
            {
                "mail_ahasend_account_id": ACCOUNT_ID,
                "mail_ahasend_api_key": "aha-sk-test",
                "mail_ahasend_domain": "example.com",
                **values,
            }
        )
        settings.execute()
        return self.env["res.config.settings"].create({})

    def _ahasend(self, dns_valid=True, paused=False, domain_status=200):
        def answer(method, url, **kwargs):
            if "/domains/" in url:
                return json_response(
                    {"dns_valid": dns_valid, "paused": paused}, status=domain_status
                )
            if method == "POST":
                return json_response(
                    {"id": "cred-1", "username": "user", "password": "secret"}
                )
            return json_response(None)

        return patch(REQUEST, side_effect=answer)

    def test_account_is_kept_on_a_mail_server(self):
        settings = self._settings()
        server = self.env["ir.mail_server"]._ahasend_settings_server()
        self.assertEqual(server.ahasend_account_id, ACCOUNT_ID)
        self.assertEqual(server.ahasend_api_key, "aha-sk-test")
        self.assertEqual(server.from_filter, "example.com")
        # Odoo sends through it once sending is connected
        self.assertFalse(server.active)
        self.assertEqual(settings.mail_ahasend_account_id, ACCOUNT_ID)
        # A change of the settings changes that mail server
        self._settings(mail_ahasend_api_key="aha-sk-new")
        self.assertEqual(server.ahasend_api_key, "aha-sk-new")
        self.assertEqual(len(self.env["ir.mail_server"]._ahasend_servers()), 1)

    def test_clearing_the_account_removes_its_mail_server(self):
        self._settings()
        self._settings(mail_ahasend_account_id=False)
        self.assertFalse(
            self.env["ir.mail_server"]
            .with_context(active_test=False)
            .search([("name", "=", "AhaSend")])
        )

    def test_connect_and_disconnect_sending(self):
        settings = self._settings()
        server = self.env["ir.mail_server"]._ahasend_settings_server()
        self.assertFalse(settings.mail_ahasend_url_is_public)
        # A domain that is not ready, or that AhaSend cannot tell about
        for problem in (
            {"dns_valid": False},
            {"paused": True},
            {"domain_status": 404},
            {"domain_status": 500},
        ):
            with self._ahasend(**problem), self.assertRaises(UserError):
                settings.action_ahasend_connect_sending()
        # A key that cannot read domains connects: AhaSend checks the domain
        with self._ahasend(domain_status=403):
            settings.action_ahasend_connect_sending()
        with self.assertRaises(UserError):
            settings.action_ahasend_connect_sending()
        self.assertTrue(server.active)
        self.assertEqual(server.smtp_user, "user")
        self.assertEqual(server.ahasend_credential_id, "cred-1")
        # The credential only sends from the domain, and AhaSend stays on
        with self.assertRaises(UserError):
            self._settings(mail_ahasend_domain="other.example")
        with self.assertRaises(UserError):
            self._settings(mail_ahasend_account_id=False)
        with self._ahasend():
            self.env["res.config.settings"].create(
                {}
            ).action_ahasend_disconnect_sending()
        self.assertFalse(server.active)
        self.assertFalse(server.ahasend_credential_id)
        with self.assertRaises(UserError):
            self._settings(mail_ahasend_domain=False).action_ahasend_connect_sending()
        # A mail server that is in use stays when the account is cleared
        server.active = True
        self._settings(mail_ahasend_account_id=False)
        self.assertTrue(server.exists())
        self.assertFalse(server.ahasend_api_key)
