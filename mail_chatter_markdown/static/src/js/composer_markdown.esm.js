/* @odoo-module */

import {Composer} from "@mail/core/common/composer";
import {MailComposerChatGPT} from "@mail/core/web/mail_composer_chatgpt";
import {Message} from "@mail/core/common/message_model";
import {Store} from "@mail/core/common/store_service";
import {_t} from "@web/core/l10n/translation";
import {convertBrToLineBreak} from "@mail/utils/common/format";
import {markup} from "@odoo/owl";
import {patch} from "@web/core/utils/patch";
import {rpc} from "@web/core/network/rpc";

patch(Composer.prototype, {
    setup() {
        super.setup(...arguments);
        this.state.isMarkdownMode = false;
    },

    get postData() {
        return {
            ...super.postData,
            markdownMode: this.state.isMarkdownMode,
        };
    },

    toggleMarkdownMode() {
        this.state.isMarkdownMode = !this.state.isMarkdownMode;
    },

    async sendMessage() {
        await super.sendMessage(...arguments);
        if (!this.props.composer.text) {
            this.state.isMarkdownMode = false;
        }
    },

    async editMessage() {
        const composer = this.props.composer;
        if (!this.state.isMarkdownMode || !composer.message?.is_note) {
            return super.editMessage(...arguments);
        }
        if (this.askDeleteFromEdit) {
            return super.editMessage(...arguments);
        }
        await this.processMessage(async (value) => {
            await composer.message.edit(value, composer.attachments, {
                mentionedChannels: composer.mentionedChannels,
                mentionedPartners: composer.mentionedPartners,
                markdownMode: true,
            });
        });
        this.suggestion?.clearRawMentions();
        if (!composer.text) {
            this.state.isMarkdownMode = false;
        }
    },
});

patch(Store.prototype, {
    async getMessagePostParams(values) {
        const params = await super.getMessagePostParams(...arguments);
        if (values.postData.markdownMode && values.postData.isNote) {
            // Keep the source text intact until the server-side Markdown parser runs.
            params.post_data.body = values.body;
            params.context = {
                ...params.context,
                mail_chatter_markdown: true,
            };
        }
        return params;
    },
});

patch(Message.prototype, {
    async edit(body, attachments = [], options = {}) {
        if (!options.markdownMode) {
            return super.edit(...arguments);
        }
        if (convertBrToLineBreak(this.body) === body && attachments.length === 0) {
            return;
        }
        const validMentions = this.store.getMentionsFromText(body, {
            mentionedChannels: options.mentionedChannels || [],
            mentionedPartners: options.mentionedPartners || [],
        });
        const hadLink = this.hasLink;
        const allAttachments = attachments.concat(this.attachment_ids);
        const data = await rpc("/mail/message/update_content", {
            attachment_ids: allAttachments.map((attachment) => attachment.id),
            attachment_tokens: allAttachments.map(
                (attachment) => attachment.access_token
            ),
            body,
            message_id: this.id,
            partner_ids: validMentions?.partners?.map((partner) => partner.id),
            ...this.thread.rpcParams,
            markdown_mode: true,
        });
        this.store.insert(data, {html: true});
        if ((hadLink || this.hasLink) && this.store.hasLinkPreviewFeature) {
            rpc("/mail/link_preview", {message_id: this.id}, {silent: true});
        }
        return data;
    },
});

patch(MailComposerChatGPT.prototype, {
    setup() {
        super.setup(...arguments);
        this.markdownBtnLabel = _t("Markdown");
    },

    async onConvertMarkdownButtonClick() {
        const body = this.props.record.data.body || "";
        const converted = await rpc("/mail_chatter_markdown/convert", {body});
        this.props.record.update({body: markup(converted)});
    },
});
