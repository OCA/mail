Many companies receive orders, delivery notes or requests in a mailbox that
someone reads and copies into Odoo by hand. The mail gateway of Odoo can create
a record from each email, but an alias is tied to one model, and a reply is
posted as a note on the previous record.

That does not fit messages that must first be identified and grouped: the same
sender writes from several addresses, sends a correction as a reply, or
splits an order over several emails.

This module brings those emails into the inbox of `mail_message_import`. Each
one is an independent message, linked to a known sender and grouped with the
rest of its conversation, so that other modules can process them the same way
whether they arrive by email or by any other channel.
