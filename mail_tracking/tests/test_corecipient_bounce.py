# Copyright 2026
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html).
"""A bounce for ONE recipient must not mark the co-recipients as error.

mail.tracking.email tracks per SMTP send, so a bounce propagates to the
co-recipients' trackings (and recipients without a tracking show 'unknown').
tracking_status() must reconcile against the core mail.notification, which is
per recipient."""

from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestCoRecipientBounce(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        P = cls.env["res.partner"]
        cls.bounced = P.create({"name": "Bounced", "email": "bounced@example.com"})
        cls.untracked = P.create({"name": "Untracked", "email": "new@example.com"})
        cls.delivered = P.create({"name": "Delivered", "email": "ok@example.com"})
        cls.other = P.create({"name": "Other", "email": "other@example.com"})
        cls.recipients = cls.bounced | cls.untracked | cls.delivered | cls.other
        cls.msg = cls.env["mail.message"].create(
            {
                "subject": "Subject",
                "message_type": "email",
                "subtype_id": cls.env.ref("mail.mt_comment").id,
                "model": "res.partner",
                "res_id": cls.bounced.id,
                "partner_ids": [(6, 0, cls.recipients.ids)],
            }
        )
        TE = cls.env["mail.tracking.email"].sudo()
        # One real bounce (bounced) + propagated soft-bounce on co-recipients;
        # untracked has NO tracking at all.
        for p, state in [
            (cls.bounced, "soft-bounced"),
            (cls.delivered, "soft-bounced"),
            (cls.other, "soft-bounced"),
        ]:
            TE.create(
                {
                    "name": "t",
                    "mail_message_id": cls.msg.id,
                    "partner_id": p.id,
                    "recipient": p.email,
                    "state": state,
                }
            )
        # Core mail.notification: per recipient, reliable.
        N = cls.env["mail.notification"].sudo()
        for p, st in [
            (cls.bounced, "bounce"),
            (cls.untracked, "sent"),
            (cls.delivered, "sent"),
            (cls.other, "sent"),
        ]:
            N.create(
                {
                    "mail_message_id": cls.msg.id,
                    "res_partner_id": p.id,
                    "notification_type": "email",
                    "notification_status": st,
                }
            )

    def _status_by_partner(self):
        return {e["partner_id"]: e["status"] for e in self.msg.tracking_status()}

    def test_only_real_bounce_shows_error(self):
        st = self._status_by_partner()
        self.assertEqual(st[self.bounced.id], "error", "the real bounce stays error")
        self.assertEqual(
            st[self.untracked.id],
            "sent",
            "no-tracking co-recipient delivered by core must be 'sent', not 'unknown'",
        )
        self.assertEqual(
            st[self.delivered.id],
            "sent",
            "co-recipient delivered by core must not inherit the bounce",
        )
        self.assertEqual(
            st[self.other.id],
            "sent",
            "co-recipient delivered by core must not inherit the bounce",
        )
