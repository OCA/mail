import {Message} from "@mail/core/common/message_model";
import {patch} from "@web/core/utils/patch";
import {url} from "@web/core/utils/urls";

patch(Message.prototype, {
    get authorAvatarUrl() {
        if (this.gateway_type === "whatsapp" && !this.author) {
            return url("/mail_gateway_whatsapp/static/description/icon.png");
        }
        return super.authorAvatarUrl;
    },
});
