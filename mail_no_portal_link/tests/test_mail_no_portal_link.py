# Copyright 2026 Open Eye Development <https://openeyedev.eu>.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).

from odoo.tools import email_normalize

from odoo.addons.mail.tests.common import MailCommon

PARAM = "mail_no_portal_link.portal_link_default"
MARKER_MODEL = "mail.no.portal.link.marker"


class TestMailNoPortalLink(MailCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._create_portal_user()
        cls.user_portal.notification_type = "email"
        cls.user_employee.notification_type = "email"
        cls.partner_customer = cls.env["res.partner"].create(
            {"name": "Portal Customer", "email": "customer@example.com"}
        )
        cls.thread = cls.env["mail.no.portal.link.test"].create(
            {"name": "Test thread", "partner_id": cls.partner_customer.id}
        )
        cls.thread.message_subscribe(
            partner_ids=(
                cls.partner_portal | cls.user_employee.partner_id | cls.partner_customer
            ).ids
        )
        template_model = cls.env["ir.model"]._get("mail.no.portal.link.test")
        cls.template_default = cls.env["mail.template"].create(
            {
                "name": "Template default",
                "model_id": template_model.id,
                "subject": "Default template",
                "body_html": "<p>Template default body</p>",
                "include_portal_link": "default",
            }
        )
        cls.template_include = cls.env["mail.template"].create(
            {
                "name": "Template include",
                "model_id": template_model.id,
                "subject": "Include template",
                "body_html": "<p>Template include body</p>",
                "include_portal_link": "include",
            }
        )
        cls.template_no_include = cls.env["mail.template"].create(
            {
                "name": "Template no include",
                "model_id": template_model.id,
                "subject": "No include template",
                "body_html": "<p>Template no include body</p>",
                "include_portal_link": "no_include",
            }
        )

    def _set_global_default(self, value):
        self.env["ir.config_parameter"].sudo().set_param(PARAM, value)
        self.addCleanup(
            self.env["ir.config_parameter"].sudo().set_param, PARAM, "default_include"
        )

    def _post_and_get_mails(self):
        with self.mock_mail_gateway():
            self.thread.with_context(mail_notify_force_send=True).message_post(
                body="<p>Hello</p>",
                subtype_id=self.env.ref("mail.mt_comment").id,
            )
        return self._mails

    def _post_template_and_get_mails(self, template):
        with self.mock_mail_gateway():
            self.thread.with_context(
                mail_notify_force_send=True
            ).message_post_with_source(
                template,
                subtype_xmlid="mail.mt_comment",
            )
        return self._mails

    def _get_mail_body(self, mails, partner):
        mails = [
            mail
            for mail in mails
            if email_normalize(mail["email_to"]) == email_normalize(partner.email)
        ]
        self.assertEqual(len(mails), 1)
        return mails[0]["body"]

    def _assert_portal_link(self, mails, present):
        portal_body = self._get_mail_body(mails, self.partner_portal)
        customer_body = self._get_mail_body(mails, self.partner_customer)
        employee_body = self._get_mail_body(mails, self.user_employee.partner_id)
        for body in (portal_body, customer_body):
            if present:
                self.assertIn("/mail/view", body)
            else:
                self.assertNotIn("/mail/view", body)
                self.assertNotIn("access_token", body)
        if present:
            # the shared customer gets a signed portal link
            self.assertIn("access_token", customer_body)
        # internal users always keep their backend access button
        self.assertIn("/mail/view", employee_body)

    def test_portal_link_shown_by_default(self):
        """Installing the module changes nothing: portal links are shown."""
        self._assert_portal_link(self._post_and_get_mails(), present=True)

    def test_portal_link_suppressed_with_global_no_include(self):
        """Global 'Default No Portal Link': no portal link for portal users
        and shared customers; internal users keep their backend button."""
        self._set_global_default("default_no_include")
        self._assert_portal_link(self._post_and_get_mails(), present=False)

    def test_template_no_include_overrides_global_default(self):
        """A template set to 'no_include' suppresses the links even when the
        global default is 'default_include'."""
        # global default is 'default_include' here
        self._assert_portal_link(
            self._post_template_and_get_mails(self.template_no_include), present=False
        )

    def test_template_include_overrides_global_no_include(self):
        """A template set to 'include' shows the links even when the global
        default is 'default_no_include'."""
        self._set_global_default("default_no_include")
        self._assert_portal_link(
            self._post_template_and_get_mails(self.template_include), present=True
        )

    def test_template_default_follows_global_default(self):
        """A template set to 'default' follows the global setting."""
        self._set_global_default("default_no_include")
        self._assert_portal_link(
            self._post_template_and_get_mails(self.template_default), present=False
        )
        self._set_global_default("default_include")
        self._assert_portal_link(
            self._post_template_and_get_mails(self.template_default), present=True
        )

    def _post_rendered_template_body(self, template):
        """Simulate flows that render the template body and then call
        message_post directly, without the mail composer (e.g. the invoice
        "Send" button, account.move.send)."""
        body = template._render_field("body_html", [self.thread.id])[self.thread.id]
        with self.mock_mail_gateway():
            self.thread.with_context(mail_notify_force_send=True).message_post(
                body=body,
                subtype_id=self.env.ref("mail.mt_comment").id,
            )
        return self._mails

    def test_template_no_include_via_rendered_body(self):
        """Template 'no_include' applies when the body was rendered from the
        template, even if the global default is 'default_include'."""
        # global default is 'default_include' here
        mails = self._post_rendered_template_body(self.template_no_include)
        self._assert_portal_link(mails, present=False)
        # the render marker is consumed once the record has been notified
        self.assertFalse(
            self.env[MARKER_MODEL].search(
                [("res_model", "=", self.thread._name), ("res_id", "=", self.thread.id)]
            )
        )

    def test_template_include_via_rendered_body(self):
        """Template 'include' applies when the body was rendered from the
        template, even if the global default is 'default_no_include'."""
        self._set_global_default("default_no_include")
        mails = self._post_rendered_template_body(self.template_include)
        self._assert_portal_link(mails, present=True)

    def test_second_render_updates_existing_marker(self):
        """Rendering another template's body on the same record (without a
        message posted in between) updates the existing render marker instead
        of creating a new one, and the last rendered template wins."""
        self._set_global_default("default_no_include")
        self.template_no_include._render_field("body_html", [self.thread.id])
        self.template_include._render_field("body_html", [self.thread.id])
        markers = self.env[MARKER_MODEL].search(
            [("res_model", "=", self.thread._name), ("res_id", "=", self.thread.id)]
        )
        self.assertEqual(len(markers), 1)
        self.assertEqual(markers.template_id, self.template_include)
        # posting directly afterwards applies the last rendered template
        # ('include'), even though the global default is 'default_no_include'
        self._assert_portal_link(self._post_and_get_mails(), present=True)

    def test_no_template_falls_back_to_global_default(self):
        """After a template-based post, a plain message on the same record uses
        the global default again (render marker was consumed)."""
        self._post_rendered_template_body(self.template_no_include)
        # global default is 'default_include': links are back for a plain post
        self._assert_portal_link(self._post_and_get_mails(), present=True)

    def test_groups_fillup(self):
        """Unit-level check of the recipients groups data."""
        message = self.thread.message_post(
            body="<p>Hello</p>",
            subtype_id=self.env.ref("mail.mt_comment").id,
        )

        def groups_by_name():
            groups = self.thread._notify_get_recipients_groups_fillup(
                self.thread._notify_get_recipients_groups(message, "Test"),
                "Test",
                msg_vals={"model": self.thread._name, "res_id": self.thread.id},
            )
            return {group[0]: group[2] for group in groups}

        # global default 'default_include': nothing is suppressed
        groups = groups_by_name()
        self.assertTrue(groups["portal"]["has_button_access"])
        self.assertTrue(groups["portal_customer"]["has_button_access"])
        self.assertTrue(groups["user"]["has_button_access"])

        # global 'default_no_include': portal groups are cleared, users are not
        self._set_global_default("default_no_include")
        groups = groups_by_name()
        self.assertFalse(groups["portal"]["has_button_access"])
        self.assertFalse(groups["portal"]["button_access"])
        self.assertFalse(groups["portal_customer"]["has_button_access"])
        self.assertFalse(groups["portal_customer"]["button_access"])
        self.assertTrue(groups["user"]["has_button_access"])
