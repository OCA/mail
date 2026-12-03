{
    "name": "Mail Security Notification Config",
    "summary": "Choose which account security update emails are sent to users",
    "version": "18.0.1.0.0",
    "category": "Social",
    "website": "https://github.com/OCA/mail",
    "author": "Ecosoft, Odoo Community Association (OCA)",
    "license": "AGPL-3",
    "installable": True,
    "depends": [
        "auth_totp_mail",
    ],
    "data": [
        "views/res_config_settings_views.xml",
    ],
}
