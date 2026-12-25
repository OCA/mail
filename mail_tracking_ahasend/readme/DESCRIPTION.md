This module connects the mail tracking of *mail_tracking* with
[AhaSend](https://ahasend.com), a European transactional email service.

Odoo sends its mail through AhaSend over SMTP. AhaSend then reports what
happened to each email through a webhook: delivered, deferred, bounced,
failed, suppressed, opened, clicked, unsubscribed or marked as spam. The
module turns these reports into mail tracking events, so the tracking
status in Odoo shows what happened after the email left Odoo.

It also adds a button to fetch the status of an email from AhaSend, and
buttons on contacts to check, add and remove an address in the AhaSend
suppression list.

A recipient who unsubscribes with the AhaSend unsubscribe link, or who
reports an email as spam, is put on Odoo's blacklist, so that the
mailings of Email Marketing skip the address too.

With the OCA module *Mail tracking for mass mailing*
(`mail_tracking_mass_mailing`), the events also show in the statistics
of a mailing. It comes from the same repository as *mail_tracking*, and
installs itself next to Email Marketing when it is in the addons path.
