import { timingSafeEqual } from "node:crypto";
import { createServer, type IncomingMessage, type Server, type ServerResponse } from "node:http";

export interface OutboundLarkClient {
  im: {
    message: {
      create(payload: {
        params: { receive_id_type: "open_id" | "chat_id" };
        data: { receive_id: string; msg_type: "text" | "interactive"; content: string };
      }): Promise<{ code?: number; msg?: string; data?: { message_id?: string } }>;
      patch(payload: {
        path: { message_id: string };
        data: { content: string };
      }): Promise<{ code?: number; msg?: string }>;
    };
  };
}

export interface OutboundServerOptions {
  internalToken: string;
  larkClient: OutboundLarkClient | null;
}

function constantTimeMatch(provided: string, expected: string): boolean {
  if (!provided || !expected) return false;
  const a = Buffer.from(provided, "utf8");
  const b = Buffer.from(expected, "utf8");
  if (a.length !== b.length) return false;
  return timingSafeEqual(a, b);
}

function sendJson(res: ServerResponse, status: number, body: Record<string, unknown>): void {
  const raw = JSON.stringify(body);
  res.writeHead(status, {
    "Content-Type": "application/json; charset=utf-8",
    "Content-Length": Buffer.byteLength(raw),
  });
  res.end(raw);
}

async function readJsonBody(req: IncomingMessage): Promise<Record<string, unknown>> {
  const chunks: Buffer[] = [];
  let total = 0;
  for await (const chunk of req) {
    const buf = Buffer.isBuffer(chunk) ? chunk : Buffer.from(chunk);
    total += buf.length;
    if (total > 1024 * 1024) {
      throw new Error("Payload too large");
    }
    chunks.push(buf);
  }
  const text = Buffer.concat(chunks).toString("utf8");
  if (!text.trim()) return {};
  return JSON.parse(text) as Record<string, unknown>;
}

export function createOutboundServer(opts: OutboundServerOptions): Server {
  return createServer(async (req, res) => {
    const method = req.method || "GET";
    const urlPath = (req.url || "/").split("?")[0];

    if (method === "GET" && urlPath === "/health") {
      sendJson(res, 200, {
        status: "ok",
        service: "jiumai-feishu-gateway",
        lark_configured: opts.larkClient !== null,
      });
      return;
    }

    const headerToken = String(req.headers["x-internal-token"] || "").trim();
    if (!constantTimeMatch(headerToken, opts.internalToken)) {
      sendJson(res, 401, { detail: "Invalid X-Internal-Token." });
      return;
    }

    if (!opts.larkClient) {
      sendJson(res, 503, { detail: "Feishu App ID / Secret not configured on gateway." });
      return;
    }

    let body: Record<string, unknown>;
    try {
      body = await readJsonBody(req);
    } catch {
      sendJson(res, 400, { detail: "Invalid JSON body." });
      return;
    }

    if (method === "POST" && urlPath === "/send") {
      const receiveIdType = body.receive_id_type;
      const receiveId = typeof body.receive_id === "string" ? body.receive_id.trim() : "";
      const msgType = body.msg_type;
      const rawContent = body.content;

      if (
        (receiveIdType !== "open_id" && receiveIdType !== "chat_id") ||
        !receiveId ||
        (msgType !== "text" && msgType !== "interactive") ||
        rawContent === undefined
      ) {
        sendJson(res, 422, { detail: "Missing or invalid /send parameters." });
        return;
      }

      const contentStr = typeof rawContent === "string" ? rawContent : JSON.stringify(rawContent);
      try {
        const result = await opts.larkClient.im.message.create({
          params: { receive_id_type: receiveIdType },
          data: {
            receive_id: receiveId,
            msg_type: msgType,
            content: contentStr,
          },
        });
        if (result.code && result.code !== 0) {
          sendJson(res, 502, { detail: result.msg || `Feishu API error ${result.code}` });
          return;
        }
        sendJson(res, 200, { message_id: result.data?.message_id || null });
      } catch (err) {
        sendJson(res, 502, {
          detail: err instanceof Error ? err.message : "Failed to send Feishu message",
        });
      }
      return;
    }

    if (method === "POST" && urlPath === "/update-card") {
      const messageId = typeof body.message_id === "string" ? body.message_id.trim() : "";
      const card = body.card;
      if (!messageId || !card || typeof card !== "object") {
        sendJson(res, 422, { detail: "Missing or invalid /update-card parameters." });
        return;
      }
      try {
        const result = await opts.larkClient.im.message.patch({
          path: { message_id: messageId },
          data: { content: JSON.stringify(card) },
        });
        if (result.code && result.code !== 0) {
          sendJson(res, 502, { detail: result.msg || `Feishu patch error ${result.code}` });
          return;
        }
        sendJson(res, 200, { ok: true });
      } catch (err) {
        sendJson(res, 502, {
          detail: err instanceof Error ? err.message : "Failed to patch Feishu card",
        });
      }
      return;
    }

    sendJson(res, 404, { detail: "Not found." });
  });
}
