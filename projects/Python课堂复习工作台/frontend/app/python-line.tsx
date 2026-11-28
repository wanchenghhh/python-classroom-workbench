import type { CodeSpan } from "./api";

export function PythonLine({ text, spans }: { text: string; spans?: CodeSpan[] }) {
  if (!spans?.length) return text || " ";
  const characters = Array.from(text);
  return <>
    {spans.map(({ start, end, kind }, index) => {
      const plain = characters.slice(spans[index - 1]?.end ?? 0, start).join("");
      return <span key={start}>{plain}<span className={`syntax-${kind}`}>{characters.slice(start, end).join("")}</span></span>;
    })}
    {characters.slice(spans[spans.length - 1].end).join("")}
  </>;
}
