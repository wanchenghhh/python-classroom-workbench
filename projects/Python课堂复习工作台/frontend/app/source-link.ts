import type { Anchor } from "./api";

export type SourceReference = Anchor & { file_id: number };
type SearchParams = Record<string, string | string[] | undefined>;

export function sourceReference(params: SearchParams): SourceReference | undefined {
  const values = [params.file, params.version, params.from, params.to];
  if (!values.every((value) => typeof value === "string" && /^[1-9]\d*$/.test(value))) return;
  const [file_id, version_id, start_line, end_line] = values.map(Number);
  if (![file_id, version_id, start_line, end_line].every(Number.isSafeInteger)) return;
  if (end_line < start_line || end_line - start_line >= 30) return;
  return { file_id, version_id, start_line, end_line };
}

export function sourceLink(page: "/classroom" | "/practice", source?: SourceReference) {
  if (!source) return page;
  const query = new URLSearchParams({
    file: String(source.file_id), version: String(source.version_id),
    from: String(source.start_line), to: String(source.end_line),
  });
  return `${page}?${query}`;
}

export function positiveId(value: string | string[] | undefined): number | undefined {
  return typeof value === "string" && /^[1-9]\d*$/.test(value) && Number.isSafeInteger(Number(value))
    ? Number(value) : undefined;
}

export function practiceLink(questionId: number, source?: SourceReference) {
  const path = sourceLink("/practice", source);
  return `${path}${source ? "&" : "?"}question=${questionId}`;
}

export function linesOf(text: string) {
  return text.replace(/\r\n?/g, "\n").replace(/\n$/, "").split("\n");
}
