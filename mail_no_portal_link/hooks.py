# Copyright 2026 Open Eye Development <https://openeyedev.eu>.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).


def post_init_hook(env):
    """Set the global default to "show portal links", so that installing the
    module does not change the emails that are sent out.

    When tests are enabled, the test model mail.no.portal.link.test is
    registered (imported from the module __init__.py, see there). Give it an
    access rule here: Odoo checks for missing access rules right after this
    hook runs and logs a WARNING for every model without one, and OCA CI fails
    on such warnings. Production installs never register the test model, so no
    rule is created (and no dangling reference) there.
    """
    env["ir.config_parameter"].sudo().set_param(
        "mail_no_portal_link.portal_link_default", "default_include"
    )
    test_model = "mail.no.portal.link.test"
    if test_model in env.registry.models:
        access = env["ir.model.access"].sudo()
        if not access.search_count([("model_id.model", "=", test_model)]):
            model = env["ir.model"].sudo().search([("model", "=", test_model)])
            # No external id on purpose: records with a module xmlid that was
            # not loaded from a data file are removed again at the end of the
            # module load. Without an xmlid the rule simply survives.
            access.create(
                {
                    "name": f"{test_model} test model",
                    "model_id": model.id,
                    "group_id": env.ref("base.group_user").id,
                    "perm_read": True,
                    "perm_write": True,
                    "perm_create": True,
                    "perm_unlink": True,
                }
            )
