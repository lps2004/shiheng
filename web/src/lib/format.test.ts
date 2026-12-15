import { describe, expect, it } from "vitest";
import { grams, latency, money, shortId } from "../lib/format";

describe("format helpers", () => {
  it("renders money from cents", () => {
    expect(money(12345)).toBe("¥123.45");
    expect(money(0)).toBe("¥0.00");
  });

  it("renders grams and kilograms", () => {
    expect(grams(450)).toBe("450 g");
    expect(grams(1250)).toBe("1.25 kg");
  });

  it("renders latency", () => {
    expect(latency(850)).toBe("850 ms");
    expect(latency(1250)).toBe("1.3 s");
  });

  it("shortens long ids without hiding the suffix", () => {
    expect(shortId("plan-h1-1234567890")).toContain("…");
    expect(shortId("short")).toBe("short");
  });
});