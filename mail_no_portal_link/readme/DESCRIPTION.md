By default, Odoo includes an access button in notification emails sent to
portal users and shared customers. That button links to the customer portal
(for shared customers, a signed `/mail/view` URL containing an `access_token`,
`pid` and `hash`).

This module makes the inclusion of those portal links configurable:

* globally, with a setting in *Settings > General Settings > Emails*
  (**Portal link in notification emails**): *Default Show Portal Link*
  (the default, so installing this module changes nothing) or
  *Default No Portal Link*;
* per mail template, with the **Portal link** field on the template form:
  *Default (from general settings)*, *Include portal link* or
  *Do not include portal link*.

When portal links are suppressed, notification emails addressed to portal
users and shared customers no longer contain the access button, while internal
users keep their usual backend access button.
