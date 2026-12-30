import * as Lark from "@larksuiteoapi/node-sdk";

import { FastApiClient } from "./apiClient.js";
import { loadConfig } from "./config.js";
import { createOutboundServer, type OutboundLarkClient } from "./outbound.js";
import { startFeishuWs } from "./ws.js";

async function main(): Promise<void> {
  const config = loadConfig();
  if (!config.internalGatewayToken) {
    console.warn(
      "[feishu-gateway] WARNING: INTERNAL_GATEWAY_TOKEN is empty; outbound endpoints will reject requests."
    );
  }

  const hasFeishuCreds = Boolean(config.feishuAppId && config.feishuAppSecret);
  const larkClient = hasFeishuCreds
    ? new Lark.Client({
        appId: config.feishuAppId,
        appSecret: config.feishuAppSecret,
      })
    : null;

  const server = createOutboundServer({
    internalToken: config.internalGatewayToken,
    larkClient: larkClient as unknown as OutboundLarkClient | null,
  });

  server.listen(config.gatewayPort, config.gatewayHost, () => {
    console.log(
      `[feishu-gateway] outbound HTTP listening on http://${config.gatewayHost}:${config.gatewayPort}`
    );
  });

  if (larkClient) {
    const apiClient = new FastApiClient({
      apiBaseUrl: config.apiBaseUrl,
      internalToken: config.internalGatewayToken,
      cardActionTimeoutMs: config.cardActionTimeoutMs,
    });
    await startFeishuWs(config, apiClient, larkClient);
  } else {
    console.log(
      "[feishu-gateway] FEISHU_APP_ID / FEISHU_APP_SECRET not configured; WSClient standby (HTTP health ready)."
    );
  }
}

main().catch((err) => {
  console.error("[feishu-gateway] fatal startup error:", err);
  process.exit(1);
});
