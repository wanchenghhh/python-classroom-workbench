"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { api, questionKinds, type Note, type Question, type ReviewQueue, type Source } from "./api";
import { formatLearningDate, noteTitle } from "./learning-text";
import { practiceLink, sourceLink } from "./source-link";
import { WorkbenchHeader } from "./workbench-header";

function continueLabel(question: Question) {
  if (question.status === "needs_review") return "待核对";
  if (question.status === "queued") return "已排队";
  if (question.status === "running") return "生成中";
  return question.code_draft ? "已有草稿" : "待作答";
}

export function LearningHome() {
  const [overview, setOverview] = useState<{
    notes: Note[] | null; questions: Question[] | null; queue: ReviewQueue | null; hasCourses: boolean | null;
    featured: Source | null;
  } | null>(null);
  const [retry, setRetry] = useState(0);

  useEffect(() => {
    let active = true;
    async function load() {
      const [notes, questions, queue, files] = await Promise.allSettled([
        api<Note[]>("/notes?limit=4"), api<Question[]>("/questions?unfinished=true"), api<ReviewQueue>("/reviews"), api<Source[]>("/files"),
      ]);
      if (active) setOverview({
        notes: notes.status === "fulfilled" ? notes.value : null,
        questions: questions.status === "fulfilled" ? questions.value.slice(0, 4) : null,
        queue: queue.status === "fulfilled" ? queue.value : null,
        hasCourses: files.status === "fulfilled" ? files.value.some((file) => file.available) : null,
        featured: files.status === "fulfilled"
          ? files.value.find((file) => file.available && file.chapter.startsWith("07") && file.name === "01-列表练习.py") ?? null : null,
      });
    }
    void load();
    return () => { active = false; };
  }, [retry]);

  const unavailable = overview && (overview.notes === null || overview.questions === null || overview.queue === null
    || overview.hasCourses === null);
  const featured = overview?.featured;
  return (
    <>
      <WorkbenchHeader section="home" />
      <main id="main-content" tabIndex={-1} className="workbench learning-home">
        <section className="learning-intro" aria-labelledby="learning-title">
          <div>
            <h1 id="learning-title">Python 学习工作台</h1>
            <form className="home-search" action="/classroom" role="search">
              <label htmlFor="classroom-search">查找课堂原例</label>
              <div className="inline-controls">
                <input id="classroom-search" name="q" maxLength={100} placeholder="按文件名、代码或知识点搜索" />
                <button className="primary" type="submit">搜索课堂</button>
              </div>
            </form>
            <Link className="intro-link" href={overview?.hasCourses === false ? "/classroom#import-courses" : "/classroom"}>
              {overview?.hasCourses === false ? "导入课堂资料" : "浏览课程目录"} <span aria-hidden="true">→</span>
            </Link>
          </div>
          <article className="lesson-preview" aria-label="Python 保序去重示例">
            <div className="lesson-preview-head">
              <h2>列表练习 <span>· 保序去重</span></h2>
              <span className="lesson-language">Python</span>
            </div>
            <pre><code>items = [<span className="syntax-number">3</span>, <span className="syntax-number">1</span>, <span className="syntax-number">3</span>, <span className="syntax-number">2</span>]{'\n'}
              <span className="syntax-builtin">list</span>(<span className="syntax-builtin">dict</span>.fromkeys(items)){'\n'}
              <span className="syntax-comment"># [3, 1, 2]</span>
            </code></pre>
            {featured && <Link className="intro-link" href={sourceLink("/classroom", {
              file_id: featured.id, version_id: featured.version_id, start_line: 1, end_line: 1,
            })}>打开第 07 章原例 <span aria-hidden="true">→</span></Link>}
          </article>
        </section>
        {unavailable && <div className="notice problem notice-action" role="alert">
          <span>部分学习记录暂时无法读取。</span>
          <button type="button" className="secondary" onClick={() => { setOverview(null); setRetry((value) => value + 1); }}>重新读取</button>
        </div>}
        <div className="learning-overview">
          <section className="panel overview-card" data-tone="violet" aria-labelledby="today-heading">
            <div className="pane-heading"><h2 id="today-heading"><span className="overview-mark" aria-hidden="true">↻</span>今日到期复习</h2>
              {overview?.queue && <span>{overview.queue.due_count} 条</span>}
            </div>
            <div className="overview-body">
              {!overview ? <p className="light-text" role="status">正在读取…</p> : !overview.queue ? <p className="light-text">复习队列暂不可用。</p>
                : overview.queue.due_count === 0 ? <p className="light-text">今天没有到期的练习。</p>
                  : <ul className="overview-list">{overview.queue.records.filter((record) => record.is_due).slice(0, 4).map((record) => (
                    <li key={record.id}><Link href={`/reviews?record=${record.id}`}><strong>保序去重 · {questionKinds[record.kind]}</strong><span>{record.file_name}</span></Link></li>
                  ))}</ul>}
              <Link className="link overview-link" href="/reviews">查看错题复习 <span aria-hidden="true">→</span></Link>
            </div>
          </section>
          <section className="panel overview-card" data-tone="blue" aria-labelledby="continue-heading">
            <div className="pane-heading"><h2 id="continue-heading"><span className="overview-mark" aria-hidden="true">▶</span>继续练习</h2></div>
            <div className="overview-body">
              {!overview ? <p className="light-text" role="status">正在读取…</p> : !overview.questions ? <p className="light-text">练习记录暂不可用。</p>
                : overview.questions.length === 0 ? <p className="light-text">暂无未完成的练习。</p>
                  : <ul className="overview-list">{overview.questions.map((question) => (
                    <li key={question.id}><Link href={practiceLink(question.id, question)}>
                      <strong>{questionKinds[question.kind]} · {continueLabel(question)}</strong><span>{question.file_name}</span>
                    </Link></li>
                  ))}</ul>}
              <Link className="link overview-link" href="/practice">打开练习 <span aria-hidden="true">→</span></Link>
            </div>
          </section>
          <section className="panel overview-card" data-tone="teal" aria-labelledby="recent-notes-heading">
            <div className="pane-heading"><h2 id="recent-notes-heading"><span className="overview-mark" aria-hidden="true">≡</span>最近笔记</h2></div>
            <div className="overview-body">
              {!overview ? <p className="light-text" role="status">正在读取…</p> : !overview.notes ? <p className="light-text">笔记暂不可用。</p>
                : overview.notes.length === 0 ? <p className="light-text">保存的笔记会显示在这里。</p>
                  : <ul className="overview-list">{overview.notes.map((note) => (
                    <li key={note.id}><Link href={`/notes?note=${note.id}`}>
                      <strong>{noteTitle(note)}</strong><span>{formatLearningDate(note.updated_at)}</span>
                    </Link></li>
                  ))}</ul>}
              <Link className="link overview-link" href="/notes">查看我的笔记 <span aria-hidden="true">→</span></Link>
            </div>
          </section>
        </div>
      </main>
    </>
  );
}
