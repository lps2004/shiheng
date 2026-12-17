import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import ShareExportPanel from "./ShareExportPanel";
import { buildSharedPlanUrl } from "../lib/share";
import type { ShareLinkCreated, ShareLinkSummary } from "../types";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

const originalClipboard = Object.getOwnPropertyDescriptor(navigator, "clipboard");

function stubClipboard(writeText: (text: string) => Promise<void>) {
  Object.defineProperty(navigator, "clipboard", {
    value: { writeText },
    configurable: true,
  });
}

function renderPanel() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <ShareExportPanel planId="p1" householdId="h1" />
    </QueryClientProvider>,
  );
}

afterEach(() => {
  vi.restoreAllMocks();
  if (originalClipboard) {
    Object.defineProperty(navigator, "clipboard", originalClipboard);
  } else {
    delete (navigator as unknown as { clipboard?: Clipboard }).clipboard;
  }
});

describe("ShareExportPanel", () => {
  it("downloads the plan PDF, validates TTL, creates/copies a one-time link, and revokes it", async () => {
    const oldLink: ShareLinkSummary = {
      id: "shr_old",
      plan_id: "p1",
      status: "active",
      created_at: "2026-12-17T08:00:00Z",
      expires_at: "2026-12-24T08:00:00Z",
      revoked_at: null,
    };
    let links: ShareLinkSummary[] = [oldLink];
    const postBodies: unknown[] = [];
    const deleteUrls: string[] = [];

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const method = init?.method ?? "GET";
      if (url.endsWith("/api/v1/plans/p1/share-links") && method === "GET") {
        return jsonResponse(links);
      }
      if (url.endsWith("/api/v1/plans/p1/share-links") && method === "POST") {
        const body = JSON.parse(String(init?.body)) as { expires_in_days: number };
        postBodies.push(body);
        const created: ShareLinkSummary = {
          id: "shr_new",
          plan_id: "p1",
          status: "active",
          created_at: "2026-12-17T09:00:00Z",
          expires_at: "2026-12-31T09:00:00Z",
          revoked_at: null,
        };
        links = [created, ...links];
        const createdBody: ShareLinkCreated = {
          link: created,
          token: "tok-abc",
          public_path: "/api/v1/shared/plans/tok-abc",
        };
        return jsonResponse(createdBody, 201);
      }
      if (url.endsWith("/api/v1/households/h1/share-links/shr_new") && method === "DELETE") {
        deleteUrls.push(url);
        const revoked: ShareLinkSummary = {
          ...(links.find((link) => link.id === "shr_new") as ShareLinkSummary),
          status: "revoked",
          revoked_at: "2026-12-17T09:05:00Z",
        };
        links = links.map((link) => (link.id === "shr_new" ? revoked : link));
        return jsonResponse(revoked);
      }
      if (url.endsWith("/api/v1/plans/p1/export.pdf") && method === "GET") {
        return new Response(new Blob(["%PDF-1.4"], { type: "application/pdf" }), {
          status: 200,
          headers: {
            "Content-Type": "application/pdf",
            "Content-Disposition": 'attachment; filename="shiheng-plan-p1.pdf"',
          },
        });
      }
      throw new Error(`unexpected request ${method} ${url}`);
    });
    vi.stubGlobal("fetch", fetchMock);

    const createObjectURL = vi.fn((_blob: Blob) => "blob:mock-plan-pdf");
    const revokeObjectURL = vi.fn();
    vi.stubGlobal("URL", { createObjectURL, revokeObjectURL });
    let downloadedFilename = "";
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(
      function (this: HTMLAnchorElement) {
        downloadedFilename = this.download;
      },
    );

    const writeText = vi.fn(async (_text: string) => undefined);
    stubClipboard(writeText);

    renderPanel();
    expect(await screen.findByText(/创建 2026/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "下载 PDF" }));
    await waitFor(() => expect(createObjectURL).toHaveBeenCalledTimes(1));
    const pdfBlob = createObjectURL.mock.calls[0][0] as Blob;
    expect(pdfBlob.type).toBe("application/pdf");
    expect(downloadedFilename).toBe("shiheng-plan-p1.pdf");
    expect(
      await screen.findByText("家庭计划 PDF 已开始下载。"),
    ).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("有效期（天）"), { target: { value: "0" } });
    fireEvent.click(screen.getByRole("button", { name: "生成只读分享链接" }));
    expect(
      await screen.findByRole("alert"),
    ).toHaveTextContent("有效期请输入 1–90 的整数天数。");
    expect(postBodies).toHaveLength(0);

    fireEvent.change(screen.getByLabelText("有效期（天）"), { target: { value: "14" } });
    fireEvent.click(screen.getByRole("button", { name: "生成只读分享链接" }));

    await waitFor(() => expect(postBodies).toEqual([{ expires_in_days: 14 }]));
    const expectedUrl = buildSharedPlanUrl(window.location.origin, "tok-abc");
    const urlInput = (await screen.findByRole("textbox", {
      name: "只读分享链接",
    })) as HTMLInputElement;
    expect(urlInput.value).toBe(expectedUrl);
    expect(screen.getByText("新分享链接（仅本次显示）")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "复制链接" }));
    await waitFor(() => expect(writeText).toHaveBeenCalledWith(expectedUrl));
    expect(await screen.findByText("已复制分享链接。")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "撤销分享链接 shr_new" }));
    await waitFor(() => expect(deleteUrls).toHaveLength(1));
    expect(deleteUrls[0]).toContain("/api/v1/households/h1/share-links/shr_new");
    expect(
      await screen.findByText("分享链接已撤销，旧链接不可再访问。"),
    ).toBeInTheDocument();
    await waitFor(() =>
      expect(
        screen.queryByRole("textbox", { name: "只读分享链接" }),
      ).not.toBeInTheDocument(),
    );
    expect(await screen.findByText("已撤销")).toBeInTheDocument();
  });

  it("keeps the form retryable after a server error", async () => {
    let failCreate = true;
    const links: ShareLinkSummary[] = [];
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const method = init?.method ?? "GET";
      if (url.endsWith("/api/v1/plans/p1/share-links") && method === "GET") {
        return jsonResponse(links);
      }
      if (url.endsWith("/api/v1/plans/p1/share-links") && method === "POST") {
        if (failCreate) {
          return jsonResponse({ error: { message: "分享创建失败" } }, 500);
        }
        const created: ShareLinkSummary = {
          id: "shr_retry",
          plan_id: "p1",
          status: "active",
          created_at: "2026-12-17T09:10:00Z",
          expires_at: "2026-12-24T09:10:00Z",
          revoked_at: null,
        };
        return jsonResponse(
          {
            link: created,
            token: "tok-retry",
            public_path: "/api/v1/shared/plans/tok-retry",
          },
          201,
        );
      }
      throw new Error(`unexpected request ${method} ${url}`);
    });
    vi.stubGlobal("fetch", fetchMock);
    renderPanel();

    await screen.findByText("尚无分享链接。");
    fireEvent.click(screen.getByRole("button", { name: "生成只读分享链接" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("分享创建失败");
    await waitFor(() =>
      expect(
        screen.getByRole("button", { name: "生成只读分享链接" }),
      ).toBeEnabled(),
    );

    failCreate = false;
    fireEvent.click(screen.getByRole("button", { name: "生成只读分享链接" }));
    expect(await screen.findByText("新分享链接（仅本次显示）")).toBeInTheDocument();
    const urlInput = screen.getByRole("textbox", {
      name: "只读分享链接",
    }) as HTMLInputElement;
    expect(urlInput.value).toBe(buildSharedPlanUrl(window.location.origin, "tok-retry"));
  });
});