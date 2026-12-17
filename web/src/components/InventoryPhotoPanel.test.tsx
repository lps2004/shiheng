import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import InventoryPhotoPanel from "./InventoryPhotoPanel";
import type { InventoryPhotoDraft } from "../types";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

const pendingDraft: InventoryPhotoDraft = {
  id: "vinv-1",
  household_id: "h1",
  schema_version: "p1-vision-v1",
  status: "awaiting_confirmation",
  provider: "fake",
  model: "fixture-vision-v1",
  prompt_version: "vision-inventory-v1",
  confidence_threshold: 0.75,
  latency_ms: 12,
  image_sha256: "a".repeat(64),
  image_mime: "image/png",
  image_bytes: 1024,
  items: [
    {
      food_id: "rice",
      name: "大米",
      grams: 800,
      confidence: 0.6,
      requires_confirmation: true,
    },
    {
      food_id: "egg",
      name: "鸡蛋",
      grams: 100,
      confidence: 0.9,
      requires_confirmation: false,
    },
  ],
  unknown_food_ids: [],
  created_at: "2026-12-17T08:00:00Z",
  resolved_at: null,
};

const confirmedDraft: InventoryPhotoDraft = {
  ...pendingDraft,
  status: "confirmed",
  resolved_at: "2026-12-17T08:01:00Z",
};

const confirmedResponse = {
  draft: confirmedDraft,
  added_lots: [
    {
      id: "lot-1",
      household_id: "h1",
      draft_id: "vinv-1",
      food_id: "rice",
      name: "大米",
      grams: 650,
      expires_in_days: 3,
      source: "photo",
      created_at: "2026-12-17T08:01:00Z",
    },
    {
      id: "lot-2",
      household_id: "h1",
      draft_id: "vinv-1",
      food_id: "egg",
      name: "鸡蛋",
      grams: 100,
      expires_in_days: 5,
      source: "photo",
      created_at: "2026-12-17T08:01:00Z",
    },
  ],
};

const discardedDraft: InventoryPhotoDraft = {
  ...pendingDraft,
  status: "discarded",
  resolved_at: "2026-12-17T08:02:00Z",
};

const PNG_BYTES = new Uint8Array([137, 80, 78, 71, 13, 10, 26, 10, 1, 2, 3]);
const PNG_BASE64 = "iVBORw0KGgoBAgM=";

function pngFile(name = "fridge.png"): File {
  return new File([PNG_BYTES], name, { type: "image/png" });
}

function renderPanel(householdId = "h1") {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  const view = render(
    <QueryClientProvider client={queryClient}>
      <InventoryPhotoPanel householdId={householdId} />
    </QueryClientProvider>,
  );
  return {
    queryClient,
    rerenderHousehold: (nextHouseholdId: string) =>
      view.rerender(
        <QueryClientProvider client={queryClient}>
          <InventoryPhotoPanel householdId={nextHouseholdId} />
        </QueryClientProvider>,
      ),
  };
}

afterEach(() => {
  vi.restoreAllMocks();
});

describe("InventoryPhotoPanel", () => {
  it("loads an awaiting draft, requires low-confidence acknowledgement, and confirms edited values", async () => {
    let drafts: InventoryPhotoDraft[] = [pendingDraft];
    let confirmBody: Record<string, unknown> | null = null;
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith("/households/h1/inventory-photos") && (!init?.method || init.method === "GET")) {
        return jsonResponse(drafts);
      }
      if (
        url.endsWith("/households/h1/inventory-photos/vinv-1/confirm") &&
        init?.method === "POST"
      ) {
        confirmBody = JSON.parse(String(init.body)) as Record<string, unknown>;
        drafts = [confirmedDraft];
        return jsonResponse(confirmedResponse);
      }
      throw new Error(`unexpected request ${init?.method ?? "GET"} ${url}`);
    });
    vi.stubGlobal("fetch", fetchMock);
    const { queryClient } = renderPanel();
    queryClient.setQueryData(["household", "h1"], { id: "h1" });
    queryClient.setQueryData(["households"], []);

    expect(await screen.findByText("待确认草稿")).toBeInTheDocument();
    const submit = screen.getByRole("button", { name: "确认入库" });
    expect(submit).toBeDisabled();
    expect(screen.getByText(/还有 1 项低置信度未确认/)).toBeInTheDocument();

    fireEvent.click(screen.getByLabelText("确认低置信度 大米"));
    expect(submit).not.toBeDisabled();
    fireEvent.change(screen.getByLabelText("大米 克重"), { target: { value: "650" } });
    fireEvent.change(screen.getByLabelText("大米 保质期（天）"), { target: { value: "3" } });
    fireEvent.change(screen.getByLabelText("鸡蛋 保质期（天）"), { target: { value: "5" } });
    fireEvent.click(submit);

    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("已确认入库 2 项食材"));
    expect(confirmBody).toEqual({
      items: [
        {
          food_id: "rice",
          grams: 650,
          expires_in_days: 3,
          acknowledge_low_confidence: true,
        },
        {
          food_id: "egg",
          grams: 100,
          expires_in_days: 5,
          acknowledge_low_confidence: false,
        },
      ],
    });
    expect(queryClient.getQueryState(["household", "h1"])?.isInvalidated).toBe(true);
    expect(queryClient.getQueryState(["households"])?.isInvalidated).toBe(true);
    expect(await screen.findByLabelText("库存照片")).toBeInTheDocument();
  });

  it("lets users exclude a low-confidence item instead of acknowledging it", async () => {
    let confirmBody: Record<string, unknown> | null = null;
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith("/households/h1/inventory-photos") && (!init?.method || init.method === "GET")) {
        return jsonResponse([pendingDraft]);
      }
      if (
        url.endsWith("/households/h1/inventory-photos/vinv-1/confirm") &&
        init?.method === "POST"
      ) {
        confirmBody = JSON.parse(String(init.body)) as Record<string, unknown>;
        return jsonResponse({
          draft: confirmedDraft,
          added_lots: [confirmedResponse.added_lots[1]],
        });
      }
      throw new Error(`unexpected request ${init?.method ?? "GET"} ${url}`);
    });
    vi.stubGlobal("fetch", fetchMock);
    renderPanel();

    expect(await screen.findByText("待确认草稿")).toBeInTheDocument();
    const submit = screen.getByRole("button", { name: "确认入库" });
    expect(submit).toBeDisabled();
    fireEvent.click(screen.getByLabelText("纳入 大米"));
    expect(screen.getByLabelText("确认低置信度 大米")).toBeDisabled();
    expect(submit).not.toBeDisabled();
    fireEvent.click(submit);

    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("已确认入库 1 项食材"));
    expect(confirmBody).toEqual({
      items: [
        {
          food_id: "egg",
          grams: 100,
          expires_in_days: 7,
          acknowledge_low_confidence: false,
        },
      ],
    });
  });

  it("validates grams and expiry client-side and recovers after an API error", async () => {
    let confirmCalls = 0;
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith("/households/h1/inventory-photos") && (!init?.method || init.method === "GET")) {
        return jsonResponse([pendingDraft]);
      }
      if (
        url.endsWith("/households/h1/inventory-photos/vinv-1/confirm") &&
        init?.method === "POST"
      ) {
        confirmCalls += 1;
        if (confirmCalls === 1) {
          return jsonResponse({ error: { code: "CONFLICT", message: "草稿状态已变化" } }, 409);
        }
        return jsonResponse(confirmedResponse);
      }
      throw new Error(`unexpected request ${init?.method ?? "GET"} ${url}`);
    });
    vi.stubGlobal("fetch", fetchMock);
    renderPanel();

    expect(await screen.findByText("待确认草稿")).toBeInTheDocument();
    fireEvent.click(screen.getByLabelText("确认低置信度 大米"));
    const submit = screen.getByRole("button", { name: "确认入库" });

    fireEvent.change(screen.getByLabelText("大米 克重"), { target: { value: "0" } });
    fireEvent.click(submit);
    expect(await screen.findByRole("alert")).toHaveTextContent("克重需大于 0 且不超过 5000 克");
    expect(confirmCalls).toBe(0);

    fireEvent.change(screen.getByLabelText("大米 克重"), { target: { value: "650" } });
    fireEvent.change(screen.getByLabelText("大米 保质期（天）"), { target: { value: "999" } });
    fireEvent.click(submit);
    expect(await screen.findByRole("alert")).toHaveTextContent("保质期需为 0–365 天的整数");
    expect(confirmCalls).toBe(0);

    fireEvent.change(screen.getByLabelText("大米 保质期（天）"), { target: { value: "3" } });
    fireEvent.click(submit);
    await waitFor(() =>
      expect(screen.getByRole("alert")).toHaveTextContent("草稿状态已变化"),
    );
    expect(confirmCalls).toBe(1);
    expect(screen.getByText("待确认草稿")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "确认入库" })).not.toBeDisabled();

    fireEvent.click(screen.getByRole("button", { name: "确认入库" }));
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("已确认入库 2 项食材"));
    expect(confirmCalls).toBe(2);
  });

  it("previews the selected photo, shows recognition busy state, and retries the same payload", async () => {
    const analyzeBodies: Record<string, unknown>[] = [];
    let resolveFirst: (response: Response) => void = () => {};
    const firstAnalyze = new Promise<Response>((resolve) => {
      resolveFirst = resolve;
    });
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith("/households/h1/inventory-photos") && (!init?.method || init.method === "GET")) {
        return jsonResponse([]);
      }
      if (
        url.endsWith("/households/h1/inventory-photos/analyze") &&
        init?.method === "POST"
      ) {
        analyzeBodies.push(JSON.parse(String(init.body)) as Record<string, unknown>);
        if (analyzeBodies.length === 1) return firstAnalyze;
        return jsonResponse(pendingDraft);
      }
      throw new Error(`unexpected request ${init?.method ?? "GET"} ${url}`);
    });
    vi.stubGlobal("fetch", fetchMock);
    renderPanel();

    const fileInput = await screen.findByLabelText("库存照片");
    expect(screen.getByRole("button", { name: "识别食材" })).toBeDisabled();
    fireEvent.change(fileInput, { target: { files: [pngFile()] } });
    expect(await screen.findByAltText("库存照片预览")).toBeInTheDocument();
    expect(screen.getByText("fridge.png")).toBeInTheDocument();
    const analyzeButton = screen.getByRole("button", { name: "识别食材" });
    expect(analyzeButton).not.toBeDisabled();

    fireEvent.click(analyzeButton);
    const busy = await screen.findByRole("button", { name: "识别中…" });
    expect(busy).toBeDisabled();
    expect(screen.getByLabelText("库存照片")).toBeDisabled();
    expect(analyzeBodies[0]).toEqual({
      filename: "fridge.png",
      mime_type: "image/png",
      image_base64: PNG_BASE64,
    });

    resolveFirst(jsonResponse({ error: { code: "AI_UNAVAILABLE", message: "vision unavailable" } }, 503));
    expect(await screen.findByRole("alert")).toHaveTextContent("识别失败：vision unavailable");
    expect(screen.getByAltText("库存照片预览")).toBeInTheDocument();
    const retry = screen.getByRole("button", { name: "重试识别" });
    expect(retry).not.toBeDisabled();

    fireEvent.click(retry);
    expect(await screen.findByText("待确认草稿")).toBeInTheDocument();
    expect(analyzeBodies).toHaveLength(2);
    expect(analyzeBodies[1]).toEqual(analyzeBodies[0]);
  });

  it("rejects unsupported and oversized files before calling the API", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith("/households/h1/inventory-photos") && (!init?.method || init.method === "GET")) {
        return jsonResponse([]);
      }
      throw new Error(`unexpected request ${init?.method ?? "GET"} ${url}`);
    });
    vi.stubGlobal("fetch", fetchMock);
    renderPanel();

    const fileInput = await screen.findByLabelText("库存照片");
    fireEvent.change(fileInput, {
      target: { files: [new File(["hello"], "notes.txt", { type: "text/plain" })] },
    });
    expect(await screen.findByRole("alert")).toHaveTextContent("仅支持 JPG、PNG 或 WebP");
    expect(screen.queryByAltText("库存照片预览")).not.toBeInTheDocument();

    const big = new File([new Uint8Array(5 * 1024 * 1024 + 1)], "big.png", {
      type: "image/png",
    });
    fireEvent.change(fileInput, { target: { files: [big] } });
    expect(await screen.findByRole("alert")).toHaveTextContent("图片不能超过 5MB");
    expect(screen.queryByAltText("库存照片预览")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "识别食材" })).toBeDisabled();
    expect(
      fetchMock.mock.calls.filter(([url]) => String(url).endsWith("/analyze")),
    ).toHaveLength(0);
  });

  it("discards a draft, shows the outcome notice, and recovers from a discard error", async () => {
    let drafts: InventoryPhotoDraft[] = [pendingDraft];
    let discardCalls = 0;
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith("/households/h1/inventory-photos") && (!init?.method || init.method === "GET")) {
        return jsonResponse(drafts);
      }
      if (
        url.endsWith("/households/h1/inventory-photos/vinv-1/discard") &&
        init?.method === "POST"
      ) {
        discardCalls += 1;
        if (discardCalls === 1) {
          return jsonResponse({ error: { code: "CONFLICT", message: "草稿已被处理" } }, 409);
        }
        drafts = [discardedDraft];
        return jsonResponse(discardedDraft);
      }
      throw new Error(`unexpected request ${init?.method ?? "GET"} ${url}`);
    });
    vi.stubGlobal("fetch", fetchMock);
    renderPanel();

    expect(await screen.findByText("待确认草稿")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "放弃草稿" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("草稿已被处理");
    expect(screen.getByText("待确认草稿")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "放弃草稿" }));
    await waitFor(() =>
      expect(screen.getByRole("status")).toHaveTextContent("已放弃本次识别草稿，未写入库存"),
    );
    expect(discardCalls).toBe(2);
    expect(await screen.findByLabelText("库存照片")).toBeInTheDocument();
    expect(
      fetchMock.mock.calls.filter(([url]) => String(url).includes("/confirm")),
    ).toHaveLength(0);
  });

  it("isolates a pending recognition from another household and keeps it for its owner", async () => {
    let resolveAnalyze: (response: Response) => void = () => {};
    const analyzePromise = new Promise<Response>((resolve) => {
      resolveAnalyze = resolve;
    });
    let h1Analyzed = false;
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith("/households/h1/inventory-photos") && (!init?.method || init.method === "GET")) {
        return jsonResponse(h1Analyzed ? [pendingDraft] : []);
      }
      if (url.endsWith("/households/h2/inventory-photos") && (!init?.method || init.method === "GET")) {
        return jsonResponse([]);
      }
      if (
        url.endsWith("/households/h1/inventory-photos/analyze") &&
        init?.method === "POST"
      ) {
        return analyzePromise;
      }
      throw new Error(`unexpected request ${init?.method ?? "GET"} ${url}`);
    });
    vi.stubGlobal("fetch", fetchMock);
    const { rerenderHousehold } = renderPanel("h1");

    const h1Input = await screen.findByLabelText("库存照片");
    fireEvent.change(h1Input, { target: { files: [pngFile()] } });
    expect(await screen.findByAltText("库存照片预览")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "识别食材" }));
    expect(await screen.findByRole("button", { name: "识别中…" })).toBeDisabled();

    rerenderHousehold("h2");
    expect(await screen.findByLabelText("库存照片")).not.toBeDisabled();
    expect(screen.getByRole("button", { name: "识别食材" })).toBeDisabled();
    expect(screen.queryByAltText("库存照片预览")).not.toBeInTheDocument();
    expect(screen.queryByText("待确认草稿")).not.toBeInTheDocument();
    expect(screen.queryByText("识别中…")).not.toBeInTheDocument();

    h1Analyzed = true;
    resolveAnalyze(jsonResponse(pendingDraft));
    await waitFor(() => expect(fetchMock).toHaveBeenCalled());
    expect(screen.queryByText("待确认草稿")).not.toBeInTheDocument();
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "识别食材" })).toBeDisabled();

    rerenderHousehold("h1");
    expect(await screen.findByText("待确认草稿")).toBeInTheDocument();
  });

  it("shows a warning for ignored unknown catalog foods without hiding known items", async () => {
    const draftWithUnknown: InventoryPhotoDraft = {
      ...pendingDraft,
      unknown_food_ids: ["avocado", "dragon_fruit"],
    };
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith("/households/h1/inventory-photos") && (!init?.method || init.method === "GET")) {
        return jsonResponse([draftWithUnknown]);
      }
      throw new Error(`unexpected request ${init?.method ?? "GET"} ${url}`);
    });
    vi.stubGlobal("fetch", fetchMock);
    renderPanel();

    expect(await screen.findByText("待确认草稿")).toBeInTheDocument();
    expect(screen.getByText(/已忽略 2 项食材库外食材：avocado、dragon_fruit/)).toBeInTheDocument();
    expect(screen.getByText("大米")).toBeInTheDocument();
    expect(screen.getByText("鸡蛋")).toBeInTheDocument();
    expect(screen.queryByText("avocado")).not.toBeInTheDocument();
  });
});