import assert from "node:assert/strict";
import { describe, it } from "node:test";
import type { AddressInfo } from "node:net";

import { FastApiClient } from "./apiClient.js";
import { createOutboundServer, type OutboundLarkClient } from "./outbound.js";
import { parseCardAction, parseInboundMessage } from "./ws.js";

describe("ws event parsers", () => {
  it("parses p2p text messages and ignores bot self-messages", () => {
    const msg = parseInboundMessage({
      event_id: "evt_1",
      sender: { sender_type: "user", sender_id: { open_id: "ou_user1" } },
      message: {
        message_id: "om_1",
        chat_id: "oc_1",
        chat_type: "p2p",
        message_type: "text",
        content: JSON.stringify({ text: "调研 2026 WAIC 医疗论坛" }),
      },
    });
    assert.deepEqual(msg, {
      event_id: "evt_1",
      message_id: "om_1",
      chat_id: "oc_1",
      chat_type: "p2p",
      sender_open_id: "ou_user1",
      text: "调研 2026 WAIC 医疗论坛",
      mentioned_bot: true,
    });

    const selfMsg = parseInboundMessage({
      sender: { sender_type: "app", sender_id: { open_id: "ou_bot" } },
      message: {
        message_id: "om_self",
        chat_id: "oc_1",
        chat_type: "p2p",
        message_type: "text",
        content: JSON.stringify({ text: "bot reply" }),
      },
    });
    assert.equal(selfMsg, null);
  });

  it("strips group @mention placeholders and checks botOpenId accurately", () => {
    const raw = {
      event_id: "evt_grp",
      sender: { sender_type: "user", sender_id: { open_id: "ou_user2" } },
      message: {
        message_id: "om_grp",
        chat_id: "oc_grp",
        chat_type: "group",
        message_type: "text",
        content: JSON.stringify({ text: "@_user_1 帮我调研医保AI收费政策" }),
        mentions: [{ key: "@_user_1", id: { open_id: "ou_bot_real" }, name: "九脉顾问" }],
      },
    };
    const hitBot = parseInboundMessage(raw, "ou_bot_real");
    assert.equal(hitBot?.mentioned_bot, true);
    assert.equal(hitBot?.text, "帮我调研医保AI收费政策");

    const hitOther = parseInboundMessage(raw, "ou_different_bot");
    assert.equal(hitOther?.mentioned_bot, false);
  });

  it("parses card.action.trigger payload with Card JSON 2.0 values", () => {
    const act = parseCardAction({
      event_id: "evt_card_1",
      operator: { operator_id: { open_id: "ou_reviewer" } },
      action: { value: { action: "publish", report_id: 2, draft_version: 3 } },
      context: { open_message_id: "om_card_99" },
    });
    assert.deepEqual(act, {
      event_id: "evt_card_1",
      operator_open_id: "ou_reviewer",
      action: "publish",
      report_id: 2,
      draft_version: 3,
      open_message_id: "om_card_99",
    });

    const invalid = parseCardAction({
      operator: { operator_id: { open_id: "ou_reviewer" } },
      action: { value: { action: "delete", report_id: 2, draft_version: 1 } },
    });
    assert.equal(invalid, null);
  });
});

describe("FastApiClient card-action timeout fallback", () => {
  it("returns graceful info toast before 3s Feishu deadline on slow backend", async () => {
    const slowFetch = (async (_url: unknown, init?: RequestInit) => {
      return new Promise<Response>((_resolve, reject) => {
        init?.signal?.addEventListener("abort", () => {
          const err = new Error("Timed out");
          err.name = "TimeoutError";
          reject(err);
        });
      });
    }) as unknown as typeof fetch;

    const client = new FastApiClient({
      apiBaseUrl: "http://127.0.0.1:8800",
      internalToken: "tok",
      cardActionTimeoutMs: 60,
      fetchImpl: slowFetch,
    });
    const t0 = Date.now();
    const res = await client.forwardCardAction({
      event_id: "evt_slow",
      operator_open_id: "ou_reviewer",
      action: "publish",
      report_id: 2,
      draft_version: 1,
    });
    const elapsed = Date.now() - t0;
    assert.ok(elapsed < 500, `Expected fast timeout fallback, took ${elapsed}ms`);
    assert.equal(res.toast?.type, "info");
    assert.ok(res.toast?.content.includes("处理中"));
  });
});

describe("outbound HTTP server (/send & /update-card)", () => {
  it("enforces X-Internal-Token and forwards to Lark SDK client", async () => {
    const createCalls: unknown[] = [];
    const patchCalls: unknown[] = [];
    const mockLark: OutboundLarkClient = {
      im: {
        message: {
          async create(payload) {
            createCalls.push(payload);
            return { code: 0, data: { message_id: "om_sent_123" } };
          },
          async patch(payload) {
            patchCalls.push(payload);
            return { code: 0 };
          },
        },
      },
    };

    const server = createOutboundServer({
      internalToken: "secret-gateway-token",
      larkClient: mockLark,
    });
    await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
    const { port } = server.address() as AddressInfo;
    const base = `http://127.0.0.1:${port}`;

    try {
      const health = await fetch(`${base}/health`);
      assert.equal(health.status, 200);

      const unauth = await fetch(`${base}/send`, {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-Internal-Token": "wrong" },
        body: JSON.stringify({}),
      });
      assert.equal(unauth.status, 401);

      const sendResp = await fetch(`${base}/send`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-Internal-Token": "secret-gateway-token",
        },
        body: JSON.stringify({
          receive_id_type: "open_id",
          receive_id: "ou_reviewer",
          msg_type: "interactive",
          content: { schema: "2.0", body: { elements: [] } },
        }),
      });
      assert.equal(sendResp.status, 200);
      assert.deepEqual(await sendResp.json(), { message_id: "om_sent_123" });
      assert.equal(createCalls.length, 1);

      const patchResp = await fetch(`${base}/update-card`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-Internal-Token": "secret-gateway-token",
        },
        body: JSON.stringify({
          message_id: "om_sent_123",
          card: { schema: "2.0", header: { template: "green" }, body: { elements: [] } },
        }),
      });
      assert.equal(patchResp.status, 200);
      assert.deepEqual(await patchResp.json(), { ok: true });
      assert.equal(patchCalls.length, 1);
    } finally {
      server.close();
    }
  });
});
