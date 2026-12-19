To configure this module, you need to:

1.  In AhaSend, verify your sending domain and create SMTP credentials.
    Set them up as the outgoing mail server in Odoo.
2.  Set up the AhaSend account in *Settings \> General Settings \>
    Emails*, as the *AhaSend* module (`mail_ahasend`)
    describes. The API key needs these scopes: `accounts:read`,
    `messages:read:all`, `suppressions:read`, `suppressions:write`,
    `suppressions:delete`, `webhooks:write:all` and
    `webhooks:delete:all`.
3.  In the *AhaSend delivery tracking* box, click *Connect tracking*. Odoo creates the
    webhook in AhaSend and stores its signing secret. *Disconnect
    tracking* deletes it again. With a *Sending domain* set, the webhook
    and the suppression actions are limited to that domain.

To create the webhook in the AhaSend dashboard instead, turn on
developer mode and use *Manual webhook setup* in the *AhaSend delivery tracking* box:
copy the *Endpoint URL*
(`https://<your-odoo>/mail/tracking/ahasend/<database>/<mail server ID>`) into the
webhook's endpoint URL, send all events or at least the message events
and *Suppression Created*, and copy the webhook's secret into *Webhook
secret*.

The webhook belongs to the mail server that holds the AhaSend account,
and each AhaSend mail server has its own webhook and secret. For a
second AhaSend account, use *Connect tracking* on the *AhaSend* tab of
its outgoing mail server.

A suppression that you add from a contact lasts 365 days.

This module needs the OCA module *Job Queue* (`queue_job`) with a running
job runner: `server_wide_modules = web,queue_job` in the Odoo configuration
and at least one worker, as the *Job Queue* module describes. On Odoo.sh,
use the OCA module `queue_job_cron_jobrunner` instead, where it exists for
your Odoo version.

Odoo can send an email before the transaction that creates its tracking
record is committed, for example in a scheduled action that commits once at
the end. AhaSend's webhook can then arrive before Odoo knows the email. An
event that may be for such an email (same AhaSend account, a sending domain
of the mail server, a Message-ID made by Odoo) is answered at once and held in
a job of the channel `root.ahasend`. The job looks for the email again after
about 10 seconds, then after waits that double up to 10 minutes, and applies
the event once the email is there. After 2 hours it gives up quietly. Events that clearly belong to mail of another system are dropped as
before.

Every hour, the scheduled action *AhaSend: sync delivery statuses* asks
AhaSend for the status of the emails of the last 2 days that are still
*Sent* or *Deferred*, as a backstop for events that never reached Odoo. It
skips mail servers whose tracking is not connected.

The full setup guide is at <https://ahasend.com/docs/guides/odoo>.
