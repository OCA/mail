# Copyright 2026 AhaSend B.V.
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

from unittest.mock import patch

from lxml import etree

from odoo.exceptions import UserError
from odoo.tests import tagged

from odoo.addons.base.tests.common import BaseCommon

from ..models.ir_mail_server import SENDING_ENCRYPTION
from .common import ACCOUNT_ID, REQUEST, configure, json_response

DOMAIN = "mail.example.com"


class FakeAhaSend:
    """Answer the calls of the settings like the AhaSend Management API."""

    def __init__(self, **domain):
        self.domain = {"domain": DOMAIN, "dns_valid": True, "paused": False, **domain}
        self.domain_status = 200
        self.calls = []

    def __call__(self, method, url, **kwargs):
        path = url.split(f"/accounts/{ACCOUNT_ID}", 1)[1]
        self.calls.append((method, path, kwargs.get("json")))
        if path.startswith("/domains/"):
            if self.domain_status != 200:
                return json_response({"message": "error"}, self.domain_status)
            return json_response(self.domain)
        if method == "POST" and path == "/smtp-credentials":
            return json_response(
                {"id": "cred-1", "username": "smtp-user", "password": "smtp-password"},
                201,
            )
        if method == "DELETE":
            return json_response(None, 204)
        raise AssertionError(f"Unexpected call {method} {path}")


@tagged("post_install", "-at_install")
class TestAhaSendSettings(BaseCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        configure(cls.env)
        cls.icp = cls.env["ir.config_parameter"].sudo()

    def test_settings_are_in_the_emails_block(self):
        arch = self.env["res.config.settings"].get_view(view_type="form")["arch"]
        tree = etree.fromstring(arch)
        self.assertTrue(tree.xpath("//block[@id='emails']/setting[@id='mail_ahasend']"))
        # Sending has a box of its own, right after the AhaSend settings
        self.assertEqual(
            tree.xpath(
                "//setting[@id='mail_ahasend']/following-sibling::setting[1]/@id"
            ),
            ["mail_ahasend_sending"],
        )

    def test_odoo_url_defaults_to_base_url(self):
        base_url = self.icp.get_param("web.base.url")
        settings = self.env["res.config.settings"].create({})
        self.assertEqual(settings.mail_ahasend_base_url, base_url)
        self.assertEqual(
            settings._mail_ahasend_endpoint("/mail/test"),
            f"{base_url.rstrip('/')}/mail/test/{self.env.cr.dbname}",
        )
        # Saving the base URL as is keeps the parameter empty
        settings.execute()
        self.assertFalse(self.icp.get_param("ahasend.webhooks_base_url"))

    def test_odoo_url_is_stored_when_different(self):
        settings = self.env["res.config.settings"].create(
            {"mail_ahasend_base_url": "https://public.example.com"}
        )
        settings.execute()
        self.assertEqual(
            self.icp.get_param("ahasend.webhooks_base_url"),
            "https://public.example.com",
        )

    def test_odoo_url_is_public(self):
        settings = self.env["res.config.settings"].create({})
        settings.mail_ahasend_base_url = "http://localhost:8069"
        self.assertFalse(settings.mail_ahasend_url_is_public)
        settings.mail_ahasend_base_url = "https://odoo.example.com"
        self.assertTrue(settings.mail_ahasend_url_is_public)

    def test_odoo_url_is_hidden_when_inferred(self):
        settings_model = self.env["res.config.settings"]
        # A base URL that AhaSend cannot reach stays visible, with its warning
        self.icp.set_param("web.base.url", "http://localhost:8069")
        self.assertFalse(settings_model.create({}).mail_ahasend_url_is_inferred)
        self.icp.set_param("web.base.url", "https://odoo.example.com")
        self.assertTrue(settings_model.create({}).mail_ahasend_url_is_inferred)
        # Another address that AhaSend can reach needs no attention either
        self.icp.set_param("web.base.url", "http://localhost:8069")
        self.icp.set_param("ahasend.webhooks_base_url", "https://public.example.com")
        self.assertTrue(settings_model.create({}).mail_ahasend_url_is_inferred)
        self.icp.set_param("ahasend.webhooks_base_url", "http://public.example.com")
        self.assertFalse(settings_model.create({}).mail_ahasend_url_is_inferred)


@tagged("post_install", "-at_install")
class TestAhaSendSending(BaseCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        configure(cls.env, **{"ahasend.domain": DOMAIN})
        cls.icp = cls.env["ir.config_parameter"].sudo()
        cls.mail_servers = cls.env["ir.mail_server"]

    def _settings(self, **values):
        return self.env["res.config.settings"].create(values)

    def _connect(self, ahasend=None):
        ahasend = ahasend or FakeAhaSend()
        with patch(REQUEST, side_effect=ahasend):
            self._settings().action_ahasend_connect_sending()
        return ahasend

    def test_connect(self):
        ahasend = self._connect()
        self.assertEqual(
            ahasend.calls,
            [
                ("GET", f"/domains/{DOMAIN}", None),
                (
                    "POST",
                    "/smtp-credentials",
                    {
                        "name": f"Odoo ({self.env.cr.dbname})",
                        "scope": "scoped",
                        "domains": [DOMAIN],
                    },
                ),
            ],
        )
        server = self.mail_servers._ahasend_sending_server()
        self.assertRecordValues(
            server,
            [
                {
                    "name": "AhaSend",
                    "smtp_host": "send.ahasend.com",
                    "smtp_port": 587,
                    "smtp_encryption": SENDING_ENCRYPTION,
                    "smtp_user": "smtp-user",
                    "smtp_pass": "smtp-password",
                    "from_filter": DOMAIN,
                }
            ],
        )
        self.assertEqual(self.icp.get_param("ahasend.sending_credential_id"), "cred-1")
        self.assertEqual(self._settings()._mail_ahasend_connections(), ["sending"])

    def test_connect_needs_a_sending_domain(self):
        self.icp.set_param("ahasend.domain", False)
        with self.assertRaisesRegex(UserError, "sending domain first"):
            self._connect()
        self.assertFalse(self.mail_servers._ahasend_sending_server())

    def test_connect_refuses_a_domain_that_cannot_send(self):
        cases = [
            ("not verified", FakeAhaSend(dns_valid=False)),
            ("paused", FakeAhaSend(paused=True)),
        ]
        gone = FakeAhaSend()
        gone.domain_status = 404
        cases.append(("has no domain", gone))
        for message, ahasend in cases:
            with self.subTest(message=message):
                with self.assertRaisesRegex(UserError, message):
                    self._connect(ahasend)
                self.assertNotIn(
                    "POST", [call[0] for call in ahasend.calls], "No credential"
                )

    def test_connect_without_the_scope_to_read_domains(self):
        ahasend = FakeAhaSend()
        ahasend.domain_status = 403
        self._connect(ahasend)
        self.assertTrue(self.mail_servers._ahasend_sending_server())

    def test_connect_twice(self):
        self._connect()
        with self.assertRaisesRegex(UserError, "already connected"):
            self._connect()

    def test_domain_is_locked_while_connected(self):
        self._connect()
        with self.assertRaisesRegex(UserError, "Disconnect sending"):
            self._settings(mail_ahasend_domain="other.example.com").execute()

    def test_cannot_turn_off_while_connected(self):
        self._connect()
        with self.assertRaisesRegex(UserError, "Disconnect sending first"):
            self._settings(mail_ahasend_enabled=False).execute()

    def test_disconnect(self):
        self._connect()
        server = self.mail_servers._ahasend_sending_server()
        ahasend = FakeAhaSend()
        with patch(REQUEST, side_effect=ahasend):
            self._settings().action_ahasend_disconnect_sending()
        self.assertEqual(ahasend.calls, [("DELETE", "/smtp-credentials/cred-1", None)])
        self.assertFalse(server.exists())
        self.assertFalse(self.icp.get_param("ahasend.sending_credential_id"))
        self.assertFalse(self._settings()._mail_ahasend_connections())

    def test_archived_server_counts_as_not_connected(self):
        """Odoo's neutralization archives the mail servers of a copy."""
        self._connect()
        server = self.mail_servers._ahasend_sending_server()
        server.active = False
        self.assertFalse(self.mail_servers._ahasend_sending_server())
        self.assertEqual(
            self.mail_servers._ahasend_sending_server(archived=True), server
        )
