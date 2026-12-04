# Copyright 2026 Odoo Community Association (OCA)
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl.html).
{
    "name": "Mail Notification Mark All as Read",
    "version": "18.0.1.0.0",
    "category": "Productivity/Discuss",
    "development_status": "Beta",
    "summary": "Mark all inbox notifications as read from the messaging menu.",
    "author": "Odoo Community Association (OCA)",
    "website": "https://github.com/OCA/mail",
    "images": ["static/description/icon.png"],
    "license": "AGPL-3",
    "application": False,
    "preloadable": True,
    "depends": ["mail"],
    "assets": {
        "web.assets_backend": [
            "mail_notification_mark_all_read/static/src/**/*.esm.js",
            "mail_notification_mark_all_read/static/src/**/*.xml",
        ],
        "web.assets_unit_tests": [
            "mail_notification_mark_all_read/static/tests/**/*.test.js",
        ],
    },
    "installable": True,
    "auto_install": False,
}
