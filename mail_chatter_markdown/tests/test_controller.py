# Copyright 2026 Semper Connect
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

from odoo.tests import HttpCase, tagged


@tagged("post_install", "-at_install")
class TestMarkdownNotePost(HttpCase):
    def test_markdown_mode_renders_posted_internal_note(self):
        self.authenticate("admin", "admin")
        partner = self.env["res.partner"].create({"name": "Markdown note target"})
        source = (
            "## Incident\n\n"
            "**Conclusion**\n\n"
            "| Event | Time |\n"
            "| --- | --- |\n"
            "| Restart | 09:01 |"
        )

        self.make_jsonrpc_request(
            "/mail/message/post",
            {
                "thread_model": "res.partner",
                "thread_id": partner.id,
                "post_data": {
                    "body": source,
                    "message_type": "comment",
                    "subtype_xmlid": "mail.mt_note",
                },
                "context": {"mail_chatter_markdown": True},
            },
        )

        message = self.env["mail.message"].search(
            [("model", "=", "res.partner"), ("res_id", "=", partner.id)],
            order="id desc",
            limit=1,
        )
        self.assertEqual(message.subtype_id, self.env.ref("mail.mt_note"))
        self.assertIn("<h2>Incident</h2>", message.body)
        self.assertIn("<strong>Conclusion</strong>", message.body)
        self.assertIn("<table>", message.body)
