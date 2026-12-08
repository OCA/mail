# Copyright 2026 Semper Connect
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

from odoo.tests import TransactionCase, tagged

from ..utils import (
    markdown_editor_body_to_html,
    markdown_to_html,
    prepare_markdown_edit_body,
    prepare_markdown_post_data,
)


@tagged("post_install", "-at_install")
class TestMarkdownToHtml(TransactionCase):
    def test_formats_common_markdown_and_tables(self):
        source = (
            "# Incident\n\n"
            "**Conclusion**\n\n"
            "| Événement | Heure |\n"
            "| --- | --- |\n"
            "| Redémarrage | 09:01 |\n\n"
            "```python\nprint('ok')\n```"
        )

        result = markdown_to_html(source)

        self.assertIn("<h1>Incident</h1>", result)
        self.assertIn("<strong>Conclusion</strong>", result)
        self.assertIn("<table>", result)
        self.assertIn("<th>Événement</th>", result)
        self.assertIn("<pre>", result)
        self.assertIn("<code", result)

    def test_does_not_allow_raw_html_or_scripted_links(self):
        source = '<script>alert("xss")</script>\n\n[unsafe](javascript:alert(1))'

        result = markdown_to_html(source)

        self.assertNotIn("<script", result.lower())
        self.assertNotIn("javascript:", result.lower())

    def test_empty_input_returns_empty_html(self):
        self.assertEqual(markdown_to_html(""), "")

    def test_explicit_internal_note_mode_is_consumed(self):
        post_data = {
            "body": "## Heading\n\n**formatted**",
            "subtype_xmlid": "mail.mt_note",
        }

        result, context = prepare_markdown_post_data(
            post_data, {"mail_chatter_markdown": True}, is_internal=True
        )

        self.assertIn("<h2>Heading</h2>", result["body"])
        self.assertIn("<strong>formatted</strong>", result["body"])
        self.assertNotIn("mail_chatter_markdown", context)
        self.assertEqual(post_data["body"], "## Heading\n\n**formatted**")

    def test_disabled_mode_preserves_standard_post_data(self):
        post_data = {"body": "## Plain text", "subtype_xmlid": "mail.mt_note"}

        result, context = prepare_markdown_post_data(post_data, {}, is_internal=True)

        self.assertIs(result, post_data)
        self.assertEqual(result["body"], "## Plain text")
        self.assertEqual(context, {})

    def test_invalid_mode_escapes_body_without_rendering(self):
        post_data = {
            "body": "<script>alert(1)</script>",
            "subtype_xmlid": "mail.mt_comment",
        }

        result, context = prepare_markdown_post_data(
            post_data, {"mail_chatter_markdown": True}, is_internal=False
        )

        self.assertEqual(result["body"], "&lt;script&gt;alert(1)&lt;/script&gt;")
        self.assertNotIn("mail_chatter_markdown", context)

    def test_non_string_body_is_treated_as_empty(self):
        post_data = {"body": None, "subtype_xmlid": "mail.mt_note"}

        result, _context = prepare_markdown_post_data(
            post_data, {"mail_chatter_markdown": True}, is_internal=True
        )

        self.assertEqual(result["body"], "")

    def test_marked_internal_note_edits_are_rendered(self):
        result = prepare_markdown_edit_body(
            "## Edited\n\n**formatted**",
            markdown_mode=True,
            is_internal=True,
            is_note=True,
        )

        self.assertIn("<h2>Edited</h2>", result)
        self.assertIn("<strong>formatted</strong>", result)

    def test_marked_non_note_edits_are_escaped(self):
        result = prepare_markdown_edit_body(
            "<script>alert(1)</script>",
            markdown_mode=True,
            is_internal=True,
            is_note=False,
        )

        self.assertEqual(result, "&lt;script&gt;alert(1)&lt;/script&gt;")

    def test_non_string_edit_body_is_treated_as_empty(self):
        result = prepare_markdown_edit_body(
            None,
            markdown_mode=True,
            is_internal=True,
            is_note=True,
        )

        self.assertEqual(result, "")

    def test_unmarked_note_edits_keep_the_original_body(self):
        source = "## Not converted"

        self.assertEqual(
            prepare_markdown_edit_body(
                source,
                markdown_mode=False,
                is_internal=True,
                is_note=True,
            ),
            source,
        )

    def test_empty_html_editor_body_returns_empty(self):
        self.assertEqual(markdown_editor_body_to_html(""), "")

    def test_converts_markdown_pasted_in_html_editor(self):
        editor_body = (
            "<p>## Synthèse</p><p><br></p><p>**Conclusion**</p>"
            "<p><br></p><p>| Event | Time |</p>"
            "<p>| --- | --- |</p><p>| Restart | 09:01 |</p>"
        )

        result = markdown_editor_body_to_html(editor_body)

        self.assertIn("<h2>Synthèse</h2>", result)
        self.assertIn("<strong>Conclusion</strong>", result)
        self.assertIn("<table>", result)
