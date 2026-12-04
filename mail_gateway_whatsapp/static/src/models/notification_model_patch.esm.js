import {GATEWAY_ICONS} from "@mail_gateway/models/mail_gateway_model.esm";
import {Notification} from "@mail/core/common/notification_model";
import {_t} from "@web/core/l10n/translation";
import {patch} from "@web/core/utils/patch";

GATEWAY_ICONS.whatsapp = "oi_whatsapp";

const WHATSAPP_STATUS_ICONS = {
    sent: "check",
    delivered: "check_circle",
    read: "check_circle",
};

patch(Notification.prototype, {
    setup() {
        super.setup(...arguments);
        /** @type {string|false|undefined} */
        this.whatsapp_status = undefined;
    },
    get isWhatsappSent() {
        return this.gateway_type === "whatsapp" && this.notification_status === "sent";
    },
    get statusIcon() {
        if (this.isWhatsappSent && this.whatsapp_status) {
            return WHATSAPP_STATUS_ICONS[this.whatsapp_status];
        }
        return super.statusIcon;
    },
    get statusClass() {
        if (this.isWhatsappSent && this.whatsapp_status === "read") {
            return "text-info";
        }
        return super.statusClass;
    },
    get statusTitle() {
        if (!this.isWhatsappSent) {
            return super.statusTitle;
        }
        switch (this.whatsapp_status) {
            case "delivered":
                return _t("Delivered");
            case "read":
                return _t("Read");
        }
        return _t("Sent");
    },
});
