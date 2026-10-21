# Copyright 2026 Camptocamp SA
# @author Simone Orsi <simahawk@gmail.com>
# License LGPL-3.0 or later (http://www.gnu.org/licenses/lgpl).

import re

from psycopg2.errors import UniqueViolation

from odoo.exceptions import ValidationError
from odoo.tests import TransactionCase
from odoo.tools import mute_logger


class TestResCompanyMail(TransactionCase):
    def _get_email(self, department: str, company=None) -> str:
        if company is None:
            company = self.env.company
        return company.get_department_email(department)

    def test_create_valid_email(self):
        """A valid address on a department is stored as given."""
        mail = self.env["res.company.mail"].create(
            [{"department": "sale", "email": "sales@example.com"}]
        )
        self.assertEqual(mail.company_id, self.env.company)
        self.assertEqual(mail.email, "sales@example.com")

    def test_invalid_email_raises(self):
        """A malformed address is rejected with a ValidationError."""
        with self.assertRaisesRegex(
            ValidationError, "'not-an-email' is not a valid email address."
        ):
            self.env["res.company.mail"].create(
                [{"department": "sale", "email": "not-an-email"}]
            )

    def test_multiple_addresses_raise(self):
        """Several addresses in one field are rejected (strict check)."""
        with self.assertRaisesRegex(
            ValidationError,
            "'a@example.com, b@example.com' is not a valid email address.",
        ):
            self.env["res.company.mail"].create(
                [{"department": "sale", "email": "a@example.com, b@example.com"}]
            )

    @mute_logger("odoo.sql_db")
    def test_one_email_per_department(self):
        """A company cannot have two emails for the same department."""
        self.env["res.company.mail"].create(
            [
                {
                    "department": "purchase",
                    "email": "p1@example.com",
                    "company_id": self.env.company.id,
                }
            ]
        )
        with self.assertRaisesRegex(
            UniqueViolation,
            re.escape(
                f"Key (company_id, department)=({self.env.company.id}, purchase)"
                f" already exists."
            ),
        ):
            self.env["res.company.mail"].create(
                [
                    {
                        "department": "purchase",
                        "email": "p2@example.com",
                        "company_id": self.env.company.id,
                    }
                ]
            )

    def test_get_department_email_returns_configured(self):
        """get_department_email returns the address configured for the department."""
        self.env["res.company.mail"].create(
            [{"department": "accounting", "email": "acc@example.com"}]
        )
        email = self._get_email("accounting")
        self.assertEqual(email, "acc@example.com")

    def test_get_department_email_missing_returns_empty_string(self):
        """get_department_email returns '' when no address is configured."""
        self.assertEqual(self._get_email("logistics"), "")

    def test_get_department_email_invalid_returns_empty_string(self):
        """get_department_email returns '' when the department key is invalid."""
        with self.assertLogs(
            "odoo.addons.mail_company_department.models.res_company", "WARNING"
        ) as log:
            self.assertEqual(self._get_email("invalid-department"), "")
        self.assertEqual(len(log.records), 1)
        self.assertEqual(
            log.records[0].msg, "Invalid department key 'invalid-department'"
        )
        self.assertEqual(log.records[0].levelname, "WARNING")
