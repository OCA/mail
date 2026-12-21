# Copyright 2025 Komit
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

import json
from unittest.mock import MagicMock, patch

import requests

from odoo import Command
from odoo.exceptions import UserError, ValidationError
from odoo.tests.common import new_test_user, tagged
from odoo.tools import mute_logger

from odoo.addons.base.models.ir_mail_server import MailDeliveryException
from odoo.addons.mail_gateway.tests.common import MailGatewayTestCase


@tagged("-at_install", "post_install")
class TestMailWhatsAppCoverage(MailGatewayTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.gateway = cls.env["mail.gateway"].create(
            {
                "name": "gateway",
                "gateway_type": "whatsapp",
                "token": "token",
                "whatsapp_security_key": "key",
                "whatsapp_account_id": "123456",
                "whatsapp_from_phone": "111",
                "webhook_secret": "MY-SECRET",
                "member_ids": [(4, cls.env.user.id)],
            }
        )
        cls.partner = cls.env["res.partner"].create(
            {"name": "Ada Lovelace", "phone": "+34900111222"}
        )

    def _create_template(self, **kwargs):
        vals = {
            "name": "Template",
            "category": "utility",
            "language": "es",
            "body": "Body",
            "gateway_id": self.gateway.id,
            "state": "approved",
            "is_supported": True,
        }
        vals.update(kwargs)
        return self.env["mail.whatsapp.template"].create(vals)

    # ------------------------------------------------------------------
    # Template constraints
    # ------------------------------------------------------------------
    def test_check_buttons_max_total(self):
        tmpl = self._create_template()
        with self.assertRaisesRegex(ValidationError, "maximum of 10 buttons"):
            tmpl.write(
                {
                    "button_ids": [
                        Command.create({"name": f"B{i}", "button_type": "quick_reply"})
                        for i in range(11)
                    ]
                }
            )

    def test_check_buttons_max_url(self):
        tmpl = self._create_template()
        with self.assertRaisesRegex(ValidationError, "maximum of 2 URL buttons"):
            tmpl.write(
                {
                    "button_ids": [
                        Command.create(
                            {
                                "name": f"U{i}",
                                "button_type": "url",
                                "website_url": "https://example.com",
                            }
                        )
                        for i in range(3)
                    ]
                }
            )

    def test_check_buttons_max_phone(self):
        tmpl = self._create_template()
        with self.assertRaisesRegex(ValidationError, "maximum of 1 Call Number"):
            tmpl.write(
                {
                    "button_ids": [
                        Command.create(
                            {
                                "name": f"P{i}",
                                "button_type": "phone_number",
                                "call_number": "+34600000000",
                            }
                        )
                        for i in range(2)
                    ]
                }
            )

    def test_check_variables_two_headers(self):
        with self.assertRaisesRegex(
            ValidationError, "exactly 1 variable in the header"
        ):
            self._create_template(
                header="{{1}} {{2}}",
                variable_ids=[
                    Command.create(
                        {"name": "{{1}}", "line_type": "header", "field_name": "name"}
                    ),
                    Command.create(
                        {"name": "{{2}}", "line_type": "header", "field_name": "phone"}
                    ),
                ],
            )

    def test_check_variables_header_index(self):
        with self.assertRaisesRegex(ValidationError, r"header should be used as"):
            self._create_template(
                header="{{2}}",
                variable_ids=[
                    Command.create(
                        {"name": "{{2}}", "line_type": "header", "field_name": "name"}
                    ),
                ],
            )

    def test_check_variables_body_gap(self):
        with self.assertRaisesRegex(ValidationError, "should start at 1"):
            self._create_template(
                body="{{1}} {{3}}",
                variable_ids=[
                    Command.create(
                        {"name": "{{1}}", "line_type": "body", "field_name": "name"}
                    ),
                    Command.create(
                        {"name": "{{3}}", "line_type": "body", "field_name": "phone"}
                    ),
                ],
            )

    def test_variable_check_name_invalid(self):
        tmpl = self._create_template()
        with self.assertRaisesRegex(ValidationError, "format"):
            self.env["mail.whatsapp.template.variable"].create(
                {
                    "name": "not-a-var",
                    "line_type": "body",
                    "template_id": tmpl.id,
                    "field_name": "name",
                }
            )

    def test_variable_check_field_name_missing(self):
        tmpl = self._create_template()
        with self.assertRaisesRegex(ValidationError, "associated with a field"):
            self.env["mail.whatsapp.template.variable"].create(
                {
                    "name": "{{1}}",
                    "line_type": "body",
                    "template_id": tmpl.id,
                    "field_name": False,
                }
            )

    def test_variable_check_field_name_invalid_path(self):
        tmpl = self._create_template()
        with self.assertRaisesRegex(ValidationError, "valid field path"):
            self.env["mail.whatsapp.template.variable"].create(
                {
                    "name": "{{1}}",
                    "line_type": "body",
                    "template_id": tmpl.id,
                    "field_name": "not_a_real_field",
                }
            )

    # ------------------------------------------------------------------
    # Button constraints
    # ------------------------------------------------------------------
    def test_button_invalid_url(self):
        tmpl = self._create_template()
        with self.assertRaisesRegex(ValidationError, "valid URL"):
            self.env["mail.whatsapp.template.button"].create(
                {
                    "name": "Web",
                    "button_type": "url",
                    "website_url": "not-a-url",
                    "template_id": tmpl.id,
                }
            )

    def test_button_check_variable_ids(self):
        tmpl = self._create_template()
        static_button = self.env["mail.whatsapp.template.button"].create(
            {
                "name": "Static",
                "button_type": "url",
                "url_type": "static",
                "website_url": "https://example.com",
                "template_id": tmpl.id,
            }
        )
        # A dynamic url auto-creates its placeholder variable
        dynamic_button = self.env["mail.whatsapp.template.button"].create(
            {
                "name": "{{1}}",
                "button_type": "url",
                "url_type": "dynamic",
                "website_url": "https://example.com/",
                "template_id": tmpl.id,
            }
        )
        self.assertTrue(dynamic_button.variable_ids)
        dynamic_button.check_variable_ids()
        # A static url with a placeholder variable is invalid
        static_button.variable_ids = [
            Command.create(
                {
                    "name": "{{1}}",
                    "line_type": "button",
                    "template_id": tmpl.id,
                    "field_name": "name",
                }
            )
        ]
        with self.assertRaises(ValidationError):
            static_button.check_variable_ids()

    # ------------------------------------------------------------------
    # Export / import component building
    # ------------------------------------------------------------------
    def test_prepare_components_to_export(self):
        tmpl = self._create_template(
            header="Hello {{1}}",
            footer="Bye",
            body="Body {{1}}",
            variable_ids=[
                Command.create(
                    {"name": "{{1}}", "line_type": "header", "field_name": "name"}
                ),
                Command.create(
                    {"name": "{{1}}", "line_type": "body", "field_name": "name"}
                ),
            ],
        )
        self.env["mail.whatsapp.template.button"].create(
            {
                "name": "{{1}}",
                "button_type": "url",
                "url_type": "dynamic",
                "website_url": "https://example.com/",
                "template_id": tmpl.id,
            }
        )
        self.env["mail.whatsapp.template.button"].create(
            {
                "name": "Call",
                "button_type": "phone_number",
                "call_number": "+34600000000",
                "template_id": tmpl.id,
            }
        )
        components = tmpl._prepare_components_to_export()
        types = {c["type"] for c in components}
        self.assertEqual(types, {"BODY", "HEADER", "FOOTER", "BUTTONS"})
        buttons = next(c for c in components if c["type"] == "BUTTONS")["buttons"]
        button_types = {b["type"] for b in buttons}
        self.assertEqual(button_types, {"URL", "PHONE_NUMBER"})

    def test_prepare_values_to_import_button_update_and_unsupported(self):
        tmpl = self._create_template(template_uid="999")
        existing = self.env["mail.whatsapp.template.button"].create(
            {
                "name": "Existing",
                "button_type": "quick_reply",
                "template_id": tmpl.id,
            }
        )
        json_data = {
            "name": "imported_tmpl",
            "category": "MARKETING",
            "language": "es",
            "status": "APPROVED",
            "id": "999",
            "components": [
                {"type": "BODY", "text": "Body"},
                {
                    "type": "BUTTONS",
                    "buttons": [{"type": "QUICK_REPLY", "text": "Existing"}],
                },
                {"type": "CAROUSEL"},  # unsupported -> is_supported False
            ],
        }
        vals = tmpl._prepare_values_to_import(self.gateway, json_data)
        self.assertFalse(vals["is_supported"])
        # button update command referencing the existing button
        button_cmds = vals["button_ids"]
        self.assertTrue(
            any(
                cmd[0] == Command.UPDATE and cmd[1] == existing.id
                for cmd in button_cmds
            )
        )

    def test_button_export_template_http_error(self):
        tmpl = self._create_template()

        def _bad_response(*args, **kwargs):
            response = requests.Response()
            response.status_code = 400
            response._content = b'{"error": "bad"}'
            response.url = args[0] if args else ""
            return response

        with patch.object(requests, "post", _bad_response):
            with self.assertRaises(UserError):
                tmpl.button_export_template()

        # a non-HTTP error is also wrapped into a UserError
        def _raise(*args, **kwargs):
            raise ValueError("boom")

        with patch.object(requests, "post", _raise):
            with self.assertRaises(UserError):
                tmpl.button_export_template()

    def test_sync_template_error(self):
        tmpl = self._create_template(template_uid="123")

        def _raise(*args, **kwargs):
            raise ValueError("boom")

        with patch.object(requests, "get", _raise):
            with self.assertRaises(UserError):
                tmpl.button_sync_template()

    def test_import_template_request_error(self):
        self.gateway.whatsapp_account_id = "123456"

        def _raise(*args, **kwargs):
            raise ValueError("network down")

        with patch.object(requests, "get", _raise):
            with self.assertRaises(UserError):
                self.gateway.button_import_whatsapp_template()

    def test_button_dynamic_placeholder_name(self):
        tmpl = self._create_template()
        button = self.env["mail.whatsapp.template.button"].create(
            {
                "name": "{{2}}",
                "button_type": "url",
                "url_type": "dynamic",
                "website_url": "https://example.com/",
                "template_id": tmpl.id,
            }
        )
        # the auto-generated placeholder is not named {{1}}
        with self.assertRaisesRegex(ValidationError, r"can only be"):
            button.check_variable_ids()

    # ------------------------------------------------------------------
    # Rendering / value extraction
    # ------------------------------------------------------------------
    def test_render_body_message_default_res_ids(self):
        tmpl = self._create_template(
            header="Hi {{1}}",
            body="Name {{1}}",
            variable_ids=[
                Command.create(
                    {"name": "{{1}}", "line_type": "header", "field_name": "name"}
                ),
                Command.create(
                    {"name": "{{1}}", "line_type": "body", "field_name": "name"}
                ),
            ],
        )
        rendered = tmpl.with_context(
            default_res_ids=[self.partner.id]
        ).render_body_message()
        self.assertIn(self.partner.name, rendered)

    def test_extract_value_from_field_path_variants(self):
        parent = self.env["res.partner"].create({"name": "Parent Co"})
        self.partner.parent_id = parent
        tmpl = self._create_template(
            body="{{1}}",
            variable_ids=[
                Command.create(
                    {"name": "{{1}}", "line_type": "body", "field_name": "parent_id"}
                ),
            ],
        )
        var = tmpl.variable_ids
        # relational field -> display name of the related record
        self.assertEqual(
            var._get_variables_value(self.partner), {"body-{{1}}": "Parent Co"}
        )
        # chained path -> last model + last field name
        var.field_name = "parent_id.name"
        self.assertEqual(var._extract_value_from_field_path(self.partner), "Parent Co")
        # selection field -> exported label
        var.field_name = "type"
        self.assertTrue(var._extract_value_from_field_path(self.partner))

    def test_variable_display_name_and_onchange(self):
        tmpl = self._create_template()
        Variable = self.env["mail.whatsapp.template.variable"]
        # display name: header variant vs body variant
        header_var = Variable.new(
            {"name": "{{1}}", "line_type": "header", "template_id": tmpl.id}
        )
        body_var = Variable.new(
            {"name": "{{1}}", "line_type": "body", "template_id": tmpl.id}
        )
        self.assertTrue(header_var.display_name)
        self.assertIn("{{1}}", body_var.display_name)
        # onchange resets the field on an in-memory record (no constraint flush)
        onchange_var = Variable.new(
            {
                "name": "{{1}}",
                "line_type": "body",
                "template_id": tmpl.id,
                "field_name": "name",
            }
        )
        onchange_var._onchange_model_id()
        self.assertFalse(onchange_var.field_name)

    def test_button_back2draft(self):
        tmpl = self._create_template()
        tmpl.button_back2draft()
        self.assertEqual(tmpl.state, "draft")

    # ------------------------------------------------------------------
    # discuss.channel avatar
    # ------------------------------------------------------------------
    def test_generate_avatar_gateway_whatsapp(self):
        channel = self.partner._whatsapp_get_channel("phone", self.gateway)
        avatar = channel._generate_avatar_gateway()
        self.assertIn("<svg", avatar)

    def test_generate_avatar_gateway_non_whatsapp(self):
        # A non-whatsapp gateway channel falls back to super() (returns False)
        other_gateway = self.env["mail.gateway"].create(
            {
                "name": "abstract gateway",
                "gateway_type": "abstract",
                "token": "abs-token",
                "webhook_secret": "ABS-SECRET",
            }
        )
        channel = self.env["discuss.channel"].create(
            {
                "name": "abstract channel",
                "gateway_id": other_gateway.id,
                "channel_type": "gateway",
            }
        )
        self.assertFalse(channel._generate_avatar_gateway())

    # ------------------------------------------------------------------
    # Inbound status updates
    # ------------------------------------------------------------------
    def test_receive_update_status_failed(self):
        service = self.env["mail.gateway.whatsapp"]
        channel = self.partner._whatsapp_get_channel("phone", self.gateway)
        token = channel.gateway_channel_token
        message = channel.with_context(no_gateway_notification=True).message_post(
            body="hi", message_type="comment", subtype_xmlid="mail.mt_comment"
        )
        notification = self.env["mail.notification"].create(
            {
                "mail_message_id": message.id,
                "notification_type": "gateway",
                "gateway_channel_id": channel.id,
                "gateway_message_id": "wamid.TEST",
                "res_partner_id": self.partner.id,
            }
        )
        update = {
            "entry": [
                {
                    "changes": [
                        {
                            "field": "messages",
                            "value": {
                                "statuses": [
                                    # delivered status, overridden by the failure
                                    {
                                        "recipient_id": token,
                                        "id": "wamid.TEST",
                                        "status": "delivered",
                                    },
                                    # unknown recipient -> no channel, skipped
                                    {
                                        "recipient_id": "0000",
                                        "id": "wamid.TEST",
                                        "status": "failed",
                                    },
                                    # failed status without a matching notification
                                    {
                                        "recipient_id": token,
                                        "id": "wamid.UNKNOWN",
                                        "status": "failed",
                                    },
                                    # failed status updating our notification
                                    {
                                        "recipient_id": token,
                                        "id": "wamid.TEST",
                                        "status": "failed",
                                        "errors": [
                                            {
                                                "code": 131,
                                                "error_data": {"details": "Boom"},
                                            }
                                        ],
                                    },
                                ]
                            },
                        }
                    ]
                }
            ]
        }
        service._receive_update(self.gateway, update)
        self.assertEqual(notification.notification_status, "exception")
        self.assertIn("Boom", notification.failure_reason)

    def test_receive_update_status_delivery(self):
        service = self.env["mail.gateway.whatsapp"]
        channel = self.partner._whatsapp_get_channel("phone", self.gateway)
        token = channel.gateway_channel_token
        channel_message = channel.with_context(
            no_gateway_notification=True
        ).message_post(
            body="hi", message_type="comment", subtype_xmlid="mail.mt_comment"
        )
        document_message = self.partner.message_post(
            body="hi", message_type="comment", subtype_xmlid="mail.mt_comment"
        )
        notifications = self.env["mail.notification"]
        # The channel and the document notifications share the same wamid
        for message in channel_message | document_message:
            notifications |= self.env["mail.notification"].create(
                {
                    "mail_message_id": message.id,
                    "notification_type": "gateway",
                    "notification_status": "sent",
                    "gateway_channel_id": channel.id,
                    "gateway_message_id": "wamid.TEST",
                    "res_partner_id": self.partner.id,
                }
            )

        def receive(status):
            service._receive_update(
                self.gateway,
                {
                    "entry": [
                        {
                            "changes": [
                                {
                                    "field": "messages",
                                    "value": {
                                        "statuses": [
                                            {
                                                "recipient_id": token,
                                                "id": "wamid.TEST",
                                                "status": status,
                                            }
                                        ]
                                    },
                                }
                            ]
                        }
                    ]
                },
            )

        receive("sent")
        self.assertEqual(set(notifications.mapped("whatsapp_status")), {"sent"})
        receive("delivered")
        self.assertEqual(set(notifications.mapped("whatsapp_status")), {"delivered"})
        receive("read")
        self.assertEqual(set(notifications.mapped("whatsapp_status")), {"read"})
        # Webhooks may arrive out of order: a late status doesn't go back
        receive("delivered")
        self.assertEqual(set(notifications.mapped("whatsapp_status")), {"read"})
        # Unknown statuses are ignored
        receive("deleted")
        self.assertEqual(set(notifications.mapped("whatsapp_status")), {"read"})
        self.assertEqual(set(notifications.mapped("notification_status")), {"sent"})

    def test_receive_update_status_bsuid(self):
        # Statuses of messages sent to a BSUID only carry recipient_user_id
        service = self.env["mail.gateway.whatsapp"]
        bsuid = "GB.13491208655302741918"
        channel = self.env["discuss.channel"].create(
            {
                "name": "bsuid",
                "gateway_id": self.gateway.id,
                "gateway_channel_token": bsuid,
                "channel_type": "gateway",
            }
        )
        message = channel.with_context(no_gateway_notification=True).message_post(
            body="hi", message_type="comment", subtype_xmlid="mail.mt_comment"
        )
        notification = self.env["mail.notification"].create(
            {
                "mail_message_id": message.id,
                "notification_type": "gateway",
                "notification_status": "sent",
                "gateway_channel_id": channel.id,
                "gateway_message_id": "wamid.BSUID",
                "res_partner_id": self.partner.id,
            }
        )
        service._receive_update(
            self.gateway,
            {
                "entry": [
                    {
                        "changes": [
                            {
                                "field": "messages",
                                "value": {
                                    "statuses": [
                                        {
                                            "recipient_user_id": bsuid,
                                            "id": "wamid.BSUID",
                                            "status": "delivered",
                                        },
                                        # no recipient at all: ignored
                                        {"id": "wamid.BSUID", "status": "read"},
                                    ]
                                },
                            }
                        ]
                    }
                ]
            },
        )
        self.assertEqual(notification.whatsapp_status, "delivered")

    def test_receive_update_message_without_sender(self):
        # A message with neither a phone number nor a BSUID is ignored
        service = self.env["mail.gateway.whatsapp"]
        domain = [("gateway_id", "=", self.gateway.id)]
        channels = self.env["discuss.channel"].search(domain)
        service._receive_update(
            self.gateway,
            {
                "entry": [
                    {
                        "changes": [
                            {
                                "field": "messages",
                                "value": {
                                    "messages": [
                                        {
                                            "id": "wamid.NOSENDER",
                                            "timestamp": "1234",
                                            "text": {"body": "MESSAGE_BODY"},
                                            "type": "text",
                                        }
                                    ]
                                },
                            }
                        ]
                    }
                ]
            },
        )
        self.assertEqual(self.env["discuss.channel"].search(domain), channels)

    def test_receive_update_image_and_location(self):
        service = self.env["mail.gateway.whatsapp"]
        token = self.partner.phone.replace("+", "").replace(" ", "")

        def fake_get(url, *args, **kwargs):
            response = requests.Response()
            response.status_code = 200
            if "cdn" in url:
                response._content = b"IMAGEBYTES"
            else:
                response._content = json.dumps(
                    {"url": "https://cdn.example.com/img", "mime_type": "image/png"}
                ).encode()
            return response

        value = {
            "messaging_product": "whatsapp",
            "contacts": [{"wa_id": token, "profile": {"name": "Ada"}}],
            "messages": [
                {
                    "from": token,
                    "id": "wamid.IMG",
                    "timestamp": "1700000000",
                    "type": "image",
                    "image": {"id": "IMG_ID", "caption": "Nice pic"},
                },
                {
                    "from": token,
                    "id": "wamid.LOC",
                    "timestamp": "1700000001",
                    "type": "location",
                    "location": {"latitude": "1.23", "longitude": "4.56"},
                },
            ],
        }
        update = {"entry": [{"changes": [{"field": "messages", "value": value}]}]}
        # The controller processes inbound updates with ``no_gateway_notification``
        # so incoming messages are not echoed back to the Meta API.
        gateway = self.gateway.with_context(no_gateway_notification=True)
        with patch.object(requests, "get", fake_get):
            service._receive_update(gateway, update)
        channel = self.env["discuss.channel"].search(
            [("gateway_id", "=", self.gateway.id)]
        )
        self.assertTrue(channel.message_ids)
        self.assertTrue(channel.message_ids.attachment_ids)

    def test_receive_update_ignores_other_fields(self):
        service = self.env["mail.gateway.whatsapp"]
        token = self.partner.phone.replace("+", "")
        value = {
            "messages": [
                {
                    "from": token,
                    "id": "wamid.OTHER",
                    "timestamp": "1700000000",
                    "text": {"body": "ignored"},
                }
            ]
        }
        update = {"entry": [{"changes": [{"field": "account_update", "value": value}]}]}
        service._receive_update(self.gateway, update)
        self.assertFalse(
            self.env["discuss.channel"].search([("gateway_id", "=", self.gateway.id)])
        )

    def test_send_payload_document(self):
        service = self.env["mail.gateway.whatsapp"]
        channel = self.partner._whatsapp_get_channel("phone", self.gateway)
        payload = service._send_payload(
            channel,
            media_id="MEDIA_ID",
            media_type="document",
            media_name="invoice.pdf",
        )
        self.assertEqual(payload["type"], "document")
        self.assertEqual(
            payload["document"], {"id": "MEDIA_ID", "filename": "invoice.pdf"}
        )
        payload = service._send_payload(
            channel, media_id="MEDIA_ID", media_type="image"
        )
        self.assertEqual(payload["image"], {"id": "MEDIA_ID"})

    # ------------------------------------------------------------------
    # mail.thread helpers
    # ------------------------------------------------------------------
    def test_get_whatsapp_channel_vals(self):
        Partner = self.env["res.partner"]
        vals = Partner._get_whatsapp_channel_vals("3412345", self.gateway, self.partner)
        self.assertEqual(vals["gateway_channel_token"], "3412345")
        self.assertEqual(vals["partner_id"], self.partner.id)
        vals_no_partner = Partner._get_whatsapp_channel_vals(
            "3412345", self.gateway, Partner.browse()
        )
        self.assertNotIn("partner_id", vals_no_partner)

    def test_whatsapp_get_channel_creates_gateway_channel(self):
        channel = self.partner._whatsapp_get_channel("phone", self.gateway)
        self.assertTrue(channel)
        gateway_channel = self.env["res.partner.gateway.channel"].search(
            [
                ("partner_id", "=", self.partner.id),
                ("gateway_id", "=", self.gateway.id),
            ]
        )
        self.assertTrue(gateway_channel)
        # a second call reuses the existing gateway channel
        self.partner._whatsapp_get_channel("phone", self.gateway)
        self.assertEqual(
            self.env["res.partner.gateway.channel"].search_count(
                [
                    ("partner_id", "=", self.partner.id),
                    ("gateway_id", "=", self.gateway.id),
                ]
            ),
            1,
        )

    def test_whatsapp_get_partner_without_partner_field(self):
        self.assertIsNone(self.env["mail.blacklist"]._whatsapp_get_partner())

    def test_whatsapp_get_channel_no_phone(self):
        partner = self.env["res.partner"].create({"name": "No Phone"})
        with self.assertRaisesRegex(UserError, "Phone cannot be sanitized"):
            partner._whatsapp_get_channel("phone", self.gateway)

    # ------------------------------------------------------------------
    # ir.actions.server
    # ------------------------------------------------------------------
    def test_server_action_model_coherency(self):
        with self.assertRaisesRegex(ValidationError, "non transient mail.thread"):
            self.env["ir.actions.server"].create(
                {
                    "name": "WA transient",
                    "model_id": self.env["ir.model"]._get_id("res.users.settings"),
                    "state": "whatsapp",
                    "whatsapp_gateway_id": self.gateway.id,
                }
            )

    def test_server_action_run_whatsapp(self):
        tmpl = self._create_template(
            model_id=self.env["ir.model"]._get_id("res.partner"),
        )
        action = self.env["ir.actions.server"].create(
            {
                "name": "WA action",
                "model_id": self.env["ir.model"]._get_id("res.partner"),
                "state": "whatsapp",
                "whatsapp_gateway_id": self.gateway.id,
                "whatsapp_partner": "{{ object.id }}",
                "whatsapp_template_id": tmpl.id,
            }
        )
        self.assertTrue(action.available_model_ids)
        service_cls = type(self.env["mail.gateway.whatsapp"])
        with patch.object(service_cls, "_send", return_value=None):
            action.with_context(
                active_model="res.partner",
                active_ids=self.partner.ids,
                active_id=self.partner.id,
            ).run()
        channel = self.env["discuss.channel"].search(
            [("gateway_id", "=", self.gateway.id)]
        )
        self.assertTrue(channel)

    def test_server_action_run_whatsapp_as_gateway_user(self):
        # mail.gateway is only readable by administrators
        gateway_user = new_test_user(
            self.env,
            login="wa_server_action_user",
            groups="base.group_user,base.group_partner_manager,"
            "mail_gateway.gateway_user",
        )
        tmpl = self._create_template(
            model_id=self.env["ir.model"]._get_id("res.partner"),
        )
        action = self.env["ir.actions.server"].create(
            {
                "name": "WA action",
                "model_id": self.env["ir.model"]._get_id("res.partner"),
                "state": "whatsapp",
                "whatsapp_gateway_id": self.gateway.id,
                "whatsapp_partner": "{{ object.id }}",
                "whatsapp_template_id": tmpl.id,
            }
        )
        service_cls = type(self.env["mail.gateway.whatsapp"])
        with patch.object(service_cls, "_send", return_value=None):
            action.with_user(gateway_user).with_context(
                active_model="res.partner",
                active_ids=self.partner.ids,
                active_id=self.partner.id,
            ).run()
        channel = self.env["discuss.channel"].search(
            [("gateway_id", "=", self.gateway.id)]
        )
        self.assertTrue(channel.message_ids)

    def test_server_action_run_whatsapp_no_active_ids(self):
        tmpl = self._create_template(
            model_id=self.env["ir.model"]._get_id("res.partner"),
        )
        action = self.env["ir.actions.server"].create(
            {
                "name": "WA action noctx",
                "model_id": self.env["ir.model"]._get_id("res.partner"),
                "state": "whatsapp",
                "whatsapp_gateway_id": self.gateway.id,
                "whatsapp_partner": "{{ object.id }}",
                "whatsapp_template_id": tmpl.id,
            }
        )
        # No active_ids/active_id -> action does nothing
        self.assertFalse(action._run_action_whatsapp_multi())

    # ------------------------------------------------------------------
    # Wizards
    # ------------------------------------------------------------------
    def test_whatsapp_composer(self):
        composer = (
            self.env["whatsapp.composer"]
            .with_context(
                active_model="res.partner",
                active_id=self.partner.id,
            )
            .create(
                {
                    "res_model": "res.partner",
                    "res_id": self.partner.id,
                    "number_field_name": "phone",
                    "gateway_id": self.gateway.id,
                }
            )
        )
        # is_required_template computed with no previous message -> True
        self.assertTrue(composer.is_required_template)
        composer.onchange_gateway_id()
        self.assertFalse(composer.template_id)
        # Sending without body raises
        with self.assertRaisesRegex(UserError, "Body is required"):
            composer.action_send_whatsapp()
        # With body -> posts a message on the channel
        composer.body = "Hello"
        service_cls = type(self.env["mail.gateway.whatsapp"])
        with patch.object(service_cls, "_send", return_value=None):
            composer.action_send_whatsapp()
        action = composer.action_view_whatsapp()
        self.assertEqual(action["tag"], "mail.action_discuss")

    def test_whatsapp_composer_missing_record(self):
        composer = self.env["whatsapp.composer"].create(
            {
                "res_model": "res.partner",
                "gateway_id": self.gateway.id,
                "body": "Hello",
            }
        )
        self.assertFalse(composer.action_view_whatsapp())
        self.assertFalse(composer.action_send_whatsapp())
        self.assertFalse(
            self.env["discuss.channel"].search([("gateway_id", "=", self.gateway.id)])
        )

    def test_whatsapp_composer_not_required_template(self):
        # Missing number_field_name -> template is not required
        composer = self.env["whatsapp.composer"].create(
            {
                "res_model": "res.partner",
                "res_id": self.partner.id,
                "gateway_id": self.gateway.id,
            }
        )
        self.assertFalse(composer.is_required_template)

    def test_whatsapp_composer_default_get_multiple(self):
        # A second whatsapp gateway -> the wizard cannot auto-pick one
        self.env["mail.gateway"].create(
            {
                "name": "gateway 2",
                "gateway_type": "whatsapp",
                "token": "token2",
                "whatsapp_security_key": "key2",
                "webhook_secret": "SECRET-2",
            }
        )
        defaults = self.env["whatsapp.composer"].default_get(
            ["find_gateway", "gateway_id"]
        )
        self.assertTrue(defaults["find_gateway"])

    def test_prepare_value_to_send_res_id_context(self):
        tmpl = self._create_template(
            body="Hi {{1}}",
            model_id=self.env["ir.model"]._get_id("res.partner"),
            variable_ids=[
                Command.create(
                    {"name": "{{1}}", "line_type": "body", "field_name": "name"}
                ),
            ],
        )
        # prepare_value_to_send resolves the record from the ``res_id`` context
        components = tmpl.with_context(res_id=self.partner.id).prepare_value_to_send()
        body = next(c for c in components if c["type"] == "body")
        self.assertEqual(body["parameters"][0]["text"], self.partner.name)

    def test_whatsapp_composer_default_get(self):
        defaults = self.env["whatsapp.composer"].default_get(
            ["find_gateway", "gateway_id"]
        )
        # Only one whatsapp gateway exists -> auto-selected
        self.assertFalse(defaults["find_gateway"])
        self.assertEqual(defaults["gateway_id"], self.gateway.id)

    def test_compose_gateway_message_template(self):
        tmpl = self._create_template(
            body="Hello world",
            model_id=self.env["ir.model"]._get_id("res.partner"),
        )
        composer = self.env["mail.compose.gateway.message"].create(
            {
                "model": "res.partner",
                "res_ids": f"[{self.partner.id}]",
                "whatsapp_template_id": tmpl.id,
            }
        )
        composer.onchange_whatsapp_template_id()
        self.assertTrue(composer.body)
        # sending applies the whatsapp template context branch
        service_cls = type(self.env["mail.gateway.whatsapp"])
        with patch.object(service_cls, "_send", return_value=None):
            composer._action_send_mail()

    # ------------------------------------------------------------------
    # Inbound edge cases
    # ------------------------------------------------------------------
    def _new_message_value(self, token, **message):
        message_vals = {
            "from": token,
            "id": "wamid.IN",
            "timestamp": "1700000000",
            "text": {"body": "Hello"},
        }
        message_vals.update(message)
        return {
            "messaging_product": "whatsapp",
            "contacts": [{"wa_id": token, "profile": {"name": "Ada"}}],
            "messages": [message_vals],
        }

    def test_receive_update_empty_and_no_channel(self):
        service = self.env["mail.gateway.whatsapp"]
        service._receive_update(self.gateway, {})
        value = self._new_message_value("34900111333")
        update = {"entry": [{"changes": [{"field": "messages", "value": value}]}]}
        with patch.object(type(service), "_get_channel", return_value=False):
            service._receive_update(self.gateway, update)
        self.assertFalse(
            self.env["discuss.channel"].search([("gateway_id", "=", self.gateway.id)])
        )

    def test_receive_update_media_without_url_and_contacts(self):
        service = self.env["mail.gateway.whatsapp"]
        value = self._new_message_value(
            "34900111333",
            sticker={"mime_type": "image/webp"},
            contacts=[{"name": {"formatted_name": "Bob"}}],
        )
        update = {"entry": [{"changes": [{"field": "messages", "value": value}]}]}
        gateway = self.gateway.with_context(no_gateway_notification=True)
        service._receive_update(gateway, update)
        channel = self.env["discuss.channel"].search(
            [("gateway_id", "=", self.gateway.id)]
        )
        self.assertEqual(len(channel.message_ids), 1)
        self.assertFalse(channel.message_ids.attachment_ids)

    def test_receive_update_reply_to_record_message(self):
        service = self.env["mail.gateway.whatsapp"]
        channel = self.partner._whatsapp_get_channel("phone", self.gateway)
        token = channel.gateway_channel_token
        sent = channel.with_context(no_gateway_notification=True).message_post(
            body="Question", message_type="comment", subtype_xmlid="mail.mt_comment"
        )
        record_message = self.partner.message_post(
            body="Question", message_type="comment", subtype_xmlid="mail.mt_comment"
        )
        sent.gateway_message_id = record_message
        self.env["mail.notification"].create(
            {
                "mail_message_id": sent.id,
                "notification_type": "gateway",
                "gateway_channel_id": channel.id,
                "gateway_message_id": "wamid.SENT",
                "res_partner_id": self.partner.id,
            }
        )
        value = self._new_message_value(
            token, text={"body": "Answer"}, context={"id": "wamid.SENT"}
        )
        update = {"entry": [{"changes": [{"field": "messages", "value": value}]}]}
        gateway = self.gateway.with_context(no_gateway_notification=True)
        service._receive_update(gateway, update)
        reply = channel.message_ids.filtered(lambda m: m.parent_id == sent)
        self.assertTrue(reply)
        self.assertEqual(reply.gateway_message_id.model, "res.partner")
        self.assertEqual(reply.gateway_message_id.res_id, self.partner.id)
        self.assertIn("Answer", reply.gateway_message_id.body)

    def test_get_author_and_channel_vals_without_contact(self):
        service = self.env["mail.gateway.whatsapp"]
        update = {
            "messages": [{"from": "34900111333"}],
            "contacts": [{"wa_id": "34900111444", "profile": {"name": "Other"}}],
        }
        self.assertFalse(service._get_author(self.gateway, update))
        self.assertFalse(service._get_author(self.gateway, {"messages": [{}]}))
        vals = service._get_channel_vals(self.gateway, "34900111333", update)
        self.assertEqual(vals["name"], "34900111333")

    # ------------------------------------------------------------------
    # Outbound edge cases
    # ------------------------------------------------------------------
    def _new_gateway_notification(self):
        channel = self.partner._whatsapp_get_channel("phone", self.gateway)
        message = channel.with_context(no_gateway_notification=True).message_post(
            body="Hello", message_type="comment", subtype_xmlid="mail.mt_comment"
        )
        return self.env["mail.notification"].create(
            {
                "mail_message_id": message.id,
                "notification_type": "gateway",
                "gateway_channel_id": channel.id,
                "res_partner_id": self.partner.id,
            }
        )

    def test_send_raise_exception(self):
        service = self.env["mail.gateway.whatsapp"]
        notification = self._new_gateway_notification()
        with (
            patch.object(requests, "post", side_effect=requests.ConnectionError),
            mute_logger(
                "odoo.addons.mail_gateway_whatsapp.models.mail_gateway_whatsapp"
            ),
            self.assertRaises(MailDeliveryException),
        ):
            service._send(self.gateway, notification, raise_exception=True)

    def test_send_auto_commit(self):
        service = self.env["mail.gateway.whatsapp"]
        notification = self._new_gateway_notification()
        response = MagicMock()
        response.json.return_value = {"messages": [{"id": "wamid.OUT"}]}
        with (
            patch.object(requests, "post", return_value=response),
            patch.object(self.env.cr, "commit") as commit_mock,
        ):
            service._send(self.gateway, notification, auto_commit=True)
        commit_mock.assert_called_once()
        self.assertEqual(notification.notification_status, "sent")
        self.assertEqual(notification.gateway_message_id, "wamid.OUT")

    # ------------------------------------------------------------------
    # Template variables and buttons
    # ------------------------------------------------------------------
    def test_header_variable_lifecycle(self):
        tmpl = self._create_template(header="Hello {{1}}")
        header_variable = tmpl.variable_ids.filtered(
            lambda var: var.line_type == "header"
        )
        self.assertEqual(header_variable.name, "{{1}}")
        # Keep the variable while the header still uses it
        tmpl.header = "Hi {{1}}"
        self.assertEqual(
            tmpl.variable_ids.filtered(lambda var: var.line_type == "header"),
            header_variable,
        )
        # Drop it once the header has no variable anymore
        tmpl.header = "Hi"
        self.assertFalse(
            tmpl.variable_ids.filtered(lambda var: var.line_type == "header")
        )

    def test_prepare_components_to_export_static_and_quick_reply(self):
        tmpl = self._create_template()
        self.env["mail.whatsapp.template.button"].create(
            [
                {
                    "name": "Site",
                    "button_type": "url",
                    "url_type": "static",
                    "website_url": "https://example.com",
                    "template_id": tmpl.id,
                },
                {
                    "name": "Yes",
                    "button_type": "quick_reply",
                    "template_id": tmpl.id,
                },
            ]
        )
        components = tmpl._prepare_components_to_export()
        buttons = next(c for c in components if c["type"] == "BUTTONS")["buttons"]
        self.assertEqual(
            buttons,
            [
                {"type": "URL", "text": "Site", "url": "https://example.com"},
                {"type": "QUICK_REPLY", "text": "Yes"},
            ],
        )

    def test_extract_value_without_field_name(self):
        tmpl = self._create_template(body="{{1}}")
        self.assertEqual(
            tmpl.variable_ids._extract_value_from_field_path(self.partner), ""
        )

    def test_button_dynamic_variable_update_and_checks(self):
        tmpl = self._create_template()
        button = self.env["mail.whatsapp.template.button"].create(
            {
                "name": "{{1}}",
                "button_type": "url",
                "url_type": "dynamic",
                "website_url": "https://example.com/",
                "template_id": tmpl.id,
            }
        )
        variable = button.variable_ids
        # Changing the url updates the existing placeholder
        button.website_url = "https://example.org/"
        self.assertEqual(button.variable_ids, variable)
        self.assertEqual(variable.sample_value, "https://example.org/")
        # More than one placeholder is invalid
        button.variable_ids = [
            Command.create(
                {"name": "{{2}}", "line_type": "button", "template_id": tmpl.id}
            )
        ]
        with self.assertRaisesRegex(ValidationError, "only contain one placeholder"):
            button.check_variable_ids()
        # A dynamic url without placeholder is invalid
        button.variable_ids = [Command.clear()]
        with self.assertRaisesRegex(ValidationError, "must have a placeholder"):
            button.check_variable_ids()

    def test_receive_update_media_with_url(self):
        service = self.env["mail.gateway.whatsapp"]
        value = self._new_message_value(
            "34900111333",
            document={
                "url": "https://cdn.example.com/doc",
                "mime_type": "application/pdf",
                "caption": "Invoice",
            },
        )
        update = {"entry": [{"changes": [{"field": "messages", "value": value}]}]}
        response = requests.Response()
        response.status_code = 200
        response._content = b"PDFBYTES"
        gateway = self.gateway.with_context(no_gateway_notification=True)
        with patch.object(requests, "get", return_value=response) as get_mock:
            service._receive_update(gateway, update)
        get_mock.assert_called_once()
        channel = self.env["discuss.channel"].search(
            [("gateway_id", "=", self.gateway.id)]
        )
        attachment = channel.message_ids.attachment_ids
        self.assertEqual(attachment.name, "document.pdf")
        self.assertEqual(attachment.raw, b"PDFBYTES")

    def test_template_values_without_record(self):
        tmpl = self._create_template(
            body="Name {{1}}",
            model_id=self.env["ir.model"]._get_id("res.partner"),
            variable_ids=[
                Command.create(
                    {"name": "{{1}}", "line_type": "body", "field_name": "name"}
                ),
            ],
        )
        components = tmpl.prepare_value_to_send()
        self.assertEqual(
            components,
            [{"type": "body", "parameters": [{"type": "text", "text": " "}]}],
        )
        self.assertEqual(tmpl.render_body_message(), "Name ")
