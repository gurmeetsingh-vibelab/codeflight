# CodeFlight / BugForge Enterprise — Google Cloud Run Deployment Guide

This guide explains **exact, step-by-step instructions** to deploy CodeFlight / BugForge Enterprise to **Google Cloud Run** right now—cleanly, securely, and with zero proxy/WebSocket headaches.

---

## 1. Recommended Deployment Architecture

For immediate deployment, use **Unified Single-Service Mode** (`deploy/Dockerfile.cloudrun`).

```mermaid
flowchart LR
    User["Organizer / Candidate Browser"] -->|"HTTPS + WSS (Same Origin)"| CR["Cloud Run Service: codeflight (Gen2)<br/>2 vCPU · 4 GiB RAM · timeout=3600s · session-affinity"]
    subgraph CR["Cloud Run Container (Gen2 gVisor, PORT=8080)"]
        SPA["Static React SPA (/app/frontend_dist)"]
        API["FastAPI REST + WebSocket Gateway (/api/v1/*, /ws/terminal/*)"]
        PA["Plane A Control (/var/bugforge/control, chmod 0700)"]
        PB["Plane B Workspaces + Isolated tmux PTY (UID sandbox 1001, rlimits, scrubbed env)"]
    end
    API -->|"Secret Manager mount (Plane A only)"| SM["Google Secret Manager<br/>(GEMINI_API_KEY)"]
    API -->|"LLM / ADK Calls"| Gemini["Gemini API / Google ADK"]
    API -.->|"Optional: PERSISTENCE_BACKEND=gcp"| GCP["Cloud Firestore + Cloud Storage"]
```

### Why Unified Single-Service Mode is Recommended Now
| Concern | Unified Mode (`deploy/Dockerfile.cloudrun`) — **Recommended** | Split 2-Service Mode (`backend` + `frontend` nginx) |
|---|---|---|
| **Setup complexity** | **1 Cloud Run service, 1 URL** | 2 Cloud Run services + reverse-proxy wiring |
| **WebSockets (`/ws/terminal/*`)** | Direct to FastAPI + `tmux` with `--session-affinity` & `3600s` timeout | Double-hop through nginx proxy |
| **CORS & Auth** | Same-origin (zero CORS / IAM proxy issues) | Requires careful `Host` / SNI headers |
| **Monthly cost** | **~50% lower** (only 1 warm instance) | Requires warm instances for both services |
| **Two-Plane Security** | **100% preserved** (`0700` Plane A, `sandbox` UID 1001 for candidate PTY/tests, per-session `tmux`, proxied `bf_cand_*` tokens) | Same |

> **Choose your Persistence Mode:**
> - **Path A — Immediate Launch / Demo (`PERSISTENCE_BACKEND=local`, default):** Zero database setup. Runs SQLite + workspaces inside a single warm Gen2 Cloud Run instance (`--min-instances=1 --max-instances=1`). Best for launching **today** to test, demo, or run pilot sessions. *(Note: restarting or redeploying resets container-local disk state.)*
> - **Path B — Durable Production (`PERSISTENCE_BACKEND=gcp`):** Persists assessments, sessions, trajectories, ground truth, verdicts, and agent configs in **Cloud Firestore** + **Cloud Storage** across redeploys.

---

## 2. Prerequisites (Check Once)

1. **Google Cloud Account & Project** with **Billing enabled**.
2. **Google Cloud CLI (`gcloud`)** installed and authenticated.
3. **Gemini API Key** (from Google AI Studio) for live ADK Jury, Socratic Coach, Chaos Agent, and Candidate AI Assistant. *(Optional if you deploy with `-AllowNoGeminiKey` for deterministic offline fallback mode.)*

Verify your `gcloud` login and project in **PowerShell** (Windows) or **Bash**:

```powershell
# Check who you are logged in as
gcloud auth list

# List your existing GCP projects (pick a PROJECT_ID or create a new one)
gcloud projects list

# Set your active project (replace YOUR_PROJECT_ID)
$PROJECT_ID = "YOUR_PROJECT_ID"
$REGION = "us-central1"
gcloud config set project $PROJECT_ID
gcloud config set run/region $REGION
```

> If you don't have a project yet:
> ```powershell
> gcloud projects create codeflight-prod-01 --name="CodeFlight Enterprise"
> ```
> Then link a Billing Account in the [Google Cloud Console Billing page](https://console.cloud.google.com/billing).

---

## 3. Store Your API Key in Google Secret Manager (Never Hardcode Keys)

First enable Secret Manager (if not already enabled):

```powershell
gcloud services enable secretmanager.googleapis.com --project $PROJECT_ID
```

Now store your `GEMINI_API_KEY` cleanly **without trailing newlines**:

### Windows PowerShell
```powershell
$keyFile = Join-Path $env:TEMP "gemini.key"
[System.IO.File]::WriteAllText($keyFile, "PASTE_YOUR_GEMINI_API_KEY_HERE")
gcloud secrets create bugforge-gemini-api-key --data-file=$keyFile --project $PROJECT_ID
Remove-Item $keyFile -Force
```

*(If the secret already exists and you want to rotate/update it, run `gcloud secrets versions add bugforge-gemini-api-key --data-file=$keyFile --project $PROJECT_ID` instead.)*

### macOS / Linux / Google Cloud Shell (Bash)
```bash
printf '%s' 'PASTE_YOUR_GEMINI_API_KEY_HERE' | \
  gcloud secrets create bugforge-gemini-api-key --data-file=- --project="$PROJECT_ID"
```

*(Optional)* If you also have an `ANTIGRAVITY_API_KEY`, create `bugforge-antigravity-key` the same way—the deploy scripts automatically detect and attach it only if it exists.

---

## 4. Deploy Immediately (One Command)

Run from the repository root (`25_coder_skill_tester/`).

### Path A: Immediate Launch / Demo (Fastest — ~5 Minutes)

The `-Bootstrap` / `BOOTSTRAP=true` flag automatically:
1. Enables required GCP APIs (`run`, `cloudbuild`, `artifactregistry`, `secretmanager`).
2. Creates the Docker Artifact Registry repository (`codeflight`).
3. Grants `roles/secretmanager.secretAccessor` to the Cloud Run runtime service account.
4. Builds the unified container remotely in **Google Cloud Build** (no local Docker upload pain; `.dockerignore` excludes `.env`, `node_modules`, `.venv`, and `data/`).
5. Deploys to **Cloud Run Gen2** with `--session-affinity`, `--timeout=3600`, `--no-cpu-throttling`, `2 vCPU`, `4 GiB RAM`, and Secret Manager bindings.
6. Verifies `/ready` on the live HTTPS URL!

#### Windows PowerShell
```powershell
.\deploy\cloudrun-deploy.ps1 `
  -ProjectId $PROJECT_ID `
  -Region $REGION `
  -Bootstrap
```

#### macOS / Linux / Google Cloud Shell (Bash)
```bash
PROJECT_ID="YOUR_PROJECT_ID" REGION="us-central1" BOOTSTRAP=true ./deploy/cloudrun-deploy.sh
```

> **Subsequent redeploys** (after code changes) don't need `-Bootstrap`:
> ```powershell
> .\deploy\cloudrun-deploy.ps1 -ProjectId $PROJECT_ID -Region $REGION
> ```

---

### Path B: Durable Production (`PERSISTENCE_BACKEND=gcp` — Firestore + GCS)

When you want assessments, candidate submissions, trajectories, and verdicts to persist across container restarts and redeploys:

1. **Create a Cloud Firestore Native-mode database** (one-time per project):
   ```powershell
   gcloud services enable firestore.googleapis.com storage.googleapis.com --project $PROJECT_ID
   gcloud firestore databases create --location=$REGION --type=firestore-native --project $PROJECT_ID
   ```

2. **Deploy with `-Persistence gcp`:**
   ```powershell
   # Windows PowerShell
   .\deploy\cloudrun-deploy.ps1 `
     -ProjectId $PROJECT_ID `
     -Region $REGION `
     -Persistence gcp `
     -MinInstances 1 `
     -MaxInstances 1 `
     -Bootstrap
   ```
   ```bash
   # Bash / Cloud Shell
   PROJECT_ID="YOUR_PROJECT_ID" REGION="us-central1" PERSISTENCE_BACKEND=gcp MIN_INSTANCES=1 MAX_INSTANCES=1 BOOTSTRAP=true ./deploy/cloudrun-deploy.sh
   ```

> **Why keep `MaxInstances=1` even with Firestore for now?**
> While metadata (assessments, sessions, events, verdicts) lives in Firestore, **staged assessment files** (`/var/bugforge/control/assessments/{id}/stage`) and **live candidate git workspaces / `tmux` sessions** (`/var/bugforge/workspaces/{session_id}`) live on the instance filesystem. Keeping `MaxInstances=1` guarantees that an assessment staged by an organizer is immediately available to every joining candidate. When you are ready to scale beyond 20 concurrent candidates, mount a **Cloud Storage FUSE volume** or **Filestore NFS** on `/var/bugforge/control/assessments` (see Section 8).

---

### Optional: Split 2-Service Deployment (`backend` + `frontend` nginx)

If you ever want the React frontend and FastAPI backend as two separate Cloud Run services:

```powershell
.\deploy\cloudrun-deploy.ps1 -ProjectId $PROJECT_ID -Region $REGION -Mode split -Bootstrap
```

---

## 5. Optional: Local Docker Smoke Test Before Deploying

If Docker Desktop is running locally, you can build and verify the exact production image on `http://localhost:8080` before touching GCP:

```powershell
# Build the unified Cloud Run container
docker build -f deploy/Dockerfile.cloudrun -t codeflight-cloudrun:local .

# Run locally on PORT=8080 (pass your GEMINI_API_KEY via env or omit for fallback mode)
docker run --rm -p 8080:8080 `
  -e PORT=8080 `
  -e ENVIRONMENT=production `
  -e PERSISTENCE_BACKEND=local `
  -e GEMINI_API_KEY="YOUR_KEY_OR_EMPTY" `
  codeflight-cloudrun:local
```

Then open:
- `http://localhost:8080/health`
- `http://localhost:8080/ready`
- `http://localhost:8080/` (full React UI)

---

## 6. Post-Deploy Verification Checklist

After `cloudrun-deploy.ps1` / `cloudrun-deploy.sh` prints your `APP_URL` (e.g. `https://codeflight-xxxx-uc.a.run.app`), run these 5 quick checks:

1. **Health & Isolation Readiness:**
   ```powershell
   curl.exe -s "$APP_URL/health"
   curl.exe -s "$APP_URL/ready"
   ```
   Confirm `"status": "ready"` and `"planes_isolated": true`.

2. **Organizer Console (`/organizer`):**
   - Open `$APP_URL/organizer` in your browser.
   - Verify the AI Status badge shows live Gemini connectivity (if `bugforge-gemini-api-key` was configured).
   - Create a quick test assessment (e.g., `sde` template) and copy the generated `invite_code`.

3. **Candidate Join & IDE (`/candidate`):**
   - Open `$APP_URL/candidate` in an Incognito window and join with the `invite_code`.
   - Confirm the Monaco file tree loads and edits save cleanly.

4. **Interactive Linux PTY + `tmux` Terminal (WebSocket):**
   - In the bottom terminal pane, run:
     ```bash
     pwd
     env
     ls ../../
     ```
   - Verify:
     - `pwd` is inside `/var/bugforge/workspaces/<session_id>/repo`.
     - `env` does **NOT** contain `GEMINI_API_KEY`, `GOOGLE_API_KEY`, or `ANTIGRAVITY_API_KEY` (Plane A secret scrubbing works!).
     - Refreshing the browser tab reconnects WebSocket and replays terminal scrollback cleanly.

5. **`EVAL_MODE` 403 Security Check:**
   - Replace `<SESSION_ID>` with your candidate session ID:
     ```powershell
     curl.exe -i "$APP_URL/api/v1/sessions/<SESSION_ID>/ground-truth"
     ```
   - Must return **`HTTP/2 403`** with `"error": "EVAL_MODE_RESTRICTED"`.

---

## 7. Viewing Logs & Controlling Cloud Run Costs

### Stream Live Production Logs
```powershell
gcloud run services logs tail codeflight --project $PROJECT_ID --region $REGION
```

### Cost Breakdown & Saving Credits When Idle
- With `--min-instances=1 --cpu=2 --memory=4Gi --no-cpu-throttling`:
  - Gives **zero cold starts**, uninterrupted background `tmux` shells, and persistent container-local SQLite while running.
  - Costs roughly **\$3–\$4/day** (or ~\$100–\$120/month) while kept warm 24/7.
- **To pay \$0 when you are NOT actively demoing or testing**, scale `min-instances` down to `0` (and back to `1` before a demo):
  ```powershell
  # Pause / scale to zero (saves 100% idle compute cost)
  gcloud run services update codeflight --min-instances=0 --project $PROJECT_ID --region $REGION

  # Wake up / keep warm before a demo or live assessment
  gcloud run services update codeflight --min-instances=1 --project $PROJECT_ID --region $REGION
  ```
- **To completely delete the deployment:**
  ```powershell
  gcloud run services delete codeflight --project $PROJECT_ID --region $REGION
  ```

---

## 8. Troubleshooting Common Issues

| Symptom | Cause | Fix |
|---|---|---|
| `PERMISSION_DENIED` on Secret Manager during deploy | Cloud Run service account lacks `secretmanager.secretAccessor` | Re-run with `-Bootstrap` (or grant `roles/secretmanager.secretAccessor` to `<PROJECT_NUMBER>-compute@developer.gserviceaccount.com`) |
| `gcloud builds submit` fails with permission error | Cloud Build service account lacks Artifact Registry Writer | Grant `roles/artifactregistry.writer` and `roles/logging.logWriter` to `<PROJECT_NUMBER>@cloudbuild.gserviceaccount.com` and `<PROJECT_NUMBER>-compute@developer.gserviceaccount.com` |
| WebSocket terminal disconnects after 5 minutes | Service deployed without `--timeout=3600` or `--session-affinity` | Use `deploy/cloudrun-deploy.ps1` / `.sh` which sets `--timeout=3600 --session-affinity --no-cpu-throttling` |
| `400 FailedPrecondition: Firestore database (default) does not exist` | `PERSISTENCE_BACKEND=gcp` used before creating Firestore DB | Run `gcloud firestore databases create --location=$REGION --type=firestore-native --project $PROJECT_ID` |
| Candidate gets "Assessment not found" after redeploy | Deployed in `PERSISTENCE_BACKEND=local` (ephemeral container disk) | Switch to `-Persistence gcp` (Path B) for persistent assessments & results |
| Live AI / ADK falls back to deterministic mode | `GEMINI_API_KEY` secret missing or empty | Verify secret value with `gcloud secrets versions list bugforge-gemini-api-key --project $PROJECT_ID` and redeploy |

---

## 9. Recommended Next Steps After Initial Launch

Once your first Cloud Run deployment is live and verified:
1. **Protect Organizer Routes:** Add authentication (Firebase Auth / Google Identity-Aware Proxy / JWT admin login) in front of `/api/v1/organizer/*` before sharing the public URL widely.
2. **Mount Persistent Workspace Volume (for Multi-Instance Scale):** Attach a Cloud Run Gen2 **GCS FUSE volume** (`--add-volume` / `--add-volume-mount`) for `/var/bugforge/control/assessments` so multiple Cloud Run instances share staged assessment repositories seamlessly.
3. **Custom Domain:** Map `app.yourdomain.com` via `gcloud beta run domain-mappings create` or a Cloud Load Balancer with Cloud Armor.
4. **CI/CD Automation:** Connect `deploy/cloudbuild.yaml` to a GitHub Cloud Build trigger for automatic staging/prod deployments on merge to `main`.
