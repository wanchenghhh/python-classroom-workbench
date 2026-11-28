import { sourceReference } from "../source-link";
import { Workbench } from "../workbench";

export default async function Classroom({ searchParams }: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const params = await searchParams;
  const query = typeof params.q === "string" ? params.q.trim().slice(0, 100) : "";
  return <Workbench reference={sourceReference(params)} initialSearch={query} />;
}
