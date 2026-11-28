import { positiveId } from "../source-link";
import { Notebook } from "./notebook";

export default async function NotesPage({ searchParams }: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  return <Notebook requestedId={positiveId((await searchParams).note)} />;
}
