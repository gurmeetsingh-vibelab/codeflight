import React, { useCallback, useEffect, useRef, useState } from "react";
import { AssessmentItem } from "./types/organizer";
import { IncidentTicket, SessionConfig } from "./types/schemas";
import { PortalLanding } from "./components/PortalLanding";
import { OrganizerShell } from "./components/organizer/OrganizerShell";
import { CandidateJoinView } from "./components/candidate/CandidateJoinView";
import { WorkspaceLayout } from "./components/ide/WorkspaceLayout";
import { SubmissionCompleteView } from "./components/candidate/SubmissionCompleteView";

type WorkspaceView = {
  kind: "candidate_workspace";
  session: SessionConfig;
  ticket: IncidentTicket;
  assessment: AssessmentItem;
  isOrganizerPreview?: boolean;
};

type AppView =
  | { kind: "landing" }
  | { kind: "organizer" }
  | { kind: "candidate_join"; inviteCode?: string; isOrganizerPreview?: boolean }
  | WorkspaceView
  | {
      kind: "candidate_submitted";
      organizationName: string;
      assessmentTitle: string;
      submittedAt: string;
      isOrganizerPreview?: boolean;
    };

interface HistoryRouteState {
  kind?: AppView["kind"];
  isOrganizerPreview?: boolean;
}

function normalizePathname(pathname: string): string {
  const trimmed = pathname.replace(/\/+$/, "");
  return trimmed === "" ? "/" : trimmed;
}

function resolveViewFromLocation(
  activeWorkspace: WorkspaceView | null,
  historyState?: HistoryRouteState | null
): { view: AppView; shouldNormalizeToHome: boolean } {
  if (typeof window === "undefined") {
    return { view: { kind: "landing" }, shouldNormalizeToHome: false };
  }

  const pathname = normalizePathname(window.location.pathname);
  const params = new URLSearchParams(window.location.search);
  const invite = params.get("invite")?.trim();

  // Preserve deep-link support for both `/?invite=CODE` and `/join?invite=CODE`.
  if (invite && (pathname === "/" || pathname === "/join")) {
    return {
      view: {
        kind: "candidate_join",
        inviteCode: invite.toUpperCase(),
        isOrganizerPreview: Boolean(historyState?.isOrganizerPreview)
      },
      shouldNormalizeToHome: false
    };
  }

  if (pathname === "/organizer") {
    return { view: { kind: "organizer" }, shouldNormalizeToHome: false };
  }

  if (pathname === "/join") {
    return {
      view: {
        kind: "candidate_join",
        isOrganizerPreview: Boolean(historyState?.isOrganizerPreview)
      },
      shouldNormalizeToHome: false
    };
  }

  if (pathname === "/workspace") {
    if (activeWorkspace) {
      return { view: activeWorkspace, shouldNormalizeToHome: false };
    }
    return { view: { kind: "landing" }, shouldNormalizeToHome: true };
  }

  if (pathname === "/") {
    return { view: { kind: "landing" }, shouldNormalizeToHome: false };
  }

  return { view: { kind: "landing" }, shouldNormalizeToHome: true };
}

function getRouteUrl(view: AppView): string {
  switch (view.kind) {
    case "landing":
      return "/";
    case "organizer":
      return "/organizer";
    case "candidate_join":
      return view.inviteCode
        ? `/join?invite=${encodeURIComponent(view.inviteCode)}`
        : "/join";
    case "candidate_workspace":
    case "candidate_submitted":
      return "/workspace";
  }
}

function getInitialView(): AppView {
  return resolveViewFromLocation(null, typeof window !== "undefined" ? window.history.state : null)
    .view;
}

export const App: React.FC = () => {
  const [view, setView] = useState<AppView>(getInitialView);
  const activeWorkspaceRef = useRef<WorkspaceView | null>(null);

  const navigateTo = useCallback((nextView: AppView, options?: { replace?: boolean }) => {
    if (nextView.kind === "candidate_workspace") {
      activeWorkspaceRef.current = nextView;
    } else if (nextView.kind === "candidate_submitted") {
      activeWorkspaceRef.current = null;
    }

    setView(nextView);

    if (typeof window === "undefined") return;

    const targetUrl = getRouteUrl(nextView);
    const currentUrl = `${normalizePathname(window.location.pathname)}${window.location.search}`;
    const state: HistoryRouteState = {
      kind: nextView.kind,
      isOrganizerPreview:
        "isOrganizerPreview" in nextView ? Boolean(nextView.isOrganizerPreview) : false
    };

    if (options?.replace) {
      window.history.replaceState(state, "", targetUrl);
    } else if (currentUrl !== targetUrl) {
      window.history.pushState(state, "", targetUrl);
    }
  }, []);

  useEffect(() => {
    if (typeof window === "undefined") return;

    // Normalize stale `/workspace` or unknown URLs on fresh load back to `/`.
    const initial = resolveViewFromLocation(activeWorkspaceRef.current, window.history.state);
    if (initial.shouldNormalizeToHome) {
      window.history.replaceState({ kind: "landing" } satisfies HistoryRouteState, "", "/");
    }

    const handlePopState = (event: PopStateEvent) => {
      const resolved = resolveViewFromLocation(
        activeWorkspaceRef.current,
        (event.state as HistoryRouteState | null) ?? null
      );
      if (resolved.shouldNormalizeToHome) {
        window.history.replaceState({ kind: "landing" } satisfies HistoryRouteState, "", "/");
      }
      setView(resolved.view);
    };

    window.addEventListener("popstate", handlePopState);
    return () => window.removeEventListener("popstate", handlePopState);
  }, []);

  if (view.kind === "organizer") {
    return (
      <OrganizerShell
        onExitToLanding={() => navigateTo({ kind: "landing" })}
        onPreviewCandidate={(inviteCode) => {
          const code = inviteCode.trim().toUpperCase();
          const previewUrl = `${window.location.origin}/join?invite=${encodeURIComponent(code)}`;
          const opened = window.open(previewUrl, "_blank", "noopener,noreferrer");
          if (!opened) {
            navigateTo({
              kind: "candidate_join",
              inviteCode: code,
              isOrganizerPreview: true
            });
          }
        }}
      />
    );
  }

  if (view.kind === "candidate_join") {
    return (
      <CandidateJoinView
        key={view.inviteCode ?? "blank"}
        initialInviteCode={view.inviteCode}
        onBack={() => navigateTo({ kind: "landing" })}
        onJoined={(session, ticket, assessment) => {
          navigateTo({
            kind: "candidate_workspace",
            session,
            ticket,
            assessment,
            isOrganizerPreview: view.isOrganizerPreview
          });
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
          navigateTo(
            {
              kind: "candidate_submitted",
              organizationName: view.assessment.organization_name,
              assessmentTitle: view.assessment.title,
              submittedAt: new Date().toISOString(),
              isOrganizerPreview: view.isOrganizerPreview
            },
            { replace: true }
          )
        }
      />
    );
  }

  if (view.kind === "candidate_submitted") {
    return (
      <SubmissionCompleteView
        organizationName={view.organizationName}
        assessmentTitle={view.assessmentTitle}
        submittedAt={view.submittedAt}
        isOrganizerPreview={Boolean(view.isOrganizerPreview)}
        onJoinAnother={() => navigateTo({ kind: "candidate_join" })}
        onReturnToOrganizer={
          view.isOrganizerPreview ? () => navigateTo({ kind: "organizer" }) : undefined
        }
      />
    );
  }

  return (
    <PortalLanding
      onSelectOrganizer={() => navigateTo({ kind: "organizer" })}
      onSelectCandidate={() => navigateTo({ kind: "candidate_join" })}
    />
  );
};

export default App;
