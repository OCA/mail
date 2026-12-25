// Copyright 2026 AhaSend B.V.
// License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

// An error answer of AhaSend (AhaSendError in models/ir_mail_server.py) is a
// UserError, but the web client picks its dialog by the exact class name.
// Without this, it shows a server error with a traceback instead of the
// message.
import {WarningDialog, odooExceptionTitleMap} from "@web/core/errors/error_dialogs";
import {_t} from "@web/core/l10n/translation";
import {registry} from "@web/core/registry";

const AHASEND_ERROR = "odoo.addons.mail_ahasend.models.ir_mail_server.AhaSendError";

odooExceptionTitleMap.set(AHASEND_ERROR, _t("AhaSend"));
registry.category("error_dialogs").add(AHASEND_ERROR, WarningDialog);
