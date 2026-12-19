# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).

from odoo.tools import config

from . import models
from . import wizards
from .hooks import post_init_hook

if config["test_enable"]:
    # Odoo's test runner imports a module's tests/ package only after the
    # registry has been built for that module, and model classes are only
    # registered into the registry while the module is being loaded. So a new
    # model defined under tests/ would never be registered. Import the test
    # model now, while this module is being loaded, so that it is registered
    # when tests are enabled (and only then: production loads never import it).
    from .tests import test_model  # noqa: F401
