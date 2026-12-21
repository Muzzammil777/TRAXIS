# Release and recovery

1. Select a reviewed commit on main with passing release checks. Record its full SHA and both previous service versions. Record the database revision with `python -m alembic -c backend/alembic.ini current`. Verify a recoverable backup before schema changes.
2. Compare the existing Render services with render.yaml. Confirm their source is main and automatic deploys are off before merging. Check the build roots, frontend origin, HTTPS API URL and private bucket. Reconcile the existing services in place. Avoid creating a second pair. Changes to the blueprint require a separate approved sync.
3. After release approval, apply additive migrations once from an authorized environment with `python -m alembic -c backend/alembic.ini upgrade head`. Deploy the selected API commit, check /api/ready, then deploy the same dashboard commit. Render supplies RENDER_GIT_COMMIT. For other builds set TRAXIS_BUILD_SHA on the server and during the frontend build.
4. Run `python scripts/verify_release.py --commit FULL_SHA --site HTTPS_DASHBOARD --api HTTPS_API`. Record the result, database revision, UTC time and hardware rehearsal results. The static version file and API must both match. /api/health reports process liveness. /api/ready checks the migration heads and private bucket with a ten-second cache. Initial database or bucket connection failures can prevent startup entirely. Check the service logs in that case.
5. If verification fails, pause the rollout. Restore the previous dashboard and API versions in Render, then verify both versions and run the fictional smoke checks. Keep compatible additive schema changes. Rehearse recovery on an isolated database before considering any production restore.

## Staff access and retention

- Disable public sign-ups in Supabase Auth. Use your staff onboarding process to provision password-capable accounts in the same project. Supply the project's publishable key in `TRAXIS_SUPABASE_PUBLISHABLE_KEY`. Apply the migrations before changing authentication mode.
- From the backend directory run `python -m traxis.staff USER_UUID --name "Staff name"` for view access. Repeat `--grant review`, `--grant case` or `--grant admin` for the permissions the person needs. Use a unique display name. After a role change, staff sign in again. Run `python -m traxis.staff USER_UUID --disable` to revoke access immediately, including active sessions.
- Start in `hybrid` mode to rehearse staff login with legacy tokens available. Proceed to `staff` mode after staff, reviewer, case worker, and administrator checks succeed. The laptop uses its existing ingest token in every mode. Browser staff sessions are held in memory and expire after at most an hour. Use the staff provisioning command as well as Supabase Auth when offboarding or revoking accounts.
- The Settings access log shows recent protected searches, evidence access, case access and staff mutations. Staff log entries use a stable account UUID. The log excludes request payloads, full URLs, and passwords. Legacy actions identify a shared role.
- Set `TRAXIS_RETENTION_DAYS` only when ready to review a retention period. The Settings preview uses stored record age and excludes evidence linked to incidents, notifications, corrections or active holds. The preview also counts old dismissed citizen reports. Administrators can place and release evidence holds using sighting IDs. Retention decisions and deletion are outside this workflow.

## Restore rehearsal

Use a matching PostgreSQL client version and a disposable local TLS database. Run `python scripts/check_staff_governance.py --restore`. It creates a separate database, restores a dump without active staff sessions, and checks the migration revision, hold history, and evidence checksums against copied fixture objects. Use `TRAXIS_TEST_POSTGRES_PORT` if the disposable server runs on a port other than 55432.

For an authorized backup, establish a quiet window for ingestion and staff writes. Use the approved encrypted backup destination and PostgreSQL credentials supplied outside command history. Back up the TRAXIS schema and migration revision with a custom-format dump and omit data in `traxis.staff_sessions`. Copy private evidence objects to a versioned, access-controlled destination and record their checksums. Restore the paired dump and objects into an isolated project and bucket. Verify the revision, row counts, holds, evidence checksums and authenticated access before considering any production recovery. Disable outbound email and worker writes for restore rehearsals. Supabase Auth identities have their own recovery process and need to remain aligned with the staff UUIDs.

## ICAIET rehearsal card

1. From a clean checkout, install the backend requirements and Playwright, run `python -m playwright install chromium`, and run `npm --prefix frontend ci`. Start the disposable TLS PostgreSQL described in the README.
2. Run `python scripts/check_traffic_trajectory.py --screenshots rehearsal`. The script runs its own local dashboard, API, database migrations and private evidence fixture. It uses four counted cameras and one intermediate network point.
3. In Traffic, select both live and replay for 10 February 2026 from 10:00:03 to 10:30:00 Asia/Kolkata. Expect 4 passages, 2 distinct readable plates and 1 unreadable passage. Camera B contributes one passage.
4. Search for the fictional plate `FIXTUREX` and open the matching case. The fixture confirms B before A. Both maps display A before B by capture time with a gap of 4 minutes and 2 seconds. Pin 2 opens Camera B evidence. The connection joins observed locations and the road remains unknown.
5. Describe the results as a synthetic workflow rehearsal. Validate physical camera coverage, frame quality, and OCR accuracy separately on the intended hardware and held-out recordings.

## TRAXIS 2.0 schema gate

The API at this checkpoint requires the complete Alembic head `0018_evaluation_reports`. Investigation matching is part of ordinary ingest and depends on `0010_investigations` even when every optional feature is off. Sighting intake checks the same readiness gate as `/api/ready` before saving evidence. Validate migrations and restoration with disposable databases. Keep the hosted stack on its existing version until a separate approved release can meet the migration and recovery prerequisites.

### Complete migration chain

| Revision | Schema area |
|---|---|
| `0001_sightings` | Sighting and evidence metadata |
| `0002_operations` | Locations, cameras and live capture |
| `0003_camera_deletion` | Camera removal and historical observations |
| `0004_watchlist_review` | Watchlist, incidents and decisions |
| `0005_owner_email_closure` | Verified email, notifications and recovery |
| `0006_traffic_camera_links` | Camera connections and traffic |
| `0007_citizen_reports` | Citizen intake |
| `0008_plate_corrections` | Reviewed OCR corrections |
| `0009_staff_and_holds` | Named staff, access audit and retention holds |
| `0010_investigations` | Historical searches and ingest matching |
| `0011_appearance_search` | Photo embeddings and jobs |
| `0012_camera_intelligence` | Calibration, health and historic coverage |
| `0013_casework` | Assignments, diary and handover |
| `0014_citizen_portal` | One-time codes, sessions and reporter updates |
| `0015_traffic_categories` | Detector categories |
| `0016_citizen_attachments` | Private supporting images |
| `0017_parking_baselines` | Directional gate assignments and attested occupancy |
| `0018_evaluation_reports` | Aggregate benchmark records |

### Feature switches and prerequisites

| Setting | Behavior |
|---|---|
| Settings → **Demo Mode** | Off on each dashboard start. Administrator switch starts the bundled browser-only presentation. |
| `TRAXIS_PHOTO_SEARCH` | Off unless set to `1`. Requires named case staff, the CPU worker and matching MobileNet ONNX model. Existing pgvector support is optional. |
| `TRAXIS_CAMERA_INTELLIGENCE` | Off unless set to `1`. Enables recording camera history. Forecasts require at least three comparable weeks. Parking requires calibrated gates and a current attested baseline. |
| `TRAXIS_CITIZEN_CODE_SECRET` | Unset by default. Set a secret of at least 32 characters to enable private reporter tracking, staff-issued codes, updates and attachments. |
| `TRAXIS_RESEND_API_KEY`, `TRAXIS_EMAIL_FROM`, `TRAXIS_CONTROL_ROOM_CONTACT`, `TRAXIS_OBSERVATION_TIME_ZONE` | Provider credentials, routing and time zone for configured email. Local release tests use a mock provider. |
| `TRAXIS_AUTH_MODE`, `TRAXIS_SUPABASE_PUBLISHABLE_KEY` | Default mode is `legacy`. Use `hybrid` or `staff` with the publishable key for named sign-in. |
| `TRAXIS_REVIEW_SLA_MINUTES` | Defaults to 30 minutes. Controls the overdue review indicator. |
| `TRAXIS_RETENTION_DAYS` | Unset by default. A value enables administrator retention previews. |
| `VITE_CASE_MAP_STYLE_URL`, `VITE_CASE_MAP_CENTER`, `VITE_CASE_MAP_ZOOM`, `VITE_LOCATION_SEARCH_URL` | Optional map and search configuration. Browser fixtures supply local responses or block external calls. |

The release suite uses fictional data and disposable PostgreSQL. It checks schema upgrades, a fixture-only restore, refusal of ingest against a schema older than 0010, case ordering, review permissions, browser exports, private attachments, mock notifications, traffic suppression and forecast and parking prerequisites. Separate release evidence is still needed for physical camera coverage, clock alignment, uninterrupted load and reconnect tests, labelled OCR and appearance accuracy, parking calibration, and forecast quality.
