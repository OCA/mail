# Copyright 2026 Semper Connect
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
{
    "name": "Mail Chatter Markdown",
    "summary": "Format pasted Markdown as HTML in chatter notes",
    "version": "18.0.1.0.0",
    "category": "Productivity/Discuss",
    "author": "Semper Connect, Odoo Community Association (OCA)",
    "website": "https://github.com/OCA/mail",
    "license": "AGPL-3",
    "depends": ["mail"],
    "external_dependencies": {"python": ["markdown"]},
    "assets": {
        "web.assets_backend": [
            "mail_chatter_markdown/static/src/js/composer_markdown.esm.js",
            "mail_chatter_markdown/static/src/xml/composer_markdown.xml",
        ],
    },
    "installable": True,
}
