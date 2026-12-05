When a notification is disabled for the company of a user, changing that
setting on the user no longer sends the *Security Update* email.

Disabling the password notification also stops the email sent after a user
resets their own password.

The settings are read from the main company (`company_id`) of the user whose
account changes, not from the company active in the session.
