export type Source = {
  id: number;
  chapter: string;
  name: string;
  relative_path: string;
  version_id: number;
  available: boolean;
  text_only: boolean;
};

export type CodeSpan = { start: number; end: number; kind: "keyword" | "string" | "comment" | "number" | "definition" | "builtin" };
export type CodeSyntax = Record<number, CodeSpan[] | undefined>;
export type Detail = Source & { current_version_id: number; content: string; can_generate: boolean; syntax: CodeSyntax };
export type Anchor = { version_id: number; start_line: number; end_line: number };
type NoteFields = { id: number; title: string; body: string; tags: string[]; updated_at: string; excerpt: string };
export type ReferencedNote = NoteFields & Anchor & { file_id: number; file_name: string; can_generate: boolean };
export type Note = ReferencedNote | (NoteFields & {
  file_id: null; file_name: null; version_id: null; start_line: null; end_line: null; can_generate: false;
});

export function hasNoteSource(note: Note): note is ReferencedNote {
  return note.file_id !== null;
}
export type ErrorDetail = { code: string; message: string };
export type QuestionKind = "read_output" | "find_bug" | "short_code";
export const questionKinds: Record<QuestionKind, string> = { read_output: "读输出", find_bug: "找错", short_code: "短代码改写" };
export type BugBehavior = "empty" | "sorted" | "unchanged";
export type AnswerList = (number | string)[];
export type Answer = AnswerList | { line: number; behavior: BugBehavior } | { code: string };
export type Attempt = {
  id: number; answer: Answer; expected: AnswerList; correct: boolean; explanation: string; hints_used: number;
  feedback: { message: string; inputs: AnswerList | null; actual: AnswerList | null; expected: AnswerList | null;
    passed: number | null; total: number | null } | null;
};
export type Draft = { stem: string; inputs: AnswerList; answer: AnswerList; hint: string; explanation: string };
export type Question = Anchor & {
  id: number;
  file_id: number;
  file_name: string;
  status: "queued" | "running" | "ready" | "needs_review" | "failed" | "rejected";
  kind: QuestionKind;
  review_id: number | null;
  is_variant: boolean;
  stem: string | null;
  inputs: AnswerList;
  hint: string | null;
  hints: string[];
  hint_count: number;
  exercise_code: string | null;
  syntax: CodeSyntax;
  code_draft: string | null;
  candidate: Draft | null;
  error: ErrorDetail | null;
  last_attempt: Attempt | null;
};
export type Review = Anchor & {
  id: number; original_question_id: number; file_id: number; file_name: string; kind: QuestionKind; reason: string;
  status: "pending" | "hinted" | "verifying" | "mastered"; due_on: string | null; is_due: boolean; streak: number;
  variant_question_id: number | null; variant_status: Question["status"] | null;
};
export type ReviewHistory = {
  id: number; question_id: number; variant: boolean; correct: boolean; hints_used: number; created_at: string; inputs: AnswerList;
  answer: Answer;
  feedback: Attempt["feedback"];
};
export type ReviewDetail = Review & { history: ReviewHistory[] };
export type ReviewQueue = { today: string; due_count: number; records: Review[] };
export type ImportSummary = {
  chapters: number; files: number; text_only: number; updated: number; unchanged: number; missing: number; skipped: number;
  imported_at: string | null;
  issues: { path: string; reason: string }[];
};

export async function api<T>(path: string, options?: { method: string; body: unknown }): Promise<T> {
  const response = await fetch(`/api/v1${path}`, {
    cache: "no-store",
    ...(options && {
      method: options.method,
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(options.body),
    }),
  }).catch(() => { throw new Error("无法连接工作台服务。"); });
  const data = await response.json().catch(() => undefined);
  if (!response.ok || data === undefined) {
    throw new Error(data?.error?.message ?? "工作台暂时无法响应，请稍后重试。");
  }
  return data as T;
}

export function parseAnswer(input: string, words = false): AnswerList {
  try {
    const parsed: unknown = JSON.parse(input);
    if (Array.isArray(parsed) && parsed.length <= 30 &&
      parsed.every(words ? (value) => typeof value === "string" && value.length <= 40 : Number.isSafeInteger)) return parsed;
  } catch {
    // The example in the form also serves as recovery guidance.
  }
  throw new Error(words ? '请输入带双引号的单词列表，例如 ["pear", "apple"]。' : "请输入整数列表，例如 [3, 1, 2]。");
}

export function lineRange(start: number, end: number) {
  return { start_line: Math.min(start, end), end_line: Math.max(start, end) };
}
