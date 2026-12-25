To configure this module, you need to:

1.  In AhaSend, verify your sending domain and create an API key. The
    scopes it needs depend on the AhaSend modules you install; each
    module's configuration lists them. Note your account ID and the
    secret key of the API key.
2.  In Odoo, go to *Settings \> General Settings \> Emails* and fill
    in the account ID and the secret key in the *Use AhaSend* box.
    Optionally, fill in the *Sending domain*: it limits the AhaSend
    features to one sending domain.

To send the email of Odoo through AhaSend, fill in the sending domain
and click *Send through AhaSend* in the *AhaSend sending* box. Odoo creates an SMTP credential in
AhaSend that only sends from that domain, and turns on the outgoing mail
server named *AhaSend* that uses it. For this the API key needs the scopes
`domains:read`, `smtp-credentials:write:all` and
`smtp-credentials:delete:all`. AhaSend accepts a new credential after a
minute or two. The mail server sends for senders on the sending domain:
set the alias domain of your company to that domain, so that Odoo sends
its notifications from it. *Disconnect sending* deletes the credential
and archives the mail server again. You can also add an outgoing mail server
with an SMTP credential yourself.

Odoo keeps the AhaSend account on that outgoing mail server: the account ID, the secret key and the sending
domain (its *FROM Filtering*). The settings show the first mail server
with an AhaSend account. For a second AhaSend account, for another
company for example, turn on developer mode, add an outgoing mail
server under *Settings \> Technical \> Email \> Outgoing Mail Servers*
and fill in its *AhaSend* tab.

AhaSend reaches Odoo on its base URL (the system parameter
`web.base.url`), which must be a public `https://` address. The settings
warn when it is not.

AhaSend calls Odoo without a session, so Odoo must know the database
from the request alone. That works when the server runs one database,
or when `dbfilter` selects one database for the host name AhaSend
calls. On a server that lists several databases for that host name,
Odoo answers AhaSend with 404. The database name at the end of the
AhaSend endpoint URLs does not select the database; it makes Odoo
refuse a delivery that was made for another database.

To stop using AhaSend, disconnect what Odoo connected in AhaSend and
clear the account ID.

The full setup guide is at <https://ahasend.com/docs/guides/odoo>.
