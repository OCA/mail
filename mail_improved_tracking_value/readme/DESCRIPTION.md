This module stores the ids of the records involved in tracked changes of
many2many and one2many fields, in two JSON fields of `mail.tracking.value`:
`old_value_ids` and `new_value_ids`. The names stay in `old_value_char` and
`new_value_char` as Odoo stores them. The ids tell which records were added or
removed even when two records share a name or one is renamed or archived later.

It depends on Discuss Tracking (`mail_tracking`), which defines
`mail.tracking.value` and is installed with this module.
