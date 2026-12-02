Read the ids of the tracked changes of any tracked many2many or one2many
field, for example the tags of the applicants (`hr_recruitment`):

```python
field = env["ir.model.fields"]._get("hr.applicant", "categ_ids")
env["mail.tracking.value"].search_read(
    [("field_id", "=", field.id)],
    ["old_value_ids", "new_value_ids", "old_value_char", "new_value_char"],
)
# [{'old_value_ids': [1], 'new_value_ids': [1, 2],
#   'old_value_char': 'Tag A', 'new_value_char': 'Tag A, Tag B', ...}]
```

`old_value_ids` and `new_value_ids` are lists of ids; a side without records is
stored empty and reads as `False`.
