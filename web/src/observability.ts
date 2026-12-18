import * as Sentry from "@sentry/react";
import type { Breadcrumb, ErrorEvent } from "@sentry/react";

const SENSITIVE_HEADERS = new Set([
  "authorization",
  "cookie",
  "set-cookie",
  "x-api-key",
  "x-auth-token",
  "proxy-authorization",
]);
const SENSITIVE_KEYS = new Set([
  ...SENSITIVE_HEADERS,
  "token",
  "share_token",
  "password",
  "secret",
  "api_key",
  "apikey",
  "access_token",
  "refresh_token",
]);

type UnknownRecord = Record<string, unknown>;

export interface FrontendObservabilityEnv {
  readonly VITE_SENTRY_DSN?: string;
  readonly VITE_SENTRY_ENVIRONMENT?: string;
  readonly VITE_SENTRY_RELEASE?: string;
  readonly MODE?: string;
}

function isRecord(value: unknown): value is UnknownRecord {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function findShareTokens(value: string): string[] {
  return Array.from(value.matchAll(/(\/shared\/plans\/)([^/?#]+)/g), (match) => match[2]);
}

function collectShareTokens(value: unknown, tokens = new Set<string>()): Set<string> {
  if (typeof value === "string") {
    for (const token of findShareTokens(value)) tokens.add(token);
  } else if (Array.isArray(value)) {
    for (const item of value) collectShareTokens(item, tokens);
  } else if (isRecord(value)) {
    for (const [key, item] of Object.entries(value)) {
      collectShareTokens(key, tokens);
      collectShareTokens(item, tokens);
    }
  }
  return tokens;
}

export function scrubSentryText(value: string): string {
  return value.replace(/(\/shared\/plans\/)([^/?#]+)/g, "$1[redacted]");
}

function scrubTextWithTokens(value: string, tokens: ReadonlySet<string>): string {
  let result = scrubSentryText(value);
  for (const token of [...tokens].sort((a, b) => b.length - a.length)) {
    result = result.split(token).join("[redacted]");
  }
  return result;
}

function scrubUrl(value: string, tokens: ReadonlySet<string>): string {
  const withoutFragment = value.split("#", 1)[0] ?? "";
  const withoutQuery = withoutFragment.split("?", 1)[0] ?? "";
  return scrubTextWithTokens(withoutQuery, tokens);
}

function scrubHeaders(value: unknown, tokens: ReadonlySet<string>): unknown {
  if (isRecord(value)) {
    const result: UnknownRecord = {};
    for (const [key, item] of Object.entries(value)) {
      result[key] = SENSITIVE_HEADERS.has(key.toLowerCase())
        ? "[redacted]"
        : scrubValue(item, tokens);
    }
    return result;
  }
  if (Array.isArray(value)) {
    return value.map((item) => {
      if (
        Array.isArray(item) &&
        item.length === 2 &&
        SENSITIVE_HEADERS.has(String(item[0]).toLowerCase())
      ) {
        return [item[0], "[redacted]"];
      }
      return scrubValue(item, tokens);
    });
  }
  return scrubValue(value, tokens);
}

function scrubValue(value: unknown, tokens: ReadonlySet<string>): unknown {
  if (typeof value === "string") return scrubTextWithTokens(value, tokens);
  if (Array.isArray(value)) return value.map((item) => scrubValue(item, tokens));
  if (isRecord(value)) {
    const result: UnknownRecord = {};
    for (const [key, item] of Object.entries(value)) {
      result[key] = SENSITIVE_KEYS.has(key.toLowerCase())
        ? "[redacted]"
        : scrubValue(item, tokens);
    }
    return result;
  }
  return value;
}

function scrubBreadcrumbObject(
  breadcrumb: UnknownRecord,
  tokens: ReadonlySet<string>,
): UnknownRecord {
  const result: UnknownRecord = { ...breadcrumb };
  if (typeof result.message === "string") {
    result.message = scrubTextWithTokens(result.message, tokens);
  }
  if (isRecord(result.data)) {
    const data: UnknownRecord = {};
    for (const [key, value] of Object.entries(result.data)) {
      const lowered = key.toLowerCase();
      if (lowered === "url" && typeof value === "string") {
        data[key] = scrubUrl(value, tokens);
      } else if (lowered === "headers") {
        data[key] = scrubHeaders(value, tokens);
      } else if (SENSITIVE_KEYS.has(lowered)) {
        data[key] = "[redacted]";
      } else {
        data[key] = scrubValue(value, tokens);
      }
    }
    result.data = data;
  }
  return result;
}

export function scrubSentryBreadcrumb(breadcrumb: Breadcrumb): Breadcrumb {
  const tokens = collectShareTokens(breadcrumb);
  return scrubValue(
    scrubBreadcrumbObject(breadcrumb as unknown as UnknownRecord, tokens),
    tokens,
  ) as unknown as Breadcrumb;
}

export function scrubSentryEvent(event: ErrorEvent): ErrorEvent {
  const tokens = collectShareTokens(event);
  const result: UnknownRecord = { ...(event as unknown as UnknownRecord) };
  delete result.user;

  if (isRecord(result.request)) {
    const request: UnknownRecord = { ...result.request };
    if (typeof request.url === "string") {
      request.url = scrubUrl(request.url, tokens);
    }
    delete request.query_string;
    delete request.data;
    delete request.cookies;
    if (request.headers !== undefined) {
      request.headers = scrubHeaders(request.headers, tokens);
    }
    if (request.env !== undefined) {
      request.env = scrubValue(request.env, tokens);
    }
    result.request = request;
  }

  if (Array.isArray(result.breadcrumbs)) {
    result.breadcrumbs = result.breadcrumbs.map((item) =>
      isRecord(item)
        ? scrubBreadcrumbObject(item, tokens)
        : scrubValue(item, tokens),
    );
  } else if (isRecord(result.breadcrumbs) && Array.isArray(result.breadcrumbs.values)) {
    result.breadcrumbs = {
      ...result.breadcrumbs,
      values: result.breadcrumbs.values.map((item) =>
        isRecord(item)
          ? scrubBreadcrumbObject(item, tokens)
          : scrubValue(item, tokens),
      ),
    };
  }

  return scrubValue(result, tokens) as unknown as ErrorEvent;
}

export function initFrontendObservability(
  env: FrontendObservabilityEnv = import.meta.env,
): boolean {
  const dsn = (env.VITE_SENTRY_DSN ?? "").trim();
  if (!dsn) return false;

  Sentry.init({
    dsn,
    environment: env.VITE_SENTRY_ENVIRONMENT?.trim() || env.MODE || "development",
    release: env.VITE_SENTRY_RELEASE?.trim() || undefined,
    tracesSampleRate: 0,
    dataCollection: {
      userInfo: false,
      cookies: false,
      httpHeaders: false,
      httpBodies: [],
      urlQueryParams: false,
      graphQL: { document: false, variables: false },
      genAI: { inputs: false, outputs: false },
      mcp: { inputs: false, outputs: false },
      databaseQueryData: false,
      queues: false,
      stackFrameVariables: false,
      frameContextLines: 0,
    },
    beforeSend: (event) => scrubSentryEvent(event),
    beforeBreadcrumb: (breadcrumb) => scrubSentryBreadcrumb(breadcrumb),
  });
  return true;
}

export function captureFrontendException(
  error: unknown,
  componentStack?: string | null,
): void {
  Sentry.withScope((scope) => {
    if (componentStack) {
      scope.setContext("react", { componentStack });
    }
    Sentry.captureException(error);
  });
}