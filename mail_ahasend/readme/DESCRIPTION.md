This module connects Odoo to [AhaSend](https://ahasend.com), the
European transactional email service. You set up the AhaSend account
in the general settings. Odoo keeps it on an outgoing mail server, and
each mail server can have its own account, so several AhaSend accounts
work next to each other in one database, one per company for example.

The module can create the SMTP credential of a mail server in AhaSend,
and it gives other modules the connection to the AhaSend Management
API. *Mail tracking for AhaSend* (`mail_tracking_ahasend`), in this
repository, uses it to show delivery, bounce, open and click events in
Odoo's mail tracking.

When a database is neutralized, this module removes the AhaSend API
keys from the copy, so that the copy cannot act on the production
account.
