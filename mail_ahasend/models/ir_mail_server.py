# Copyright 2026 AhaSend B.V.
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

from odoo import api, models

SENDING_SERVER_NAME = "AhaSend"
SENDING_HOST = "send.ahasend.com"
SENDING_PORT = 587
# The connection encryption of the mail server, as Odoo names it
SENDING_ENCRYPTION = "starttls_strict"


class IrMailServer(models.Model):
    _inherit = "ir.mail_server"

    @api.model
    def _ahasend_sending_server(self, archived=False):
        """Return the mail server that Odoo made to send through AhaSend.

        :param archived: also return the mail server when it is archived, as
            in a neutralized copy of the database
        :return: an empty recordset when sending is not connected to AhaSend
        """
        icp = self.env["ir.config_parameter"].sudo()
        if not icp.get_param("ahasend.sending_credential_id"):
            return self.browse()
        try:
            server_id = int(icp.get_param("ahasend.sending_server_id") or 0)
        except ValueError:
            return self.browse()
        server = self.sudo().with_context(active_test=False).browse(server_id).exists()
        return server if archived else server.filtered("active")
