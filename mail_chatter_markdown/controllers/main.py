# Copyright 2026 Semper Connect
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

from odoo import http
from odoo.http import request

from odoo.addons.mail.controllers.thread import ThreadController as MailThreadController

from ..utils import prepare_markdown_post_data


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
