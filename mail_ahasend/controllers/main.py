# Copyright 2026 AhaSend B.V.
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

import json
import logging

from odoo import SUPERUSER_ID
from odoo.http import request

_logger = logging.getLogger(__name__)


def ahasend_response(status, text):
    return request.make_response(
        text, headers=[("Content-Type", "text/plain")], status=status
    )


def ahasend_dispatch(db, find, handler):
    """Verify a signed AhaSend delivery and pass it to ``handler``.

    ``db`` comes from the URL: a delivery for another database than the one
    Odoo serves is refused.

    :param find: ``find(env)`` returns the receiving record and its secret
    :param handler: called as ``handler(record, payload, delivery_id)``
    """
    if request.db != db:
        return ahasend_response(404, "Unknown database")
    # A public route has no user: the superuser gives the handlers one
    env = request.env(user=SUPERUSER_ID)
    headers = request.httprequest.headers
    body = request.httprequest.get_data()
    delivery_id = headers.get("webhook-id")
    record, secret = find(env)
    if not record or not secret:
        return ahasend_response(404, "Unknown receiver")
    if not env["ir.mail_server"]._ahasend_signature_valid(
        secret,
        delivery_id,
        headers.get("webhook-timestamp"),
        headers.get("webhook-signature"),
        body,
    ):
        _logger.warning("AhaSend: delivery %s failed verification", delivery_id)
        return ahasend_response(401, "Invalid signature")
    try:
        payload = json.loads(body)
    except ValueError:
        return ahasend_response(400, "Invalid JSON")
    if not isinstance(payload, dict):
        return ahasend_response(400, "Invalid payload")
    handler(record, payload, delivery_id)
    return ahasend_response(200, "OK")
