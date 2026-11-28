import { describe, expect, it } from "vitest";
import { sourceLink, sourceReference } from "./source-link";

describe("links between classroom and practice", () => {
  const reference = { file_id: 47, version_id: 52, start_line: 8, end_line: 16 };

  it("round trips the original file version and line range", () => {
    for (const page of ["/classroom", "/practice"] as const) {
      const link = new URL(sourceLink(page, reference), "http://127.0.0.1");
      expect(link.pathname).toBe(page);
      expect(sourceReference(Object.fromEntries(link.searchParams))).toEqual(reference);
    }
  });

  it("ignores incomplete, ambiguous, or out-of-range references", () => {
    const params = { file: "47", version: "52", from: "8", to: "16" };
    for (const override of [{ file: undefined }, { version: ["52", "53"] }, { from: "0" }, { to: "7" }, { to: "38" }]) {
      expect(sourceReference({ ...params, ...override })).toBeUndefined();
    }
  });
});
