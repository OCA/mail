import {
    PhoneField,
    phoneField,
    phoneFieldProps,
} from "@web/views/fields/phone/phone_field";
import {_t} from "@web/core/l10n/translation";
import {patch} from "@web/core/utils/patch";
import {t} from "@odoo/owl";
import {useService} from "@web/core/utils/hooks";
import {user} from "@web/core/user";

Object.assign(phoneFieldProps, {
    enableButton: t.boolean().optional(true),
});

patch(PhoneField.prototype, {
    setup() {
        super.setup();
        this.action = useService("action");
    },
    get actionButtons() {
        if (!this.props.enableButton || !this.value) {
            return super.actionButtons;
        }
        return [
            ...super.actionButtons,
            {
                icon: "oi_whatsapp",
                onSelected: () => this.onClickSendWhatsapp(),
                name: _t("WhatsApp"),
            },
        ];
    },
    async onClickSendWhatsapp() {
        await this.props.record.save();
        this.action.doAction(
            {
                type: "ir.actions.act_window",
                target: "new",
                name: _t("Send WhatsApp Message"),
                res_model: "whatsapp.composer",
                views: [[false, "form"]],
                context: {
                    ...user.context,
                    default_res_model: this.props.record.resModel,
                    default_res_id: this.props.record.resId,
                    default_number_field_name: this.props.name,
                },
            },
            {
                onClose: () => this.props.record.load(),
            }
        );
    },
});

patch(phoneField, {
    extractProps({options}) {
        const props = super.extractProps(...arguments);
        props.enableButton = options.enable_sms;
        return props;
    },
});
