# Copyright 2026 AhaSend B.V.
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
{
    "name": "Mail tracking for AhaSend",
    "summary": "Mail tracking and AhaSend webhooks integration",
    "version": "19.0.1.0.0",
    "category": "Social Network",
    "website": "https://github.com/OCA/mail",
    "author": "AhaSend B.V., Odoo Community Association (OCA)",
    "maintainers": ["MarkNLD"],
    "development_status": "Beta",
    "license": "AGPL-3",
    "application": False,
    "installable": True,
    "depends": ["mail_ahasend", "mail_tracking", "queue_job"],
    "data": [
        "data/ir_cron.xml",
        "data/queue_job_data.xml",
        "views/mail_tracking_email.xml",
        "views/res_partner.xml",
        "views/ir_mail_server_views.xml",
        "wizards/res_config_settings_views.xml",
    ],
}
