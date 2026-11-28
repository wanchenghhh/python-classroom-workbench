import type { Note } from "./api";

const learningDate = new Intl.DateTimeFormat("zh-CN", {
  month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit", timeZone: "Asia/Shanghai",
});

export function noteTitle(note: Note) {
  const firstLine = note.body.split("\n").find((line) => line.trim() && !line.startsWith("```"));
  return note.title || note.file_name || firstLine?.trim().slice(0, 36) || "无标题笔记";
}

export function formatLearningDate(value: string) {
  const date = new Date(value);
  return Number.isNaN(date.valueOf()) ? value : learningDate.format(date);
}
