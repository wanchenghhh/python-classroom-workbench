"use client";

import Link from "next/link";
import { useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { api, hasNoteSource, lineRange, type Detail, type ImportSummary, type Note, type ReferencedNote, type ReviewQueue, type Source } from "./api";
import { formatLearningDate } from "./learning-text";
import { PythonLine } from "./python-line";
import { linesOf, sourceLink, type SourceReference } from "./source-link";
import { WorkbenchHeader } from "./workbench-header";

export function Workbench({ reference, initialSearch }: { reference?: SourceReference; initialSearch: string }) {
  const [sources, setSources] = useState<Source[]>([]);
  const [file, setFile] = useState<Detail | null>(null);
  const [notes, setNotes] = useState<ReferencedNote[]>([]);
  const [range, setRange] = useState({ start_line: 1, end_line: 1 });
  const [search, setSearch] = useState(initialSearch);
  const [appliedSearch, setAppliedSearch] = useState(initialSearch);
  const [edited, setEdited] = useState<ReferencedNote | null>(null);
  const [body, setBody] = useState("");
  const [summary, setSummary] = useState<ImportSummary | null>(null);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const [noteError, setNoteError] = useState("");
  const [loading, setLoading] = useState(true);
  const [retry, setRetry] = useState(0);
  const [opening, setOpening] = useState(false);
  const [importing, setImporting] = useState(false);
  const [saving, setSaving] = useState(false);
  const [directoryOpen, setDirectoryOpen] = useState(false);
  const [expandedCode, setExpandedCode] = useState(false);
  const [rangeStep, setRangeStep] = useState<"start" | "end" | null>(null);
  const [due, setDue] = useState<number | null>(null);
  const [jump, setJump] = useState<{ line: number; reveal?: boolean } | null>(null);
  const selection = useRef(0);
  const scan = useRef(0);
  const codePane = useRef<HTMLDivElement>(null);
  const noteInput = useRef<HTMLTextAreaElement>(null);
  const directoryToggle = useRef<HTMLButtonElement>(null);
  const fileTitle = useRef<HTMLHeadingElement>(null);

  useEffect(() => {
    let alive = true;
    async function load() {
      try {
        const [entries, saved, queue, lastImport] = await Promise.all([
          api<Source[]>(`/files?q=${encodeURIComponent(initialSearch)}`), api<Note[]>("/notes?anchored_only=true"),
          api<ReviewQueue>("/reviews").catch(() => null), api<ImportSummary | null>("/import").catch(() => null),
        ]);
        const first = entries.find((item) => item.chapter.startsWith("07") && item.name === "01-列表练习.py") ?? entries[0];
        let initial: Detail | null = null;
        let focus = reference;
        if (focus) {
          initial = await api<Detail>(`/files/${focus.file_id}?version_id=${focus.version_id}`).catch(() => null);
          if (!initial || focus.end_line > linesOf(initial.content).length) focus = undefined;
        }
        if (!initial && first) initial = await api<Detail>(`/files/${first.id}`);
        if (alive) {
          setSources(entries);
          setNotes(saved.filter(hasNoteSource));
          setSummary(lastImport);
          setDue(queue?.due_count ?? null);
          setFile(initial);
          setRange(focus ? lineRange(focus.start_line, focus.end_line) : { start_line: 1, end_line: 1 });
          setJump({ line: focus?.start_line ?? 1, reveal: Boolean(focus) });
          if (reference && !focus) setError("无法定位原引用，已打开可用的课堂资料。");
        }
      } catch (err) {
        if (alive) setError((err as Error).message);
      } finally {
        if (alive) setLoading(false);
      }
    }
    void load();
    return () => { alive = false; };
  }, [reference, initialSearch, retry]);

  useEffect(() => {
    const pane = codePane.current;
    const line = jump && pane?.querySelector<HTMLElement>(`[data-line="${jump.line}"]`);
    if (pane && line) {
      pane.scrollTop += line.getBoundingClientRect().top - pane.getBoundingClientRect().top - 55;
      if (jump?.reveal) line.scrollIntoView({ block: "nearest", inline: "nearest" });
    }
  }, [jump]);

  function rememberSource(detail: Detail, position: typeof range, term = appliedSearch) {
    const href = sourceLink("/classroom", { file_id: detail.id, version_id: detail.version_id,
      ...(position.end_line - position.start_line < 30 ? position : lineRange(position.start_line, position.start_line)) });
    const query = term ? `&q=${encodeURIComponent(term)}` : "";
    window.history.replaceState(null, "", `${href}${query}`);
  }

  async function openFile(id: number, version?: number, note?: ReferencedNote, term = appliedSearch) {
    const request = ++selection.current;
    setOpening(true);
    setError("");
    try {
      const detail = await api<Detail>(`/files/${id}${version ? `?version_id=${version}` : ""}`);
      if (request !== selection.current) return;
      setFile(detail);
      const nextRange = note ? lineRange(note.start_line, note.end_line) : { start_line: 1, end_line: 1 };
      setRange(nextRange);
      rememberSource(detail, nextRange, term);
      setRangeStep(null);
      setExpandedCode(false);
      setDirectoryOpen(false);
      if (directoryOpen) requestAnimationFrame(() => fileTitle.current?.focus());
      setJump({ line: nextRange.start_line, reveal: Boolean(note) });
      if (note) {
        setEdited(note);
        setBody(note.body);
        setNoteError("");
        setNotice("");
      }
    } catch (err) {
      if (request === selection.current) setError((err as Error).message);
    } finally {
      if (request === selection.current) setOpening(false);
    }
  }

  function selectLine(row: number, extend: boolean) {
    const nextRange = lineRange(extend || rangeStep === "end" ? range.start_line : row, row);
    setRange(nextRange);
    if (file) rememberSource(file, nextRange);
    setRangeStep(rangeStep === "start" && !extend ? "end" : null);
  }

  async function loadSources(term: string) {
    const request = ++scan.current;
    const entries = await api<Source[]>(`/files?q=${encodeURIComponent(term)}`);
    if (request === scan.current) {
      setSources(entries);
      setAppliedSearch(term);
    }
    return entries;
  }

  async function importCourses() {
    setImporting(true);
    setError("");
    setNotice("");
    try {
      const result = await api<ImportSummary>("/import", { method: "POST", body: {} });
      setSummary(result);
      setSearch("");
      const entries = await loadSources("");
      const first = entries.find((item) => item.chapter.startsWith("07") && item.name === "01-列表练习.py") ?? entries[0];
      if (first && !file) await openFile(first.id, undefined, undefined, "");
      else if (file) await openFile(file.id, edited ? edited.version_id : undefined, edited ?? undefined, "");
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setImporting(false);
    }
  }

  async function searchSources(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    try {
      const term = search.trim();
      await loadSources(term);
      if (file) rememberSource(file, range, term);
      else window.history.replaceState(null, "", term ? `/classroom?q=${encodeURIComponent(term)}` : "/classroom");
    } catch (err) {
      setError((err as Error).message);
    }
  }

  async function saveNote(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!file || !body.trim() || saving) return;
    setSaving(true);
    setNoteError("");
    setNotice("");
    try {
      const saved = await api<ReferencedNote>(edited ? `/notes/${edited.id}` : "/notes", {
        method: edited ? "PATCH" : "POST",
        body: edited ? { body } : { body, ...range, version_id: file.version_id },
      });
      setNotes((current) => [saved, ...current.filter((note) => note.id !== saved.id)]);
      setEdited(null);
      setBody("");
      setNotice("笔记已保存。");
    } catch (err) {
      setNoteError((err as Error).message);
    } finally {
      setSaving(false);
    }
  }

  const chapters = useMemo(() => Object.groupBy(sources, (source) => source.chapter), [sources]);
  const content = file?.content;
  const text = useMemo(() => content === undefined ? [] : linesOf(content), [content]);
  const orderedNotes = useMemo(() => file
    ? [...notes.filter((note) => note.file_id === file.id), ...notes.filter((note) => note.file_id !== file.id)]
    : notes, [file, notes]);
  const practiceReference = file?.can_generate && range.end_line - range.start_line < 30
    ? { file_id: file.id, version_id: file.version_id, ...range } : undefined;
  const practiceHref = sourceLink("/practice", practiceReference);

  return (
    <>
      <WorkbenchHeader section="classroom" practiceHref={practiceHref} />
      <main id="main-content" tabIndex={-1} className="workbench classroom">
        <div className="classroom-heading">
          <h1>课堂知识</h1>
          <div className="classroom-heading-actions">
            {due !== null && <Link className="link" href="/reviews">今日到期复习 {due} 条</Link>}
            <button id="import-courses" className="secondary" onClick={() => void importCourses()} disabled={loading || importing}>
              {importing ? "正在导入…" : "导入课堂资料"}
            </button>
          </div>
        </div>
        {summary && (
          <div className="notice">
            <p role="status">{summary.imported_at && <>最近导入 {formatLearningDate(summary.imported_at)} · </>}已扫描 {summary.chapters} 章、{summary.files} 个文件，{summary.text_only} 个纯讲解。更新 {summary.updated} 个，
              无变化 {summary.unchanged} 个，缺失 {summary.missing} 个，跳过 {summary.skipped} 个。</p>
            {summary.issues?.length > 0 && <details className="import-issues"><summary>查看未能读取的文件</summary>
              <ul>{summary.issues.map((issue) => <li key={issue.path}><strong>{issue.path}</strong> · {issue.reason}</li>)}</ul>
            </details>}
          </div>
        )}
        {error && <div className="notice problem notice-action" role="alert">
          <span>{error}</span>
          {!file && !sources.length && <button type="button" className="secondary" onClick={() => {
            setError(""); setLoading(true); setRetry((attempt) => attempt + 1);
          }}>重新读取课堂资料</button>}
        </div>}
        <div className="workspace-grid">
          <aside className="panel course-pane" aria-label="课程目录" onKeyDown={(event) => {
            if (event.key === "Escape" && directoryOpen) {
              setDirectoryOpen(false);
              directoryToggle.current?.focus();
            }
          }}>
            <div className="pane-heading directory-heading"><h2>课程目录</h2><span>{loading ? "正在加载" : `${sources.length} 个文件`}</span></div>
            <button type="button" className="directory-toggle" ref={directoryToggle} aria-expanded={directoryOpen} aria-controls="classroom-directory"
              onClick={() => setDirectoryOpen(!directoryOpen)}>
              <span>课程目录</span><span>{directoryOpen ? "收起" : `${sources.length} 个文件 · 展开`}</span>
            </button>
            <div id="classroom-directory" className="directory-content" data-open={directoryOpen}>
              <form className="search" role="search" onSubmit={searchSources}>
                <label className="sr-only" htmlFor="search">搜索课程与笔记</label>
                <input id="search" maxLength={100} value={search} onChange={(event) => setSearch(event.target.value)} placeholder="搜索课程与笔记" />
                <button className="secondary" type="submit">搜索</button>
              </form>
              {appliedSearch && <p className="light-text search-caption">「{appliedSearch}」的搜索结果</p>}
              <div className="course-list">
                {Object.entries(chapters).map(([chapter, entries]) => (
                  <details key={chapter} open={Boolean(appliedSearch) || !file || chapter === file.chapter}>
                    <summary>{chapter}</summary>
                    {entries?.map((item) => (
                      <button type="button" className="file-nav" aria-current={file?.id === item.id ? "true" : undefined}
                        key={item.id} onClick={() => void openFile(item.id)}>
                        {item.name}{item.available ? "" : "（历史）"}
                      </button>
                    ))}
                  </details>
                ))}
                {!sources.length && <p className="light-text">{loading ? "正在加载…" : error ? "暂时无法读取课程目录。" : appliedSearch ? "没有匹配的资料。" : "导入课堂资料后，章节会显示在这里。"}</p>}
              </div>
            </div>
          </aside>

          <div className="study-column">
            <section className="panel source-pane" aria-label="课堂原例" aria-busy={loading || opening}>
              {file ? <>
                <div className="file-heading">
                  <div>
                    <p className="file-context"><span className="source-language">{file.text_only ? "纯讲解" : "Python"}</span>{file.chapter}</p>
                    <h2 ref={fileTitle} tabIndex={-1}>{file.name}</h2>
                  </div>
                  <div className="source-version">
                    <p>{opening ? "正在打开课件…" : `版本 ${file.version_id}${file.available ? "" : " · 原文件当前不可用"}`}</p>
                    {file.current_version_id !== file.version_id && <button className="link" onClick={() => void openFile(file.id)}>查看最新版本</button>}
                  </div>
                </div>
                <div className="code-tools">
                  <p id="classroom-selection" role="status">{rangeStep === "start" ? "请选择起始行" : rangeStep === "end" ? "请选择结束行" : `已选第 ${range.start_line === range.end_line ? range.start_line : `${range.start_line}–${range.end_line}`} 行`}</p>
                  <div className="code-tools-actions">
                    <button type="button" className="secondary" aria-pressed={rangeStep !== null}
                      onClick={() => setRangeStep(rangeStep ? null : "start")}>选多行</button>
                    <button type="button" className="secondary" aria-expanded={expandedCode} aria-controls="classroom-code"
                      onClick={() => setExpandedCode(!expandedCode)}>{expandedCode ? "收起代码" : "展开代码"}</button>
                  </div>
                </div>
                <div id="classroom-code" className={`code${expandedCode ? " code-expanded" : ""}${file.text_only ? " code-explanation" : ""}`} ref={codePane} tabIndex={0}
                  role="region" aria-label="课堂代码" aria-describedby="classroom-selection">
                  {text.map((line, index) => {
                    const row = index + 1;
                    const highlighted = row >= range.start_line && row <= range.end_line;
                    return <div className={highlighted ? "code-row selected" : "code-row"} key={row}>
                      <button type="button" title={`选择第 ${row} 行，按住 Shift 扩选`} aria-label={`选择第 ${row} 行`}
                        aria-pressed={highlighted} data-line={row} tabIndex={row === range.start_line ? 0 : -1}
                        onClick={(event) => selectLine(row, event.shiftKey)}
                        onKeyDown={(event) => {
                          if (event.key !== "ArrowUp" && event.key !== "ArrowDown") return;
                          event.preventDefault();
                          const nextRow = row + (event.key === "ArrowUp" ? -1 : 1);
                          codePane.current?.querySelector<HTMLElement>(`[data-line="${nextRow}"]`)?.focus();
                        }}>{row}</button>
                      <code><PythonLine text={line} spans={file.syntax?.[row]} /></code>
                    </div>;
                  })}
                </div>
                <div className="source-actions">
                  <button type="button" className="secondary" disabled={saving} onClick={() => noteInput.current?.focus()}>写引用笔记</button>
                  {practiceReference && <Link className="primary" href={practiceHref}>用选中代码去练习</Link>}
                </div>
              </> : <div className="empty-state"><h2>{loading ? "正在读取课件" : "从一份课堂原例开始"}</h2>
                {!loading && <p>从课程目录选一个文件，或先导入课堂资料。</p>}
              </div>}
            </section>

            <section className="panel notes-pane" aria-labelledby="quote-notes-heading">
              <div className="pane-heading"><h2 id="quote-notes-heading">引用笔记</h2><span>{notes.length} 条最近记录</span></div>
              <div className="quote-notes-layout">
                <form onSubmit={saveNote} className="note-form">
                  <label htmlFor="note-body">{edited ? "编辑笔记" : "写下你的理解"}</label>
                  <p id="note-source" className="light-text">{edited ? `${edited.file_name} · 第 ${edited.start_line}–${edited.end_line} 行`
                    : file ? `引用第 ${range.start_line}–${range.end_line} 行` : "选择文件后即可写笔记。"}</p>
                  <textarea id="note-body" ref={noteInput} value={body} onChange={(event) => setBody(event.target.value)}
                    aria-describedby={noteError ? "note-source note-error" : "note-source"} maxLength={3000}
                    placeholder="这段代码为什么这样写？" disabled={!file || saving} />
                  {noteError && <p id="note-error" className="problem-text" role="alert">{noteError}</p>}
                  <div className="note-actions">
                    <button className="primary" type="submit" disabled={!file || opening || !body.trim() || saving}>
                      {saving ? "正在保存…" : "保存笔记"}
                    </button>
                    {edited && <button className="secondary" type="button" disabled={saving} onClick={() => {
                      setEdited(null); setBody(""); setNoteError("");
                    }}>取消编辑</button>}
                  </div>
                  {notice && <p className="light-text" role="status">{notice}</p>}
                </form>
                <div className="saved-notes">
                  {orderedNotes.map((note) => <article className="saved-note" key={note.id}>
                    {note.title && <h3>{note.title}</h3>}
                    <p className="light-text">{note.file_name} · 第 {note.start_line}–{note.end_line} 行</p>
                    <p>{note.body}</p>
                    <button type="button" className="link" disabled={saving} onClick={() => void openFile(note.file_id, note.version_id, note)}>
                      回到引用并编辑
                    </button>
                  </article>)}
                  {!notes.length && <p className="light-text">{loading ? "正在读取笔记…" : "保存的笔记会显示在这里。"}</p>}
                </div>
              </div>
            </section>
          </div>
        </div>
      </main>
    </>
  );
}
