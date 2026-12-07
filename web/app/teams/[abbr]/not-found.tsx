import { StatusAction, StatusLink, StatusPage } from "@/components/status-page";

/** /teams/[abbr] for an abbreviation that isn't a team. */
export default function TeamNotFound() {
  return (
    <StatusPage
      label="404"
      title="No such team"
      actions={
        <>
          <StatusAction href="/teams">All 30 teams</StatusAction>
          <StatusLink href="/odds">Season odds</StatusLink>
        </>
      }
    >
      <p>Team pages use the three-letter abbreviation, like /teams/bos or /teams/lal.</p>
    </StatusPage>
  );
}
