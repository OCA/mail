The mail tracking screens of *mail_tracking* now show what AhaSend
reports for each email, such as *Delivered*, *Bounced* or *Opened*.
These statuses are not known from a plain SMTP server.

Opens and clicks that AhaSend detects as bots are ignored.

When a webhook was missed, open the tracking record and click *Check
AhaSend* to fetch the current status of the email. AhaSend keeps message
data for a limited time, which depends on your plan and retention
settings.

To catch up on all recent email at once, click *Sync from AhaSend* in
the *AhaSend toolbox* box of the email settings. It checks the
email of the last 2 days that can still get a new status, or of the
last day when AhaSend keeps the message metadata of your account for 1
day. When the sync cannot finish in one run, it keeps what it found and
tells you to run it again.

With several AhaSend accounts, Odoo finds the account of an email by its
sender: the mail server whose *FROM Filtering* covers the sender, else
the first mail server with an AhaSend account. *Sync from AhaSend* in
the settings checks the email of the first account; the *AhaSend* tab of
each outgoing mail server has the same button for its own account.

On a contact, the *AhaSend* buttons next to *Email bounced* let you:

- check whether AhaSend suppresses the address,
- add the address to the AhaSend suppressions,
- remove the address from the AhaSend suppressions.

Only administrators see these buttons and *Check AhaSend*, and only
they can use them.
