import type { Metadata } from "next";
import { positiveId } from "../source-link";
import { Reviews } from "./reviews";

export const metadata: Metadata = { title: "错题复习 | Python课堂复习工作台" };

export default async function ReviewPage({ searchParams }: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  return <Reviews requestedId={positiveId((await searchParams).record)} />;
}
