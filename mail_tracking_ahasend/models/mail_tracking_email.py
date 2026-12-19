# Copyright 2026 AhaSend B.V.
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

import logging
import re
from datetime import datetime, timedelta, timezone

from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.tools import email_split, float_compare

from odoo.addons.mail_ahasend.models.ahasend_api import AhaSendError
from odoo.addons.queue_job.exception import RetryableJobError

_logger = logging.getLogger(__name__)

# AhaSend webhook event type: mail.tracking.event type
AHASEND_EVENT_TYPES = {
    "message.delivered": "delivered",
    "message.transient_error": "deferral",
    "message.bounced": "hard_bounce",
    # Retries ran out: the address may still be valid, so it is not marked as
    # bounced on the partner.
    "message.failed": "soft_bounce",
    "message.suppressed": "reject",
    "message.opened": "open",
    "message.clicked": "click",
    "message.unsubscribed": "unsub",
    "message.complained": "spam",
}

# AhaSend message status (Management API): mail.tracking.event type
AHASEND_STATUS_TYPES = {
    "Delivered": "delivered",
    "Opened": "open",
    "Clicked": "click",
    "Deferred": "deferral",
    "Bounced": "hard_bounce",
    "Failed": "soft_bounce",
    "Suppressed": "reject",
}

# Webhooks can arrive out of order: an event of the key type that arrives while
# the tracking is in one of these states is older news, and would move the state
# backwards
STALE_STATES = {
    "deferral": {
        "delivered",
        "opened",
        "rejected",
        "spam",
        "unsub",
        "bounced",
        "soft-bounced",
    },
    "delivered": {"opened", "spam", "unsub"},
}

# Odoo can send an email over SMTP before the transaction that creates its
# tracking record is committed, and AhaSend's webhook can be faster than that
# commit. An event that may be for such an email waits in a job, which looks
# for the tracking record again after a wait that grows from DEFERRED_WAIT_MIN
# to DEFERRED_WAIT_MAX seconds, until the event is older than the number of
# hours in the system parameter ahasend.deferred_event_hours
DEFERRED_EVENT_HOURS = 2
DEFERRED_WAIT_MIN = 10
DEFERRED_WAIT_MAX = 10 * 60
# Part of every Message-ID that Odoo makes
# (odoo.tools.mail.generate_tracking_message_id). The host name that follows
# differs per worker or container, so it is not compared.
ODOO_MESSAGE_ID_MARK = "-openerp-"


# Sync from AhaSend looks back this many days, or less when AhaSend keeps the
# message metadata of the account for a shorter time
SYNC_DAYS = 2
# Tracking states that a later AhaSend status can still change
SYNC_STATES = ("sent", "deferred", "delivered")
# The hourly sync is a backstop for lost webhook events: it checks the emails
# that have no news yet, and leaves opens of delivered emails to the button
CRON_SYNC_STATES = ("sent", "deferred")
# Up to this many emails, the sync asks AhaSend for each email. Above it, the
# sync reads the account's messages of the period page by page, which takes
# far fewer calls.
SYNC_LOOKUPS = 20
SYNC_PAGE_SIZE = 100
# One run reads at most this many pages, to stay within the time of a request
SYNC_PAGES = 100


def _parse_timestamp(value):
    """Return the POSIX timestamp of an RFC 3339 date, or False."""
    if not value:
        return False
    # Python reads at most 6 fractional digits; AhaSend can send 9
    value = re.sub(r"(\.\d{6})\d+", r"\1", value).replace("Z", "+00:00")
    try:
        return datetime.fromisoformat(value).timestamp()
    except ValueError:
        return False


class MailTrackingEmail(models.Model):
    _inherit = "mail.tracking.email"

    @api.model
    def _ahasend_find_tracking(self, message_id_header, recipient):
        """Find the tracking record of the email AhaSend reports on.

        Odoo sends over SMTP with its own Message-ID header, which AhaSend
        keeps, so the Message-ID and the recipient identify the tracking record.

        A mailing of Email Marketing deletes its message once it is sent. With
        the OCA module mail_tracking_mass_mailing, the tracking record then
        still has the mailing trace, which keeps the Message-ID.
        """
        recipients = email_split(recipient or "")
        if not message_id_header or not recipients:
            return self.browse()
        address = recipients[0].lower()
        tracking = self.browse()
        messages = (
            self.env["mail.message"]
            .sudo()
            .with_context(active_test=False)
            .search([("message_id", "=", message_id_header)])
        )
        if messages:
            tracking = self.sudo().search(
                [
                    ("mail_message_id", "in", messages.ids),
                    ("recipient_address", "=", address),
                ],
                order="id desc",
                limit=1,
            )
        if not tracking and "mail_stats_id" in self._fields:
            tracking = self.sudo().search(
                [
                    ("mail_stats_id.message_id", "=", message_id_header),
                    ("recipient_address", "=", address),
                ],
                order="id desc",
                limit=1,
            )
        return tracking

    @api.model
    def _ahasend_suppression_process(self, payload):
        """Keep an address out of Odoo's mailings when its owner asked
        AhaSend to stop.

        AhaSend suppresses an address for the sending domain when the
        recipient unsubscribes with the AhaSend unsubscribe link, or reports
        an email as spam. On Odoo's blacklist, mailings skip the address too.

        :param payload: the decoded body of a ``suppression.created`` webhook
        :return: True when the address was put on the blacklist
        """
        data = payload.get("data") or {}
        if payload.get("type") != "suppression.created":
            return False
        if data.get("origin") != "recipient":
            # A bounce, or a suppression that someone added by hand
            return False
        recipients = email_split(data.get("recipient") or "")
        if not recipients:
            return False
        domains = self.env["ahasend.api"]._ahasend_domains()
        if domains and data.get("sending_domain") not in domains:
            return False
        self.env["mail.blacklist"].sudo()._add(
            recipients[0],
            message=self.env._(
                "The recipient stopped this email in AhaSend: %(reason)s",
                reason=data.get("reason") or self.env._("Unsubscribed"),
            ),
        )
        _logger.info(
            "AhaSend: %s is on the blacklist (%s)", recipients[0], data.get("reason")
        )
        return True

    @api.model
    def _ahasend_metadata(self, event_type, data, timestamp):
        """Map an AhaSend message event to mail.tracking.event metadata."""
        metadata = {"recipient": data.get("recipient")}
        ts = _parse_timestamp(timestamp)
        if ts:
            dt = datetime.fromtimestamp(ts, timezone.utc)
            metadata.update(
                {
                    "timestamp": ts,
                    "time": fields.Datetime.to_string(dt),
                    "date": fields.Date.to_string(dt),
                }
            )
        for key in ("ip", "user_agent", "url"):
            if data.get(key):
                metadata[key] = data[key]
        attempt = data.get("delivery_attempt") or {}
        if event_type in {"hard_bounce", "soft_bounce", "deferral", "reject"}:
            error_type = attempt.get("classification") or (
                str(attempt["smtp_code"]) if attempt.get("smtp_code") else False
            )
            description = attempt.get("response") or False
            details = attempt.get("description") or attempt.get("enhanced_status_code")
            if event_type == "reject":
                error_type = "suppressed"
                description = self.env._("AhaSend suppressed this recipient")
            elif event_type == "soft_bounce" and not description:
                error_type = error_type or "failed"
                description = self.env._("AhaSend stopped retrying delivery")
            metadata.update(
                {
                    "error_type": error_type,
                    "error_description": description,
                    "error_details": details or False,
                    "bounce_type": error_type,
                    "bounce_description": description,
                }
            )
        elif event_type == "spam":
            metadata.update(
                {
                    "error_type": "spam",
                    "error_description": self.env._(
                        "Recipient '%s' marked this email as spam",
                        data.get("recipient"),
                    ),
                }
            )
        return metadata

    @api.model
    def _ahasend_event_maybe_ours(self, payload):
        """Tell whether a message event without a tracking record may be for
        an email that this database sent and has not committed yet.

        Mail of another system on the same AhaSend account is told apart by
        the account, the sending domains of this database and the shape of
        the Message-ID that Odoo makes.

        :param payload: the decoded body of a message webhook
        """
        data = payload.get("data") or {}
        ahasend = self.env["ahasend.api"]
        account_id = ahasend._ahasend_values().account_id
        if (
            account_id
            and data.get("account_id")
            and str(data["account_id"]).lower() != account_id.lower()
        ):
            return False
        # No domains means that this database uses all domains of the account
        domains = [domain.lower() for domain in ahasend._ahasend_domains()]
        if domains:
            senders = email_split(data.get("from") or "")
            if not senders or senders[0].rpartition("@")[2].lower() not in domains:
                return False
        if ODOO_MESSAGE_ID_MARK not in (data.get("message_id_header") or ""):
            return False
        return bool(email_split(data.get("recipient") or ""))

    @api.model
    def _ahasend_event_defer(self, payload, event_id):
        """Hold a message event until the email it is about is committed.

        AhaSend counts a delivery as done once Odoo answers it, so Odoo keeps
        the event in a job of its own. A repeated delivery with the same
        ``webhook-id`` adds no second job.
        """
        data = payload.get("data") or {}
        _logger.info(
            "AhaSend: no tracking yet for %s to %s, %s waits",
            data.get("message_id_header"),
            data.get("recipient"),
            payload.get("type"),
        )
        self.browse().with_delay(
            eta=DEFERRED_WAIT_MIN,
            identity_key=f"ahasend:{event_id}" if event_id else None,
        )._ahasend_event_deferred(payload, event_id, fields.Datetime.now())

    @api.model
    def _ahasend_deferred_event_hours(self):
        """Return how many hours a held event waits for its email."""
        value = (
            self.env["ir.config_parameter"]
            .sudo()
            .get_param("ahasend.deferred_event_hours", DEFERRED_EVENT_HOURS)
        )
        try:
            return float(value)
        except ValueError:
            return DEFERRED_EVENT_HOURS

    @api.model
    def _ahasend_event_deferred(self, payload, event_id, received_at):
        """Apply an AhaSend event that arrived before its email was committed.

        The job runs again while the tracking record is missing, until the
        event is older than the window. Then the email was not sent by this
        database after all, and the job ends without an error.

        :param received_at: when the webhook arrived, in UTC
        """
        data = payload.get("data") or {}
        tracking = self._ahasend_find_tracking(
            data.get("message_id_header"), data.get("recipient")
        )
        if tracking:
            events = self._ahasend_event_process(payload, event_id, tracking=tracking)
            return f"Applied to tracking {tracking.id}: {len(events)} event(s)"
        age = (fields.Datetime.now() - received_at).total_seconds()
        if age < self._ahasend_deferred_event_hours() * 3600:
            # Each wait is as long as the event is old: tries after about 10,
            # 20, 40 and 80 seconds, and so on. The retry counter stays at
            # zero, so the job never ends up failed for this.
            wait = int(min(max(age, DEFERRED_WAIT_MIN), DEFERRED_WAIT_MAX))
            raise RetryableJobError(
                f"No tracking yet for {data.get('message_id_header')}, "
                f"next try in {wait} seconds",
                seconds=wait,
                ignore_retry=True,
            )
        _logger.info(
            "AhaSend: no tracking for %s to %s after %s hours, %s dropped",
            data.get("message_id_header"),
            data.get("recipient"),
            self._ahasend_deferred_event_hours(),
            payload.get("type"),
        )
        return "No tracking found, the event is dropped"

    @api.model
    def _ahasend_event_process(self, payload, event_id, tracking=None, defer=False):
        """Turn one AhaSend message webhook into a mail.tracking.event.

        :param payload: the decoded webhook body
        :param event_id: the ``webhook-id`` header, stable across retries
        :param tracking: the tracking record of the email, when the caller
            knows it; else it is found by Message-ID and recipient
        :param defer: hold an event without a tracking record in a job when
            it may be for an email that is not committed yet; only the
            webhook does this
        :return: the created events, or an empty recordset when the event is
            ignored or held
        """
        events = self.env["mail.tracking.event"]
        event_type = AHASEND_EVENT_TYPES.get(payload.get("type"))
        data = payload.get("data") or {}
        if not event_type:
            _logger.debug("AhaSend: ignoring event type %s", payload.get("type"))
            return events
        if event_type in {"open", "click"} and data.get("is_bot"):
            _logger.debug("AhaSend: ignoring bot %s", event_type)
            return events
        if event_id and events.sudo().search_count(
            [("ahasend_event_id", "=", event_id)], limit=1
        ):
            _logger.debug("AhaSend: event %s already processed", event_id)
            return events
        if tracking is None:
            tracking = self._ahasend_find_tracking(
                data.get("message_id_header"), data.get("recipient")
            )
        if not tracking:
            if defer and self._ahasend_event_maybe_ours(payload):
                self._ahasend_event_defer(payload, event_id)
                return events
            # Mail sent by another system or another database on the account
            _logger.debug(
                "AhaSend: no tracking for %s to %s",
                data.get("message_id_header"),
                data.get("recipient"),
            )
            return events
        if tracking.state in STALE_STATES.get(event_type, ()):
            _logger.debug(
                "AhaSend: %s arrived after %s, ignored", event_type, tracking.state
            )
            return events
        metadata = self._ahasend_metadata(event_type, data, payload.get("timestamp"))
        metadata["ahasend_event_id"] = event_id
        _logger.info(
            "AhaSend: %s for tracking %s (%s)",
            payload.get("type"),
            tracking.id,
            data.get("recipient"),
        )
        # Events also arrive out of order in ways that STALE_STATES does not
        # cover, and held events are applied late. An event older than the
        # newest one on the tracking is recorded with its effects, such as a
        # bounce on the partner, but leaves the state as it is. The sent
        # event carries Odoo's clock, not AhaSend's, so it is not compared.
        # A stored timestamp can be off by a few microseconds: they are
        # compared to the millisecond.
        state = tracking.state
        newest = max(
            tracking.sudo()
            .tracking_event_ids.filtered(lambda event: event.event_type != "sent")
            .mapped("timestamp"),
            default=0,
        )
        events = tracking.event_create(event_type, metadata)
        timestamp = metadata.get("timestamp")
        if (
            timestamp
            and newest
            and float_compare(timestamp, newest, precision_digits=3) < 0
            and tracking.state != state
        ):
            _logger.debug(
                "AhaSend: %s is older than the last event, state stays %s",
                event_type,
                state,
            )
            tracking.sudo().write({"state": state})
        return events

    def action_manual_check_ahasend(self):
        """Fetch the message status from AhaSend, for a missed webhook."""
        self.env["ahasend.api"]._ahasend_check_admin()
        for tracking in self.filtered("message_id"):
            if not tracking._ahasend_check():
                raise UserError(
                    self.env._(
                        "AhaSend has no message with this Message-ID and "
                        "recipient. It may be past its retention period."
                    )
                )
        return True

    def _ahasend_check(self):
        """Record the current AhaSend status of this email.

        :return: False when AhaSend has no message with this Message-ID and
            recipient
        """
        self.ensure_one()
        recipients = email_split(self.recipient or "")
        result = self.env["ahasend.api"]._ahasend_request(
            "GET",
            "/messages",
            params={
                "message_id_header": self.message_id,
                "recipient": recipients[0] if recipients else None,
                "limit": 1,
            },
        )
        messages = result.get("data") or []
        if not messages:
            return False
        self._ahasend_status_process(messages[0])
        return True

    def _ahasend_status_process(self, message):
        """Record the status of an AhaSend message on this tracking record.

        :param message: a message as the Management API returns it
        """
        self.ensure_one()
        event_type = AHASEND_STATUS_TYPES.get(message.get("status"))
        if not event_type:
            return
        tracking = self.sudo()
        # A webhook already reported this status: the API has no news
        if tracking.tracking_event_ids.filtered(
            lambda event: event.event_type == event_type
        ):
            return
        event_id = f"api:{message.get('id')}:{message.get('status')}"
        payload = {
            "type": next(
                key for key, value in AHASEND_EVENT_TYPES.items() if value == event_type
            ),
            "timestamp": message.get("delivered_at") or message.get("updated_at"),
            "data": {
                "recipient": message.get("recipient"),
                "message_id_header": message.get("message_id"),
            },
        }
        tracking._ahasend_event_process(payload, event_id, tracking=tracking)

    @api.model
    def _ahasend_sync_days(self):
        """Return how many days back the sync looks.

        The status of a message is part of its metadata, which AhaSend keeps
        for at least 1 day. How long AhaSend keeps the content of the messages
        does not matter here. An API key without the ``accounts:read`` scope
        cannot read the retention: the sync then looks back SYNC_DAYS, and
        AhaSend has no answer for the emails it no longer knows.
        """
        try:
            account = self.env["ahasend.api"]._ahasend_request("GET", "")
        except AhaSendError as error:
            if error.status != 403:
                raise
            return SYNC_DAYS
        retention = account.get("message_metadata_retention")
        if isinstance(retention, int) and retention > 0:
            return min(SYNC_DAYS, retention)
        return SYNC_DAYS

    @api.model
    def _ahasend_sync_cron(self):
        """Catch up on lost webhook events every hour.

        Nothing happens while AhaSend or its tracking is not connected. An
        error of AhaSend is logged: the next run tries again.
        """
        icp = self.env["ir.config_parameter"].sudo()
        if (
            not icp.get_param("ahasend.enabled")
            or not icp.get_param("ahasend.webhook_secret")
            or not self.env["ahasend.api"]._ahasend_values().api_key
        ):
            return
        try:
            self._ahasend_sync(states=CRON_SYNC_STATES)
        except UserError as error:
            # Also an AhaSendError, which is a UserError
            _logger.warning("AhaSend: the scheduled sync failed: %s", error)

    @api.model
    def _ahasend_sync(self, states=SYNC_STATES):
        """Fetch the AhaSend status of the recent emails that can still change.

        This catches up on webhook events that Odoo missed, for example while
        it was down or before tracking was connected.

        When AhaSend stops answering during the run, or the account has more
        messages than one run reads, the statuses found so far are kept and
        ``complete`` is False.

        :param states: the tracking states to check
        :return: a dict with ``days``, ``checked`` (the emails that can still
            change), ``updated`` (those with a new state) and ``complete``
        """
        days = self._ahasend_sync_days()
        since = fields.Datetime.now() - timedelta(days=days)
        domain = [("time", ">=", since), ("state", "in", list(states))]
        if "mail_stats_id" in self._fields:
            # The email of a mailing keeps its Message-ID on the mailing trace
            domain += [
                "|",
                ("mail_message_id", "!=", False),
                ("mail_stats_id", "!=", False),
            ]
        else:
            domain.append(("mail_message_id", "!=", False))
        trackings = self.sudo().search(domain).filtered("message_id")
        states = {tracking.id: tracking.state for tracking in trackings}
        if len(trackings) <= SYNC_LOOKUPS:
            complete = trackings._ahasend_sync_lookup()
        else:
            complete = trackings._ahasend_sync_list(since)
        updated = len(trackings.filtered(lambda t: t.state != states[t.id]))
        _logger.info(
            "AhaSend: synced %s emails of the last %s days, %s updated%s",
            len(trackings),
            days,
            updated,
            "" if complete else ", stopped early",
        )
        return {
            "days": days,
            "checked": len(trackings),
            "updated": updated,
            "complete": complete,
        }

    def _ahasend_sync_lookup(self):
        """Ask AhaSend for the status of each of these emails.

        :return: False when AhaSend stopped answering before the last email
        """
        for index, tracking in enumerate(self):
            try:
                tracking._ahasend_check()
            except UserError as error:
                if not index:
                    raise
                _logger.warning("AhaSend: sync stopped at email %s: %s", index, error)
                return False
        return True

    def _ahasend_sync_list(self, since):
        """Record the status of these emails from the account's message list.

        The list holds every message of the account since ``since``, also
        those that other systems sent; they are skipped.

        :return: False when AhaSend stopped answering, or had more pages than
            one run reads
        """
        by_key = {
            (tracking.message_id, tracking.recipient_address): tracking
            for tracking in self
        }
        params = {
            "from_time": since.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "status": ",".join(AHASEND_STATUS_TYPES),
            "limit": SYNC_PAGE_SIZE,
        }
        for page in range(SYNC_PAGES):
            try:
                result = self.env["ahasend.api"]._ahasend_request(
                    "GET", "/messages", params=params
                )
            except UserError as error:
                if not page:
                    raise
                _logger.warning("AhaSend: sync stopped at page %s: %s", page, error)
                return False
            for message in result.get("data") or []:
                recipients = email_split(message.get("recipient") or "")
                tracking = by_key.get(
                    (
                        message.get("message_id"),
                        recipients[0].lower() if recipients else False,
                    )
                )
                if tracking:
                    tracking._ahasend_status_process(message)
            pagination = result.get("pagination") or {}
            cursor = pagination.get("next_cursor")
            if not pagination.get("has_more") or not cursor:
                return True
            params["after"] = cursor
        _logger.warning(
            "AhaSend: sync read %s pages and the account has more messages",
            SYNC_PAGES,
        )
        return False
