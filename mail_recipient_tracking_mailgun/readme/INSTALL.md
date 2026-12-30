If you're using a multi-database installation (with or without dbfilter
option) where /web/databse/selector returns a list of more than one
database, then you need to add `mail_recipient_tracking_mailgun` addon to wide
load addons list (by default, only `web` addon), setting `--load`
option.

Example: `--load=web,mail_recipient_tracking,mail_recipient_tracking_mailgun`
