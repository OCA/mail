/* @odoo-module */

import {Composer} from "@mail/core/common/composer";
import {Store} from "@mail/core/common/store_service";
import {patch} from "@web/core/utils/patch";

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
