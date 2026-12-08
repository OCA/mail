# Copyright 2026 Semper Connect
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

import html

import markdown

from odoo.tools import html2plaintext, html_sanitize

MARKDOWN_EXTENSIONS = ("fenced_code", "sane_lists", "tables")


def markdown_to_html(text):
    """Convert Markdown text to sanitized HTML suitable for a chatter note."""
    if not isinstance(text, str) or not text:
        return ""
    # Markdown supports inline HTML. Escape it before parsing so pasted HTML is
    # displayed as text instead of being trusted as part of the Markdown input.
    source = html.escape(text, quote=False)
    rendered = markdown.markdown(source, extensions=MARKDOWN_EXTENSIONS)
    return html_sanitize(rendered, sanitize_attributes=True, sanitize_style=True)


def markdown_editor_body_to_html(body):
    """Convert Markdown pasted into Odoo's rich HTML composer to sanitized HTML."""
    if not isinstance(body, str) or not body:
        return ""
    return markdown_to_html(html2plaintext(body))


def prepare_markdown_post_data(post_data, context, is_internal):
    """Render explicitly marked internal notes; escape any other marked body."""
    context = dict(context or {})
    markdown_mode = context.pop("mail_chatter_markdown", False)
    if not markdown_mode:
        return post_data, context

    post_data = dict(post_data)
    body = post_data.get("body", "")
    if not isinstance(body, str):
        body = ""
    is_internal_note = is_internal and post_data.get("subtype_xmlid") == "mail.mt_note"
    if is_internal_note:
        post_data["body"] = markdown_to_html(body)
    else:
        # The standard mail controller treats incoming body content as HTML.
        # Escape it when the Markdown flag is not valid for this request.
        post_data["body"] = html.escape(body, quote=False)
    return post_data, context


def prepare_markdown_edit_body(body, markdown_mode, is_internal, is_note):
    """Render explicitly marked internal note edits; escape other marked edits."""
    if not markdown_mode:
        return body
    if not isinstance(body, str):
        body = ""
    if is_internal and is_note:
        return markdown_to_html(body)
    return html.escape(body, quote=False)
