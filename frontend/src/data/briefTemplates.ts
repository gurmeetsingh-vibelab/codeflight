/**
 * Descriptive, production-realistic Problem Statements & Assessment Guidelines library
 * for CodeFlight organizers across all engineering tracks and languages.
 */

export type BriefTrackCategory =
  | "SDE"
  | "Systems"
  | "AppSec"
  | "DevOps / SRE"
  | "QA / SDET"
  | "MLOps / Data"
  | "Greenfield";

export interface ProblemStatementTemplate {
  id: string;
  name: string;
  track: BriefTrackCategory;
  languageHint: string;
  difficulty: "Junior" | "Mid-Level" | "Senior" | "Staff";
  summary: string;
  content: string;
}

export interface AssessmentGuidelineTemplate {
  id: string;
  name: string;
  audience: string;
  badge: string;
  summary: string;
  content: string;
}

export interface BriefBundlePreset {
  id: string;
  name: string;
  track: BriefTrackCategory;
  badge: string;
  summary: string;
  problemId: string;
  guidelineId: string;
}

export const PROBLEM_STATEMENT_TEMPLATES: ProblemStatementTemplate[] = [
  {
    id: "ps-sde-inventory-concurrency",
    name: "High-Concurrency Inventory Oversell & Stale Availability Cache",
    track: "SDE",
    languageHint: "Python / Java / Go / TypeScript",
    difficulty: "Senior",
    summary:
      "Flash-sale orders are overselling limited stock and displaying stale availability counts across concurrent checkouts.",
    content: `## Context & Business Impact
During yesterday's regional flash sale, our order fulfillment service accepted more confirmed orders than physical units available in two warehouses. Customer Support received 40+ escalations for cancelled backorders, and the storefront continued showing items as "In Stock" for several minutes after stock reached zero.

## Observed Production Symptoms
- Under concurrent checkout traffic for the same SKU and warehouse, total reserved units exceed on-hand inventory.
- Availability reads immediately following a confirmed reservation or cancellation frequently return outdated stock counts.
- Single-threaded unit tests in the repository currently pass, masking the failure mode under concurrent load.

## System Constraints
- Preserve all existing public service interfaces and response schemas so downstream checkout clients require no breaking changes.
- Reservation throughput for *different* SKUs or warehouses should not be unnecessarily serialized behind a single global bottleneck.
- Keep in-memory state consistent even if a reservation fails validation mid-request.

## Deliverables & Acceptance Criteria
1. **Reproduce the failure** with automated tests covering concurrent reservations and post-mutation availability reads.
2. **Identify and resolve the root causes** cleanly without introducing deadlocks or breaking existing callers.
3. **Verify zero regressions** across both existing tests and your newly added concurrency/cache-invalidation tests.
4. **Document your diagnosis** concisely in Engineering Notes (root cause, fix trade-offs, and verification steps).`
  },
  {
    id: "ps-sde-webhook-idempotency",
    name: "Payment Webhook Retry Storm & Duplicate Ledger Charges",
    track: "SDE",
    languageHint: "TypeScript / Node.js / Python / C#",
    difficulty: "Mid-Level",
    summary:
      "Upstream payment gateway retries are causing duplicate customer charges and inconsistent ledger totals on edge-case payloads.",
    content: `## Context & Business Impact
Our billing ingestion service processes asynchronous payment confirmation webhooks from an external payment provider. Because the provider guarantees *at-least-once* delivery, network jitter regularly triggers duplicate webhook deliveries within seconds of one another. Finance flagged 38 customer accounts that were billed twice over the weekend, alongside several small orders where promotional discounts were silently dropped.

## Observed Production Symptoms
- Replaying an identical webhook event ID creates a second ledger charge instead of returning the original confirmation safely.
- Retried events with differing casing or whitespace around identifiers bypass deduplication checks.
- Edge-case order totals (zero/negative quantities or boundary discount thresholds) produce inconsistent billing amounts.

## System Constraints
- Webhook processing must be strictly idempotent for repeated deliveries of the same event ID.
- Malformed or non-positive monetary amounts must be rejected cleanly with clear validation errors and zero ledger side effects.
- Do not introduce external database dependencies; keep all persistence compatible with the repository's existing store abstraction.

## Deliverables & Acceptance Criteria
1. Reproduce both duplicate webhook processing and boundary billing defects using realistic automated tests.
2. Fix the underlying idempotency and validation bugs cleanly.
3. Ensure repeated webhook replays return deterministic responses without duplicating charges.
4. Leave the test suite green with targeted regression tests for replay, casing, and boundary cases.`
  },
  {
    id: "ps-systems-lru-ttl-cache",
    name: "Bounded LRU-TTL Cache Tail-Latency Spike & Thundering Herd",
    track: "Systems",
    languageHint: "C++ / Go / Rust / Java / Python",
    difficulty: "Senior",
    summary:
      "Cache expirations trigger upstream database storms, unbounded memory growth, and hanging concurrent lookups.",
    content: `## Context & Business Impact
Our low-latency API gateway relies on an in-process bounded cache with per-entry TTL expiration and single-flight request coalescing to shield downstream databases. After deploying the latest release, on-call engineers observed memory steadily exceeding configured capacity limits, P99 latency spiking 10x after TTL expirations, and occasional request hangs whenever a single upstream lookup threw an error.

## Observed Production Symptoms
- Eviction metrics drift from expected LRU order under mixed read/write workloads, allowing expired entries to occupy active slots.
- When a cached key expires under heavy concurrency, requests either stall indefinitely or stampede the upstream loader simultaneously.
- If an upstream computation raises an exception or times out, subsequent callers for the same key fail to recover cleanly.

## System Constraints
- Core lookup and insertion paths must remain $O(1)$ amortized time complexity with strict thread/task safety.
- Maximum capacity and TTL expiration invariants must hold deterministically under concurrent access.
- Failed upstream computations must release any in-flight coalescing state so retries can succeed cleanly.

## Deliverables & Acceptance Criteria
1. Investigate the cache implementation and write deterministic tests reproducing expiration, eviction, coalescing, and exception-recovery failures.
2. Implement a clean, minimal, race-free fix preserving public API signatures.
3. Confirm all baseline and newly authored stress/edge-case tests pass reliably across repeated runs.`
  },
  {
    id: "ps-appsec-tenant-vault",
    name: "Multi-Tenant Document Vault Authorization & Token Expiry Audit",
    track: "AppSec",
    languageHint: "Python / TypeScript / Java / Go",
    difficulty: "Senior",
    summary:
      "Penetration testing surfaced cross-tenant document exposure and expired bearer tokens still accepted on sensitive endpoints.",
    content: `## Context & Business Impact
During a pre-SOC2 external penetration test, security researchers reported two high-severity findings in our multi-tenant Document Vault service: authenticated users from Tenant A were able to fetch confidential records belonging to Tenant B by guessing document IDs, and previously issued session tokens continued working after their expiration timestamp.

## Observed Security Symptoms
- Requesting a document by ID succeeds solely on valid authentication without verifying tenant ownership or least-privilege role scope.
- Tokens past their \`exp\` timestamp (or with tampered algorithm/signature headers) are not consistently rejected fail-closed.
- Error responses occasionally leak internal authorization details or distinguish between "not found" and "belongs to another tenant" inconsistently.

## Security Requirements
- Enforce **fail-closed** tenant isolation across every read, list, update, and delete code path.
- Require strict cryptographic signature verification, algorithm pinning, and mandatory expiration checks on every bearer token.
- Never log raw credentials, signing secrets, or bearer tokens.

## Deliverables & Acceptance Criteria
1. Reproduce both the cross-tenant access flaw (IDOR) and the token validation bypass in automated security regression tests.
2. Remediate all authorization and token verification flaws cleanly at the service/middleware boundary.
3. Verify legitimate same-tenant workflows remain unaffected while unauthorized and expired requests are strictly denied.`
  },
  {
    id: "ps-devops-k8s-rollout",
    name: "Zero-Ready Kubernetes Rollout & Reverse-Proxy Gateway Timeouts",
    track: "DevOps / SRE",
    languageHint: "Docker / Kubernetes YAML / Nginx / Shell",
    difficulty: "Mid-Level",
    summary:
      "New production pods stay 0/1 Ready, service endpoints are empty, and reporting routes fail with 504 Gateway Timeout.",
    content: `## Context & Business Impact
Following the v2.4 infrastructure release for our Billing Reporting service, production traffic is failing across the cluster. Although the application container starts cleanly without crashing, Kubernetes marks every pod as \`0/1 Ready\`, the Service has zero active endpoints, and external requests to the reporting route time out with \`504 Gateway Timeout\` while audit logs are missing original client IP addresses.

## Observed Operational Symptoms
- \`kubectl get endpoints\` shows \`<none>\` for the billing service despite pods running in the namespace.
- Readiness probes fail repeatedly even though the application listens cleanly on its configured container port.
- Reporting API requests (~2–5s latency) terminate prematurely at the Nginx reverse proxy with \`504 Gateway Timeout\`.
- Upstream audit logs record the proxy's internal IP rather than the caller's forwarded client IP.

## Operational Constraints
- Maintain zero-downtime deployment best practices (explicit resource requests/limits, valid readiness/liveness probes, non-root container posture where configured).
- Do not bypass health checks or weaken security headers to make checks pass.

## Deliverables & Acceptance Criteria
1. Inspect the Dockerfile, Kubernetes manifests, Nginx configuration, and application entrypoint to trace every mismatch.
2. Align Service selectors, container ports, probe paths/ports, upstream proxy timeouts, and forwarding headers cleanly.
3. Validate all manifests and configuration verification checks pass without warnings or regressions.`
  },
  {
    id: "ps-qa-brittle-suite",
    name: "Green CI Masking Production Regressions & Flaky Test Fixtures",
    track: "QA / SDET",
    languageHint: "Python / TypeScript / Java / C#",
    difficulty: "Mid-Level",
    summary:
      "CI reports 100% green while production breaks because mocks stub out core domain logic and shared fixtures leak state.",
    content: `## Context & Business Impact
Engineering leadership paused releases after two critical production bugs slipped past a completely green CI pipeline. A postmortem revealed that existing test suites mock away core business-logic collaborators instead of verifying real behavior, share mutable fixture state across tests (causing order-dependent flakes), and omit boundary/negative inputs entirely.

## Observed Quality Gaps
- Core deduplication and validation paths remain completely untested because mocks force hardcoded success return values.
- Running tests in randomized order triggers intermittent failures caused by shared singleton/module-level state across test cases.
- Missing coverage for boundary values (zero, negative, empty payload, duplicate event replay, and malformed inputs).

## Quality Engineering Standards
- Every test must be **isolated, deterministic, and order-independent** (must pass under randomized execution order).
- Replace over-broad mocks with real in-memory collaborators where feasible so tests fail genuinely when production logic breaks.
- Keep fixtures concise, readable, and clearly scoped.

## Deliverables & Acceptance Criteria
1. Audit existing fixtures and test suites to pinpoint state leakage and false-positive mocks.
2. Refactor fixtures for strict per-test isolation and replace deceptive mocks with behavioral assertions.
3. Add comprehensive boundary and regression tests — and fix any underlying production bugs those tests uncover.`
  },
  {
    id: "ps-mlops-feature-skew",
    name: "Online vs. Offline Feature Skew Degrading Production Fraud Precision",
    track: "MLOps / Data",
    languageHint: "Python / SQL",
    difficulty: "Senior",
    summary:
      "Model offline evaluation is 0.94 AUC, yet production inference shows sharp false-positive spikes due to preprocessing drift.",
    content: `## Context & Business Impact
Our real-time transaction fraud scoring pipeline achieved strong offline validation metrics before release, yet within 24 hours of deployment, false-positive declines jumped by 28% on legitimate international transactions. Investigation points to subtle training-serving skew between feature engineering, missing-value imputation, and model registry version routing.

## Observed Pipeline Symptoms
- Online inference applies inconsistent normalization/scaling or timestamp windowing compared to offline feature definitions.
- Null or unseen categorical inputs silently coerce into extreme feature values instead of safe fallback encodings.
- Model registry resolution occasionally serves a stale or shadow artifact when semantic version sorting is triggered.

## System Constraints
- Inference latency must remain lightweight and deterministic with zero external network calls during unit testing.
- Feature transformations must share a single canonical contract between batch and online scoring paths.

## Deliverables & Acceptance Criteria
1. Trace the feature transformation, inference, and model-registry modules to isolate all training-serving discrepancies.
2. Unify preprocessing logic, handle missing/unseen inputs safely, and fix registry version selection.
3. Add deterministic parity and edge-case tests verifying online/offline output equivalence.`
  },
  {
    id: "ps-greenfield-task-queue",
    name: "Design & Build a Rate-Limited Idempotent Task Queue Service",
    track: "Greenfield",
    languageHint: "Any Language (Python / TS / Go / Java / C++ / C# / Rust)",
    difficulty: "Senior",
    summary:
      "Build a clean, modular, well-tested background job scheduler supporting per-tenant rate limits, idempotency keys, and retries.",
    content: `## Context & Goal
Your team is launching a new multi-tenant notification platform and needs a clean, production-quality **Idempotent Task Queue & Rate Limiter** module built from scratch in this workspace. Downstream partners enforce strict per-tenant throughput limits and require safe retry semantics without duplicating side effects.

## Functional Requirements
1. **Task Submission & Idempotency:** Submit tasks with a \`tenant_id\`, \`idempotency_key\`, \`payload\`, and optional \`priority\`. Re-submitting the same \`(tenant_id, idempotency_key)\` must return the existing task without enqueueing a duplicate.
2. **Per-Tenant Rate Limiting:** Enforce configurable token-bucket or sliding-window throughput limits per tenant so a noisy tenant cannot starve others.
3. **Worker Execution & Retry Policy:** Execute queued tasks via a pluggable handler, retrying transient failures up to \`max_retries\` with backoff before moving permanently failed jobs to a dead-letter state.
4. **Observability & Stats:** Expose clean metrics (queued, running, succeeded, retried, dead-lettered, rate-limited counts per tenant).

## Engineering Expectations
- Structure the project into clean, cohesive modules with clear separation of concerns and strong type annotations.
- Avoid heavy external infrastructure; implement clean in-memory stores behind testable interfaces.
- Include thorough unit and edge-case tests covering idempotency collisions, rate-limit exhaustion, fairness across tenants, and dead-letter transitions.

## Deliverables & Acceptance Criteria
1. Clean modular source files and a runnable test suite executable from the terminal.
2. All functional requirements and boundary cases verified by automated tests.
3. Brief architecture & trade-off notes recorded in Engineering Notes before submitting.`
  }
];

export const ASSESSMENT_GUIDELINE_TEMPLATES: AssessmentGuidelineTemplate[] = [
  {
    id: "gl-enterprise-hiring",
    name: "Enterprise Engineering Hiring Standard",
    audience: "Hiring Teams",
    badge: "Recommended",
    summary: "Balanced real-world engineering rubric covering diagnosis, clean diffs, verification, and thoughtful AI collaboration.",
    content: `## Assessment Guidelines

Welcome! Treat this workspace the same way you would a real production repository on the job.

### How Your Work Is Evaluated
1. **Root-Cause & Diagnostic Rigor:** Inspect relevant files, reproduce issues via tests/logs, and verify your hypotheses before applying broad edits.
2. **Patch Quality & Regression Safety:** Aim for clean, minimal, maintainable changes with thorough automated tests and zero regressions.
3. **AI Collaboration & Engineering Ownership:** If an AI assistant or API key is enabled, use it thoughtfully — cite concrete files/symptoms, critically review every suggestion, and verify all changes with tests. Solving independently without AI is equally respected.

### Recommended Workflow
- Explore the workspace files and run the existing test suite in the terminal first.
- Capture key diagnostic hypotheses and architectural trade-offs in **Engineering Notes**.
- Keep your final git diff focused, free of leftover debug prints or skipped tests, and run tests after your final edit before clicking **Submit Assessment**.`
  },
  {
    id: "gl-university-proctored",
    name: "University & Academic Coursework Exam",
    audience: "Universities",
    badge: "Academic",
    summary: "Clear academic integrity expectations, grading breakdown, and step-by-step verification checklist for students.",
    content: `## Academic Assessment Guidelines

Please read these instructions carefully before beginning your exam.

### Integrity & Workspace Rules
- Complete all coding, debugging, and verification inside this isolated workspace within the allotted time limit.
- Only use the tools and AI assistant (if enabled) provided inside this workspace; do not share invite codes or solutions externally.
- If you consult the built-in AI assistant, ask conceptual or diagnostic questions rather than requesting full solutions — your prompt history and independent verification are reviewed as part of grading.

### Grading Breakdown
- **Functional Correctness & Hidden Test Verification:** Does your implementation pass all public and private instructor test cases?
- **Problem-Solving Process:** Did you read existing code, reproduce failures, and test edge cases systematically?
- **Code Clarity & Documentation:** Is your code clean, readable, well-structured, and accompanied by brief notes explaining your fix?

### Before Submitting
- Save all open editor tabs (\`Ctrl+S\`).
- Run the full test suite in the terminal and confirm zero syntax or runtime errors.
- Record a 2–3 sentence summary of your root-cause findings in **Engineering Notes**.`
  },
  {
    id: "gl-senior-staff-architecture",
    name: "Senior / Staff Systems & Architecture Rubric",
    audience: "Senior / Staff Hiring",
    badge: "Senior+",
    summary: "Emphasizes failure-mode analysis, concurrency safety, modular boundaries, and explicit trade-off documentation.",
    content: `## Senior / Staff Engineering Expectations

This round evaluates production engineering judgment beyond simply making tests green.

### What Strong Submissions Demonstrate
- **Systems Thinking:** Trace end-to-end data flow, concurrency invariants, error recovery paths, and resource boundaries before modifying code.
- **Surgical Minimalism:** Keep changes tightly scoped with clear module boundaries, clean abstractions, and backward compatibility.
- **Defense Against Regressions:** Write deterministic tests targeting race conditions, boundary inputs, and failure recovery — not just happy paths.
- **Clear Written Trade-Offs:** Use **Engineering Notes** to briefly explain *why* you chose your approach, alternative designs considered, and any production follow-ups (metrics, alerts, or rollout steps).

### AI Tooling Policy
- You retain 100% technical ownership of every line in your final diff. Critically audit any AI-generated suggestions for subtle edge cases or over-editing.`
  },
  {
    id: "gl-ai-native-agentic",
    name: "AI-Native & Custom Agentic Workflow Round",
    audience: "AI Engineering Roles",
    badge: "AI-Native",
    summary: "Evaluates how effectively candidates build custom scripts/agent loops with the provisioned Gemini API while preserving rigor.",
    content: `## AI-Native Engineering Guidelines

In this assessment, you have full freedom to solve the task manually, collaborate with the AI assistant, or build custom diagnostic/automation scripts in the terminal using the provisioned Gemini API key.

### What We Measure
1. **Context-Grounded Problem Solving:** Form clear technical hypotheses from code and logs before invoking AI tools or writing automation loops.
2. **Human-in-the-Loop Control:** Inspect every generated change, catch hallucinations or unnecessary churn, and refine outputs to production quality.
3. **Deterministic Verification:** Always validate fixes with reproducible automated tests after your final edit.

### Workspace Tips
- Your workspace terminal includes standard developer runtimes and your session-scoped \`CANDIDATE_GEMINI_API_KEY\` (when enabled).
- Keep any temporary helper scripts tidy or cleanly separated from production source files before submitting.`
  },
  {
    id: "gl-appsec-audit",
    name: "Application Security Audit & Remediation Rubric",
    audience: "AppSec Teams",
    badge: "Security",
    summary: "Focuses on fail-closed security invariants, threat-model clarity, zero secret leaks, and security regression tests.",
    content: `## Security Assessment Guidelines

### Remediation Principles
- **Fail Closed by Default:** Reject missing, expired, malformed, or unauthorized requests explicitly rather than falling back to permissive behavior.
- **Least Privilege & Tenant Isolation:** Verify ownership and authorization on every sensitive operation, not only authentication.
- **Zero Secret Leakage:** Never hardcode secrets, weaken cryptographic checks, or expose sensitive details in error messages or logs.
- **Prove the Fix:** Write automated security regression tests that demonstrate the exploit/bypass fails after your patch while legitimate flows continue working.

### Submission Checklist
- Summarize each vulnerability found, its threat impact, and how you mitigated it in **Engineering Notes**.
- Confirm all unit and security regression tests pass cleanly in the terminal.`
  },
  {
    id: "gl-devops-sre-triage",
    name: "DevOps / SRE Incident Response Playbook",
    audience: "SRE & Platform Teams",
    badge: "SRE / Infra",
    summary: "Guides structured triage across container builds, Kubernetes manifests, reverse proxies, and configuration verification.",
    content: `## SRE Incident Response Guidelines

### Triage Methodology
1. **Inspect Before Editing:** Review container builds, deployment/service manifests, proxy configs, and application entrypoints holistically to catch cross-file mismatches.
2. **Validate Every Layer:** Check labels/selectors, port mappings, readiness/liveness probes, timeouts, and forwarded headers systematically.
3. **Zero-Downtime Posture:** Preserve clean resource limits, safe health probes, and security best practices — do not disable probes or checks to mask failures.

### Before Submitting
- Run all repository validation tests in the terminal to verify syntax and behavioral invariants.
- Log a concise incident postmortem summary (root causes + config changes verified) in **Engineering Notes**.`
  }
];

export const BRIEF_BUNDLE_PRESETS: BriefBundlePreset[] = [
  {
    id: "brief-sde-concurrency",
    name: "Senior Backend — Concurrency & Cache Investigation",
    track: "SDE",
    badge: "Most Popular",
    summary: "Flash-sale oversell & stale cache problem brief paired with the Enterprise Hiring Standard.",
    problemId: "ps-sde-inventory-concurrency",
    guidelineId: "gl-enterprise-hiring"
  },
  {
    id: "brief-sde-webhooks",
    name: "Full-Stack / Backend — Webhook Idempotency & Billing",
    track: "SDE",
    badge: "Mid–Senior",
    summary: "Duplicate payment webhook & boundary billing incident paired with Enterprise Hiring guidelines.",
    problemId: "ps-sde-webhook-idempotency",
    guidelineId: "gl-enterprise-hiring"
  },
  {
    id: "brief-systems-cache",
    name: "Systems (C++ / Go / Rust / Java) — LRU-TTL Cache",
    track: "Systems",
    badge: "Polyglot",
    summary: "Low-latency bounded cache & thundering-herd investigation with Senior/Staff Architecture rubric.",
    problemId: "ps-systems-lru-ttl-cache",
    guidelineId: "gl-senior-staff-architecture"
  },
  {
    id: "brief-appsec-vault",
    name: "AppSec — Multi-Tenant Vault & JWT Security Audit",
    track: "AppSec",
    badge: "Security",
    summary: "Cross-tenant IDOR & token expiration findings paired with the AppSec Remediation Rubric.",
    problemId: "ps-appsec-tenant-vault",
    guidelineId: "gl-appsec-audit"
  },
  {
    id: "brief-devops-k8s",
    name: "DevOps / SRE — K8s Zero-Ready Rollout & 504s",
    track: "DevOps / SRE",
    badge: "Infra",
    summary: "Kubernetes endpoint/probe mismatch & Nginx timeout incident with SRE Triage Playbook.",
    problemId: "ps-devops-k8s-rollout",
    guidelineId: "gl-devops-sre-triage"
  },
  {
    id: "brief-greenfield-queue",
    name: "Greenfield — Rate-Limited Idempotent Task Queue",
    track: "Greenfield",
    badge: "Any Language",
    summary: "Build-from-scratch multi-tenant queue specification paired with Senior Architecture rubric.",
    problemId: "ps-greenfield-task-queue",
    guidelineId: "gl-senior-staff-architecture"
  }
];
