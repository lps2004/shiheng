import { describe, expect, it } from "vitest";
import {
  buildSharedPlanUrl,
  feedbackSignalLabel,
  shareStatusLabel,
  sharedTokenFromPath,
} from "./share";

describe("share helpers", () => {
  it("extracts only the public share page token path", () => {
    expect(sharedTokenFromPath("/shared/plans/tok-abc")).toBe("tok-abc");
    expect(sharedTokenFromPath("/shared/plans/tok-abc/")).toBe("tok-abc");
    expect(sharedTokenFromPath("/shared/plans/a%2Fb")).toBe("a/b");
    expect(sharedTokenFromPath("/")).toBeNull();
    expect(sharedTokenFromPath("/shared/plans/")).toBeNull();
    expect(sharedTokenFromPath("/api/v1/shared/plans/tok-abc")).toBeNull();
    expect(sharedTokenFromPath("/shared/plans/bad%ZZ")).toBeNull();
  });

  it("builds encoded share URLs and exposes Chinese labels", () => {
    expect(buildSharedPlanUrl("https://example.com/", "tok abc")).toBe(
      "https://example.com/shared/plans/tok%20abc",
    );
    expect(buildSharedPlanUrl("http://localhost:5173", "tok-1")).toBe(
      "http://localhost:5173/shared/plans/tok-1",
    );
    expect(feedbackSignalLabel("like")).toBe("喜欢");
    expect(feedbackSignalLabel("dislike")).toBe("不喜欢");
    expect(feedbackSignalLabel("too_troublesome")).toBe("太麻烦");
    expect(shareStatusLabel("active")).toBe("有效");
    expect(shareStatusLabel("expired")).toBe("已过期");
    expect(shareStatusLabel("revoked")).toBe("已撤销");
  });
});