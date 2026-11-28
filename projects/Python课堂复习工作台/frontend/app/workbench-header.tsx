import Link from "next/link";

export function WorkbenchHeader({ section, classroomHref = "/classroom", practiceHref = "/practice" }: {
  section: "home" | "classroom" | "notes" | "practice" | "reviews";
  classroomHref?: string;
  practiceHref?: string;
}) {
  return (
    <header className="topbar">
      <div className="topbar-content">
        <Link className="identity" href="/" aria-label="Python课堂复习工作台首页">
          <span className="brand-mark" aria-hidden="true">Py</span>
          <span>Python课堂复习工作台</span>
        </Link>
        <nav className="site-nav" aria-label="工作台页面">
          <Link href="/" aria-current={section === "home" ? "page" : undefined}>首页</Link>
          <Link href={classroomHref} aria-current={section === "classroom" ? "page" : undefined}>课堂知识</Link>
          <Link href="/notes" aria-current={section === "notes" ? "page" : undefined}>我的笔记</Link>
          <Link href={practiceHref} aria-current={section === "practice" ? "page" : undefined}>练习</Link>
          <Link href="/reviews" aria-current={section === "reviews" ? "page" : undefined}>错题复习</Link>
        </nav>
        <span className="local-indicator"><i /> 本机学习空间</span>
      </div>
    </header>
  );
}
