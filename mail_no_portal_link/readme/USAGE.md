Post a message on any record that portal users or customers follow (e.g. a
sale order, a task, an invoice), or send an email with a mail template (from
the chatter composer, or through flows that render the template and post the
message directly, like the invoice **Send** button): the notification emails
they receive contain the portal access button or not, depending on the
template's **Portal link** setting, or on the global default from the settings
when the template is set to *Default*.

This applies to all chatter notification emails, on every model inheriting
`mail.thread` and `portal.mixin`.
