import * as Lark from "@larksuiteoapi/node-sdk";

import {
  buildToastFallback,
  type CardActionCallbackResponse,
  type FastApiClient,
  type InboundCardActionPayload,
  type InboundMessagePayload,
} from "./apiClient.js";
import type { GatewayConfig } from "./config.js";

interface RawMention {
  key?: string;
  id?: { open_id?: string };
  name?: string;
}

interface RawMessageEvent {
  event_id?: string;
  sender?: {
    sender_type?: string;
    sender_id?: { open_id?: string };
  };
  message?: {
    message_id?: string;
    chat_id?: string;
    chat_type?: string;
    message_type?: string;
    content?: string;
    mentions?: RawMention[];
  };
}

interface RawCardActionEvent {
  event_id?: string;
  token?: string;
  operator?: {
    open_id?: string;
    operator_id?: { open_id?: string };
  };
  action?: {
    value?: Record<string, unknown>;
  };
  context?: {
    open_message_id?: string;
  };
  host?: {
    open_message_id?: string;
  };
}

export function parseInboundMessage(
  raw: RawMessageEvent,
  botOpenId?: string
): InboundMessagePayload | null {
  if (!raw?.message || !raw?.sender) return null;
  // Ignore messages sent by bots/apps to prevent self-loops
  if (raw.sender.sender_type === "app") return null;

  const senderOpenId = (raw.sender.sender_id?.open_id || "").trim();
  const messageId = (raw.message.message_id || "").trim();
  const chatId = (raw.message.chat_id || "").trim();
  const chatType = (raw.message.chat_type || "p2p").trim();

  if (!senderOpenId || !messageId || !chatId) return null;
  if (raw.message.message_type && raw.message.message_type !== "text") return null;

  let text = "";
  try {
    const parsed = JSON.parse(raw.message.content || "{}") as { text?: string };
    text = (parsed.text || "").trim();
  } catch {
    text = (raw.message.content || "").trim();
  }

  const mentions = raw.message.mentions || [];
  for (const mention of mentions) {
    if (mention.key) {
      text = text.replaceAll(mention.key, " ");
    }
  }
  text = text.replace(/\s+/g, " ").trim();

  const mentionedBot =
    chatType === "p2p"
      ? true
      : botOpenId
        ? mentions.some((m) => m.id?.open_id === botOpenId)
        : mentions.length > 0;

  return {
    event_id: (raw.event_id || messageId).trim(),
    message_id: messageId,
    chat_id: chatId,
    chat_type: chatType,
    sender_open_id: senderOpenId,
    text,
    mentioned_bot: mentionedBot,
  };
}

export function parseCardAction(raw: RawCardActionEvent): InboundCardActionPayload | null {
  if (!raw?.action?.value) return null;
  const val = raw.action.value;
  const action = val.action;
  if (action !== "publish" && action !== "reject") return null;

  const reportId = Number(val.report_id);
  const draftVersion = Number(val.draft_version);
  if (!Number.isInteger(reportId) || reportId <= 0) return null;
  if (!Number.isInteger(draftVersion) || draftVersion <= 0) return null;

  const operatorOpenId = (
    raw.operator?.operator_id?.open_id ||
    raw.operator?.open_id ||
    ""
  ).trim();
  if (!operatorOpenId) return null;

  const eventId = (raw.event_id || raw.token || `${operatorOpenId}:${reportId}:${draftVersion}`).trim();
  const openMessageId = (
    raw.context?.open_message_id ||
    raw.host?.open_message_id ||
    ""
  ).trim();

  return {
    event_id: eventId,
    operator_open_id: operatorOpenId,
    action,
    report_id: reportId,
    draft_version: draftVersion,
    open_message_id: openMessageId || undefined,
  };
}

export function createEventDispatcher(
  apiClient: FastApiClient,
  options?: { getBotOpenId?: () => string | undefined }
): Lark.EventDispatcher {
  const dispatcher = new Lark.EventDispatcher({});
  dispatcher.register({
    "im.message.receive_v1": async (data: unknown) => {
      const parsed = parseInboundMessage(
        data as RawMessageEvent,
        options?.getBotOpenId?.()
      );
      if (!parsed) return;
      try {
        await apiClient.forwardMessage(parsed);
      } catch (err) {
        console.error("[feishu-gateway] forwardMessage failed:", err);
      }
    },
    "card.action.trigger": async (data: unknown): Promise<CardActionCallbackResponse> => {
      const parsed = parseCardAction(data as RawCardActionEvent);
      if (!parsed) {
        return buildToastFallback("无效的卡片操作参数", "error");
      }
      return apiClient.forwardCardAction(parsed);
    },
  });
  return dispatcher;
}

export async function fetchBotOpenId(larkClient: Lark.Client): Promise<string | undefined> {
  try {
    const resp = (await larkClient.request({
      method: "GET",
      url: "/open-apis/bot/v3/info",
    })) as { bot?: { open_id?: string }; data?: { bot?: { open_id?: string } } };
    return resp?.bot?.open_id || resp?.data?.bot?.open_id;
  } catch (err) {
    console.warn("[feishu-gateway] could not fetch bot open_id; falling back to mentions check:", err);
    return undefined;
  }
}

export async function startFeishuWs(
  config: GatewayConfig,
  apiClient: FastApiClient,
  larkClient: Lark.Client
): Promise<Lark.WSClient> {
  const botOpenId = await fetchBotOpenId(larkClient);
  const wsClient = new Lark.WSClient({
    appId: config.feishuAppId,
    appSecret: config.feishuAppSecret,
    loggerLevel: Lark.LoggerLevel.info,
  });
  const eventDispatcher = createEventDispatcher(apiClient, {
    getBotOpenId: () => botOpenId,
  });
  await wsClient.start({ eventDispatcher });
  console.log(
    `[feishu-gateway] WSClient connected (botOpenId=${botOpenId || "unknown"})`
  );
  return wsClient;
}
