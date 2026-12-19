import React, { useState } from "react";
import { AssessmentItem } from "./types/organizer";
import { IncidentTicket, SessionConfig } from "./types/schemas";
import { PortalLanding } from "./components/PortalLanding";
import { OrganizerShell } from "./components/organizer/OrganizerShell";
import { CandidateJoinView } from "./components/candidate/CandidateJoinView";
import { WorkspaceLayout } from "./components/ide/WorkspaceLayout";
import { SubmissionCompleteView } from "./components/candidate/SubmissionCompleteView";

type AppView =
  | { kind: "landing" }
  | { kind: "organizer" }
  | { kind: "candidate_join"; inviteCode?: string }
  | {
      kind: "candidate_workspace";
      session: SessionConfig;
      ticket: IncidentTicket;
      assessment: AssessmentItem;
    }
  | { kind: "candidate_submitted"; organizationName: string; assessmentTitle: string };

function getInitialView(): AppView {
  if (typeof window !== "undefined") {
    const params = new URLSearchParams(window.location.search);
    const invite = params.get("invite")?.trim();
    if (invite) {
      return { kind: "candidate_join", inviteCode: invite.toUpperCase() };
    }
  }
  return { kind: "landing" };
}

function clearInviteQueryParam(): void {
  if (typeof window !== "undefined" && window.location.search.includes("invite=")) {
    window.history.replaceState({}, "", window.location.pathname);
  }
}

export const App: React.FC = () => {
  const [view, setView] = useState<AppView>(getInitialView);

  if (view.kind === "organizer") {
    return (
      <OrganizerShell
        onExitToLanding={() => setView({ kind: "landing" })}
        onPreviewCandidate={(inviteCode) =>
          setView({ kind: "candidate_join", inviteCode })
        }
      />
    );
  }

  if (view.kind === "candidate_join") {
    return (
      <CandidateJoinView
        initialInviteCode={view.inviteCode}
        onBack={() => {
          clearInviteQueryParam();
          setView({ kind: "landing" });
        }}
        onJoined={(session, ticket, assessment) => {
          clearInviteQueryParam();
          setView({ kind: "candidate_workspace", session, ticket, assessment });
        }}
      />
    );
  }

  if (view.kind === "candidate_workspace") {
    return (
      <WorkspaceLayout
        session={view.session}
        ticket={view.ticket}
        assessmentTitle={view.assessment.title}
        onSubmitted={() =>
          setView({
            kind: "candidate_submitted",
            organizationName: view.assessment.organization_name,
            assessmentTitle: view.assessment.title
          })
        }
      />
    );
  }

  if (view.kind === "candidate_submitted") {
    return (
      <SubmissionCompleteView
        organizationName={view.organizationName}
        assessmentTitle={view.assessmentTitle}
        onGoHome={() => setView({ kind: "landing" })}
        onOpenOrganizer={() => setView({ kind: "organizer" })}
      />
    );
  }

  return (
    <PortalLanding
      onSelectOrganizer={() => setView({ kind: "organizer" })}
      onSelectCandidate={() => setView({ kind: "candidate_join" })}
    />
  );
};

export default App;
