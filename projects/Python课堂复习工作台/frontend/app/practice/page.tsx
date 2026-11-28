import type { Metadata } from "next";
import { PracticeWorkbench } from "../practice";
import { positiveId, sourceReference } from "../source-link";

export const metadata: Metadata = { title: "练习 | Python课堂复习工作台" };

export default async function PracticePage({ searchParams }: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const params = await searchParams;
  return <PracticeWorkbench reference={sourceReference(params)} questionId={positiveId(params.question)} />;
}
