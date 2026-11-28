"use client";

import Link from "next/link";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { api, parseAnswer, questionKinds, type Anchor, type Answer, type Attempt, type BugBehavior, type Detail, type Question,
  type QuestionKind, type Review, type Source } from "./api";
import { linesOf, practiceLink, sourceLink, type SourceReference } from "./source-link";
import { PythonLine } from "./python-line";
import { WorkbenchHeader } from "./workbench-header";

type PracticeSource = { reference: SourceReference; excerpt: string; fileName: string };

export function PracticeWorkbench({ reference, questionId }: { reference?: SourceReference; questionId?: number }) {
  const [selected, setSelected] = useState<PracticeSource | null>(null);
  const [modelReady, setModelReady] = useState<boolean | null>(null);
  const [evaluatorReady, setEvaluatorReady] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    async function load() {
      try {
        const health = api<{ model_configured: boolean; evaluator_ready: boolean }>("/health");
        const findSource = async () => {
          if (reference) return api<Detail>(`/files/${reference.file_id}?version_id=${reference.version_id}`);
          const rows = await api<Source[]>("/files?q=01-列表练习.py");
          const original = rows.find((item) => item.chapter.startsWith("07") && item.name === "01-列表练习.py");
          return original ? api<Detail>(`/files/${original.id}`) : null;
        };
        const [status, file] = await Promise.all([health, findSource()]);
        if (!active) return;
        setModelReady(status.model_configured);
        setEvaluatorReady(status.evaluator_ready);
        if (!file?.can_generate || !file.content) {
          setSelected(null);
          if (reference) setError("这条课堂引用暂时不能发起保序去重题。");
          return;
        }
        const lines = linesOf(file.content);
        const first = reference?.start_line ?? (lines.length >= 16 ? 8 : 1);
        const last = reference?.end_line ?? Math.min(lines.length, 16);
        if (last > lines.length) {
          setSelected(null);
          setError("当前版本找不到这些行。请在课堂知识页重新选取。");
          return;
        }
        setSelected({
          reference: { file_id: file.id, version_id: file.version_id, start_line: first, end_line: last },
          excerpt: lines.slice(first - 1, last).join("\n"), fileName: file.name,
        });
        setError("");
      } catch (err) {
        if (active) {
          setSelected(null);
          setModelReady(false);
          setError((err as Error).message);
        }
      }
    }
    void load();
    return () => { active = false; };
  }, [reference]);

  const anchor = selected?.reference;
  const classroomHref = sourceLink("/classroom", anchor);

  return (
    <>
      <WorkbenchHeader section="practice" classroomHref={classroomHref} practiceHref={sourceLink("/practice", reference)} />
      <main id="main-content" tabIndex={-1} className="workbench practice-page">
        <div className="classroom-heading">
          <h1>练习</h1>
          <Link className="secondary" href={classroomHref}>返回课堂知识</Link>
        </div>
        {error && <p className="notice problem" role="alert">{error}</p>}
        <Practice anchor={anchor ?? null} fileName={selected?.fileName ?? ""} excerpt={selected?.excerpt ?? ""}
          modelReady={modelReady} evaluatorReady={evaluatorReady} requestedId={questionId} />
      </main>
    </>
  );
}

const labels: Record<Question["status"], string> = {
  queued: "已排队", running: "正在生成", ready: "可作答",
  needs_review: "待核对", failed: "生成失败", rejected: "已拒绝",
};

function rememberQuestion(question: Question) {
  window.history.replaceState(null, "", practiceLink(question.id, question));
}

type Props = {
  anchor: SourceReference | null;
  fileName: string;
  excerpt: string;
  modelReady: boolean | null;
  evaluatorReady: boolean;
  requestedId?: number;
};

function Practice({ anchor, fileName, excerpt, modelReady, evaluatorReady, requestedId }: Props) {
  const [history, setHistory] = useState<Question[]>([]);
  const [question, setQuestion] = useState<Question | null>(null);
  const [sending, setSending] = useState(false);
  const [kind, setKind] = useState<QuestionKind>("read_output");
  const [preview, setPreview] = useState<{ source: string; text: string } | null>(null);
  const [consent, setConsent] = useState(false);
  const [error, setError] = useState("");
  const [reviewNotice, setReviewNotice] = useState("");
  const [loadingHistory, setLoadingHistory] = useState(true);
  const [reconnect, setReconnect] = useState(0);
  const [interruptedQuestion, setInterruptedQuestion] = useState<number | null>(null);
  const request = useRef<{ identity: string; id: string } | null>(null);
  const previewButton = useRef<HTMLButtonElement>(null);
  const previewInput = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    let active = true;
    void Promise.allSettled([
      api<Question[]>("/questions"),
      requestedId ? api<Question>(`/questions/${requestedId}`) : Promise.resolve(null),
    ]).then(([historyResult, requestedResult]) => {
      if (!active) return;
      const rows = historyResult.status === "fulfilled" ? historyResult.value : [];
      const requested = requestedResult.status === "fulfilled" ? requestedResult.value : null;
      setHistory(requested && !rows.some((item) => item.id === requested.id) ? [requested, ...rows] : rows);
      setQuestion(requested ?? rows[0] ?? null);
      setLoadingHistory(false);
      if (requestedResult.status === "rejected") setError((requestedResult.reason as Error).message);
      else if (historyResult.status === "rejected") setError((historyResult.reason as Error).message);
    });
    return () => { active = false; };
  }, [requestedId]);

  const questionId = question?.id;
  const source = anchor ? `${anchor.version_id}:${anchor.start_line}:${anchor.end_line}` : "";
  const activePreview = preview?.source === source ? preview : null;

  function closePreview() {
    setPreview(null);
    setConsent(false);
    previewButton.current?.focus();
  }
  const pending = question?.status === "queued" || question?.status === "running";
  useEffect(() => {
    if (!questionId || !pending) return;
    let active = true;
    let next: ReturnType<typeof setTimeout>;
    let failures = 0;
    async function refresh() {
      try {
        const latest = await api<Question>(`/questions/${questionId}`);
        if (!active) return;
        failures = 0;
        setInterruptedQuestion(null);
        setQuestion((current) => current?.id === latest.id ? latest : current);
        setHistory((current) => current.map((item) => item.id === latest.id ? latest : item));
        if (latest.status !== "queued" && latest.status !== "running") return;
      } catch {
        if (!active) return;
        failures++;
        setInterruptedQuestion(questionId ?? null);
        if (failures >= 3) return;
      }
      next = setTimeout(() => void refresh(), document.hidden ? 4500 : 900 * 2 ** failures);
    }
    next = setTimeout(() => void refresh(), 900);
    return () => { active = false; clearTimeout(next); };
  }, [questionId, pending, reconnect]);

  async function generate(approvedExcerpt?: string) {
    if (!anchor || sending) return;
    setSending(true);
    setError("");
    setReviewNotice("");
    const requestAnchor: Anchor = { version_id: anchor.version_id, start_line: anchor.start_line, end_line: anchor.end_line };
    const identity = JSON.stringify({ ...requestAnchor, kind, approvedExcerpt });
    if (request.current?.identity !== identity) request.current = { identity, id: crypto.randomUUID() };
    try {
      const created = await api<Question>("/questions", {
        method: "POST",
        body: { ...requestAnchor, request_id: request.current.id, kind, excerpt: approvedExcerpt ?? "", consent: Boolean(approvedExcerpt) },
      });
      request.current = null;
      setQuestion(created);
      rememberQuestion(created);
      setHistory((current) => [created, ...current.filter((item) => item.id !== created.id)]);
      setPreview(null);
      setConsent(false);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setSending(false);
    }
  }

  async function review(decision: "approve" | "reject") {
    if (!question || sending) return;
    setSending(true);
    setError("");
    try {
      const latest = await api<Question>(`/questions/${question.id}/review`, { method: "POST", body: { decision } });
      setQuestion(latest);
      setHistory((current) => current.map((item) => item.id === latest.id ? latest : item));
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setSending(false);
    }
  }

  function updateQuestion(latest: Question) {
    setQuestion((current) => current?.id === latest.id ? latest : current);
    setHistory((current) => current.map((item) => item.id === latest.id ? latest : item));
  }

  function updateAttemptFields(id: number, fields: Partial<Pick<Question, "last_attempt" | "code_draft">>) {
    setQuestion((current) => current?.id === id ? { ...current, ...fields } : current);
    setHistory((current) => current.map((item) => item.id === id ? { ...item, ...fields } : item));
  }

  async function nextHint() {
    if (!question || sending) return;
    setSending(true);
    setError("");
    try {
      updateQuestion(await api<Question>(`/questions/${question.id}/hint`, {
        method: "POST", body: { level: question.hints.length + 1 },
      }));
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setSending(false);
    }
  }

  async function addToReview() {
    if (!question || sending) return;
    setSending(true);
    setError("");
    setReviewNotice("");
    try {
      const entry = await api<Review>("/reviews", { method: "POST", body: { question_id: question.id } });
      updateQuestion({ ...question, review_id: entry.id });
      setReviewNotice("已加入错题复习。");
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setSending(false);
    }
  }

  function submitted(attempt: Attempt) {
    if (!question) return;
    updateAttemptFields(question.id, { last_attempt: attempt });
    void api<Question>(`/questions/${question.id}`).then(updateQuestion).catch(() => {});
  }

  return (
    <section className="panel practice-pane" aria-label="保序去重练习">
      <div className="pane-heading"><h2>练习 · 保序去重</h2><span>第 07 章</span></div>
      <div className="practice-content">
        {anchor ? (
          <div className="practice-start">
            <Link className="link source-reference" href={sourceLink("/classroom", anchor)}>
              {fileName} · 第 {anchor.start_line}–{anchor.end_line} 行
            </Link>
            <p>根据当前原例出题，默认只发送合成样例。</p>
            {modelReady === false && <p className="model-message" role="status">配置 DeepSeek Key 后可生成真实题目。</p>}
            <label className="kind-picker" htmlFor="question-kind">题型
              <select id="question-kind" value={kind} disabled={sending || pending || loadingHistory}
                onChange={(event) => { setKind(event.target.value as QuestionKind); setPreview(null); setConsent(false); }}>
                {Object.entries(questionKinds).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
              </select>
            </label>
            <div className="note-actions">
              <button className="primary" onClick={() => void generate()} disabled={sending || pending || loadingHistory || !modelReady}>{sending ? "正在提交…" : "用合成样例出题"}</button>
              <button ref={previewButton} className="secondary" aria-expanded={Boolean(activePreview)}
                aria-controls={activePreview ? "source-preview" : undefined} disabled={sending || pending || loadingHistory || !modelReady || !excerpt.trim()}
                onClick={() => {
                  setPreview({ source, text: excerpt.slice(0, 600) });
                  setConsent(false);
                  requestAnimationFrame(() => previewInput.current?.focus());
                }}>预览要发送的片段</button>
            </div>
          </div>
        ) : <p className="light-text">{modelReady === null ? "正在读取练习来源…" : "在课堂知识页导入资料后，即可用第 07 章「01-列表练习.py」出题。"}</p>}
        {activePreview !== null && anchor && <section id="source-preview" className="preview" aria-label="课堂片段发送确认"
          onKeyDown={(event) => { if (event.key === "Escape" && !sending) closePreview(); }}>
          <label htmlFor="model-excerpt">将发送的课堂片段，最多 12 行</label>
          <textarea ref={previewInput} id="model-excerpt" value={activePreview.text} maxLength={600}
            onChange={(event) => { setPreview({ source, text: event.target.value }); setConsent(false); }} />
          <label className="check-label"><input type="checkbox" checked={consent} onChange={(event) => setConsent(event.target.checked)} />
            我有权分享，已去除敏感内容，同意本次发送给 DeepSeek。</label>
          <div className="note-actions">
            <button className="primary" disabled={!consent || !activePreview.text.trim() || sending}
              onClick={() => void generate(activePreview.text)}>确认发送并出题</button>
            <button className="secondary" disabled={sending} onClick={closePreview}>取消</button>
          </div>
        </section>}
        {error && <p className="notice problem" role="alert">{error}</p>}
        {loadingHistory && <p className="light-text" role="status">正在读取练习记录…</p>}
        {history.length > 1 && <label className="history" htmlFor="practice-history">最近练习
          <select id="practice-history" value={question?.id ?? ""} disabled={sending}
            onChange={(event) => {
              const chosen = history.find((item) => item.id === Number(event.target.value));
              if (!chosen) return;
              setError(""); setReviewNotice(""); setQuestion(chosen);
              rememberQuestion(chosen);
            }}>
            {history.map((item) => <option key={item.id} value={item.id}>{item.is_variant ? "变式" : "练习"} {item.id} · {questionKinds[item.kind]} · {labels[item.status]}</option>)}
          </select>
        </label>}
        {question && <article className="question-card">
          <div className="question-meta"><strong role="status" className="status-label" data-state={question.status}>{labels[question.status] ?? "状态待确认"}</strong><span>{question.is_variant ? "到期变式 · " : ""}{questionKinds[question.kind]}</span>
            <Link className="link" href={sourceLink("/classroom", question)}>
              {question.file_name} · 第 {question.start_line}–{question.end_line} 行
            </Link>
          </div>
          {pending && interruptedQuestion === question.id && <div className="notice problem notice-action" role="status">
            <span>连接暂时中断。可以重新查询原题的状态。</span>
            <button type="button" className="secondary" onClick={() => setReconnect((value) => value + 1)}>重新查询</button>
          </div>}
          {question.error && <p className="problem-text" role="status">{question.error.message}</p>}
          {question.review_id && <p><Link className="link" href={`/reviews?record=${question.review_id}`}>
            {question.is_variant ? "返回这条错题" : "查看错题记录"}
          </Link></p>}
          {question.status === "needs_review" && question.candidate && <>
            <p>{question.candidate.stem}</p>
            <p>模型输入 <code>{JSON.stringify(question.candidate.inputs)}</code> · 模型答案 <code>{JSON.stringify(question.candidate.answer)}</code></p>
            <p>固定输入 <code>{JSON.stringify(question.inputs)}</code></p>
            <div className="note-actions">
              <button className="primary" disabled={sending} onClick={() => void review("approve")}>采用固定题面</button>
              <button className="secondary" disabled={sending} onClick={() => void review("reject")}>拒绝此题</button>
            </div>
          </>}
          {question.status === "ready" && <>
            <p className="question-stem">{question.stem}</p>
            <p>输入 <code>{JSON.stringify(question.inputs)}</code></p>
            <div className="exercise-hints">
              <ol aria-live="polite">
                {question.hints.map((hint, index) => <li key={index}>{hint}</li>)}
              </ol>
              {question.hints.length < question.hint_count &&
                <button className="secondary" disabled={sending} onClick={() => void nextHint()}>
                  {question.hints.length === 0 ? "查看第 1 条提示" : "查看下一条提示"}
                </button>}
            </div>
            <AnswerForm key={question.id} question={question} evaluatorReady={evaluatorReady}
              onAttempt={submitted}
              onDraft={(code) => updateAttemptFields(question.id, { code_draft: code })} />
            {!question.is_variant && (!question.review_id || reviewNotice) && <div className="review-action">
              {!question.review_id && <button className="secondary" onClick={() => void addToReview()} disabled={sending}>加入错题复习</button>}
              {reviewNotice && <span className="light-text" role="status">{reviewNotice}</span>}
            </div>}
          </>}
        </article>}
      </div>
    </section>
  );
}

function AnswerForm({ question, evaluatorReady, onAttempt, onDraft }: {
  question: Question; evaluatorReady: boolean; onAttempt: (attempt: Attempt) => void; onDraft: (code: string) => void;
}) {
  const shortCode = question.kind === "short_code";
  const findBug = question.kind === "find_bug";
  const words = typeof question.inputs[0] === "string";
  const [input, setInput] = useState(shortCode ? question.code_draft ?? question.exercise_code ?? "" : "");
  const [line, setLine] = useState("");
  const [behavior, setBehavior] = useState<BugBehavior | "">("");
  const [submitting, setSubmitting] = useState(false);
  const [draftStatus, setDraftStatus] = useState("");
  const [error, setError] = useState("");
  const request = useRef<{ input: string; id: string } | null>(null);
  const result = question.last_attempt;

  async function saveDraft() {
    if (submitting) return;
    setSubmitting(true);
    setError("");
    setDraftStatus("");
    try {
      const saved = await api<Question>(`/questions/${question.id}/draft`, { method: "PATCH", body: { code: input } });
      onDraft(saved.code_draft ?? "");
      setDraftStatus("草稿已保存。");
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setSubmitting(false);
    }
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (submitting) return;
    setSubmitting(true);
    setError("");
    try {
      let answer: Answer;
      if (findBug) {
        if (!line || !behavior) return;
        answer = { line: Number(line), behavior };
      } else {
        answer = shortCode ? { code: input } : parseAnswer(input, words);
      }
      const identity = JSON.stringify(answer);
      if (request.current?.input !== identity) request.current = { input: identity, id: crypto.randomUUID() };
      const saved = await api<Attempt>(`/questions/${question.id}/answers`, {
        method: "POST", body: { answer, submission_id: request.current.id },
      });
      request.current = null;
      onAttempt(saved);
      if (shortCode) onDraft(input);
    } catch (err) {
      setError((err as Error).message);
      if (shortCode) {
        const latest = await api<Question>(`/questions/${question.id}`).catch(() => null);
        if (latest?.code_draft != null) onDraft(latest.code_draft);
      }
    } finally {
      setSubmitting(false);
    }
  }

  return <>
    {findBug && <pre className="exercise-source" aria-label="要检查的代码">
      {question.exercise_code?.split("\n").map((code, index) => <span className="exercise-code-line" key={index}><b>{index + 1}</b><PythonLine text={code} spans={question.syntax?.[index + 1]} /></span>)}
    </pre>}
    <form onSubmit={submit} className="answer-form">
      {findBug ? <div className="bug-answer">
        <label htmlFor="bug-line">错误行
          <select id="bug-line" value={line} onChange={(event) => setLine(event.target.value)}>
            <option value="">选择行号</option>
            {Array.from({ length: 6 }, (_, index) => <option key={index + 1} value={index + 1}>第 {index + 1} 行</option>)}
          </select>
        </label>
        <label htmlFor="bug-behavior">当前行为
          <select id="bug-behavior" value={behavior} onChange={(event) => setBehavior(event.target.value as BugBehavior)}>
            <option value="">选择结果</option><option value="empty">返回空列表</option>
            <option value="sorted">返回排序后的列表</option><option value="unchanged">原样返回输入</option>
          </select>
        </label>
        <button className="primary" type="submit" disabled={!line || !behavior || submitting}>提交答案</button>
      </div> : shortCode ? <>
        <label htmlFor="code-answer">你的 Python 函数</label>
        <p className="light-text">可用列表、集合、字典、循环和条件。评测在本机运行。</p>
        <textarea className="code-answer" id="code-answer" value={input} maxLength={4000} spellCheck={false}
          onChange={(event) => { setInput(event.target.value); setDraftStatus(""); }} />
        {!evaluatorReady && <p className="model-message">评测环境暂不可用，可以保存草稿。</p>}
        <div className="note-actions">
          <button className="primary" type="submit" disabled={!evaluatorReady || !input.trim() || submitting}>评测并提交</button>
          <button className="secondary" type="button" disabled={submitting} onClick={() => void saveDraft()}>保存草稿</button>
        </div>
        {draftStatus && <p className="light-text" role="status">{draftStatus}</p>}
      </> : <>
        <label htmlFor="answer">最后得到的列表</label>
        <div className="note-actions"><input id="answer" value={input} onChange={(event) => setInput(event.target.value)}
          placeholder={words ? '例如 ["pear", "apple"]' : "例如 [3, 1, 2]"} maxLength={300} />
        <button className="primary" type="submit" disabled={!input.trim() || submitting}>提交答案</button></div>
      </>}
    </form>
    {error && <p className="problem-text" role="alert">{error}</p>}
    {result && <div className={result.correct ? "attempt correct" : "attempt"} role="status">
      <strong>{result.correct ? "答对了" : "结果有差异"}</strong>
      {Array.isArray(result.answer) && <p>你的答案 {JSON.stringify(result.answer)} · 预期 {JSON.stringify(result.expected)}</p>}
      {result.feedback && <>
        <p>{result.feedback.message}</p>
        {result.feedback.total !== null && <p>用例通过 {result.feedback.passed}/{result.feedback.total}</p>}
        {result.feedback.inputs !== null && <p>首个失败用例 {JSON.stringify(result.feedback.inputs)} ·
          实际 {result.feedback.actual === null ? "无有效输出" : JSON.stringify(result.feedback.actual)} ·
          预期 {JSON.stringify(result.feedback.expected)}</p>}
      </>}
      {(result.correct || question.kind === "read_output") && <p>{result.explanation}</p>}
    </div>}
  </>;
}
