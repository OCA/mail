Go to *Settings > General Settings > Emails* and set **Portal links in
notification emails** to *Default No Portal Link* or *Default Show Portal
Link* (default). Alternatively, set the system parameter
`mail_no_portal_link.portal_link_default` to `default_no_include` or
`default_include`.

To override the global default for a specific mail template, open the
template (e.g. *Settings > Technical > Email Templates*), go to the
*Settings* tab and set **Portal link** to *Include portal link* or
*Do not include portal link* (*Default (from general settings)* follows the
global setting).

The template setting is applied whenever the template is used to send a
notification email: from the chatter composer, via
`message_post_with_source`, or through flows that render the template body
and post the message directly (e.g. the invoice **Send** button on
`account.move`).
