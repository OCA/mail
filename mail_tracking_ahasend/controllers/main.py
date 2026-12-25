# Copyright 2026 AhaSend B.V.
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

from odoo import http

from odoo.addons.mail_ahasend.controllers.main import ahasend_dispatch
from odoo.addons.mail_tracking.controllers import main


class MailTrackingController(main.MailTrackingController):
    @http.route(
        "/mail/tracking/ahasend/<string:db>/<int:server_id>",
        type="http",
        auth="none",
        methods=["POST"],
        csrf=False,
        # Odoo makes auth="none" routes read-only by default; this one writes
        readonly=False,
        save_session=False,
    )
    def mail_tracking_ahasend_webhook(self, db, server_id, **kwargs):
        """Receive the events of the tracking webhook of a mail server.

        Events for mail this database did not send are acknowledged and
        dropped. An event that may be for an email whose transaction is not
        committed yet is acknowledged and held in a job, which applies it once
        the email's tracking record exists.
        """

        def find(env):
            server = (
                env["ir.mail_server"]
                .with_context(active_test=False)
                .browse(server_id)
                .exists()
            )
            return server, server.ahasend_webhook_secret

        return ahasend_dispatch(db, find, self._ahasend_track)

    def _ahasend_track(self, server, payload, delivery_id):
        trackings = server.env["mail.tracking.email"]
        if payload.get("type") == "suppression.created":
            trackings._ahasend_suppression_process(payload, server)
        else:
            trackings._ahasend_event_process(payload, delivery_id, server=server)
