To post a Markdown note from a record's chatter, open **Log note** (or the full note composer), paste the text copied from ChatGPT, Claude, OpenWebUI, or another chat tool, and click **Markdown**. In the full composer, the button is next to the existing AI button in the footer. It is enabled when Markdown syntax is detected. Review the formatted content, then post the note.

For an internal note already posted with raw Markdown, open the message's **⋮** menu and choose **Convert Markdown**. You can also edit the note and use the Markdown control in the editor. The menu action is only shown while Markdown source is detected, so converting the same note twice is avoided.

Headings, emphasis, lists, links, tables, and fenced code blocks are converted to HTML. Ordinary notes and outgoing messages keep their normal behavior. Generated HTML is sanitized before it is stored.

The Python-Markdown library must be installed in the Python environment used by Odoo; the module declares it as an external dependency.
