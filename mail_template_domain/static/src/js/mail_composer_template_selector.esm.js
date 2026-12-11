import {_t} from "@web/core/l10n/translation";
import {MailComposerTemplateSelector} from "@mail/core/web/mail_composer_template_selector";
import {patch} from "@web/core/utils/patch";
import {Domain} from "@web/core/domain";
import {user} from "@web/core/user";
import {SelectCreateDialog} from "@web/views/view_dialogs/select_create_dialog";

patch(MailComposerTemplateSelector.prototype, {
    _getTemplateDomain() {
        const {render_model, domain_template_id} = this.props.record.data;
        return Domain.and([
            [["model", "=", render_model]],
            domain_template_id || [],
        ]).toList();
    },
    async fetchTemplates() {
        // Override the core method to also apply the domain defined in the domain_template_id field provided by this module.
        const domain = this._getTemplateDomain();
        const fields = ["display_name"];
        const templates = await this.orm.searchRead(
            "mail.template",
            [...domain, ["user_id", "=", user.userId]],
            fields,
            {limit: this.limit}
        );
        if (templates.length < this.limit) {
            templates.push(
                ...(await this.orm.searchRead(
                    "mail.template",
                    [...domain, ["user_id", "=", false]],
                    fields,
                    {limit: this.limit - templates.length}
                ))
            );
        }
        this.state.templates = templates;
    },
    onSelectTemplateSearchMoreBtnClick() {
        // Override the core method to also apply the domain defined in the domain_template_id field provided by this module.
        this.env.services.dialog.add(SelectCreateDialog, {
            resModel: "mail.template",
            title: _t("Select a Template"),
            multiSelect: false,
            noCreate: true,
            domain: [...this._getTemplateDomain()],
            onSelected: async (templateIds) => {
                await this.props.record.update({
                    template_id: {id: templateIds[0]},
                });
            },
        });
    },
});
