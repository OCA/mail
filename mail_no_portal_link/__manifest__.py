# Copyright 2026 Open Eye Development <https://openeyedev.eu>.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
{
    "name": "Mail No Portal Link",
    "summary": "Configurable suppression of the portal link in notification emails",
    "version": "19.0.1.0.0",
    "category": "Social Network",
    "author": "Open Eye Development,Odoo Community Association (OCA)",
    "website": "https://github.com/OCA/mail",
    "license": "LGPL-3",
    "depends": ["portal"],
    "data": [
        "security/ir.model.access.csv",
        "views/res_config_settings_views.xml",
        "views/mail_template_views.xml",
    ],
    "post_init_hook": "post_init_hook",
    "installable": True,
    "development_status": "Beta",
}
