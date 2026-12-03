import {MailComposerTemplateSelector} from "@mail/core/web/mail_composer_template_selector";
import {patch} from "@web/core/utils/patch";

patch(MailComposerTemplateSelector.prototype, {
    async fetchTemplates() {
        await super.fetchTemplates();
        const templates = this.state.templates || [];
        const domain = this.props.record.data.domain_template_id;
        if (!domain || !domain.length) {
            return;
        }
        const templates2 = await this.orm.searchRead("mail.template", domain, [
            "display_name",
        ]);
        const validIds = new Set(templates2.map((t) => t.id));
        this.state.templates = templates.filter((t) => validIds.has(t.id));
    },
});
