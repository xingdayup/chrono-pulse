export interface InboundMessagePayload {
  event_id: string;
  message_id: string;
  chat_id: string;
  chat_type: string;
  sender_open_id: string;
  text: string;
  mentioned_bot: boolean;
}

export interface InboundCardActionPayload {
  event_id: string;
  operator_open_id: string;
  action: "publish" | "reject";
  report_id: number;
  draft_version: number;
  open_message_id?: string;
}

export interface CardActionCallbackResponse {
  toast?: {
    type: "info" | "success" | "warning" | "error";
    content: string;
    i18n?: Record<string, string>;
  };
  card?: {
    type: "raw";
    data: Record<string, unknown>;
  };
}

export interface ApiClientOptions {
  apiBaseUrl: string;
  internalToken: string;
  cardActionTimeoutMs?: number;
  fetchImpl?: typeof fetch;
}

export function buildToastFallback(
  content: string,
  type: "info" | "warning" | "error" = "info"
): CardActionCallbackResponse {
  return {
    toast: {
      type,
      content,
      i18n: { zh_cn: content },
    },
  };
}

export class FastApiClient {
  private readonly apiBaseUrl: string;
  private readonly internalToken: string;
  private readonly cardActionTimeoutMs: number;
  private readonly fetchFn: typeof fetch;

  constructor(opts: ApiClientOptions) {
    this.apiBaseUrl = opts.apiBaseUrl.replace(/\/+$/, "");
    this.internalToken = opts.internalToken;
    this.cardActionTimeoutMs = opts.cardActionTimeoutMs ?? 2500;
    this.fetchFn = opts.fetchImpl ?? fetch;
  }

  async forwardMessage(payload: InboundMessagePayload): Promise<{ status: string }> {
    const resp = await this.fetchFn(`${this.apiBaseUrl}/api/internal/feishu/message`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-Internal-Token": this.internalToken,
      },
      body: JSON.stringify(payload),
      signal: AbortSignal.timeout(5000),
    });

    if (!resp.ok) {
      const text = await resp.text().catch(() => resp.statusText);
      throw new Error(`FastAPI /internal/feishu/message failed (${resp.status}): ${text}`);
    }
    return (await resp.json()) as { status: string };
  }

  async forwardCardAction(
    payload: InboundCardActionPayload
  ): Promise<CardActionCallbackResponse> {
    try {
      const resp = await this.fetchFn(`${this.apiBaseUrl}/api/internal/feishu/card-action`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-Internal-Token": this.internalToken,
        },
        body: JSON.stringify(payload),
        signal: AbortSignal.timeout(this.cardActionTimeoutMs),
      });

      if (!resp.ok) {
        return buildToastFallback("操作请求异常，请打开网页审校页确认", "error");
      }
      return (await resp.json()) as CardActionCallbackResponse;
    } catch (err) {
      const isTimeout = err instanceof Error && (err.name === "TimeoutError" || err.name === "AbortError");
      if (isTimeout) {
        // SKELETON §6.2: respond before Feishu 3s deadline; backend updates card via /update-card
        return buildToastFallback("正在处理中，请稍候查看卡片更新", "info");
      }
      return buildToastFallback("后端服务暂不可达，请稍后重试或前往网页审校页", "error");
    }
  }
}
