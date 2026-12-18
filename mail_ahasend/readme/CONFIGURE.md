To configure this module, you need to:

1.  In AhaSend, verify your sending domain and create an API key. The
    scopes it needs depend on the AhaSend modules you install; each
    module's configuration lists them. Note your account ID and the
    secret key of the API key.
2.  In Odoo, go to *Settings \> General Settings \> Emails* and turn
    on *Use AhaSend*.
3.  Fill in the account ID and the secret key. Optionally, fill in:
    - *Sending domain*: limits the AhaSend features to one sending
      domain.
    - *Odoo URL*: the public `https://` address AhaSend sends events
      and email to. Odoo uses its own base URL and shows this field
      only while AhaSend cannot reach the address, because it is not an
      `https://` address.

To send the email of Odoo through AhaSend, fill in the sending domain
and click *Send through AhaSend* in the *AhaSend sending* box. Odoo creates an SMTP credential in
AhaSend that only sends from that domain, and an outgoing mail server
named *AhaSend* that uses it. For this the API key needs the scopes
`domains:read`, `smtp-credentials:write:all` and
`smtp-credentials:delete:all`. AhaSend accepts a new credential after a
minute or two. The mail server sends for senders on the sending domain:
set the alias domain of your company to that domain, so that Odoo sends
its notifications from it. *Disconnect sending* deletes the credential
and the mail server again. You can also add an outgoing mail server
with an SMTP credential yourself.

When AhaSend must reach Odoo on another address than its base URL, set
the system parameter `ahasend.webhooks_base_url` to that address.

AhaSend calls Odoo without a session, so Odoo must know the database
from the request alone. That works when the server runs one database,
or when `dbfilter` selects one database for the host name AhaSend
calls. On a server that lists several databases for that host name,
Odoo answers AhaSend with 404. The database name at the end of the
AhaSend endpoint URLs does not select the database; it makes Odoo
refuse a delivery that was made for another database.

While AhaSend is turned off in the settings, Odoo refuses the
deliveries of AhaSend.

You can set the timeout of calls to the AhaSend API, in seconds, with
the system parameter `ahasend.timeout` (default: 10). The system
parameter `ahasend.api_url` changes the address of the API, for
testing against another server.

The full setup guide is at <https://ahasend.com/docs/guides/odoo>.
