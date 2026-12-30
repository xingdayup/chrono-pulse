import { existsSync, readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

export interface GatewayConfig {
  feishuAppId: string;
  feishuAppSecret: string;
  internalGatewayToken: string;
  apiBaseUrl: string;
  gatewayHost: string;
  gatewayPort: number;
  cardActionTimeoutMs: number;
}

function loadDotEnvIfPresent(envPath: string): void {
  if (!existsSync(envPath)) return;
  const content = readFileSync(envPath, "utf8");
  for (const rawLine of content.split(/\r?\n/)) {
    const line = rawLine.trim();
    if (!line || line.startsWith("#")) continue;
    const eqIdx = line.indexOf("=");
    if (eqIdx <= 0) continue;
    const key = line.slice(0, eqIdx).trim();
    let val = line.slice(eqIdx + 1).trim();
    if (
      (val.startsWith('"') && val.endsWith('"')) ||
      (val.startsWith("'") && val.endsWith("'"))
    ) {
      val = val.slice(1, -1);
    }
    if (process.env[key] === undefined) {
      process.env[key] = val;
    }
  }
}

export function loadConfig(): GatewayConfig {
  const here = dirname(fileURLToPath(import.meta.url));
  const repoRootEnv = resolve(here, "..", "..", "..", ".env");
  loadDotEnvIfPresent(repoRootEnv);

  return {
    feishuAppId: (process.env.FEISHU_APP_ID || "").trim(),
    feishuAppSecret: (process.env.FEISHU_APP_SECRET || "").trim(),
    internalGatewayToken: (process.env.INTERNAL_GATEWAY_TOKEN || "").trim(),
    apiBaseUrl: (process.env.API_BASE_URL || "http://127.0.0.1:8000").replace(/\/+$/, ""),
    gatewayHost: (process.env.GATEWAY_HOST || "127.0.0.1").trim(),
    gatewayPort: Number.parseInt(process.env.GATEWAY_PORT || "8787", 10) || 8787,
    cardActionTimeoutMs: Number.parseInt(process.env.CARD_ACTION_TIMEOUT_MS || "2500", 10) || 2500,
  };
}
