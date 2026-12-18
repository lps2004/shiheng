import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

const captureFrontendException = vi.hoisted(() => vi.fn());

vi.mock("../observability", () => ({
  captureFrontendException,
}));

import ErrorBoundary from "./ErrorBoundary";

function Boom(): never {
  throw new Error("render boom");
}

afterEach(() => {
  captureFrontendException.mockReset();
  vi.restoreAllMocks();
});

describe("ErrorBoundary", () => {
  it("renders an accessible fallback and reports render exceptions", () => {
    const consoleError = vi.spyOn(console, "error").mockImplementation(() => {});

    render(
      <ErrorBoundary>
        <Boom />
      </ErrorBoundary>,
    );

    expect(screen.getByRole("alert")).toBeInTheDocument();
    expect(screen.getByText("页面遇到了一点问题")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "刷新页面" })).toBeInTheDocument();
    expect(captureFrontendException).toHaveBeenCalledTimes(1);
    const call = captureFrontendException.mock.calls[0];
    expect(call?.[0]).toBeInstanceOf(Error);
    expect((call?.[0] as Error).message).toBe("render boom");
    expect(typeof call?.[1]).toBe("string");
    consoleError.mockRestore();
  });

  it("renders children when no error occurs", () => {
    render(
      <ErrorBoundary>
        <p>正常内容</p>
      </ErrorBoundary>,
    );

    expect(screen.getByText("正常内容")).toBeInTheDocument();
    expect(captureFrontendException).not.toHaveBeenCalled();
  });
});