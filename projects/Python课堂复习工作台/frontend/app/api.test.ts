import { describe, expect, it } from "vitest";
import { lineRange, parseAnswer } from "./api";

describe("answer input", () => {
  it("keeps first-occurrence order in the typed answer", () => {
    expect(parseAnswer("[3, 1, 2]")).toEqual([3, 1, 2]);
  });

  it("rejects ambiguous input and non-integers", () => {
    for (const input of ["3, 1, 2", '["3", 1]', "[1.5]", "[9007199254740992]"]) {
      expect(() => parseAnswer(input)).toThrow("请输入整数列表");
    }
  });

  it("normalizes selected lines for backward selections", () => {
    expect(lineRange(16, 3)).toEqual({ start_line: 3, end_line: 16 });
  });

  it("accepts words for a word-list variant and rejects mixed lists", () => {
    expect(parseAnswer('["pear","apple"]', true)).toEqual(["pear", "apple"]);
    expect(() => parseAnswer('["pear",1]', true)).toThrow("单词列表");
  });
});
