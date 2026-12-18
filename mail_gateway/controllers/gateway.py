# Copyright 2024 Dixmit
# License LGPL-3.0 or later (http://www.gnu.org/licenses/lgpl).

import json
import logging

from odoo.http import Controller, request, route

from odoo.addons.mail.tools.discuss import add_guest_to_context

_logger = logging.getLogger(__name__)


class GatewayController(Controller):
    @route(
        "/gateway/<string:usage>/<string:token>/update",
        type="http",
        auth="public",
        methods=["GET", "POST"],
        csrf=False,
    )
    @add_guest_to_context
    def post_update(self, usage, token, *args, **kwargs):
        if request.httprequest.method == "GET":
            bot_data = (
                request.env["mail.gateway"]
                .sudo()
                ._get_gateway(token, gateway_type=usage, state="pending")
            )
            if not bot_data:
                return request.make_response(
                    json.dumps({}),
                    [
                        ("Content-Type", "application/json"),
                    ],
                )
            # Use update_env and not with_user: the ORM checks some accesses
            # with the transaction user (e.g. res.partner forbids sudo commands)
            request.update_env(user=bot_data["webhook_user_id"])
            return (
                request.env[f"mail.gateway.{usage}"]
                .with_company(bot_data["company_id"])
                ._receive_get_update(bot_data, request, **kwargs)
            )
        bot_data = (
            request.env["mail.gateway"]
            .sudo()
            ._get_gateway(token, gateway_type=usage, state="integrated")
        )
        if not bot_data:
            _logger.warning(
                "Gateway was not found for token %s with usage %s", token, usage
            )
            # Not 200: the provider must not consider the update delivered
            # (it is dropped otherwise) and can retry it later.
            return request.make_response(
                json.dumps({}),
                [
                    ("Content-Type", "application/json"),
                ],
                status=404,
            )
        charset = (
            hasattr(request.httprequest, "charset")
            and request.httprequest.charset
            or "utf-8"
        )
        jsonrequest = json.loads(request.httprequest.get_data().decode(charset))
        request.update_env(user=bot_data["webhook_user_id"])
        dispatcher = request.env[f"mail.gateway.{usage}"].with_context(
            no_gateway_notification=True
        )
        if not dispatcher._verify_update(bot_data, jsonrequest):
            _logger.warning(
                "Message could not be verified for token %s with usage %s", token, usage
            )
            # Not 200: a rejected (e.g. badly signed) update must show up as
            # an error on the provider side instead of a successful delivery.
            return request.make_response(
                json.dumps({}),
                [
                    ("Content-Type", "application/json"),
                ],
                status=403,
            )
        _logger.debug(
            "Received message for token %s with usage %s: %s",
            token,
            usage,
            json.dumps(jsonrequest),
        )
        gateway = dispatcher.env["mail.gateway"].sudo().browse(bot_data["id"])
        dispatcher._receive_update(gateway, jsonrequest)
        return request.make_response(
            json.dumps({}),
            [
                ("Content-Type", "application/json"),
            ],
        )
