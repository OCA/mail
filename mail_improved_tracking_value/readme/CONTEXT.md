Since 17.0, Odoo tracks many2many and one2many fields natively, so this module
was not migrated after 16.0
([#1359](https://github.com/OCA/social/pull/1359),
[#1465](https://github.com/OCA/social/pull/1465),
[#1466](https://github.com/OCA/social/pull/1466)). Odoo only stores the names
of the records, so the module keeps the part Odoo does not cover: the ids.
