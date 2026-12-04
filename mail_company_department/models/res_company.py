# Copyright 2026 Camptocamp SA
# @author Simone Orsi <simahawk@gmail.com>
# License LGPL-3.0 or later (http://www.gnu.org/licenses/lgpl).

from logging import getLogger

from odoo import fields, models

_logger = getLogger(__name__)


class ResCompany(models.Model):
    _inherit = "res.company"

    mail_ids = fields.One2many("res.company.mail", "company_id", "Department Emails")

    def get_department_email(self, department: str) -> str:
        """Returns the email configured for a department on this company.

        :param department: key of the department selection, e.g. "sale"
        :return: the email address; if the department key is invalid or no department
            mail is configured for it, returns an empty string instead.
        """
        self.ensure_one()
        if self._is_valid_department_key(department):
            if mail := self.mail_ids.filtered(lambda m: m.department == department)[:1]:
                return mail.email  # ``email`` is a required, Char field
        else:
            _logger.warning(f"Invalid department key '{department}'")
        return ""

    def _is_valid_department_key(self, department: str) -> bool:
        """Return True if the department key is valid.

        :param department: key to test against ``res.company.mail.department`` selection
        :return: True if the key is valid, False otherwise
        """
        return department in self._get_valid_department_keys()

    def _get_valid_department_keys(self) -> list[str]:
        """Return a list of valid department keys.

        :return: list of valid keys for ``res.company.mail.department`` selection
        """
        env = self.env
        return env["res.company.mail"]._fields["department"].get_values(env)
