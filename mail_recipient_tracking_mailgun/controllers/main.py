# Copyright 2021 Tecnativa - Jairo Llopis
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

import hashlib
import hmac
import logging
from datetime import datetime, timedelta, timezone

from werkzeug.exceptions import NotAcceptable

from odoo import SUPERUSER_ID
from odoo.exceptions import ValidationError
from odoo.http import request, route

from odoo.addons.web.controllers.utils import ensure_db

from ...mail_recipient_tracking.controllers import main

_logger = logging.getLogger(__name__)


class MailTrackingController(main.MailTrackingController):
    def _mail_tracking_mailgun_webhook_verify(self, timestamp, token, signature):
        """Avoid mailgun webhook attacks.

        See https://documentation.mailgun.com/en/latest/user_manual.html#securing-webhooks
        """
        # Request cannot be old
        processing_time = datetime.now(timezone.utc) - datetime.fromtimestamp(
            int(timestamp), timezone.utc
        )
        if not timedelta() < processing_time < timedelta(minutes=10):
            raise ValidationError(request.env._("Request is too old"))
        # Avoid replay attacks
        try:
            processed_tokens = (
                request.env.registry._mail_tracking_mailgun_processed_tokens
            )
        except AttributeError:
            processed_tokens = (
                request.env.registry._mail_tracking_mailgun_processed_tokens
            ) = set()
        if token in processed_tokens:
            raise ValidationError(request.env._("Request was already processed"))
        processed_tokens.add(token)
        params = request.env["mail.tracking.email"]._mailgun_values()
        # Assert signature
        if not params.webhook_signing_key:
            _logger.warning(
                "Skipping webhook payload verification. "
                "Set `mailgun.webhook_signing_key` config parameter to enable"
            )
            return
        hmac_digest = hmac.new(
            key=params.webhook_signing_key.encode(),
            msg=(f"{timestamp}{token}").encode(),
            digestmod=hashlib.sha256,
        ).hexdigest()
        if not hmac.compare_digest(str(signature), str(hmac_digest)):
            raise ValidationError(request.env._("Wrong signature"))

    @route(["/mail/tracking/mailgun/all"], auth="none", type="jsonrpc", csrf=False)
    def mail_tracking_mailgun_webhook(self):
        """Process webhooks from Mailgun."""
        ensure_db()
        # Verify and return 406 in case of failure, to avoid retries
        # See https://documentation.mailgun.com/en/latest/user_manual.html#routes
        try:
            self._mail_tracking_mailgun_webhook_verify(
                **request.dispatcher.jsonrequest["signature"]
            )
        except ValidationError as error:
            raise NotAcceptable from error
        # Process event. The route is auth="none", so the request has no user:
        # sudo() alone leaves env.user empty, and updating the tracking status
        # reads it (mail.message._notify_message_notification_update).
        tracking_model = request.env(user=SUPERUSER_ID)["mail.tracking.email"]
        tracking_model._mailgun_event_process(
            request.dispatcher.jsonrequest["event-data"],
            self._request_metadata(),
        )
