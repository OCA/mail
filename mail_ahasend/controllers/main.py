# Copyright 2026 AhaSend B.V.
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

import json
import logging

from odoo import SUPERUSER_ID, api, http
from odoo.http import request
from odoo.modules.registry import Registry

_logger = logging.getLogger(__name__)


def ahasend_response(status, text):
    return request.make_response(
        text, headers=[("Content-Type", "text/plain")], status=status
    )


def ahasend_dispatch(db, secret_param, handler):
    """Verify a signed AhaSend delivery and pass it to ``handler``.

    The database is part of the URL. Odoo itself picks the database of a
    request without a session: it serves these routes only when it runs one
    database or when ``dbfilter`` selects one for the host name. The name in
    the URL then guards against a delivery that reaches another database
    than the one it was made for.

    A delivery that fails the signature check is answered 401, and one for a
    database where AhaSend is turned off 403; AhaSend then retries it a few
    times and disables the endpoint after many failures in a row.

    :param secret_param: the system parameter that holds the signing secret
    :param handler: called as ``handler(env, payload, delivery_id)`` with
        the environment of the superuser, as Odoo's own mail gateway uses
    """
    if db not in http.db_list(force=True):
        return ahasend_response(404, "Unknown database")
    httprequest = request.httprequest
    body = httprequest.get_data()
    headers = httprequest.headers

    def run(env):
        delivery_id = headers.get("webhook-id")
        icp = env["ir.config_parameter"].sudo()
        if not icp.get_param("ahasend.enabled"):
            return ahasend_response(403, "AhaSend is turned off")
        secret = icp.get_param(secret_param)
        if not env["ahasend.api"]._ahasend_signature_valid(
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
        handler(env, payload, delivery_id)
        return ahasend_response(200, "OK")

    if request.db == db:
        # A public route has no user. The superuser gives the handlers a user
        # and a company, which alias models can need.
        return run(request.env(user=SUPERUSER_ID))
    with Registry(db).cursor() as cr:
        return run(api.Environment(cr, SUPERUSER_ID, {}))
