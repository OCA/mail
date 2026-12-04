import {MessagingMenu} from "@mail/core/public_web/messaging_menu";
import {getActiveHotkey} from "@web/core/hotkeys/hotkey_service";
import {patch} from "@web/core/utils/patch";
import {useRef} from "@odoo/owl";

patch(MessagingMenu.prototype, {
    setup() {
        super.setup(...arguments);
        this.markAllAsReadButton = useRef("mark-all-as-read");
        this.messagingMenuTrigger = useRef("messaging-menu-trigger");
    },
    get showMarkAllInboxNotificationsAsRead() {
        return (
            !this.env.inDiscussApp &&
            this.store.discuss.activeTab === "main" &&
            this.store.inbox.counter > 0
        );
    },
    async markAllInboxNotificationsAsRead() {
        if (document.activeElement === this.markAllAsReadButton.el) {
            // Move focus before the unread counter update removes the focused button.
            this.messagingMenuTrigger.el?.focus();
        }
        await this.env.services.orm.silent.call("mail.message", "mark_all_as_read", []);
    },
    onKeydown(ev) {
        const button = this.markAllAsReadButton.el;
        const trigger = this.messagingMenuTrigger.el;
        const hotkey = getActiveHotkey(ev);
        if (
            button &&
            hotkey === "tab" &&
            (ev.target === trigger ||
                ev.target.matches?.(".o-mail-MessagingMenu-headerFilter.o-active"))
        ) {
            this.state.activeIndex = null;
            ev.preventDefault();
            ev.stopPropagation();
            button.focus();
            return;
        }
        if (button && ev.target === button) {
            if (hotkey === "enter") {
                ev.preventDefault();
                ev.stopPropagation();
                button.click();
                return;
            }
            if (["tab", "arrowdown", "arrowup"].includes(hotkey)) {
                this.state.activeIndex = null;
                ev.preventDefault();
                ev.stopPropagation();
                this.notificationList.el?.children[0]?.focus();
                return;
            }
        }
        return super.onKeydown(...arguments);
    },
});
