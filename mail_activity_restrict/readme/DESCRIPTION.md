When the option "Restrict Write to Assigned User" is enabled on an activity type,
only the assigned user can edit, mark as done, cancel or delete activities of that
type. For other users the chatter hides these buttons.

The restriction is enforced through the activity access check, so it applies
consistently to write, done and cancel flows. Anybody allowed to create an
activity may still assign it to another user; afterwards only the assigned user
can hand it over to somebody else.

Because the check applies to every write made as the current user, a flagged
type also refuses writes that business code makes on behalf of a user who is
not the assignee: for example approval flows that close or reschedule their
activities (`activity_feedback`, `activity_unlink`, `activity_reschedule`) when
a manager approves, or the synchronisation of meeting activities with their
calendar events. Enable the option only on dedicated activity types, not on
generic types such as To Do or Meeting, or on types used by approval flows.
