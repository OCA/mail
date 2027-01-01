/* @odoo-module */

import {markup, toRaw, useState} from "@odoo/owl";
import {Composer} from "@mail/core/common/composer";
import {MailComposerChatGPT} from "@mail/core/web/mail_composer_chatgpt";
import {Message} from "@mail/core/common/message_model";
import {Store} from "@mail/core/common/store_service";
import {_t} from "@web/core/l10n/translation";
import {convertBrToLineBreak} from "@mail/utils/common/format";
import {messageActionsRegistry} from "@mail/core/common/message_actions";
import {patch} from "@web/core/utils/patch";
import {rpc} from "@web/core/network/rpc";

const MARKDOWN_SOURCE_REGEXP =
    /(^|\n)\s{0,3}(?:#{1,6}\s|[-*+]\s|\d+[.)]\s|>\s|```|\|[^|\n]+\|)|(?:\*\*[^*]+\*\*|__[^_]+__|`[^`]+`)/m;

function hasMarkdownSource(content) {
    const container = document.createElement("div");
    container.innerHTML = String(content || "");
    return MARKDOWN_SOURCE_REGEXP.test(
        container.innerText || container.textContent || ""
    );
}

patch(Composer.prototype, {
    setup() {
        super.setup(...arguments);
        this.state.isMarkdownMode = false;
    },

    get isMarkdownButtonVisible() {
        const composer = this.props.composer;
        if (this.props.type === "note" && !composer.message) {
            return true;
        }
        return Boolean(composer.message?.is_note && hasMarkdownSource(composer.text));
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
        this.markdownState = useState({converting: false});
        this.lastMarkdownResult = null;
    },

    get canConvertMarkdown() {
        const body = String(this.props.record.data.body || "");
        return (
            !this.markdownState.converting &&
            hasMarkdownSource(body) &&
            body !== this.lastMarkdownResult
        );
    },

    async onConvertMarkdownButtonClick() {
        if (!this.canConvertMarkdown) {
            return;
        }
        const body = String(this.props.record.data.body || "");
        this.markdownState.converting = true;
        try {
            const converted = await rpc("/mail_chatter_markdown/convert", {body});
            this.lastMarkdownResult = converted;
            this.props.record.update({body: markup(converted)});
        } finally {
            this.markdownState.converting = false;
        }
    },
});

messageActionsRegistry.add("convert-markdown", {
    condition: (component) =>
        component.props.message.is_note &&
        component.props.message.editable &&
        hasMarkdownSource(component.props.message.body),
    icon: "fa fa-code",
    title: _t("Convert Markdown"),
    onClick: async (component) => {
        const message = toRaw(component.props.message);
        const converted = await rpc("/mail_chatter_markdown/convert", {
            body: message.body,
        });
        const attachments = message.attachment_ids;
        const data = await rpc("/mail/message/update_content", {
            attachment_ids: attachments.map((attachment) => attachment.id),
            attachment_tokens: attachments.map((attachment) => attachment.access_token),
            body: converted,
            message_id: message.id,
            partner_ids: [],
            ...message.thread.rpcParams,
        });
        component.store.insert(data, {html: true});
    },
    sequence: 79,
});
