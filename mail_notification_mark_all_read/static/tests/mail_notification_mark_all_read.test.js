import {Command, onRpc, serverState} from "@web/../tests/web_test_helpers";
import {
    assertSteps,
    click,
    contains,
    defineMailModels,
    start,
    startServer,
    step,
} from "@mail/../tests/mail_test_helpers";
import {describe, expect, test} from "@odoo/hoot";
import {press} from "@odoo/hoot-dom";

describe.current.tags("desktop");
defineMailModels();

function createInboxNotification(pyEnv, name, recipientId = serverState.partnerId) {
    const targetPartnerId = pyEnv["res.partner"].create({name});
    const messageId = pyEnv["mail.message"].create({
        body: `${name} inbox notification`,
        message_type: "comment",
        model: "res.partner",
        needaction: true,
        res_id: targetPartnerId,
    });
    return pyEnv["mail.notification"].create({
        mail_message_id: messageId,
        notification_type: "inbox",
        res_partner_id: recipientId,
    });
}

test("mark all as read is limited to the all tab and current user", async () => {
    const pyEnv = await startServer();
    const inboxNotificationIds = Array.from({length: 35}, (_, index) =>
        createInboxNotification(pyEnv, `Target ${index}`)
    );
    const otherPartnerId = pyEnv["res.partner"].create({name: "Other recipient"});
    const otherNotificationId = createInboxNotification(
        pyEnv,
        "Other recipient",
        otherPartnerId
    );
    const channelPartnerId = pyEnv["res.partner"].create({name: "Channel member"});
    const channelId = pyEnv["discuss.channel"].create({
        name: "Unread channel",
        channel_member_ids: [
            Command.create({
                fold_state: "open",
                message_unread_counter: 1,
                partner_id: serverState.partnerId,
            }),
            Command.create({partner_id: channelPartnerId}),
        ],
    });
    const [channelMemberId] = pyEnv["discuss.channel.member"].search([
        ["channel_id", "=", channelId],
        ["partner_id", "=", serverState.partnerId],
    ]);
    const [seenMessageId, unreadMessageId] = pyEnv["mail.message"].create([
        {
            author_id: channelPartnerId,
            body: "Previous channel message",
            message_type: "comment",
            model: "discuss.channel",
            res_id: channelId,
        },
        {
            author_id: channelPartnerId,
            body: "Unread channel message",
            message_type: "comment",
            model: "discuss.channel",
            res_id: channelId,
        },
    ]);
    pyEnv["discuss.channel.member"].write([channelMemberId], {
        seen_message_id: seenMessageId,
        new_message_separator: unreadMessageId,
    });
    expect(
        pyEnv["discuss.channel.member"]._compute_message_unread_counter([
            channelMemberId,
        ])
    ).toBe(1);

    onRpc("mail.message", "mark_all_as_read", ({args}) => {
        expect(args).toEqual([]);
        step("mark-all-as-read");
    });

    await start();
    await click(".o-mail-MessagingMenu-trigger");
    await contains(".o-mail-NotificationItem", {count: 30});
    await contains(".o-mail-MessagingMenu-markAllAsRead", {count: 1});
    await click(".o-mail-MessagingMenu-headerFilter:nth-child(2)");
    await contains(".o-mail-MessagingMenu-markAllAsRead", {count: 0});
    await click(".o-mail-MessagingMenu-headerFilter:nth-child(3)");
    await contains(".o-mail-MessagingMenu-markAllAsRead", {count: 0});
    await click(".o-mail-MessagingMenu-headerFilter:first-child");
    await click(".o-mail-MessagingMenu-markAllAsRead");

    await assertSteps(["mark-all-as-read"]);
    await contains(".o-mail-MessagingMenu-markAllAsRead", {count: 0});
    expect(
        pyEnv["mail.notification"]
            .read(inboxNotificationIds, ["is_read"])
            .every((row) => row.is_read)
    ).toBe(true);
    expect(
        pyEnv["mail.notification"].read(otherNotificationId, ["is_read"])[0].is_read
    ).toBe(false);
    const currentChannelMember = pyEnv["discuss.channel.member"].read(channelMemberId, [
        "seen_message_id",
        "new_message_separator",
    ])[0];
    expect(
        pyEnv["discuss.channel.member"]._compute_message_unread_counter([
            channelMemberId,
        ])
    ).toBe(1);
    expect(currentChannelMember.seen_message_id[0]).toBe(seenMessageId);
    expect(currentChannelMember.new_message_separator).toBe(unreadMessageId);
});

test("mark all button is keyboard accessible from the messaging menu", async () => {
    const pyEnv = await startServer();
    createInboxNotification(pyEnv, "Keyboard target");
    onRpc("mail.message", "mark_all_as_read", ({args}) => {
        expect(args).toEqual([]);
        step("mark-all-as-read");
    });

    await start();
    const trigger = document.querySelector(".o-mail-MessagingMenu-trigger");
    trigger.focus();
    await press("Enter");
    await contains(".o-mail-MessagingMenu-markAllAsRead", {count: 1});
    await press("Tab");
    const button = document.querySelector(".o-mail-MessagingMenu-markAllAsRead");
    expect(button).toBeFocused();
    await press("Enter");

    await assertSteps(["mark-all-as-read"]);
    await contains(".o-mail-MessagingMenu-markAllAsRead", {count: 0});
    expect(trigger).toBeFocused();
});

test("keyboard navigation from mark all reaches an inbox item", async () => {
    const pyEnv = await startServer();
    createInboxNotification(pyEnv, "Keyboard target");
    const markAllCalls = [];
    onRpc("mail.message", "mark_all_as_read", ({args}) => markAllCalls.push(args));

    await start();
    const trigger = document.querySelector(".o-mail-MessagingMenu-trigger");
    trigger.focus();
    await press("Enter");
    await contains(".o-mail-MessagingMenu-markAllAsRead", {count: 1});
    await press("Tab");
    await press("ArrowDown");
    const firstNotification = document.querySelector(".o-mail-NotificationItem");
    expect(firstNotification).toBeFocused();
    await press("Enter");

    expect(markAllCalls).toEqual([]);
});
