import type { Breadcrumb, ErrorEvent } from "@sentry/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const sentryMocks = vi.hoisted(() => ({
  init: vi.fn(),
  withScope: vi.fn(),
  captureException: vi.fn(),
}));

vi.mock("@sentry/react", () => ({
  init: sentryMocks.init,
  withScope: sentryMocks.withScope,
  captureException: sentryMocks.captureException,
}));

import {
  captureFrontendException,
  initFrontendObservability,
  scrubSentryBreadcrumb,
  scrubSentryEvent,
} from "./observability";

interface InitOptions {
  dsn: string;
  environment: string;
  release?: string;
  tracesSampleRate: number;
  dataCollection: Record<string, unknown>;
  beforeSend: (event: ErrorEvent) => ErrorEvent;
  beforeBreadcrumb: (breadcrumb: Breadcrumb) => Breadcrumb;
}

interface LooseEvent {
  request: {
    url: string;
    query_string?: string;
    headers: Record<string, string>;
    data?: unknown;
    cookies?: unknown;
  };
  user?: unknown;
  breadcrumbs?: Array<{
    message: string;
    data: { url: string; headers: Record<string, string> };
  }>;
  extra?: { nested: { token: string; url: string }; note: string };
}

function lastInitOptions(): InitOptions {
  const call = sentryMocks.init.mock.calls.at(-1);
  if (!call) throw new Error("Sentry.init was not called");
  return call[0] as InitOptions;
}

beforeEach(() => {
  sentryMocks.init.mockClear();
  sentryMocks.withScope.mockClear();
  sentryMocks.captureException.mockClear();
});

describe("frontend Sentry observability", () => {
  it("stays disabled without a DSN", () => {
    expect(initFrontendObservability({ VITE_SENTRY_DSN: "   " })).toBe(false);
    expect(sentryMocks.init).not.toHaveBeenCalled();
  });

  it("initializes with privacy-safe collection and scrubs hooks", () => {
    const enabled = initFrontendObservability({
      VITE_SENTRY_DSN: " https://public@example.invalid/1 ",
      VITE_SENTRY_ENVIRONMENT: "staging",
      VITE_SENTRY_RELEASE: "web@1.2.3",
      MODE: "production",
    });

    expect(enabled).toBe(true);
    const options = lastInitOptions();
    expect(options.dsn).toBe("https://public@example.invalid/1");
    expect(options.environment).toBe("staging");
    expect(options.release).toBe("web@1.2.3");
    expect(options.tracesSampleRate).toBe(0);
    expect(options.dataCollection).toMatchObject({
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
    });

    const event = {
      request: {
        url: "https://example.test/api/v1/shared/plans/HOOK-TOKEN/export.pdf?token=QS",
        headers: { Authorization: "Bearer HOOK-AUTH" },
      },
    } as unknown as ErrorEvent;
    const scrubbed = options.beforeSend(event) as unknown as LooseEvent;
    expect(scrubbed.request.url).toBe(
      "https://example.test/api/v1/shared/plans/[redacted]/export.pdf",
    );
    expect(scrubbed.request.headers.Authorization).toBe("[redacted]");

    const breadcrumb = {
      message: "GET /shared/plans/HOOK-BREADCRUMB",
      data: { url: "/api/v1/shared/plans/HOOK-BREADCRUMB?x=1" },
    } as unknown as Breadcrumb;
    const scrubbedBreadcrumb = options.beforeBreadcrumb(
      breadcrumb,
    ) as unknown as NonNullable<LooseEvent["breadcrumbs"]>[number];
    expect(scrubbedBreadcrumb.message).toBe("GET /shared/plans/[redacted]");
    expect(scrubbedBreadcrumb.data.url).toBe("/api/v1/shared/plans/[redacted]");
  });

  it("redacts share tokens, sensitive headers, bodies and user data", () => {
    const event = {
      request: {
        url: "https://example.test/api/v1/shared/plans/TOKEN123/export.pdf?token=QS",
        query_string: "token=QS",
        headers: {
          Authorization: "Bearer AUTH-SECRET",
          Cookie: "session=COOKIE-SECRET",
          "X-Api-Key": "APIKEY-SECRET",
          "User-Agent": "shiheng-tests",
        },
        data: { secret: "BODY-SECRET" },
        cookies: { session: "COOKIE-SECRET" },
      },
      user: { email: "person@example.test" },
      breadcrumbs: [
        {
          message: "GET /shared/plans/TOKEN123",
          data: {
            url: "/api/v1/shared/plans/TOKEN123?token=QS",
            headers: { Authorization: "Bearer AUTH-SECRET" },
          },
        },
      ],
      extra: {
        nested: { token: "EXTRA-TOKEN-SECRET", url: "/shared/plans/TOKEN123" },
        note: "share TOKEN123",
      },
    } as unknown as ErrorEvent;

    const scrubbed = scrubSentryEvent(event) as unknown as LooseEvent;

    expect(scrubbed.request.url).toBe(
      "https://example.test/api/v1/shared/plans/[redacted]/export.pdf",
    );
    expect(scrubbed.request.query_string).toBeUndefined();
    expect(scrubbed.request.data).toBeUndefined();
    expect(scrubbed.request.cookies).toBeUndefined();
    expect(scrubbed.request.headers).toEqual({
      Authorization: "[redacted]",
      Cookie: "[redacted]",
      "X-Api-Key": "[redacted]",
      "User-Agent": "shiheng-tests",
    });
    expect(scrubbed.user).toBeUndefined();
    expect(scrubbed.breadcrumbs?.[0]?.message).toBe("GET /shared/plans/[redacted]");
    expect(scrubbed.breadcrumbs?.[0]?.data.url).toBe("/api/v1/shared/plans/[redacted]");
    expect(scrubbed.breadcrumbs?.[0]?.data.headers.Authorization).toBe("[redacted]");
    expect(scrubbed.extra?.nested.token).toBe("[redacted]");
    expect(scrubbed.extra?.nested.url).toBe("/shared/plans/[redacted]");
    expect(scrubbed.extra?.note).toBe("share [redacted]");

    const payload = JSON.stringify(scrubbed);
    expect(payload).not.toContain("TOKEN123");
    expect(payload).not.toContain("AUTH-SECRET");
    expect(payload).not.toContain("COOKIE-SECRET");
    expect(payload).not.toContain("APIKEY-SECRET");
    expect(payload).not.toContain("BODY-SECRET");
    expect(payload).not.toContain("EXTRA-TOKEN-SECRET");
    expect(payload).not.toContain("person@example.test");
  });

  it("scrubs standalone breadcrumbs", () => {
    const breadcrumb = {
      category: "http",
      message: "GET /api/v1/shared/plans/BREADCRUMB-TOKEN",
      data: {
        url: "https://example.test/shared/plans/BREADCRUMB-TOKEN?x=1",
        method: "GET",
        headers: { Authorization: "Bearer AUTH-SECRET" },
      },
    } as unknown as Breadcrumb;

    const scrubbed = scrubSentryBreadcrumb(breadcrumb) as unknown as {
      message: string;
      data: { url: string; method: string; headers: Record<string, string> };
    };

    expect(JSON.stringify(scrubbed)).not.toContain("BREADCRUMB-TOKEN");
    expect(JSON.stringify(scrubbed)).not.toContain("AUTH-SECRET");
    expect(scrubbed.data.method).toBe("GET");
    expect(scrubbed.data.url).toBe("https://example.test/shared/plans/[redacted]");
    expect(scrubbed.data.headers.Authorization).toBe("[redacted]");
  });

  it("captures exceptions with optional React component stack context", () => {
    const setContext = vi.fn();
    sentryMocks.withScope.mockImplementation(
      (callback: (scope: { setContext: typeof setContext }) => void) =>
        callback({ setContext }),
    );
    const error = new Error("render boom");

    captureFrontendException(error, " at Boom");

    expect(setContext).toHaveBeenCalledWith("react", {
      componentStack: " at Boom",
    });
    expect(sentryMocks.captureException).toHaveBeenCalledWith(error);

    setContext.mockClear();
    captureFrontendException(error);
    expect(setContext).not.toHaveBeenCalled();
    expect(sentryMocks.captureException).toHaveBeenCalledTimes(2);
  });
});