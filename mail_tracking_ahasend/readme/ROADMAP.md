- AhaSend has no email validation API, so there is no equivalent of the
  mailbox validity check of *mail_tracking_mailgun*.
- Two Odoo databases that share an AhaSend account and a sending domain
  cannot be told apart. Each holds the events of the other database's
  mail, retries them until the waiting time ends, then drops them.
