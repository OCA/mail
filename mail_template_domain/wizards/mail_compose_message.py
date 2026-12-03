import ast

from odoo import api, fields, models
from odoo.fields import Domain
from odoo.tools.safe_eval import safe_eval


class MailComposeMessage(models.TransientModel):
    _inherit = "mail.compose.message"

    domain_template_id = fields.Json(compute="_compute_domain_template_id")
    # add domain to the existing field
    template_id = fields.Many2one(domain="domain_template_id")

    @api.depends("res_ids", "model")
    def _compute_domain_template_id(self):
        mail_template_model = self.env["mail.template"]
        for item in self:
            item.domain_template_id = []
            if not item.model:
                continue
            if not item.res_ids:
                res_ids = []
            elif isinstance(item.res_ids, list):
                res_ids = item.res_ids
            elif isinstance(item.res_ids, str):
                res_ids = ast.literal_eval(item.res_ids)
            records = self.env[item.model].browse(res_ids)
            if not records.exists():
                item.domain_template_id = []
                continue
            domain = Domain("model", "=", item.model) & (
                Domain("user_id", "=", False) | Domain("user_id", "=", self.env.uid)
            )
            full_templates = mail_template_model.search(domain)
            valid_templates = mail_template_model
            eval_context = {
                "uid": self.env.uid,
                "user": self.env.user,
                "context_today": lambda item=item: fields.Date.context_today(item),
            }
            for template in full_templates:
                if not template.filter_model or not template.filter_domain:
                    valid_templates += template
                    continue
                domain = template.filter_domain
                if isinstance(domain, str):
                    domain = safe_eval(domain, eval_context)
                records_ok = records.filtered_domain(domain)
                if len(records) == len(records_ok):
                    valid_templates += template
            domain = [("id", "in", valid_templates.ids)]
            item.domain_template_id = domain
