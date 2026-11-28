"use client";

import Link from "next/link";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { api, hasNoteSource, type Note } from "../api";
import { formatLearningDate, noteTitle } from "../learning-text";
import { sourceLink } from "../source-link";
import { WorkbenchHeader } from "../workbench-header";

type NoteFields = Pick<Note, "title" | "body" | "tags">;

export function Notebook({ requestedId }: { requestedId?: number }) {
  const [records, setRecords] = useState<Note[] | null>(null);
  const [selected, setSelected] = useState<Note | null>(null);
  const [query, setQuery] = useState("");
  const [appliedQuery, setAppliedQuery] = useState("");
  const [listError, setListError] = useState("");
  const [searching, setSearching] = useState(false);
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const [retry, setRetry] = useState(0);
  const heading = useRef<HTMLHeadingElement>(null);

  useEffect(() => {
    let active = true;
    void Promise.allSettled([api<Note[]>("/notes"), requestedId ? api<Note>(`/notes/${requestedId}`) : Promise.resolve(null)])
      .then(([rows, requested]) => {
        if (!active) return;
        if (rows.status === "fulfilled") {
          setRecords(rows.value);
          setSelected(requested.status === "fulfilled" && requested.value ? requested.value : rows.value[0] ?? null);
        }
        if (rows.status === "rejected") setListError((rows.reason as Error).message);
        else if (requested.status === "rejected") setListError((requested.reason as Error).message);
      });
    return () => { active = false; };
  }, [requestedId, retry]);

  function openNote(note: Note | null, moveFocus = true) {
    setSelected(note);
    setSaved(false);
    window.history.replaceState(null, "", note ? `/notes?note=${note.id}` : "/notes");
    if (moveFocus) heading.current?.focus();
  }

  async function findNotes(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (searching) return;
    setSearching(true);
    setListError("");
    const term = query.trim();
    try {
      setRecords(await api<Note[]>(`/notes?q=${encodeURIComponent(term)}`));
      setAppliedQuery(term);
    } catch (err) {
      setListError((err as Error).message);
    } finally {
      setSearching(false);
    }
  }

  async function save(fields: NoteFields) {
    setSaving(true);
    setSaved(false);
    try {
      const note = await api<Note>(selected ? `/notes/${selected.id}` : "/notes",
        { method: selected ? "PATCH" : "POST", body: fields });
      openNote(note, false);
      setSaved(true);
      if (!appliedQuery) setRecords((rows) => [note, ...(rows ?? []).filter((item) => item.id !== note.id)].slice(0, 100));
      else {
        try {
          setRecords(await api<Note[]>(`/notes?q=${encodeURIComponent(appliedQuery)}`));
        } catch (err) {
          setListError((err as Error).message);
        }
      }
    } finally {
      setSaving(false);
    }
  }

  return (
    <>
      <WorkbenchHeader section="notes" />
      <main id="main-content" tabIndex={-1} className="workbench notebook">
        <div className="classroom-heading"><h1>我的笔记</h1>
          <button type="button" className="primary" disabled={saving || searching || records === null} onClick={() => openNote(null)}>新建独立笔记</button>
        </div>
        {listError && <div className="notice problem notice-action" role="alert"><span>{listError}</span>
          {!records && <button type="button" className="secondary" onClick={() => { setListError(""); setRetry((value) => value + 1); }}>重新读取</button>}
        </div>}
        <div className="notebook-grid">
          <section className="panel" aria-labelledby="note-list-heading">
            <div className="pane-heading"><h2 id="note-list-heading">笔记列表</h2>{records && <span>{records.length} 条</span>}</div>
            <form className="search" onSubmit={findNotes} role="search">
              <label className="sr-only" htmlFor="notebook-search">搜索笔记</label>
              <input id="notebook-search" value={query} maxLength={100} placeholder="搜索标题、正文或标签" onChange={(event) => setQuery(event.target.value)} />
              <button className="secondary" disabled={searching || saving}>搜索</button>
            </form>
            <div className="notebook-list" aria-busy={!records && !listError || searching}>
              {records?.map((note) => (
                <button type="button" key={note.id} className="notebook-record" disabled={saving}
                  aria-current={note.id === selected?.id ? "true" : undefined} onClick={() => openNote(note)}>
                  <strong>{noteTitle(note)}</strong>
                  <small>{formatLearningDate(note.updated_at)} · {note.file_name ? "课堂引用" : "独立笔记"}</small>
                  {note.tags.length > 0 && <span>{note.tags.join(" · ")}</span>}
                </button>
              ))}
              {records?.length === 0 && <p className="light-text">{appliedQuery ? "没有匹配的笔记。" : "保存的笔记会显示在这里。"}</p>}
              {!records && !listError && <p className="light-text" role="status">正在读取笔记…</p>}
            </div>
          </section>
          <section className="panel" aria-labelledby="note-editor-heading">
            <div className="pane-heading"><h2 id="note-editor-heading" ref={heading} tabIndex={-1}>{selected ? "编辑笔记" : "独立笔记"}</h2></div>
            <div className="notebook-detail">
              {selected && hasNoteSource(selected) && <div className="note-origin">
                <div className="note-origin-links">
                  <Link className="link" href={sourceLink("/classroom", selected)}>查看原引用 · {selected.file_name} · 第 {selected.start_line}–{selected.end_line} 行</Link>
                  {selected.can_generate && <Link className="secondary" href={sourceLink("/practice", selected)}>用原引用去练习</Link>}
                </div>
                {selected.excerpt && <details><summary>查看引用代码</summary><pre>{selected.excerpt}</pre></details>}
              </div>}
              <NoteEditor key={selected?.id ?? "new"} note={selected} saving={saving || records === null} saved={saved} onSave={save} />
            </div>
          </section>
        </div>
      </main>
    </>
  );
}

function NoteEditor({ note, saving, saved, onSave }: {
  note: Note | null; saving: boolean; saved: boolean; onSave: (fields: NoteFields) => Promise<void>;
}) {
  const [title, setTitle] = useState(note?.title ?? "");
  const [body, setBody] = useState(note?.body ?? "");
  const [tagInput, setTagInput] = useState(note?.tags.join("，") ?? "");
  const [error, setError] = useState("");
  const [dirty, setDirty] = useState(false);
  const textInput = useRef<HTMLTextAreaElement>(null);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (saving || !body.trim()) return;
    setError("");
    const tags = [...new Set(tagInput.split(/[，,、]/).map((tag) => tag.trim()).filter(Boolean))];
    if (tags.length > 8 || tags.some((tag) => Array.from(tag).length > 24)) {
      setError("最多填写 8 个标签，每个标签最多 24 个字。");
      return;
    }
    try {
      await onSave({ title, body, tags });
      setDirty(false);
    } catch (err) {
      setError((err as Error).message);
    }
  }

  function insertCodeBlock() {
    const input = textInput.current;
    if (!input || saving) return;
    const before = body.slice(0, input.selectionStart);
    const after = body.slice(input.selectionEnd);
    const selected = body.slice(input.selectionStart, input.selectionEnd);
    const prefix = (before && !before.endsWith("\n") ? "\n" : "") + "```python\n";
    const next = before + prefix + selected + "\n```\n" + after;
    if (next.length > 3000) return;
    setBody(next);
    setDirty(true);
    requestAnimationFrame(() => {
      input.focus();
      input.setSelectionRange(before.length + prefix.length, before.length + prefix.length + selected.length);
    });
  }

  const blocks = body.split(/^\x60{3}[^\n]*\r?\n([\s\S]*?)^\x60{3}[ \t]*(?:\r?\n|$)/m);
  return (
    <form className="notebook-form" onSubmit={submit}>
      <label htmlFor="note-title">标题</label>
      <input id="note-title" value={title} maxLength={80} disabled={saving} onChange={(event) => { setTitle(event.target.value); setDirty(true); }} />
      <label htmlFor="note-tags">知识点标签</label>
      <input id="note-tags" value={tagInput} maxLength={200} disabled={saving} placeholder="例如 循环，列表"
        onChange={(event) => { setTagInput(event.target.value); setDirty(true); }} />
      <div className="notebook-body-heading">
        <label htmlFor="notebook-body">正文</label>
        <button className="secondary" type="button" onClick={insertCodeBlock} disabled={saving}>插入代码块</button>
      </div>
      <textarea id="notebook-body" ref={textInput} value={body} maxLength={3000} required disabled={saving}
        onChange={(event) => { setBody(event.target.value); setDirty(true); }} />
      {blocks.length > 1 && <details className="note-preview"><summary>预览笔记</summary><div>
        {blocks.map((text, index) => text ? index % 2 === 1
          ? <pre key={index}><code>{text.trimEnd()}</code></pre>
          : <p key={index}>{text}</p> : null)}
      </div></details>}
      <div className="note-actions">
        <button className="primary" type="submit" disabled={saving || !body.trim()}>{saving ? "正在保存…" : "保存笔记"}</button>
        {saved && !dirty && <p className="light-text" role="status">笔记已保存。</p>}
      </div>
      {error && <p className="problem-text" role="alert">{error}</p>}
    </form>
  );
}
