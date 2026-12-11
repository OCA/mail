import json

from odoo.addons.base.tests.common import BaseCommon


class TestMailTemplateDomain(BaseCommon):
    _test_user_groups = None

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.partner_company = cls.env["res.partner"].create(
            {"name": "Test company partner", "vat": "ES1234567"}
        )
        cls.partner_individual = cls.env["res.partner"].create(
            {"name": "Test individual partner"}
        )
        model_id = cls.env["ir.model"]._get("res.partner").id
        cls.template_no_domain = cls.env["mail.template"].create(
            {
                "name": "Template no domain",
                "model_id": model_id,
            }
        )
        cls.template_company = cls.env["mail.template"].create(
            {
                "name": "Template company",
                "model_id": model_id,
                "filter_model": True,
                "filter_domain": "[('is_company', '=', True)]",
            }
        )
        cls.template_no_match = cls.env["mail.template"].create(
            {
                "name": "Template no match",
                "model_id": model_id,
                "filter_model": True,
                "filter_domain": "[('id', '<', 0)]",
            }
        )

    def _search_templates(self, records):
        composer = self.env["mail.compose.message"].create(
            {
                "model": records._name,
                "res_ids": json.dumps(records.ids),
                "composition_mode": "comment",
            }
        )
        return self.env["mail.template"].search(composer.domain_template_id)

    def test_templates_partner_company(self):
        templates = self._search_templates(self.partner_company)
        self.assertIn(self.template_no_domain, templates)
        self.assertIn(self.template_company, templates)
        self.assertNotIn(self.template_no_match, templates)

    def test_templates_partner_individual(self):
        templates = self._search_templates(self.partner_individual)
        self.assertIn(self.template_no_domain, templates)
        self.assertNotIn(self.template_company, templates)
        self.assertNotIn(self.template_no_match, templates)

    def test_template_domain_all_records_match(self):
        """Template appears only when ALL selected records match the domain."""
        partner_company2 = self.env["res.partner"].create(
            {"name": "Test company 2", "vat": "1234568B"}
        )
        templates = self._search_templates(self.partner_company | partner_company2)
        self.assertIn(self.template_company, templates)
        self.assertIn(self.template_no_domain, templates)
        self.assertNotIn(self.template_no_match, templates)

    def test_template_domain_not_all_records_match(self):
        """Template hidden when at least one selected record does not match."""
        templates = self._search_templates(
            self.partner_company | self.partner_individual
        )
        self.assertNotIn(self.template_company, templates)
        self.assertIn(self.template_no_domain, templates)
        self.assertNotIn(self.template_no_match, templates)

    def test_composer_without_model(self):
        """The composer must not crash when it has no model."""
        composer = self.env["mail.compose.message"].create(
            {"composition_mode": "comment"}
        )
        self.assertFalse(composer.domain_template_id)
