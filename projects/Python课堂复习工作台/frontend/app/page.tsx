import { redirect } from "next/navigation";
import { sourceLink, sourceReference } from "./source-link";
import { LearningHome } from "./learning-home";

export default async function Home({ searchParams }: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const reference = sourceReference(await searchParams);
  if (reference) redirect(sourceLink("/classroom", reference));
  return <LearningHome />;
}
