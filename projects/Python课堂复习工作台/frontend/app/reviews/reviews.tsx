"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { api, questionKinds, type Answer, type Question, type Review, type ReviewDetail, type ReviewQueue } from "../api";
import { practiceLink, sourceLink } from "../source-link";
import { WorkbenchHeader } from "../workbench-header";

const statuses: Record<Review["status"], string> = {
  pending: "待复习", hinted: "提示后做对", verifying: "待再次验证", mastered: "复习完成",
};

function showAnswer(answer: Answer): string {
  if (Array.isArray(answer)) return JSON.stringify(answer);
  if ("code" in answer) return answer.code;
  const behavior = { empty: "返回空列表", sorted: "返回排序后的列表", unchanged: "原样返回输入" };
  return `第 ${answer.line} 行 · ${behavior[answer.behavior]}`;
}

export function Reviews({ requestedId }: { requestedId?: number }) {
  const router = useRouter();
  const [queue, setQueue] = useState<ReviewQueue | null>(null);
  const [detail, setDetail] = useState<ReviewDetail | null>(null);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [retry, setRetry] = useState(0);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const latest = useRef(0);

  useEffect(() => {
    let active = true;
    async function load() {
      try {
        const result = await api<ReviewQueue>("/reviews");
        if (!active) return;
        setQueue(result);
        const first = result.records.find((item) => item.id === requestedId)
          ?? result.records.find((item) => item.is_due) ?? result.records[0];
        if (first) {
          const record = await api<ReviewDetail>(`/reviews/${first.id}`);
          if (active && latest.current === 0) {
            setDetail(record);
            setReason(record.reason);
          }
        }
      } catch (err) {
        if (active) setError((err as Error).message);
      }
    }
    latest.current = 0;
    void load();
    return () => { active = false; };
  }, [requestedId, retry]);

  async function selectRecord(recordId: number) {
    const request = ++latest.current;
    setError("");
    setMessage("");
    try {
      const record = await api<ReviewDetail>(`/reviews/${recordId}`);
      if (request === latest.current) {
        setDetail(record);
        setReason(record.reason);
        window.history.replaceState(null, "", `/reviews?record=${record.id}`);
      }
    } catch (err) {
      if (request === latest.current) setError((err as Error).message);
    }
  }

  async function saveReason(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!detail || busy || !reason.trim()) return;
    setBusy(true);
    setError("");
    setMessage("");
    try {
      const result = await api<Review>(`/reviews/${detail.id}`, { method: "PATCH", body: { reason } });
      setDetail((current) => current?.id === result.id ? { ...current, reason: result.reason } : current);
      setQueue((current) => current ? { ...current, records: current.records.map((item) =>
        item.id === result.id ? { ...item, reason: result.reason } : item) } : current);
      setMessage("错因已保存。");
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function openVariant() {
    if (!detail || busy) return;
    setBusy(true);
    setError("");
    try {
      const question = await api<Question>(`/reviews/${detail.id}/variant`, { method: "POST", body: {} });
      router.push(practiceLink(question.id, question));
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  const retryVariant = detail?.variant_status === "failed" || detail?.variant_status === "rejected";

  return (
    <>
      <WorkbenchHeader section="reviews" />
      <main id="main-content" tabIndex={-1} className="workbench review-page">
        <div className="classroom-heading">
          <div><h1>错题复习</h1>
            {queue && <p className="light-text review-count">今日到期 {queue.due_count} 条 · {queue.today}</p>}
          </div>
          <Link className="secondary" href="/practice">去做练习</Link>
        </div>
        {error && <div className="notice problem notice-action" role="alert"><span>{error}</span>
          {!detail && <button type="button" className="secondary" onClick={() => { setError(""); setRetry((value) => value + 1); }}>重新读取</button>}
        </div>}
        <div className="review-grid">
          <section className="panel" aria-label="复习队列">
            <div className="pane-heading"><h2>复习队列</h2>{queue && <span>{queue.records.length} 条记录</span>}</div>
            <div className="review-list">
              {queue?.records.map((item) => <button key={item.id} type="button" className="review-record"
                onClick={() => void selectRecord(item.id)} disabled={busy}
                aria-current={item.id === detail?.id ? "true" : undefined}>
                <strong>保序去重 · {questionKinds[item.kind]}</strong><span className="status-label" data-state={item.is_due ? "due" : item.status}>{statuses[item.status]}{item.is_due ? " · 已到期" : ""}</span>
                <small>{item.due_on ? `到期 ${item.due_on}` : "已完成两次独立验证"}</small>
              </button>)}
              {queue && !queue.records.length && <p className="light-text">答错、用提示答对或手动加入后，练习会出现在这里。</p>}
              {!queue && !error && <p className="light-text">正在读取复习记录…</p>}
            </div>
          </section>
          {detail && <section className="panel review-detail" aria-label="错题详情">
            <div className="pane-heading"><h2>保序去重 · {questionKinds[detail.kind]}</h2><span>{statuses[detail.status]}</span></div>
            <div className="practice-content">
              <Link className="link" href={sourceLink("/classroom", detail)}>
                {detail.file_name} · 第 {detail.start_line}–{detail.end_line} 行
              </Link>
              <dl className="review-summary">
                <div><dt>到期日</dt><dd>{detail.due_on ?? "已完成"}</dd></div>
                <div><dt>连续独立通过</dt><dd>{detail.streak} / 2</dd></div>
              </dl>
              <div className="note-actions">
                {detail.is_due && <button className="primary" onClick={() => void openVariant()} disabled={busy}>
                  {retryVariant ? "重试生成变式" : detail.variant_question_id ? "继续变式练习" : "生成到期变式"}
                </button>}
                <Link className="secondary" href={practiceLink(detail.original_question_id, detail)}>重做原题</Link>
              </div>
              {retryVariant && <p className="light-text review-fallback">上次变式没有生成成功，可以重试或先做原题。</p>}
              <form className="review-reason" onSubmit={saveReason}>
                <label htmlFor="review-reason">错因</label>
                <textarea id="review-reason" maxLength={400} value={reason} onChange={(event) => setReason(event.target.value)} />
                <button className="secondary" disabled={busy || !reason.trim() || reason === detail.reason}>保存错因</button>
                {message && <p className="light-text" role="status">{message}</p>}
              </form>
              <h3 className="history-heading">作答历史</h3>
              {!detail.history.length && <p className="light-text">完成一次作答后，这里会显示结果。</p>}
              <ol className="review-history">
                {detail.history.map((item) => <li key={item.id}>
                  <Link className="link" href={practiceLink(item.question_id, detail)}>
                    {item.variant ? "变式" : "原题"} · {item.correct ? "答对" : "答错"}
                  </Link>
                  <span>{item.hints_used ? `使用 ${item.hints_used} 条提示` : "独立作答"}</span>
                  <small>{item.created_at.slice(0, 16).replace("T", " ")} · {JSON.stringify(item.inputs)}</small>
                  <details className="stored-answer">
                    <summary>查看本次答案</summary>
                    <pre>{showAnswer(item.answer)}</pre>
                    {item.feedback && <p className="light-text">{item.feedback.message}</p>}
                  </details>
                </li>)}
              </ol>
            </div>
          </section>}
        </div>
      </main>
    </>
  );
}
