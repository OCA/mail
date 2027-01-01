# Copyright 2026 Semper Connect
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

from odoo import http
from odoo.http import request

from odoo.addons.mail.controllers.thread import ThreadController as MailThreadController

from ..utils import (
    markdown_editor_body_to_html,
    prepare_markdown_edit_body,
    prepare_markdown_post_data,
)


class ThreadController(MailThreadController):
    @http.route()
    def mail_message_post(
        self, thread_model, thread_id, post_data, context=None, **kwargs
    ):
        post_data, context = prepare_markdown_post_data(
            post_data, context, request.env.user._is_internal()
        )
        return super().mail_message_post(
            thread_model, thread_id, post_data, context=context, **kwargs
        )

    @http.route()
    def mail_message_update_content(
        self,
        message_id,
        body,
        attachment_ids,
        attachment_tokens=None,
        partner_ids=None,
        **kwargs,
    ):
        markdown_mode = kwargs.pop("markdown_mode", False)
        if markdown_mode:
            message = request.env["mail.message"]._get_with_access(
                message_id, "create", **kwargs
            )
            is_note = bool(
                message and message.subtype_id == request.env.ref("mail.mt_note")
            )
            body = prepare_markdown_edit_body(
                body,
                markdown_mode,
                request.env.user._is_internal(),
                is_note,
            )
        return super().mail_message_update_content(
            message_id,
            body,
            attachment_ids,
            attachment_tokens=attachment_tokens,
            partner_ids=partner_ids,
            **kwargs,
        )

    @http.route("/mail_chatter_markdown/convert", type="json", auth="user")
    def convert_markdown(self, body):
        """Convert Markdown pasted into the full composer to sanitized HTML."""
        return markdown_editor_body_to_html(body)
