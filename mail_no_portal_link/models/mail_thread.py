# Copyright 2026 Open Eye Development <https://openeyedev.eu>.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).

from odoo import models

DEFAULT_PARAM = "mail_no_portal_link.portal_link_default"

# Context key carrying the mail template a message is posted with
# (set by the mail.compose.message override of this module).
TEMPLATE_CONTEXT_KEY = "mail_no_portal_link_template_id"

# Recipients groups whose access button leads to the customer portal
# (see the portal addon's mail.thread extension): "portal" for portal
# users and "portal_customer" for the shared customer, whose button URL
# is a signed portal link (/mail/view?...&access_token=...&pid=...&hash=...).
PORTAL_LINK_GROUP_NAMES = ("portal", "portal_customer")

# Model storing which template last rendered a record's body (set by the
# mail.template._render_field override in this module), so that a message
# posted right after the template rendering applies the template's
# "Portal link" setting, even across processes (e.g. invoice "Send" button,
# deferred/cron sending).
MARKER_MODEL = "mail.no.portal.link.marker"


class MailThread(models.AbstractModel):
    _inherit = "mail.thread"

    def _mail_portal_link_suppressed(self):
        """Whether portal access links must be removed from notification emails.

        Resolution order:

        1. the mail template the message is posted with, if any (context key
           ``mail_no_portal_link_template_id``, set when posting through the
           mail composer, or the last template whose body was rendered for the
           record): its ``include_portal_link`` value ``no_include`` suppresses
           the links, ``include`` forces them;
        2. otherwise the global default, from the system parameter
           ``mail_no_portal_link.portal_link_default``:
           ``default_no_include`` suppresses the links, ``default_include``
           keeps them (the default, so installing the module changes nothing).
        """
        template_id = self.env.context.get(TEMPLATE_CONTEXT_KEY)
        if not template_id and self:
            marker = (
                self.env[MARKER_MODEL]
                .sudo()
                .search(
                    [("res_model", "=", self._name), ("res_id", "in", self.ids)],
                    limit=1,
                )
            )
            template_id = marker.template_id.id if marker else False
        if template_id:
            include_portal_link = (
                self.env["mail.template"].browse(template_id).include_portal_link
            )
            if include_portal_link == "no_include":
                return True
            if include_portal_link == "include":
                return False
        param = (
            self.env["ir.config_parameter"]
            .sudo()
            .get_param(DEFAULT_PARAM, "default_include")
        )
        return param == "default_no_include"

    def _notify_thread(self, message, msg_vals=False, **kwargs):
        try:
            return super()._notify_thread(message, msg_vals=msg_vals, **kwargs)
        finally:
            # render markers are single-use: drop them once the record has been
            # notified, so a later unrelated message on the record falls back
            # to the global default
            if self:
                self.env[MARKER_MODEL].sudo().search(
                    [("res_model", "=", self._name), ("res_id", "in", self.ids)]
                ).unlink()

    def _notify_get_recipients_groups_fillup(
        self, groups, model_description, msg_vals=False
    ):
        groups = super()._notify_get_recipients_groups_fillup(
            groups, model_description, msg_vals=msg_vals
        )
        if not self._mail_portal_link_suppressed():
            return groups
        for group_name, _group_func, group_data in groups:
            if group_name in PORTAL_LINK_GROUP_NAMES:
                # Remove the access button entirely for portal recipients, so
                # that no link to the portal (possibly signed with an access
                # token) is included in their notification email. Internal
                # users keep their usual backend access button.
                group_data["has_button_access"] = False
                group_data["button_access"] = {}
        return groups
