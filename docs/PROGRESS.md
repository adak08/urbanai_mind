# UrbanMind AI progress

## 2026-12-13 — Local account troubleshooting

- The running API reported database readiness. Its Google status returned disabled because the root launcher settings lacked the OAuth pair. Added development guidance to the account pages for unavailable Google sign-in and locally captured verification and reset mail.
- Added `scripts/start_local_api.ps1 -DeliverAccountMail` to process development mail using the API launcher settings. The manual pass had no due jobs after the earlier eight local captures. The command rejects staging and production modes.
- Nine isolated account-security and Brevo tests passed. Frontend lint passed. HTTP checks returned 200 and confirmed the guidance on login, registration and password recovery. Live Google sign-in and Brevo inbox delivery still need provider configuration.

## Brevo transactional account mail

- Switched staging and production account mail to the Brevo HTTPS API. The existing queue uses bounded retries and the job UUID as the idempotency key. Development mail still uses private local capture. The server needs `BREVO_API_KEY` and a Brevo-verified `ACCOUNT_MAIL_FROM`.
- `python -m pytest backend/tests -q --tb=short` returned `106 passed in 19.81s`. Coverage includes mocked provider acceptance, duplicate requests, rate limits, server errors and rejected credentials. Live inbox delivery awaits Brevo configuration.

## 2026-12-12 — Standard accounts and production security foundation

- Applied additive migrations `0031` and `0032` to the existing database. Added verified citizen registration, Argon2id passwords, profile and password controls, rotating HttpOnly sessions, replay detection, administrator-reviewed invitations, audited role/suspension changes and TOTP for staff. The account pages replace browser token entry. Explicit operator provisioning can attach an email identity to the original reporting ID.
- Added capture-only development mail, TLS SMTP configuration, durable delivery retries, transactional report and maintenance notifications, an administrator audit, request IDs, bounded database pooling, readiness and liveness, account and Copilot throttles, browser origin checks and CSP/security headers. Added workbook attachment/macro rejection and bounded OCR concurrency.
- Verified `0032 (head)`, `100 passed in 22.12s`, frontend lint and production build, isolated HTTP registration through logout, and a PostgreSQL backup/restore fixture in a separate database. The Google callback passed a signed provider fixture. No live Google or SMTP credentials were used.
- Updated KaTeX to the patched release and verified Copilot-style Markdown math. `npm audit --omit=dev` reported zero vulnerabilities. PyPI reported no advisories for the 21 checked direct pins. A transitive Python advisory scan and staging penetration/load tests remain release work.
- Local mail capture is ready. Production onboarding needs approved emails and legacy ID mappings, staging/production hosting and HTTPS origins, live SMTP, optional Google credentials and a real recovery/retention policy. See [SECURITY.md](../SECURITY.md).

## Digital Twin dark basemap sprite fallback

- OpenFreeMap's dark style references `wood-pattern` and `circle-11` without including them in either published sprite index. The shared basemap loader keeps woodland fills and place labels while removing those missing image references. [OpenFreeMap issue #135](https://github.com/hyperknot/openfreemap/issues/135)
- Frontend lint and production build passed. Chrome rendered the dark basemap and selected H3 cell without either warning, and the MapLibre worker returned HTTP 200.

## 2026-12-12 — Animated demonstration UI

- Introduced a dark-first shell with persisted light mode, keyboard workspace search, accessible dialogs and role-aware navigation. The Chandigarh overview uses a real, interactive H3 SVG preview, attributed metrics and lazy-loaded evidence charts. The digital twin uses strictly 2D themed cartography with H3 selection, opacity and animated camera controls.
- Updated Copilot, citizen reporting, official review, warnings, maintenance scenarios and administration. Copilot displays real LangGraph agent states and keeps the mobile answer visible until the map is opened. Reporting and alert timelines use recorded timestamps. Official tasks list recent audited events. Existing approval and role checks remain in force.
- Pinned the frontend packages and documented ownership, lifecycle and reduced-motion behavior in [UI_DESIGN_SYSTEM.md](UI_DESIGN_SYSTEM.md). No new credentials or migrations were required.
- `python -m pytest backend/tests -q -rs` with the local PM2.5 archive returned `97 passed in 16.20s`. `npm.cmd run lint` and `npm.cmd run build` passed. Headless Chrome verified dark and light themes, keyboard dialog behavior, desktop and narrow mobile layouts, a lazy Recharts chart, real H3 layer synchronization, four streamed agent completions, mobile map disclosure and citizen, official and administrator sign-ins. Desktop and mobile screenshots were reviewed.

## 2026-12-12 — Digital twin and role workflow integration

- Connected reviewed Chandigarh sources to the digital twin, official H3 map and Copilot. A cell reports geometric matches, zero matches in an existing spatial inventory, citywide-only evidence and unavailable coverage separately. Copilot combines multiple profile categories within its tool budget and opens a reviewed map layer when a single-category query finds spatial evidence.
- Added a shared workspace navigation menu backed by server-validated roles. The official flow connects duplicate review, cell/category-filtered priorities, drafts, hypothetical repair scenarios, alerts and citizen feedback. Migration `0030` adds audited standalone-incident creation, so a verified pinned report can enter maintenance after official review even when no duplicate exists.
- Updated ingress validation for GeoJSON feature IDs and added local row validation for Gemini mapping suggestions. The weekly OSM checker suppresses duplicate review entries caused by timestamp-only changes.
- Applied migration `0030`. The backend suite with the PM2.5 archive enabled returned `97 passed in 23.80s`. Frontend lint and production build passed. Headless Chrome verified real H3 evidence and overlay synchronization, mobile Copilot handoff, all three role sign-ins, and priority-to-scenario context. The authenticated free-tier Gemini preview returned a valid six-field mapping from the public Census headers. A real roads query returned 13 mapped ways and the typed map action.
- External data, field validation, and deployment decisions are listed separately in [CURRENT_TASK.md](CURRENT_TASK.md). CV training stayed paused, existing manual review was retained and CAMS continued to serve forecasts.

## 2026-12-12 — Reviewed city data integration and profiling

- Added versioned source registration, private raw snapshots and administrator review. CSV, XLSX, JSON/GeoJSON, PDF tables and optional English OCR share a bounded preview and publication flow. Gemini suggestions use column names and the category. An admin reviews the mapping before publication.
- Applied migrations `0028` and `0029` locally. Added PostgreSQL/PostGIS profile storage, H3 intersection filters, a dashboard dataset layer and Copilot evidence for six categories. The monitoring worker checks the fixed OSM query and stages changes for review.
- Imported 36 Census records, 36 parliamentary project records, 36 Sukhna Lake entries, 1,672 road ways, 675 footways and one mapped drain. Re-running `python -m scripts.import_city_profile` with the reviewed source keys returned the same counts. Live local API checks confirmed the six totals, 13 road records in H3 `883d10d201fffff`, and Copilot evidence for Census and historical water-quality questions.
- English OCR recovered 185 text passages across 12 scanned pages and 48 candidate table rows from page 12 of the official ward circular. The OCR candidates await human review. Set optional `TESSDATA_PREFIX` as documented in the README.
- `python -m pytest backend/tests -q -rs` with the local PM2.5 archive enabled returned `96 passed in 142.95s`. Frontend `npm.cmd run lint` and `npm.cmd run build` passed. Gemini mapping was tested with a mock. The dashboard was checked through its API and build.
- Next, obtain current municipal drainage and project inventories, verified water sampling locations and feeds, matching historical ward geometry and multilingual OCR review sets. See [source coverage](data_manifest.md) and [admin/API workflow](api_contracts.md). CV training remains paused, manual review stays active and CAMS remains the forecast.

## 2026-12-09 — Phase 1 environment audit

Read the complete root `AGENTS.md`. The project directory contained only that file at the start of the audit. `git rev-parse --is-inside-work-tree` returned `fatal: not a git repository (or any of the parent directories): .git`. No local `docs/SRS.md` or prior progress log was present.

| Check | Observed result |
| --- | --- |
| `python --version` | `Python 3.14.7` |
| `python -m pip --version` | `pip 26.2.1` for Python 3.14 |
| `python -c "import venv"` (import check) | Standard library `venv` imported successfully |
| `py --version` | `No installed Python found!` (exit 112). Invoke `python` directly. |
| `node --version` | `v24.21.0` |
| `npm --version` and `npm.cmd --version` | `11.19.0` |
| `git --version` | `git version 2.55.0.windows.5` |
| `Get-Command docker, docker-compose` (command discovery) | Neither command was available on PATH. Standard Docker Desktop paths and uninstall entries checked yielded no match. Windows service status was inaccessible. Docker Engine and `docker compose version` could not be checked. |

Phase 1 foundation initialization is pending approval under `AGENTS.md`. There is no application or database to test yet. Framework and dependency compatibility has not been verified.

Next milestone: Review the local SRS export when supplied. With approval, initialize Git, a minimal Next.js application and FastAPI service, and database-only Compose configuration for PostgreSQL with PostGIS and pgvector. Add Alembic migrations and verify frontend checks, backend tests, database connectivity, extensions, and migration execution once Docker and Compose are available.

## 2026-12-09 — Phase 1, Step 1 expanded environment audit

Reread the complete root `AGENTS.md`. Scope remains an evidence-backed, strictly 2D city intelligence platform with Chandigarh UT as the proposed pilot, subject to boundary and source validation. Phase 1 starts with PostgreSQL, PostGIS and pgvector under Docker Compose using a named volume, with Next.js and FastAPI running locally. Application services will be containerized later. ML training is separate.

| Check | Status | Command and observed result |
| --- | --- | --- |
| Current workspace and files | PASS | `Get-Location`, `Get-ChildItem -Force`, and `rg --files --hidden -g '!.git'` identified `C:\Users\Adarsh\OneDrive\Desktop\urbanmind-ai`, containing `AGENTS.md` and `docs/PROGRESS.md`. |
| Repository instructions | PASS | `Get-Content -LiteralPath AGENTS.md` read the complete file. |
| Git initialization | WARNING | `git rev-parse --show-toplevel` returned `fatal: not a git repository (or any of the parent directories): .git`. Git initialization awaits milestone approval. |
| Local SRS | WARNING | `Test-Path docs/SRS.md` returned `False`. |
| Windows and shell | PASS | Runtime reports Windows x64. Registry reports edition `CoreSingleLanguage`, version 26H2, build `26300.10075`. `$PSVersionTable` reports PowerShell Core 7.6.9. |
| Python, pip, and venv | PASS | `python --version` reported `3.14.7`, `python -m pip --version` reported `26.2.1`, and `python -c 'import venv'` exited 0. |
| Python launcher | WARNING | `py --version` returned `No installed Python found!`, exit 112. Use `python` and `python -m pip`. |
| Node.js | PASS | `node --version` reported `v24.21.0`, exit 0. |
| npm | PASS | `npm --version` reported `11.19.0`, exit 0. |
| Git CLI | PASS | `git --version` reported `2.55.0.windows.5`, exit 0. |
| Docker CLI | FAIL | `Get-Command docker` found no executable on PATH. Standard Docker Desktop locations and Windows uninstall entries checked yielded no match. `Get-Service com.docker.service` found no matching service. |
| Docker Compose | FAIL | `docker compose version` was blocked by the missing Docker CLI. `Get-Command docker-compose` found no standalone executable. |
| Docker Engine connectivity | NOT CHECKED | `docker version` could not query a daemon because the CLI was unavailable. Docker context and Linux container mode are unverified. |
| WSL installation and WSL2 execution | PASS | `wsl --version` reported `3.0.5.0`. `wsl --status` and `wsl --list --verbose` initially returned `Wsl/E_ACCESSDENIED` inside the sandbox and both exited 0 outside it. Default version is 2, and Ubuntu is registered as version 2. `wsl --distribution Ubuntu --exec uname -sr` exited 0 with `Linux 6.18.58.1-microsoft-standard-WSL2`. |
| Disk space | PASS | `System.IO.DriveInfo` reported 90.69 GiB free of 243.44 GiB on `C:`. |
| Memory | PASS | `Microsoft.VisualBasic.Devices.ComputerInfo` reported 23.69 GiB total and 11.64 GiB available after CIM and `systeminfo` were denied. |
| TCP 3000, 8000, 5432 | PASS | `netstat -ano -p tcp` found no IPv4 listeners on these ports. Exclusive temporary bind checks succeeded individually on `127.0.0.1` and `::1` for all three ports. |
| Next.js runtime prerequisite | PASS | Node 24.21.0 meets the published 20.9 minimum. [Next.js installation requirements](https://nextjs.org/docs/app/getting-started/installation) |
| Docker Desktop prerequisites | WARNING | WSL 3.0.5.0 and 23.69 GiB RAM meet Docker Desktop's documented minimums. Support for the detected Windows build and the remaining Docker prerequisites were not verified. [Docker Desktop Windows requirements](https://docs.docker.com/desktop/setup/install/windows-install/) |
| Project dependency compatibility | NOT CHECKED | No project manifests exist. Verify pinned Next.js dependencies and Windows wheels for the selected FastAPI stack and PostgreSQL driver before standardizing on Node 24 and Python 3.14. Verify GIS and ML packages in their intended environments when those milestones begin. |

Docker and its Compose plugin are the missing Phase 1 toolchain components. After installation approval, set up a Docker runtime for Linux containers, then verify `docker --version`, `docker compose version`, and client-to-server connectivity via `docker version` from the project shell. Export the SRS to `docs/SRS.md` for review before implementation. After separate foundation approval, initialize Git and the minimal local frontend and backend, bring up database-only Compose, and verify PostgreSQL connectivity, both extensions, and Alembic migrations. The audit stops here.

### Docker installation follow-up

- **PASS — Docker CLI and Compose.** The user installed Docker Desktop. `docker --version` reported `29.10.1` (build `c48360f`), and `docker compose version` reported `v5.8.1`.
- **PASS — Linux engine connectivity.** The first check targeted `default` and reported a missing `docker_engine` named pipe. `docker desktop status` could not reach Desktop. After `docker desktop start --timeout 45` exited 0, `docker context ls` showed `desktop-linux` active and `docker version` confirmed server `29.10.1` on Linux.
- **PASS — Test container.** The first `docker run --rm hello-world` attempt from the Codex-launched PowerShell could not find `docker-credential-desktop` on PATH. Adding Docker Desktop's `resources/bin` directory to PATH for that process allowed Docker to pull the image and print `Hello from Docker!` with exit 0. This made no persistent PATH change.

The SRS export and approval for foundation initialization are still pending. Application and database setup have not begun.

## 2026-12-09 — Phase 1 foundation database startup

The user initialized the local Git repository and created `.gitignore`, `docker/db/Dockerfile`, the root `compose.yaml`, and the ignored local `.env`. `git check-ignore .env` returned `.env`. Compose initially rejected line 1 because the PowerShell here-string wrapper had been saved inside the YAML. Removed the wrapper from `compose.yaml` and verified `docker compose config --quiet` exited 0.

`docker compose up --build -d --wait --wait-timeout 90 db` exited 0. The build installed the PostgreSQL 17 PostGIS package on the pgvector PostgreSQL 17 image. Compose created the `urbanmind-ai_postgres_data` volume and reported `urbanmind-ai-db-1` as healthy on `127.0.0.1:5432`. Extension activation and persistence testing are pending. The next task is the Alembic migration for `postgis` and `vector`.

### PostgreSQL extension migration

- Initialized Alembic under `backend/`, added revision `0001`, and pinned the working migration dependencies in `backend/requirements.txt`. The migration gets its connection string from `DATABASE_URL`.
- Windows Application Control blocked the compiled SQLAlchemy 2.1.10 module. Alembic 1.20.1, SQLAlchemy 2.0.59, and the pure-Python `pg8000` 1.31.8 driver imported and ran under Python 3.14.7.
- Ran `alembic -c backend/alembic.ini upgrade head` twice, both with exit 0. `current` reported `0001 (head)`. `pg_extension` returned `postgis 3.7.0` and `vector 0.8.7`. A geometry function returned `POINT(76.78 30.74)` and a vector distance query returned `5`.
- Next task is the minimal FastAPI health endpoint and a test against this database. The full foundation persistence check remains pending.

### FastAPI health endpoint

- Added `GET /health` in `backend/main.py`. It runs `SELECT 1` on PostgreSQL and returns HTTP 200 with `{"status":"ok"}` or HTTP 503 when PostgreSQL is unavailable. Pinned API and test dependencies and documented local startup in `readme.md`.
- `python -m pytest -q backend/tests` passed both cases in 2.62 seconds, with real PostgreSQL for the success case and an unused local port for the connection failure. The initial run warned about Starlette's legacy HTTP client. The final run used the pinned HTTPX2 dependency and emitted no warnings.
- Started Uvicorn temporarily on `127.0.0.1:8000`. An independent HTTP request returned `200 {"status":"ok"}`. Stopped the test server after verification.
- Next task is the minimal local Next.js page that calls the endpoint. The full foundation persistence check is still pending.

### Next.js health status page

- Created the local Next.js 16.5.1 App Router frontend with TypeScript, ESLint, and Tailwind. Added a server-rendered root page that calls FastAPI `/health` on request and displays **Connected** or **Unavailable**. The server-only `API_BASE_URL` defaults to `http://127.0.0.1:8000`.
- `npm run lint`, `npm run build`, and `tsc --noEmit` exited 0. Next.js reported `/` as server-rendered on demand.
- Verified the production build over HTTP on temporary local ports. Before FastAPI started, the page displayed **Unavailable**. With FastAPI connected to the running Docker PostgreSQL database, it displayed **Connected**. After stopping the temporary API, it displayed **Unavailable** again. Both temporary servers were stopped afterward.
- Updated the project README with local frontend startup and checks. The next step is the foundation acceptance review, including a database persistence check and a reproducible setup from the documented commands.

### Foundation acceptance review

- Added `.env.example` and documented first-run local password generation in `readme.md`. Confirmed `.env` is ignored. Saved the Google Docs Markdown export at `docs/SRS.md` and verified the connector's 869,737-byte file size and the foundation and development-log sections.
- Applied Alembic revision `0001` to a newly created isolated test database on the Compose service. Inserted one labeled test row, ran `docker compose restart db`, and waited for `db` to report healthy. The row, `0001 (head)`, PostGIS `3.7.0`, and pgvector `0.8.7` survived the restart. Both backend tests passed against the isolated database. Removed only that test database after verification.
- Copied the working source into a clean temporary directory without `.env`, dependencies, or build output. A fresh Python virtual environment installed `backend/requirements-dev.txt`, passed `pip check`, and returned `2 passed` for the backend tests. `npm ci`, lint, production build, and `tsc --noEmit` all exited 0. Running the clean-copy build with FastAPI returned HTTP 200 and **Connected** on the Next.js page.
- npm still reports peer-range warnings for the import, React, and JSX accessibility plugins bundled by `eslint-config-next`. Kept the supported ESLint `10.16.0`, pinned it explicitly, and verified that the final lockfile resolves the same package paths and versions as the clean install. Lint passed with the final pin.
- Foundation acceptance checks passed. Stop for user review before validating the Chandigarh UT boundary or implementing the H3 map.

## 2026-12-09 — Chandigarh UT boundary source audit

- Retrieved OSM level-4 administrative relation `1942809`, `IN-CH`, version `41`. Preserved the raw public ODbL snapshot and generated a labeled candidate with `scripts/prepare_chandigarh_boundary.py`. Added source, license, checksum, scope references, and the reproduction command to `docs/data_manifest.md`.
- Read-only PostGIS checks confirmed a valid WGS84 Polygon, counterclockwise exterior, 375 ring positions, and 116.424 km² geodesic area versus the published 114 km². The administrative centre and Manimajra Fort references were inside. The Panchkula reference was outside.
- Scope validation did not pass. A Ministry of Tourism sanctuary reference was 174.0 m outside, and one Table A point in the final Gazette notification was approximately 4.07 km outside the OSM polygon. The candidate remains in `data/validation`; it has not been loaded as the application boundary.
- Two small 2011 comparison layers also exclude the tourism reference and cannot settle the current administrative alignment. The official national district download reported 71.2 MB in a header-only check and was left undownloaded. Byte-for-byte reproduction of the saved OSM candidate passed.
- Next step is to obtain and compare a current licensed Chandigarh UT administrative boundary vector, then review the discrepancy before generating H3 cells or building the map.

### Government boundary follow-up

- Queried Chandigarh only from the direct NIC BharatMaps state and district layers and compared the results in PostGIS. The NIC state polygon was valid and measured 114.733 km². It overlaps the OSM candidate by 96.34% of their combined area. The approximate maximum boundary separation was 698 m. Both published Sukhna reference points also fall outside the NIC administrative polygon.
- Matched the metrics against Survey of India-derived BharAtlas extracts. The official Survey of India workbook identifies the 2025 state boundary edition, with Chandigarh harmonized in 2024. The direct NIC layer does not identify its edition or data-specific redistribution terms. Kept the government sources as comparison evidence and recorded details in the data manifest.
- Local Docker PostgreSQL was healthy and the user's existing FastAPI returned HTTP 200 with `status=ok` on port 8000. Port 3000 did not return a successful response at check time. The launch instructions remain in `readme.md`.
- Boundary comparison complete. Next decision is which geometry to use for H3 clipping and how to license its distribution. The approximately 698 m separation can affect edge cells.

### Retry of local startup and boundary review

- Confirmed Docker PostgreSQL was healthy and FastAPI returned HTTP 200 on port 8000. Started the Next.js development server on port 3000 and verified HTTP 200 with **Connected**. Left the server running for local review.
- Retried the NIC reuse check against the official policies. Confirmed the published digital-display guidance for Survey of India data. The NIC service documentation does not establish redistribution terms for its queried geometry or clipped derivatives.
- Windows Application Control blocked the Python H3 4.5.1 wheel. Used temporary `h3-js` 4.5.0 and PostGIS to verify the boundary sensitivity without altering project dependencies or writing a grid. There were 9 resolution-8 and 36 resolution-9 cell IDs present in exactly one outline. Every clipping coverage check left less than 1 m² uncovered. Full counts and method are in `docs/data_manifest.md`.

## 2026-12-09 — Chandigarh H3 pilot grid implementation

- Added Alembic revision `0002` for `geo_boundaries` and `geo_cells`, including a unique cell key and a PostGIS index on the clipped geometry. Added `scripts/load_chandigarh_grid.py`, the H3 candidate generator, and a lockfile pinned to `h3-js` 4.5.0. Pinned the raw OpenStreetMap checksum and stored source attribution and the approximate-pilot designation with the boundary.
- In an isolated database, `alembic upgrade head` applied both migrations. Two grid loads produced identical IDs and full and clipped geometries, with digest `89390b3c3cffa800ce308a2a50ef3476`. Both resolutions covered the Chandigarh centre and excluded the Panchkula reference. `alembic downgrade 0001` removed the two grid tables and preserved PostGIS and pgvector in that isolated database.
- Applied revision `0002` and loaded the project database. Resolution 8 contains 182 cells, including 67 boundary-clipped cells. Resolution 9 contains 1,129 cells, including 199 boundary-clipped cells. Both reported `0.000000 m²` uncovered and `0.000000 m²` outside at the displayed precision. PostGIS verified all stored geometries in EPSG:4326. `alembic current --check-heads` returned `0002 (head)` and the two backend health tests passed in 2.96 seconds. Python compilation and the Node syntax check also passed.
- Updated `readme.md` with the setup and grid load commands. The grid is a local, approximate, ODbL pilot layer. It carries no city observations. Next task after review is to serve the clipped cells as GeoJSON and display selectable resolution 8 and 9 layers on the 2D MapLibre map.

## 2026-12-09 — Selectable 2D Chandigarh pilot map

- Added a parameterized FastAPI endpoint for clipped H3 cells at resolutions 8 and 9, with the WGS84 outline, extent, H3 IDs, boundary-clip flags, and OSM provenance. Added a same-origin Next.js route and documented both in `docs/api_contracts.md`.
- Implemented the MapLibre GL JS 6.21.0 pilot map with OpenFreeMap Positron, visible source attribution, north-up 2D controls, explicit overview and detail selection, and a keyboard-accessible cell selector. A fallback style keeps the geographic layers usable when the basemap style cannot load. The map labels the boundary as approximate and shows geometry and source details only.
- `python -m pytest -q backend/tests` returned `5 passed`. The GeoJSON tests verified 182 overview cells, 1,129 detail cells, expected longitude/latitude bounds, distinct original IDs, and HTTP 422 and 404 responses for invalid resolution and unknown city. Frontend lint, TypeScript, and the production build exited 0.
- The first production browser run exposed a MapLibre worker URL problem under Turbopack. Added the same-origin `/maplibre-worker.mjs` module route and reran the checks. Headless Chrome verified the live basemap, map-click selection of `883d14699dfffff`, both resolution levels, list selection, mobile touch with the basemap blocked, and grid retry after a simulated HTTP 503. Inspected desktop and mobile screenshots.
- Restarted the verified local UrbanMind API process so port 8000 served the new route. On the existing Next.js server at port 3000, the map page and worker returned HTTP 200, and the same-origin detail route returned 1,129 cells. Left both project services running for review.
- After review, the next milestone is a small real-source ingestion slice, starting with Chandigarh Project Sidewalk historical labels. Validate dataset terms, coverage, timestamps, geometry, and sample completeness. Record provenance and define an idempotent load before displaying those historical observations on the map. Official boundary reuse, citizen and government workflows, and later analytics remain pending.

## 2026-12-09 — Project Sidewalk historical sample

- Added Alembic revision `0003`, a checksum-validated loader, and a read-only GeoJSON endpoint for Chandigarh Sector 28. The public CC0 sample contains 47 historical labels. The local source snapshot is Git-ignored. The data manifest records the source, fields, filter, retrieval date, and review counts.
- The load inserted 47 labels on the first run and zero on repeat. All 47 points fell within the approximate OSM pilot outline. Alembic reported `0003 (head)`.
- The map displays a toggleable historical layer, a zoom control, and source details for selected labels. The verification below used the JavaScript build.

## 2026-12-09 — Frontend JavaScript migration

- Converted the Next.js pages, map components, API routes, worker route, and Next config to JavaScript and JSX. Removed `tsconfig.json`, the stale generated `next-env.d.ts`, direct TypeScript and React/Node type dependencies, and the TypeScript ESLint preset. Updated `AGENTS.md` and `readme.md` so frontend work uses JavaScript and JSX.
- `npm.cmd run lint` and `npm.cmd run build` exited 0. npm continues to report the existing ESLint peer-range warnings. `python -m pytest -q backend/tests` returned `7 passed in 3.64s`.
- Headless Chrome against the production build verified **Connected**, the worker route, both H3 resolutions (182 and 1,129 cells), all 47 Sector 28 labels, clicking a rendered marker, viewing a disputed label's source review and imagery month, and toggling the layer off. This run used the map's fallback style with OpenFreeMap blocked. The development page, sidewalk proxy, and FastAPI health endpoint each returned HTTP 200 on their usual ports.
- The next data integration step remains a weather source sample. Review the current changes before starting it.

### Environment configuration convention

- Recorded the agreed stack of Next.js with JavaScript, FastAPI with Python, and PostgreSQL with PostGIS and pgvector. Model training stays separate.
- Added a repository rule for documenting and reporting new environment variables, using Git-ignored files for local values and safe examples for setup. Verified that Git ignores the root `.env` and `frontend/.env.local`. This decision introduced no new variables.

### SRS and repository documentation

- Updated the local SRS technology stack, architecture, references, and foundation setup for JavaScript and JSX on Next.js. Documented that Node.js runs Next.js, FastAPI remains the Python application backend, PostgreSQL uses PostGIS and pgvector, and model training runs separately.
- Aligned the README and repository instructions with the stack and environment configuration convention. Verified the active docs against the frontend source and package manifest. Earlier progress entries retain the original test commands and results.

## 2026-12-09 — Chandigarh historical weather sample

- Retrieved one public Open-Meteo ERA5-Land snapshot for the Chandigarh SRS coordinates on August 10, 2025 UTC. Saved the 1,127-byte original response and recorded its SHA-256, terms, license, timestamps, units, and limits in the data manifest. PostGIS confirmed the requested point and returned model grid centre were inside the approximate pilot outline and 4,186 m apart.
- Added Alembic revision `0004`, a checksum-validated loader, the read-only FastAPI weather endpoint, and a JavaScript dashboard panel. The panel labels the data as historical estimates for one grid cell and shows the source coordinates and attribution. The source returned null precipitation for all 24 hours, which displays as **N/A**. The fixed snapshot requires no API key or new environment variable.
- `alembic -c backend/alembic.ini upgrade head` applied `0004`. Two runs of `scripts/load_weather_sample.py` inserted 24 and then 0 hours. `alembic current --check-heads` reported `0004 (head)`.
- `python -m pytest -q backend/tests` returned `10 passed in 3.95s`. `npm.cmd run lint` and `npm.cmd run build` exited 0. Headless Chrome verified the production panel at 1,360 px and 390 px, including the two numeric ranges, all 24 hours, **N/A** precipitation, source coordinates, and continued access to the H3 grid and sidewalk data. Browser checks used the fallback basemap.
- Restarted the local FastAPI process and verified the new endpoint returned HTTP 200 with 24 records. The local development page on port 3000 returned HTTP 200 and contained the weather panel. Run and inspect commands are in the README.
- Next step after review is to validate Chandigarh air-quality station identity, coordinates, available data, and access conditions.

## 2026-12-09 — Chandigarh air-quality station audit

- Matched the Sector 25 and Sector 53 CPCC stations to OpenAQ locations `10914` and `278418`. PostGIS returned true for both station points against the approximate Chandigarh pilot outline.
- Downloaded two public OpenAQ archive objects for August 10, 2025 IST. Both returned HTTP 200 without a key. `python scripts/audit_openaq_sample.py` verified the checksums, location and sensor IDs, coordinates, units, and valid concentrations. Sector 25 sensor `12235976` returned 91 of 96 quarter-hour timestamps. Sector 53 sensor `12237008` returned 68 of 96. Both had zero duplicate timestamps. A deliberate checksum mismatch was rejected.
- The archive cadence was verified, while the measurement averaging period and provider quality flags were unavailable in the CSV. Explorer returned null license metadata for both locations, and the unauthenticated OpenAQ v3 request returned HTTP 401. Recorded the original CPCB attribution guidance and OpenAQ access terms in the data manifest.
- Verified that Git ignores both local snapshots under `data/raw/openaq/`. This milestone was a source audit. The readings were kept as local evidence pending reuse and measurement metadata confirmation. No new environment variables were needed for the archive.
- Before dashboard integration, confirm the applicable station reuse terms and instrument metadata. Then load the sample by station and sensor, preserving gaps and source timestamps.

## 2026-12-09 — Local Chandigarh PM2.5 preview

- Re-ran the station audit and matched the user's output, including source IDs, start and end times in IST and UTC, 91 and 68 readings, and 5 and 28 gaps. Reviewed the CPCB reporting protocol. The protocol describes 15-minute averages, while the archive still lacks averaging and quality metadata for the specific sensors.
- Added Alembic revision `0005`, an idempotent loader using the audited archive parser, a station-specific JSON API, and a dashboard preview. Stored 159 original concentrations by archive and source timestamp. The API exposes all 96 timestamps per station with null for missing values, which the UI renders as **N/A**.
- `alembic upgrade head` applied `0005`. Two runs of `scripts/load_pm25_sample.py` inserted 91 and 68 readings on the first run and zero on repeat. `alembic current --check-heads` reported `0005 (head)`. With the local preview enabled, `python -m pytest -q backend/tests` returned `12 passed in 3.39s`. Frontend lint and production build passed.
- Headless Chrome verified both stations at 1,360 px and 390 px, all IST slots, exact first present concentrations, missing values, and continued access to weather and the H3 map. Tests used the fallback basemap. Restarted FastAPI on loopback and verified both the live API and the development dashboard returned HTTP 200.
- Added `ENABLE_LOCAL_PM25_SAMPLE=1` to the ignored local `.env` and documented the optional setting in `.env.example` with a disabled default. Provider-specific reuse terms and instrument metadata remain open for public release. Next implementation milestone after review is the citizen-reporting foundation.

## 2026-12-09 — Current Chandigarh weather card

- Added a FastAPI current-weather endpoint and a dashboard card for the verified Chandigarh request point. The card shows temperature, humidity, wind speed, 15-minute precipitation, source, and the model's valid time in IST. The provider's grid centre is shown separately from the requested point.
- The API validates units and timestamps, refreshes the in-memory estimate on demand after 15 minutes, and marks old estimates or failed refreshes as stale. Missing values are **N/A**. The feature requires no new environment variables, API keys, or migrations.
- The live endpoint returned HTTP 200 for an estimate valid at 22:45 IST. PostGIS confirmed the requested point and returned grid centre were inside the approximate Chandigarh outline and 4,948 m apart for this response.
- `python -m pytest -q backend/tests` returned `15 passed in 3.76s`, including cache reuse, failed refreshes, unavailable data, and stale validity times. Frontend lint and production build passed. Headless Chrome at 1,360 px and 390 px verified the live values and IST timestamp, historical weather, archived PM2.5, and H3 with the fallback basemap. The development page returned HTTP 200 with the new card.
- Next after review is to validate access to a recent, timestamped Chandigarh PM2.5 feed for the named stations and define its freshness rules.

## 2026-12-09 — Current Chandigarh PM2.5 feed access check

- OpenAQ Explorer reported station activity through 21:45 IST for locations `10914` and `278418`. The station-wide timestamps did not establish PM2.5 freshness. The sensor-reading endpoint returned HTTP 401 for both locations without a key. OpenAQ's December archive listing ended December 5 for Sector 25 and was empty for Sector 53.
- The documented India API relay returned HTTP 200 for Chandigarh. Its 21:00 IST response listed Sectors 22 and 25 and described the pollutant values as AQI sub-indices. The direct data.gov.in request returned HTTP 400 without a key. Neither response established a current concentration for both audited sensors.
- Added `scripts/check_current_pm25.py` to validate the authenticated OpenAQ feed. It checks the original station and sensor IDs, CPCB provider, coordinates, concentration units, and time. It distinguishes recent, stale (at least two hours old), and unavailable data. Added a blank `OPENAQ_API_KEY` to the ignored local `.env` and the example. The user needs to supply the key in their local file.
- The CLI missing-key check returned its expected exit code 2. Four synthetic payload tests passed. The full backend suite with the local archive preview enabled returned `19 passed in 3.12s`. The authenticated live check is pending credentials, so the dashboard continues to show archived PM2.5.

## 2026-12-09 — Latest Chandigarh station PM2.5 preview

- Used the user-configured `OPENAQ_API_KEY` to authenticate the probe. OpenAQ returned 28.15 µg/m³ for Sector 25 sensor `12235976` and 72.0 µg/m³ for Sector 53 sensor `12237008`, both valid at 21:45 IST. The audited station IDs, coordinates, pollutant, units, and timestamps passed validation. Authenticated locations returned null license fields. The sensor API's one-hour expected interval describes report frequency, and the averaging period remains unavailable.
- Reused the probe validation in FastAPI and connected a separate latest-reading panel to the existing local PM2.5 preview setting. The API caches successful local reads for ten minutes, distinguishes recent, stale and unavailable per station, and keeps the last validated reading as stale after a failed refresh. The key stays server-side. No new environment variables or database migrations were required.
- The authenticated CLI and application API returned both verified readings. `python -m pytest -q backend/tests` returned `22 passed in 4.58s`. Frontend lint and build passed. Headless Chrome at 1,360 px and 390 px verified the readings, status, IST timestamps, source links, archived PM2.5, weather, and the H3 map with the fallback basemap.
- FastAPI and the dashboard served the preview on their usual loopback ports. Provider-specific reuse terms remain open for public release. Next implementation milestone after review is the citizen-reporting foundation.

## 2026-12-09 — Citizen reporting foundation

- Applied Alembic revision `0006` for reporting accounts, hashed expiring credentials, and private citizen reports. Citizens can create text reports and read their own submissions. Officials can read the review queue. A confirmed manual pin is checked against the approximate Chandigarh boundary and assigned a resolution-9 H3 ID from the pilot grid. Reports start as submitted and unverified.
- Added server-side role and ownership checks, per-account submission limits, and UUID idempotency keys. A retry returns the original report. A different payload with the same key returns HTTP 409. Added a local provisioning command that writes 24-hour bearer credentials to Git-ignored role-specific environment files. FastAPI requires no new root environment variables.
- `alembic current --check-heads` reported `0006 (head)`. `python -m pytest -q backend/tests` returned `31 passed in 4.64s`. Tests covered missing and expired credentials, role restrictions, ownership, text-only reports, confirmed and out-of-boundary pins, invalid input, rate limiting, credential reissuance, and four concurrent retries returning a single report ID.
- Restarted FastAPI on loopback, verified the reporting operations and bearer scheme in OpenAPI, checked HTTP 401 for an anonymous report request, and confirmed the API docs returned HTTP 200. PostgreSQL reported zero reports in the development table and zero leftover test schemas.
- Next after review is the citizen browser form and own-report tracking. Browser sign-in, GPS consent, private photo uploads, and official review actions remain separate slices of the reporting milestone.

## 2026-12-09 — Citizen browser reporting and tracking

- Added the `/reports` page and dashboard link. Local citizen sign-in uses the provisioned token through an HttpOnly, SameSite Strict cookie scoped to the reporting page. Server actions forward it to FastAPI, where the existing role and ownership checks still apply. The form accepts a description, optional category and IST observation time, and an optional confirmed manual pin.
- Reused the dashboard's 2D MapLibre setup for the pin picker and preserved the worker and basemap fallback. Citizens can enter coordinates if the map fails. The form keeps the draft and idempotency key on a failed submission. **My reports** lists the signed-in citizen's submissions and status, with newest-first pagination.
- `npm.cmd run lint` and `npm.cmd run build` passed. `python -m pytest -q backend/tests` returned `31 passed in 4.28s`. Headless Chrome verified the dashboard grid, denial of an official token at citizen sign-in, session cookie settings, a text-only submission, a confirmed map-pin submission, UTC conversion of an IST observation time, tracking, sign-out, and isolation between citizens at desktop and mobile widths.
- Provisioned a local citizen credential in Git-ignored `.env.report-citizen.local` and verified sign-in and sign-out at the running development URL without submitting a report. The database showed zero development reports and zero leftover reporting test schemas. No new runtime environment variables or migration were needed.
- Next after review is consent-based GPS capture, followed by private photo uploads and an official review interface.

## 2026-12-09 — JWT authentication for citizen reports

- Replaced locally issued opaque reporting tokens with HS256 JWTs using PyJWT `2.15.1`. FastAPI verifies the signature, required claims, issuer, audience, and expiry, then uses the registered token hash and current database role for authorization. Next.js accepts the JWT through the existing HttpOnly cookie. The reporting tables required no migration.
- Generated `REPORT_JWT_SECRET` in the ignored root `.env` and documented the server-only setting in `.env.example` and the README. Reissued the 24-hour JWT in `.env.report-citizen.local` for the same account. Restarted FastAPI with the new secret, verified the JWT bearer format in OpenAPI, and received HTTP 200 from `/api/me/reports` with the reissued token.
- `python -m pip check` found no broken requirements. `python -m pytest -q backend/tests` returned `33 passed in 6.31s`. Tests rejected wrong signatures, algorithms, issuers and audiences, missing and expired claims, mismatched subjects, and unregistered or opaque credentials.
- Frontend lint and build passed. Desktop and mobile Chrome checks verified JWT sign-in, cookie handling, text and map-pin submissions in the isolated test schema, own-report tracking, and sign-out. The reissued JWT also worked in the running development browser app.

## 2026-12-09 — GPS consent, private photos, and official review

- Applied `0007` for GPS incident pins and accuracy. The browser requests location only when asked. A citizen confirms the point before submission, and changing the point converts it to a manual pin. Permission denial keeps manual and text-only options available. PostGIS still validates all pins against the Chandigarh pilot boundary.
- Applied `0008` for private photos. The API accepts one JPEG or PNG (up to 4 MiB and 24 megapixels), validates the decoded image, and stores a resized, metadata-stripped JPEG with its report in one transaction. Only the report owner and officials can view it. Pinned and verified Pillow `13.0.0` and python-multipart `0.0.34`.
- Applied `0009` for audited official decisions. Officials can choose needs information, verified, or rejected with a reason. The API locks the report during the decision, rejects stale transitions, and records the actor, prior state, decision, reason, and time. Citizens see the latest verification status and reason in their tracker.
- `alembic current --check-heads` returned `0009 (head)`, `pip check` found no broken requirements, and the full backend suite returned `36 passed in 6.34s`. Frontend lint and production build passed. Isolated desktop and mobile Chrome tests covered GPS consent, denial and override, retained draft/photo on a consent error, private photo access, official review transitions, and citizen tracking. The development database retained zero test reports, photos, reviews, or temporary schemas.
- Provisioned the local official JWT in Git-ignored `.env.report-official.local` using the existing signing secret. Restarted FastAPI and Next.js. Verified the live official queue through HTTP and through browser sign-in and sign-out. No new environment settings were required.

## 2026-12-10 — Optional Cloudinary report photos

- Applied Alembic revision `0010` so new photos can use authenticated Cloudinary assets. PostgreSQL remains the default and continues to serve existing photo bytes. Cloudinary uploads use the normalized, metadata-stripped JPEG and a deterministic asset ID. FastAPI authorizes the owner or official before downloading from Cloudinary. It checks the stored checksum and returns image bytes through the existing photo route without exposing signed URLs.
- Pinned the Cloudinary Python SDK at `1.47.0`. Added `REPORT_PHOTO_STORAGE=postgres` and blank `CLOUDINARY_CLOUD_NAME`, `CLOUDINARY_API_KEY`, and `CLOUDINARY_API_SECRET` entries to the ignored local `.env` and documented them in `.env.example` and the README.
- `alembic current --check-heads` reported `0010 (head)`, `pip check` found no broken requirements, and all 37 backend tests passed in 4.91 seconds. Mocked provider tests covered recovery after an upload response was lost, asset reuse, private access and checksum failure. No Cloudinary credentials were configured, so a live provider upload remains unverified.
- Restarted FastAPI with PostgreSQL storage and verified API health, authenticated My reports and the citizen page. No cloud account, hosting service or paid resource was provisioned.

## 2026-12-10 — Official Chandigarh report map

- Added an official-only FastAPI endpoint and MapLibre view for H3 resolution-9 report counts. Counts come from the current report rows and their recorded review status. Unpinned reports and pins without a matching current grid cell have separate totals. The endpoint returns cell IDs and counts without exact report coordinates, descriptions, or reporter data.
- `python -m pytest -q backend/tests` returned `38 passed in 6.53s`. Verified citizen and anonymous access denial, counting once on a repeated submission, and moving a report from the unverified to the verified count after review. Frontend lint and the production build passed. Isolated desktop and mobile Chrome tests verified map clicks, cell selection via the list, review counts, and the citizen redirect.
- Restarted the local API and verified the authorized browser path from the official queue to the map. The development endpoint returned two mapped reports, zero unpinned reports, and zero unmatched cells at check time. No database migration or new environment setting was required.
- Rechecked the saved project `.env` for Cloudinary after the user updated their configuration. The Cloudinary name, API key, and API secret were still blank in the workspace file, so photo storage remained on PostgreSQL and no cloud upload was attempted.

## 2026-12-10 — Defect dataset preparation and evaluation configuration

- The user confirmed that Cloudinary stores uploads in their setup. Began the computer-vision milestone with an offline dataset builder and YOLOX-Tiny experiment. The web app and root `.env` required no changes.
- Verified one official RDD2022 India JPEG and its D40 pothole annotation using bounded archive reads. The parser confirmed a 720 × 720 image and one box covering `[20, 473, 368, 576]`. The source and checksum are recorded in the data manifest. Broader India coverage and a complete import remain unverified. The Project Sidewalk candidate uses image-level labels and still lacks verified boxes and training rights.
- `python -m ml.defect_dataset` exports COCO annotations and provenance for train, validation, and held-out Chandigarh test splits. It requires explicit image-use authorization, validates box bounds, and checks for shared capture groups and exact duplicate images across splits. It accepts RDD2022 India only in the training split and only for pothole-only runs.
- The pinned YOLOX experiment uses validation during training. Test evaluation is selected explicitly and reports COCO AP and per-class precision and recall at the selected confidence and 0.50 IoU. These are configured metrics. Real model scores remain unavailable.
- `python -m pytest -q backend/tests/test_defect_dataset.py` returned `7 passed in 0.65s`. All backend tests returned `45 passed in 8.28s`. `python -m compileall -q ml` and the dataset CLI help check succeeded. Tests create synthetic fixtures in temporary directories.
- `nvidia-smi` detected an RTX 4050 Laptop GPU with 6,141 MiB VRAM and driver 591.66. The API environment has Pillow. A separate CUDA PyTorch/YOLOX environment and a rights-verified checkpoint still need approval and verification. No runtime or pretrained checkpoint was installed.
- Next in the current milestone is obtaining authorized Chandigarh images with reviewed boxes and independent site groups, then approving and verifying the separate training environment. Validate the detector against the held-out split before integrating inference into official review.

## 2026-12-10 — Chandigarh annotation intake

- Added `python -m ml.import_cvat`. It pairs rectangle annotations from a local CVAT for images 1.1 XML export with CSV records for the Chandigarh capture group, split, permission and review decision. It checks image dimensions and box bounds, requires positive or negative review for every exported image, and protects existing manifests from overwrite.
- Integrated the annotation XML checksum into COCO dataset provenance. Documented collection, private storage, box review, and the Windows import command in the README. The importer uses the installed backend dependencies and requires no new environment variables.
- `python -m pytest -q backend/tests/test_defect_dataset.py backend/tests/test_import_cvat.py` returned `15 passed in 0.87s`. The synthetic workflow produced COCO with a reviewed negative and the source checksum. `python -m pytest -q backend/tests` returned `53 passed in 7.91s`.
- The workspace still has no authorized Chandigarh captures, and the public candidates checked did not establish Chandigarh coverage for a holdout. Real training and evaluation remain pending. Next, obtain a permitted batch with defects and intact surfaces from separate sites and import its reviewed XML and CSV before configuring the separate training environment.

## 2026-12-10 — Chandigarh reference photo intake

- Checked KartaView's public photo endpoint at three Chandigarh locations. Each query returned zero frames within 500 m. Found three geotagged CC BY-SA 4.0 Chandigarh reference photos on Wikimedia Commons covering two roads and one walkway. Their camera coordinates passed a point-in-polygon check against the repository boundary.
- Saved three JPEGs in the Git-ignored `data/raw/defects/chandigarh/commons-review/` folder with `sources.json` and `reviews-draft.csv`. Verified that all three local JPEGs decode, have no EXIF, match their recorded SHA-256 hashes and are Git-ignored. Retained the original hashes, authors, source links and capture dates.
- The photos are pending annotation review. No boxes, training splits, or model scores were assigned. Next, add permitted close-up defect photos from independent Chandigarh sites and complete the CVAT and CSV review so a local evaluation dataset can be built.

## 2026-12-10 — Public RDD2022 pothole benchmark

- Added `python -m ml.defect_dataset --rdd-benchmark INDIA JAPAN CZECH --output OUTPUT`. It trains on India, validates on Japan, and holds out the Czech subset. It uses D40 labels from the public annotated directories, retains archive hashes, and checks for exact duplicate images across splits.
- Prepared an isolated six-image smoke dataset from the official archive. Each split contained two images and one verified pothole box. The fixture checks exercise import and splitting. These counts are source annotations, with no model scores implied.
- Ran the focused suites with `17 passed in 0.61s` and the full backend suite with `55 passed in 6.02s`. The user approved a separate local CUDA environment. Retrieved the pinned YOLOX source and verified the Apache-licensed pretrained checkpoint against the published Open Model Zoo SHA-384.
- Completed the full COCO export under `data/ml/rdd2022-potholes-v1/`. It contains 7,704 India training images and 3,187 boxes, 10,506 Japan validation images and 2,243 boxes, and 2,829 Czech test images and 197 boxes. Two India images with ambiguous EXIF orientation were excluded and recorded. Publishing `dataset.json` last avoids a Windows rename of the completed image directory.
- The isolated Windows training environment installed PyTorch 2.10.0 and torchvision 0.25.0 with CUDA 12.8, and `pip check` passed. Windows Application Control blocked PyTorch's native `c10.dll` with WinError 4551 and Code Integrity event 3077. Ubuntu WSL2 detected the RTX 4050 Laptop GPU. Added a separate Linux CUDA training image recipe using the existing Docker Desktop runtime.
- After the import changes, `python -m pytest -q backend/tests` returned `56 passed in 7.37s`.
- The benchmark now selects its confidence cutoff by macro F1 on Japan validation images and records it for the Czech holdout. A synthetic test verifies selection and the default used when validation records no true positives. The full backend suite returned `57 passed in 7.00s`. The verified dataset manifest SHA-256 is `77747e9fd60289b2596cc0f59e9a1383f196509a94ece12eac58531e96d35339`.
- Pulled the Linux PyTorch CUDA base pinned at `sha256:b85566342b86d13a67712e9315d40cdc2dad7f8d86df1aff3831f80835edbcca`. The derived image installs requirements in a container virtual environment and passed `pip check`. PyTorch `2.10.0+cu128` executed a tensor operation on the RTX 4050. The six-image smoke run trained, saved a checkpoint and reloaded it for Czech evaluation. Its scores only exercise the pipeline.
- Completed the full one-epoch YOLOX-Tiny pilot. It trained on the 7,704 India images, selected its cutoff on the 10,506 Japan images, and evaluated the saved checkpoint on 2,829 Czech images. Japan produced macro F1 of zero across the tested confidence cutoffs, so the run retained the default 0.25. At that cutoff the Czech holdout had zero true positives, zero false positives, 197 false negatives, 0% recall and undefined precision. Czech COCO mAP and AP50 were both zero.
- Saved and verified `benchmark-results.json` and `last_epoch_ckpt.pth` under `data/ml/runs/rdd2022-pothole-pilot-v1/`. The [model card](model_cards/rdd2022-potholes-pilot.md) records provenance and evaluation. The pilot failed evaluation and remains undeployed. A subsequent training run should use Japan validation to select a checkpoint before any further Czech evaluation. Chandigarh performance remains unverified.

## 2026-12-10 — Short pothole localization diagnostic

- Prepared a fixed sample from the RDD2022 India training split using seed 42. It contains 16 images with one valid D40 box each and eight images without D40 boxes. Each selected box has a short side of at least 20 pixels after resizing to the 416-pixel model input. Both training and evaluation intentionally use these same 24 images. The sample and source IDs are in `data/ml/pothole-fit-diagnostic-v1/dataset.json`.
- Ran YOLOX-Tiny on the RTX 4050 in the existing `urbanmind-rdd-training:2.10-cu128` Docker image. The seeded pretrained initialization returned AP50 and COCO mAP of 0. After 30 epochs (180 updates at batch size 4), the best checkpoint returned AP50 of 0.103460 and COCO mAP of 0.060674. At confidence 0.25 it produced no detections. This shows limited localization on the practice images.
- Continued from the first pass's best checkpoint for 60 epochs (360 more updates). Reloaded the best continuation checkpoint with `tools/eval.py` and measured AP50 of 0.301895 and COCO mAP of 0.147771. At IoU 0.50, confidence 0.25 returned zero detections, 0.10 matched 6 of 16 boxes with 20 false positives, 0.05 matched 7 with 45 false positives, and 0.025 matched 9 with 88 false positives.
- Reproducing the fit check uses the existing `ml/yolox_exp.py` with `tools/train.py -d 1 -b 4 --fp16`, fixed size 416, seed 42, cosine scheduling, zero warm-up, and disabled mosaic, flips and HSV augmentation. The first pass uses `max_epoch 30 no_aug_epochs 30 basic_lr_per_img 0.0005`. The continuation fine-tunes from the first best checkpoint with `max_epoch 60 no_aug_epochs 0 mosaic_prob 0 basic_lr_per_img 0.00075 eval_interval 10`.
- Both training and checkpoint evaluation completed successfully. Saved the measured reports and checkpoint checksums in `data/ml/runs/pothole-fit-diagnostic-v1-continuation/diagnostic-results.json`. The model learned some localization on the training images, with low precision at the lower confidence cutoffs. The next diagnostic is to inspect the missed boxes and high-scoring false positives before committing to another full run. Japan and Czech were outside this diagnostic. No new environment settings were required.

## 2026-12-10 — Local pothole training runner

- Added `scripts/train_potholes.ps1` and documented the official RDD2022 download, fresh-checkout setup and Windows commands. `Check` tests CUDA. `Train` saves the selected checkpoint's Japan evaluation. `Test` reuses that checkpoint and confidence on Czech and checks the saved checkpoint and dataset hashes.
- The script parsed in Windows PowerShell 5.1. The CUDA check and all three script modes succeeded in an end-to-end run on the six-image benchmark sample. The smoke run selected `last_epoch_ckpt.pth` and saved Japan and Czech reports with the same 0.25 threshold. The full ten-epoch run is available for the user to start. No new environment variables are required.
- Fixed the CUDA check for Windows PowerShell 5.1, which stripped the embedded quotes from the Python argument and caused `NameError: name 'cuda' is not defined`. Reran `-Phase Check` using Windows PowerShell 5.1 with process-scoped RemoteSigned. It exited 0 and printed `2.10.0+cu128 NVIDIA GeForce RTX 4050 Laptop GPU`.

## 2026-12-10 — Spatial duplicate candidate review

- Added the official-only nearby-report comparison from the Chandigarh review queue. It returns the ten closest active, same-category reports within a provisional 20 m PostGIS geography radius, including candidates in adjacent H3 cells. The page shows distance, descriptions, timestamps and available GPS accuracy for review. It preserves submitted reports and makes no merge decisions.
- Added and applied Alembic revision `0011` for the candidate geography index. `python -m alembic -c backend/alembic.ini current --check-heads` returned `0011 (head)`. No environment variables were added.
- `python -m pytest -q -ra backend/tests --tb=short` with the local PM2.5 archive enabled returned `58 passed in 5.86s`. The new test exercised real PostGIS distance ordering across H3 cells, route authorization, and exclusion of out-of-range, rejected and different-category reports. `npm.cmd run lint` and `npm.cmd run build` passed. A production Next.js HTTP smoke test with an isolated fixture verified the queue link, comparison details and authentication redirects.
- The user's separate ten-epoch pothole training was running during implementation. Next in this milestone are semantic comparison and audited link/unlink decisions for canonical incidents, followed by evidence-based inspection priority.

## 2026-12-10 — Duplicate text evidence and audited incident decisions

- Added a versioned text similarity score and shared infrastructure terms to the official nearby-report comparison. The score compares recognized English concepts such as “pothole” and “crater.” It is omitted when either description lacks usable concepts. Pretrained embeddings and validation on labeled Chandigarh report pairs remain open.
- Officials can link eligible reports to a canonical incident or unlink an individual report from it. Each decision requires a reason and records the actor, timestamp, and incident membership change. The original submissions are retained. Version checks reject stale decisions and an idempotency key prevents duplicate audit entries on retry.
- Applied Alembic revision `0012`. Running `python -m alembic -c backend/alembic.ini current --check-heads` returned `0012 (head)`. No environment variables were added. The README documents a browser walkthrough using an isolated development database.
- `python -m pytest -q -ra backend/tests --tb=short` with the local PM2.5 archive enabled returned `60 passed in 10.38s`. The integration tests covered real PostGIS eligibility, authorization, stale decisions, replay and concurrent retries, audit history, and report preservation. `npm.cmd run lint` and `npm.cmd run build` passed. A production Next.js HTTP smoke test with isolated fixtures exercised the score, both decision forms, and refreshed history.
- The separate pothole training log reached epoch 7 of 10 during verification. The preceding Japan validation recorded zero true positives. A completed validation report and passing pothole model remain pending. The next application slice is explainable inspection priority using reviewed severity, critical-facility proximity, and unresolved duration.

## 2026-12-10 — Explainable inspection priority

- Added an official-only review form and Chandigarh priority queue. The review records severity, rationale, facility evidence status, actor, and time. The queue recalculates from current verified report membership and uses PostGIS to measure distance to a sourced facility. Individual verified reports remain eligible for later duplicate linking.
- The provisional 100-point rubric allocates 60 points for severity, 25 for verified facility proximity within 500 m, and 15 for elapsed time up to 30 days. The age starts at the earliest verified member's submission. Missing severity or facility coverage displays N/A. Facility evidence is manually reviewed because no verified facility inventory is loaded. The rubric has no field calibration yet.
- Applied revision `0013`. Running `python -m alembic -c backend/alembic.ini current --check-heads` returned `0013 (head)`. No environment variables were added.
- `python -m pytest -q -ra backend/tests --tb=short` with the local PM2.5 sample enabled returned `61 passed in 7.41s`. The PostgreSQL integration test covered role checks, missing and invalid evidence, numerical scores, idempotent retries, and current grouping after link and unlink. Frontend lint and production build passed. The production HTTP smoke test used isolated fixtures to verify the official access prompt, form submission, and refreshed queue.
- Pretrained duplicate matching remains pending. The backend environment has no Sentence Transformers, PyTorch, or ONNX Runtime, and the workspace has no labeled Chandigarh duplicate pairs. The concept-based comparison remains available.
- The separate pothole run reached epoch 8 of 10. `japan-validation.json` and an approved Chandigarh image manifest were absent. The three local reference photos are still marked for review. The [Project Sidewalk candidate](https://huggingface.co/datasets/projectsidewalk/sidewalk-validator-ai-dataset-surfaceproblem) exposes image-level correctness labels. Box annotations and training rights are still unverified.

## 2026-12-10 — Optional multilingual duplicate evidence

- Added local CPU inference for the pinned [Sentence Transformers multilingual MiniLM ONNX export](https://huggingface.co/sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2/tree/e8f8c211226b894fcb81acc59f3b34ba3efd5f42). The loader checks both artifact hashes and the official comparison displays a separate cosine score. PostGIS still supplies the bounded shortlist. Report text and vectors stay in process, and official decisions continue through the existing audited workflow.
- Added optional `REPORT_EMBEDDING_MODEL_PATH` to the README and environment files. The local value is blank pending installation approval. The app provides concept evidence when the model is absent or unavailable. No database migration was required.
- `python -m pytest -q -ra backend/tests --tb=short` with the PM2.5 sample enabled returned `62 passed in 8.12s`. The new integration test exercised official authorization, the real spatial shortlist, injected cosine evidence, and the unavailable fallback. Frontend lint and build passed. A production Next.js HTTP smoke test using isolated fixtures verified the cosine display and both audited incident actions.
- Added `scripts/evaluate_report_matching.py` to measure precision, recall, F1 and false positives at a fixed cutoff on authorized held-out pairs. Checked the command-line entry point and confusion-matrix arithmetic on synthetic outcomes. The real ONNX runtime and weights have yet to be exercised. Evaluation requires labeled duplicate and distinct Chandigarh pairs, plus an independently selected cutoff.

## 2026-12-10 — Chandigarh pothole holdout workflow

- Added `--holdout-only` to the defect dataset builder. It accepts authorized Chandigarh images marked `test`, requires reviewed positives and negatives, and writes only the COCO test split. The experiment rejects training or validation against this holdout.
- Added `-Phase Chandigarh` to the PowerShell runner. It verifies the frozen checkpoint and benchmark dataset against the saved Japan evaluation, requires at least one Japan true positive, and reuses the saved confidence. Results go in a separate folder with hashes for the selected checkpoint, holdout manifest and annotations. No environment variables were added.
- `python -m pytest -q -ra backend/tests --tb=short` with the PM2.5 archive enabled returned `63 passed in 7.66s`. The test covers test-only layout, rejection of mixed splits, and required negatives. PowerShell parsing and Python compilation passed. Running `-Phase Chandigarh -RunName rdd2022-local-v2` stopped before evaluation because `japan-validation.json` was absent.
- The local training log reached epoch 9 of 10. The most recent completed Japan evaluation in the log reported macro F1 of 0. The approved Chandigarh manifest is still missing, and the three reference photos remain annotation candidates. Real Chandigarh inference metrics, model deployment, and footpath detection remain pending.

## 2026-12-10 — Chandigarh government PDF ingestion and cited retrieval

- Verified and imported the Union Budget FY 2025–26 Notes on Demands for Grants for Chandigarh, Demand No. 53, from the official Ministry of Finance archive. Pinned the PDF SHA-256 and indexed 53 passages across all three PDF pages. Repeated imports returned the same document ID and passage layout. The raw PDF is Git-ignored. The Master Plan downloads contained website error pages and were excluded.
- Added the `/government` page and `POST /api/cities/IN-CH/government/ask`. The current extractive workflow uses PostgreSQL full-text search and returns a short relevant passage, version and publication metadata, and a link to the physical PDF page. It abstains when no indexed passage matches. It does not compute budget figures or equate estimates with spending.
- Added optional pgvector reranking with the existing local multilingual encoder. PostgreSQL vector retrieval was exercised with synthetic vectors. The real model path is blank, so the imported corpus and live queries used full-text search. No new environment variables were required. The imported PDF had a text layer on every page. Scanned PDFs still need an OCR review workflow.
- Installed the pinned project-local PyMuPDF dependency, applied Alembic `0014`, and verified `0014 (head)`. With the local PM2.5 sample enabled, `python -m pytest -q -ra backend/tests --tb=short` returned `65 passed in 10.71s`. Frontend lint and production build passed.
- Real FastAPI checks found new-bus provisions on PDF page 3 and model solar city provisions on page 2. An offshore wind question and a year filter outside the corpus returned no citations. A production Next.js form smoke test against the real index verified page links and abstention. The README records the setup and PowerShell test commands.

## 2026-12-10 — Expanded Chandigarh government PDF catalog

- Added eleven verified PDFs: three archived chapters of the original Chandigarh Master Plan 2031 (Master Plan Area, Physical Setting and Planning Concepts, and Land Use), all six parts of the Chandigarh State of Environment Report 2021 edition, its Statistical Handbook, and FY 2026–27 Union Budget Demand No. 53. The archive links point to preserved bytes from `chandigarh.gov.in`. The direct downloads still returned website error pages.
- Imported each file with `python -m scripts.import_government_pdf --source <key> --pdf data/raw/government/<key>.pdf`. The pinned source manifest records PDF links and SHA-256 digests. PostgreSQL contains 12 PDFs and 6,577 passages across 420 of 427 physical pages. Pages without usable text are available in the linked originals. No migration or new environment setting was needed.
- Added the **Indexed PDFs** list at `/government` and an optional **Search within** filter. Live FastAPI checks verified the catalog count, page 1 citations from all three Master Plan chapters, page 26 from the Environment Report part 1, and page 2 from the newer budget. A source-scoped question with no supporting text abstained.
- `python -m pytest -q -ra backend/tests --tb=short` with the local PM2.5 preview enabled returned `65 passed in 10.74s`. Frontend lint and production build passed. The README includes full-corpus restore commands. The current index uses full-text retrieval.
- Restarted the local services and confirmed the running government page returned HTTP 200 and rendered **Indexed PDFs (12)** with the source filter. The next planned milestone is exposing cited retrieval through a typed City Copilot tool.

## 2026-12-10 — City Copilot for Chandigarh government documents

- Added `/copilot` and `POST /api/copilot/query`. The LangGraph Supervisor, Urban Data and Verification nodes run one typed, read-only `search_documents` call against the same 12-PDF index as Government Documents. The workflow returns a short extract, verified PDF page links, retrieval metadata, and an investigation ID. It abstains when evidence is missing and reports index outages separately.
- Reused the government catalog for the browser source filter. Both public routes share the same retrieval function. Copilot logs execution metadata without storing questions or enabling external tracing. This slice handles independent PDF questions with extractive answers. Conversation memory, map actions, and other data tools remain pending. No migration, API key, or new environment variable was needed.
- Installed pinned LangGraph and LangSmith dependencies locally. `pip check` passed. Windows Application Control blocked a native dependency used by LangSmith's optional pytest integration. Disabled that unused pytest plugin in `pytest.ini`, and verified the actual LangGraph workflow runs under the existing policy.
- With the local PM2.5 preview enabled, `python -m pytest -q -ra backend/tests --tb=short` returned `66 passed in 10.44s`. Frontend lint and production build passed. Live API checks cited Master Plan page 1 (including the area measurement), budget page 3, and Environment Report part 1 page 26. A production form smoke test confirmed the Master Plan citation and abstention against the real PostgreSQL index.
- The README includes PowerShell startup and test commands. The next Copilot slice can add validated map tools and explicit follow-up context.

## 2026-12-10 — Copilot startup recovery and ten-epoch pothole results

- The pasted FastAPI launch stopped because its PowerShell process lacked `DATABASE_URL`. Port 8000 still served the previous API, whose OpenAPI schema omitted the Copilot route. Added `scripts/start_local_api.ps1` to load the existing Git-ignored settings for the API process and simplified the README startup commands.
- Restarted the existing local FastAPI and Next.js services. The new OpenAPI schema exposes `POST /api/copilot/query`. The live API cited Master Plan page 1 and returned approximately 114 sq km; the offshore wind question abstained. The running `/copilot` page returned HTTP 200.
- The separate ten-epoch `rdd2022-local-v2` run completed and produced `japan-validation.json`. Verified the saved checkpoint and prepared dataset SHA-256 against that report. At confidence 0.25 it had 0 true positives, 5 false positives and 2,243 false negatives. Japan F1 was 0, COCO mAP was 0.00001044 and AP50 was 0.00004278. This checkpoint remains a benchmark artifact. The Czech test report and approved Chandigarh holdout manifest were absent.

## 2026-12-10 — Copilot typo correction and cited Chandigarh overview

- Reproduced the screenshot failure with `hii` followed by `tell me about chandigrah`. Added leading greeting removal and conservative single-edit correction for a bounded civic vocabulary. Ambiguous spellings retain their original text.
- General Chandigarh requests now run up to three verified, source-scoped searches and render **Location**, **Planning and area**, and **Environment and mobility** with individual PDF links. Existing specific questions still use one search. The selected document and year remain enforced. No migration or environment changes were required.
- With the local PM2.5 fixture enabled, `python -m pytest -q -ra backend/tests --tb=short` returned `66 passed in 11.68s`. Frontend lint and production build passed. Against the real corpus, the screenshot input and correctly spelled overview cited the Physical Setting and Master Plan Area chapters (page 1 each) and the Environment Report (page 4). A misspelled bus budget question cited page 3. An unsupported offshore wind question still abstained.
- Restarted both local services and submitted the exact screenshot text through the running `/copilot` form. Verified all three rendered headings, the area measurement, and all three PDF links. Additional conversational phrasing and map tools remain separate Copilot enhancements.

## 2026-12-10 — Government PDF administration

- Added a dedicated `admin` role and `/government/admin` page. Administrators can upload reviewed text-searchable government PDFs up to 4 MiB, withdraw an entire source from the public document list and both RAG routes, or restore it. Upload requires provenance fields and a confirmed official PDF link. The administrator verifies that the uploaded bytes match the cited source.
- Reused the CLI importer’s extraction and versioned index functions. Browser uploads use full-text search and store a private PDF snapshot and checksum. Indexing, withdrawal, and restoration record actor and time. Repeated submissions preserve earlier versions and avoid duplicate audit events for unchanged operations.
- Applied Alembic `0015` and verified `0015 (head)`. Issued a 24-hour local admin credential into Git-ignored `.env.report-admin.local` using the existing JWT key. No new environment variables were added.
- The full backend suite returned `66 passed in 13.28s` with the PM2.5 sample enabled. Isolated PostgreSQL tests exercised role rejection, upload and citation, invalid input, replays, withdrawal, restoration, and audit rows. Frontend lint and production build passed. Restarted both services and verified the live admin sign-in and management controls, anonymous API rejection, and the public Copilot overview.

## 2026-12-10 — Hybrid City Copilot, first slice

- Kept a single `/copilot` page and `POST /api/copilot/query`. The LangGraph Supervisor produces a typed routing decision for general knowledge, government PDFs, city data, geospatial questions, hybrid questions or clarification. General questions bypass the PDF index. City data, geospatial and hybrid routes report their current lack of connected tools.
- Added a server-only Gemini REST adapter with validated structured responses, a request timeout and no automatic retries. Added `LLM_PROVIDER`, `LLM_MODEL` and `GEMINI_API_KEY` to the environment template, the local API launcher and setup instructions. The key is blank in the local Git-ignored environment. No Gemini call was made.
- PDF generation receives checked public excerpts under numbered IDs. The backend attaches citations from retrieval and rejects unknown IDs, suspect instruction text and unsupported numeric quantities. This guard does not independently prove semantic entailment. Model errors or rejected summaries keep the verified PDF excerpts available. No PDFs were re-imported and no database migration was needed.
- `python -m pytest -q -ra backend/tests --tb=short` with the PM2.5 preview returned `68 passed in 9.68s`. Simulated Gemini tests covered general answers without retrieval, synthesized answers with page citations, bad IDs, changed quantities, model outage and rate limiting, instruction-like PDF text, and private-data requests. Frontend lint and production build passed.
- Real-index checks verified Master Plan page 1, budget page 3, no evidence for an unsupported budget question, missing-key behavior and classification of weather, air quality and incident questions. The running production form showed the missing-model notice for a general question and retained the cited Master Plan answer and Chandigarh overview.
- Stopped at the requested first-slice boundary. Live Gemini verification needs an authorized key. Actual ONNX embedding setup, vector backfill and hybrid retrieval evaluation, city tools, conversation context and controlled map actions remain subsequent work.

## 2026-12-10 — Gemini model-name validation fix

- The running backend logged `model_status=unconfigured` even though the launcher loaded a key. Its validator rejected the dot in the configured `gemini-3.5-flash-lite` model ID. Updated validation to accept dots within a safe model ID and added a regression check for the configured ID and invalid path/query forms.
- Verified that the saved configuration now constructs the Gemini adapter without sending a provider request. The backend suite returned `68 passed in 15.51s`. Restarted the identified API already occupying port 8000. Database health passed, the Copilot route was registered, and the frontend returned HTTP 200. Live generation remains to be verified with a replacement key.

## 2026-12-10 — Reactive Agentic City Copilot

- The user confirmed live Gemini generation before this slice. Added bounded Supervisor, Geospatial, Urban Data and Verification execution to the existing Copilot route. The shared weather and OpenAQ readers return provenance and freshness. The read-only PostGIS tools inspect a selected resolution-8 or resolution-9 cell, discover its neighbours, and scope official incident counts to those cells. Official users can also read the existing priority queue. Citizens can read their own report status.
- Added a map and cell follow-ups to the Copilot browser flow. A follow-up carries the public cell reference from the previous result. The API verifies the reference against PostGIS and only emits cell selection and highlight commands. Hybrid requests can retrieve PDF citations and city evidence independently and show partial results during outages. Reporting access is checked server-side and report data stays out of hosted model inputs.
- Ran `python -m pytest -q -ra backend/tests --tb=short` against the existing PostGIS database with the local PM2.5 preview enabled. Result `70 passed in 707.46s`. The new tests cover real PostGIS neighbour actions and official aggregation in an isolated schema, role restrictions and expired tokens, weather estimate freshness, missing station data, unsupported requests, and partial hybrid results. Frontend `npm.cmd run lint` and `npm.cmd run build` passed.
- Browser smoke test against the built Next.js frontend and FastAPI confirmed a real cell summary, a four-neighbour follow-up with visible highlights, a PDF page 3 bus-budget citation in a hybrid question, anonymous official-tool restriction, and recent OpenAQ readings for both configured stations. Open-Meteo was temporarily unavailable during the hybrid smoke test and the PDF citation remained available. A later direct Copilot API query returned `answered` with `evidence_found` and weather freshness `current`. Automated tests also exercised stale and missing source responses.
- No migrations, dependencies or environment variables were added. Remaining dependencies for the broader agent roadmap include the validated facility inventory, evaluated document embeddings and vector backfill, the forecasting model, proactive alerts, and the maintenance workflow. The reactive Copilot's follow-up context supports the current browser interaction and does not persist conversation history.

## 2026-12-11 — Local ONNX embeddings and hybrid document retrieval

- Installed the existing pinned ONNX CPU requirements. Both MiniLM artifacts matched their pinned SHA-256 digests. CPU inference returned two normalized 384-dimensional vectors on Python 3.14.7. `pip check` reported no broken requirements. Set the existing `REPORT_EMBEDDING_MODEL_PATH` in the ignored local configuration.
- Started the existing Docker database with its persistent volume. `python -m scripts.backfill_government_embeddings --batch-size 16` embedded 6,577 public passages with zero failures and zero remaining. One-batch replay wrote zero rows. The backfill preserves passage identity and takes only missing or incompatible vectors from non-withdrawn sources.
- Added distinct-page lexical and vector ranking and issuer, version and publication-date filters. Production answers use lexical candidates with optional vector reranking. Semantic-only candidates are available to the evaluator and keep the answer in abstention until evidence corroborates them.
- `python -m scripts.evaluate_government_retrieval` ran seven reviewed source-scoped examples. Both modes had recall@5 1.00, precision@5 0.20, correct page@1 1.00 and correct abstention 1.00. Median retrieval was 11.6 ms lexical and 19.6 ms hybrid. This small regression set does not establish an improvement or validate multilingual or cross-document recall.

## 2026-12-11 — Persistent Copilot conversation context

- Applied migration `0016`. Copilot can now persist up to 12 turns in the existing database with account ownership or a hashed anonymous session capability. History expires after seven days and supports owner-only deletion. Concurrent saves use revision checks. Reporting answers and citation excerpt text are excluded from retained history.
- Copilot reloads prior context for PM2.5, cell and document-source follow-ups. It retrieves the referenced government evidence again through the existing index. The browser keeps its conversation and session identifiers in path-scoped HTTP-only cookies.
- With the local PM2.5 preview enabled, the full backend suite returned `71 passed in 17.05s`. Frontend lint and build passed. The new integration test verified account isolation, anonymous session isolation, deletion, query redaction and PM2.5 follow-up planning.

## 2026-12-11 — Bounded planning, geospatial tools and verification

- The same Supervisor, Geospatial, Urban Data and Verification nodes now combine additional read-only tools. Added one bounded document refinement for selected synonyms, exact H3 filters, optional official incident radius, review and maintenance status filters, and submission timestamp bounds. Added the remaining map command types with allowlisted pilot layers and filters. Viewport bounds are derived in the browser from loaded cell geometry.
- Applied migration `0017` for hashed facility snapshots, sourced categories, and indexed PostGIS geography. The importer checks source time, scope, feature IDs and pilot boundary coverage. An isolated PostGIS test verified a known facility at 0 m and all four added map actions. The primary OpenStreetMap query service rejected the request and the independent service returned HTML rather than a facility snapshot. The development database contains zero facility snapshots. Nearby results remain unavailable for real requests until a valid snapshot is imported. [OSM attribution and ODbL](https://www.openstreetmap.org/copyright)

## 2026-12-11 — PM2.5 readiness and external forecast fallback

- Added `python -m scripts.train_pm25_forecast` for hourly readiness and optional chronological XGBoost evaluation against persistence. Evaluation checks horizon gaps, separate test data, error metrics, high-concentration samples and residual interval coverage. Ran the check against the real archived data. Sector 25 had 23 qualifying hours and Sector 53 had 17. Both returned zero complete training examples and `insufficient_history`. No XGBoost model was trained or deployed.
- Verified the actual CAMS Global response through Open-Meteo for a six-hour target. Copilot and the home page label it as a coarse external prediction, preserve target/retrieval times and units, and leave provider issue time and uncertainty unavailable. This fallback uses the existing local PM2.5 preview setting. [Open-Meteo Air Quality API](https://open-meteo.com/en/docs/air-quality-api)

## 2026-12-11 — APScheduler and early warnings

- Installed pinned APScheduler and added a dedicated worker with a PostgreSQL advisory lock. Added deterministic station and verified-report candidate screening, shared LangGraph verification, cooldown, duplicate prevention, expiry, recovery and official retraction. Station signals are public. Report-activity signals require official access. The Early Warning Center and official maintenance page link into the existing Copilot for investigation.
- Ran the worker once against real sources. The database stored two station observations and had zero active or historical warnings. Isolated PostGIS cases exercised insufficient sample handling, zero variance, stale observations, repeated runs, cooldown, recovery, official-only warnings and alert-to-Copilot access. No live warnings were manufactured. The worker runs only when launched as a dedicated process.

## 2026-12-11 — Maintenance scenarios, drafts and verified feedback

- Applied migration `0019` and added official-only immutable what-if snapshots, deterministic draft generation, human-approved internal assignment, versioned status updates, field-note evidence, reviewed closure and reopening, and an audit history. Copilot can run a read-only hypothetical or draft. It cannot approve, assign, or close tasks. Official Maintenance provides forms for simulation, approval, evidence and status transitions.
- The live unresolved H3 counts and inspection priority exclude closed canonical incidents and include them again upon reopening. Original report status and original submission counts remain available. The isolated maintenance test verifies hypothetical isolation, role restrictions, required human and field evidence, stale version rejection, audited closure, and reopening.

## 2026-12-11 — Agentic integration verification

- Applied migrations through `0021 (head)`. The final full backend run reported `75 passed in 34.85s`. Three additional planner checks passed for natural-language scenario counts and out-of-range counts. Frontend lint and production build passed. `pip check` reported no broken requirements and `git diff --check` reported no whitespace errors.
- With real local ONNX vectors, `python -m scripts.evaluate_copilot_investigation` found and corrected an unscoped Master Plan citation mismatch. After scoping area intent to the Master Plan Area chapter, direct retrieval met 1 of 3 checks and Copilot met all 3. Copilot cited the correct page 1, retrieved both page 1 and budget page 3 for the two-document question, and abstained on offshore wind. Observed Copilot latencies were 36.1, 71.3 and 55.6 ms. This narrow check exercises real routing and citations and leaves broader groundedness evaluation open.
- The production browser preview retained conversation history after reload and recovered the prior H3 cell for a four-neighbour follow-up. A real map filter reduced the overview list from 182 to 67 clipped cells. A live hybrid query linked budget page 3. The home page rendered a real attributed CAMS fallback forecast. Early Warnings rendered the no-active-warning state and the maintenance page required official sign-in.
- The road-damage tool returns unavailable for official assessment requests until an accepted model exists. A real facility snapshot, sufficient archive for custom PM2.5 evaluation, labeled duplicate holdouts, and broader multilingual retrieval and answer evaluation remain open. No new environment variables were introduced.

## 2026-12-11 — Real Chandigarh facility inventory

- Retrieved 343 tagged features from the documented VK Maps Overpass instance for Chandigarh relation 1942809. Snapshot SHA-256 `6623825be622950801f6d90b1967a936019adba9aeab4697c6a634adcf98f0df`. The existing importer accepted 342 feature points inside the stored pilot boundary. The resulting inventory contains 77 hospital, 89 clinic, and 176 school features. These are mapped objects and may include multiple representations of one site.
- Verified live nearby school results through the chat with a 2 km radius. Nearby searches link feature evidence to OpenStreetMap and give distance from the representative point in the selected cell. [Overpass catalogue](https://wiki.openstreetmap.org/wiki/Overpass_API)

## 2026-12-11 — Historical PM2.5 and XGBoost

- Collected 493 validated daily files for the two audited sensors from August 2025 through May 2026. Observed 103 missing files, 11 invalid files, and one empty file. PostgreSQL now contains 36,683 accepted readings. The public sample endpoint remains day-scoped so the preview does not load the training corpus.
- Added gap-aware trailing-window features with measured coverage, required station lags, and chronological embargoes. The first direct candidates failed persistence on the earlier December holdout. On the later untouched windows residual models achieved MAE 16.88 vs. 18.06 for Sector 25 and 9.09 vs. 9.84 for Sector 53. Sector 25 had two high-pollution examples with MAE 635.72 and Sector 53 had none. The research reports and artifacts are local and CAMS remains the serving path. [Model card](model_cards/pm25-six-hour.md)

## 2026-12-11 — Multilingual evidence and proactive investigations

- Added controlled Hindi retrieval expansion for documented Chandigarh topics and Hindi and Punjabi concept evidence for review. The existing ONNX pair comparison stays local. Authorized multilingual duplicate holdouts are still needed to measure a merge threshold.
- Expanded the real-PDF retrieval evaluation to 10 prompts, including Hindi. Keyword and hybrid each measured recall@5 1.00, precision@5 0.20, correct page@1 1.00 and correct abstention 1.00. Median retrieval was 8.0 ms keyword and 13.9 ms hybrid. The small scored set showed no ranking improvement.
- Added baseline mean and dispersion to screening evidence and reused the same graph to attach available weather context before publishing particulate anomaly signals. The real one-shot worker reported two stored monitoring observations and zero active alerts. Test fixtures cover the positive and recovery paths independently of live data.

## 2026-12-11 — Conversational City Copilot

- Replaced the question-and-answer form with a single scrolling chat, expanding composer, persistent thread sidebar, automatic titles, rename/delete controls, Copy, latest-answer regeneration, Markdown and math, compact streamed stage updates, and a collapsible map panel. Answer text streams after verification. Existing PDF citations, alert drafts, selected cells, and role enforcement use the same endpoints and graph. Restricted turns remain redacted in saved history.
- Applied additive migration `0022`. Browser smoke checks verified Enter and Shift+Enter, live facility results, source citations after reload, regeneration, rename, New Chat, and a 390-pixel layout without horizontal overflow. A standalone check rendered Markdown headings, lists, tables, formulas, and code. The backend test suite reported `76 passed in 12.95s`. Frontend lint and production build passed. No new environment variables were introduced.
- The previous equally weighted 49-requirement checklist now has 19 complete and 30 partial requirements, equivalent to 69.4%. [Scoring and pending work](CURRENT_TASK.md)

## 2026-12-11 — Chandigarh investigations and published evidence

- Routed UrbanMind project questions to a local capabilities profile. Added bounded investigations for environmental problems, footpath accessibility, infrastructure priorities, combined city conditions, and a comparison of 2025–26 and 2026–27 transport provisions. The four existing agents use checksum- and page-verified official PDFs, real station and weather sources, Project Sidewalk, and the mapped facility inventory. Archived PM2.5 is labeled separately when live readings are unavailable. Investigation follow-ups can recover the prior topic and present evidence-linked options.
- Expanded government retrieval for reviewed Punjabi terms and English bus procurement paraphrases. `python -m scripts.evaluate_government_retrieval` measured correct page@1, recall@5, and correct abstention of 1.00 in both modes on 15 reviewed questions. Precision@5 was 0.20 in both modes. Median retrieval was 12.2 ms keyword-only and 17.3 ms hybrid. The benchmark showed no ranking gain. `python -m scripts.evaluate_copilot_investigation` passed all 11 Copilot checks, including combined Chandigarh topics, fresh-source unavailability, cross-document comparison, and a Punjabi question.
- Preserved the continuous chat and added a per-answer map replay action. Frontend lint and the production build passed. Browser checks verified a cited footpath answer with 47 historical labels, a PDF page 13 link, persistence after reload, and reopening the map for that answer.

## 2026-12-11 — Forecast, monitoring and maintenance follow-through

- `python -m scripts.collect_pm25_archive --from 2026-10-15 --through 2026-11-30` added 5,185 validated observations from 69 files. The archive increased from 36,683 to 41,868 accepted readings. Thirteen files were missing and 12 failed validation. `python -m scripts.evaluate_frozen_pm25` checked the frozen residual models on the independent autumn holdout. An exploratory absolute-error residual model improved Sector 53 overall MAE to 14.63 µg/m³ versus 19.34 for persistence, with interval coverage of 83.1%. High-pollution evidence was limited to five episodes across both stations, with large subgroup errors. The CAMS fallback remains active. [PM2.5 model card](model_cards/pm25-six-hour.md)
- Alert handoffs attach the recorded recommendation and a later fresh reading when the same station can provide one. A live `python -m backend.monitoring_worker --once` found zero fresh station readings, zero qualifying report scopes, and published zero warnings. Local database tests exercise the station follow-up, stale and wrong-station rejection, recovery, and official access paths.
- The Copilot maintenance simulation now uses the existing immutable snapshot store. It returns an official-owned scenario ID, timestamp, selected incident IDs, hypothetical counts, and affected H3 cells. The scenario retrieval endpoint is owner-scoped. A dedicated hypothetical map layer remains open.
- The duplicate evaluator now supports separate authorized calibration and holdout JSONL files. It checks that pair IDs, incident or capture groups, and normalized descriptions are disjoint. No reviewed multilingual labels were available for calibration. The current review-only threshold behavior continues.
- Revised score is 21 complete and 28 partial, or 71.4% on the same 49-requirement checklist. No new environment settings or database migrations were introduced. [Scoring and pending work](CURRENT_TASK.md)
- Final verification after restoring the existing Docker database returned `77 passed in 23.81s` from `python -m pytest -q -ra backend/tests --tb=short`.

## 2026-12-11 — Hypothetical repair map

- Added a separate resolution-9 scenario view in Copilot and Official Maintenance. It shades only affected cells from the saved snapshot and shows the baseline, assumed repairs, remaining incidents, and snapshot time. Officials can reopen their saved snapshots through the existing owner-scoped endpoint. The scenario uses a dedicated MapLibre source and leaves the live map state and incident counts unchanged.
- Frontend lint and the production build passed. `python -m pytest -q -ra backend/tests/test_agent_operations.py --tb=short` returned `4 passed in 3.27s`. A browser check on the real Chandigarh grid confirmed the purple overlay, automatic camera fit, and selected-cell details with a labeled, temporary scenario fixture. The fixture did not write to the database and was removed after the check.
- Section 33 advances the checklist to **22 complete and 27 partial, or 72.4%**. No migration or environment setting was added. The next independent milestone is citizen maintenance feedback. [Checklist](CURRENT_TASK.md)

## 2026-12-11 — Citizen maintenance feedback

- My Reports shows the linked maintenance task status and the latest feedback disposition. The report owner can send one written observation per closure. Repeating the same submission returns the existing feedback ID. Officials can compare the observation with the original report and incident history, record a review, or reopen a still-present issue with reviewed evidence or field notes. The review and reopening are saved in one transaction, and H3 unresolved counts follow the resulting task state.
- Applied additive migration `0023 (head)` to the existing local database. `python -m pytest -q -ra backend/tests --tb=short` returned `77 passed in 25.00s`. The isolated lifecycle test covers owner and official access, closure version guards, duplicate submissions, reviewed evidence for reopening, restored H3 counts, and feedback after a later closure. Frontend lint and the production build passed. No live citizen feedback was created during tests.
- Section 36 advances the checklist to **23 complete and 26 partial, or 73.5%**. This feedback workflow accepts written observations and field evidence. The next independent milestone is improving the monitoring and alert review workflow. [Checklist](CURRENT_TASK.md)

## 2026-12-11 — Proactive monitoring and official alert review

- Added the official Active and History views for station and report warnings. Officials can acknowledge an active warning or retract it with an audited reason. The queue displays the last recorded expiry, station, and report checks with failure or stale status. The scheduler runs these checks independently so a station failure cannot skip report screening.
- Copilot now resolves the stored cell and category for an authorized report alert, opens the relevant H3 cells, and compares current verified unresolved incident counts with the original warning evidence. Station investigations retain the later same-station observation check. Public users cannot resolve official report warnings or access review records.
- Applied additive migration `0024`. The configured `python -m backend.monitoring_worker --once` checked two stations, stored one fresh observation, and found zero comparable station baselines and zero qualifying report scopes. Weather was unavailable and no warnings were published. No test alerts were written into the live dataset.
- `python -m pytest -q -ra backend/tests --tb=short` returned `78 passed in 21.62s`. Tests cover role separation, acknowledgement, retraction history, authoritative Copilot scope, expiry, and isolated monitoring failure. Frontend lint and the production build passed. A sustained run with reviewed real events remains necessary to measure alert reliability.
- Section 30 advances the checklist to **24 complete and 25 partial, or 74.5%**. [Checklist](CURRENT_TASK.md)

## 2026-12-11 — Verified report events and alert investigations

- Official verification creates a durable event on the existing review record. The 15-minute worker claims up to 100 pending reviews per run and groups them by H3 cell, category and UTC day. Reviews from today and yesterday can trigger the existing canonical-incident screen and Copilot investigation. Older reviews are acknowledged without publishing stale warnings. The daily screening pass remains active.
- The worker commits the event receipts and warning together. A failed group remains eligible for retry while other groups can finish. Official alert review displays the latest event check. Receipts reference the same-day warning and its investigation when one exists.
- Applied migration 0025 locally. A direct run of `process_report_events` on the pilot returned zero processed, failed, stale and published. The backend suite passed all 78 tests. The isolated workflow test interrupts delivery after warning insertion, retries 12 events into one warning, checks official-only Copilot access and replays a receipt after retraction. Frontend lint and production build passed.
- Section 26 brings the checklist to **25 complete and 24 partial, or 75.5%**. Next monitoring milestone is to evaluate detection latency and false alerts against reviewed real events as they become available. [Checklist](CURRENT_TASK.md)

## 2026-12-11 — Five official Copilot incident investigation tasks

1. Officials can ask for verified, unverified, rejected or needs-information incident counts. Conflicting review statuses prompt clarification.
2. Closed and unresolved searches use the linked maintenance task state. An incident without a closed task counts as unresolved.
3. Submission windows support today and yesterday in Chandigarh local time, plus rolling hours, days and weeks. Returned evidence shows the actual time bounds.
4. Radius searches accept metres and kilometres from the selected pilot cell. Queries outside the supported 100–3,000 metre range prompt clarification.
5. Citywide hotspot queries rank up to five verified H3 cells, show distinct groups and separate submission counts, and return map selection, highlights and bounds. Private results stay out of saved chat answers and maps.

The read-only pilot hotspot query returned zero qualifying cells. Tests used a disposable PostGIS schema for positive cases involving duplicate-linked submissions, scope filters, map actions, private history and official access. Frontend lint and the production build passed. The score remains **25 complete and 24 partial, or 75.5%**. Sections 17 and 18 still need inspection priority within filtered results and reviewed real hotspot evidence. The next implementable task is filtering and ranking the matching groups by available inspection priority. [Checklist](CURRENT_TASK.md)

Verification commands: `python -m pytest -q -ra backend/tests --tb=short` returned `80 passed in 22.79s`. Both `npm.cmd run lint` and `npm.cmd run build` exited successfully.

## 2026-12-11 — Copilot investigation and digital twin integration

- Applied migration `0026` for execution audit records independent of chat history. Stored tool outcomes, timing, actor or session digest, and evidence references. The graph tracks completed steps, retries and tool calls. Explicit conversational references can resolve across intervening public turns in the same chat.
- Completed filtered inspection-priority ranking using the canonical incident rubric. Official hotspot investigations compare distinct groups and show available scores. Report tracking and the official report map open Copilot with the selected H3 cell. Pollution complaint questions combine station PM2.5 and weather with an archive fallback and state the limits of site-specific verification.
- Connected the existing facility inventory, station warnings, coarse CAMS forecast and official inspection-priority overlay to the digital twin. Active report alerts expose a current unresolved count alongside the recorded anomaly. Closure and citizen-feedback reopening update the count, and official alert and map pages refresh while visible. Historical alert evidence and hypothetical scenario snapshots retain their recorded values.
- Added Hindi and Punjabi retrieval cases and infrastructure vocabulary. The 19-case public PDF check reached 100% correct top pages and abstentions for both lexical and hybrid retrieval. Hybrid showed equal retrieval quality on this set. Authorized labeled incident pairs are still needed for duplicate calibration.
- Imported 11,723 validated OpenAQ readings for a total of 53,591. The June–October evaluation exposed weaker performance than persistence at Sector 25. The new windows contained no high-pollution targets. The model card records the holdout results, and CAMS continues to serve forecasts. [PM2.5 model card](model_cards/pm25-six-hour.md)
- The checklist advances to **31 complete and 18 partial, or 81.6%**. Remaining validation includes reviewed hotspot and anomaly events, broader hosted-model and multilingual grounding, and browser coverage. [Checklist](CURRENT_TASK.md)
- `python -m pytest -q -ra backend/tests --tb=short` returned `80 passed in 30.99s`. This includes isolated role checks, report closure and reopening, concurrent maintenance transitions, priority filters, follow-ups and pollution complaint routing. Frontend lint and the production build passed. `python -m scripts.evaluate_copilot_investigation` passed 12 of 12 cases with a 60.4 ms median and zero hosted-model calls. The live-data map endpoint checks returned 342 facilities and two stations.

## 2026-12-11 — Authorized report handoff and map synchronization

- Citizen and official report views can attach a report to Copilot. FastAPI resolves the report and its verified map cell using the current account's authorization. The answer includes submitted category, current review, linked maintenance and feedback status. Descriptions, exact coordinates, and report photos stay in reporting. The report response and its map selection are redacted from saved chat turns.
- Station warning investigations open the station observation layer. Completed hypothetical scenarios open their isolated repair overlay automatically. The Copilot browser proxy rejects opaque and foreign origins with a controlled response.
- Single financial-year references in document questions now scope retrieval. A conflicting explicit filter prompts clarification. The hosted Gemini adapter requests the user's language for general answers. A live hosted-model run is still pending. Re-running the 19 public PDF cases returned equal top-page correctness and abstention for keyword and hybrid retrieval. Median latency was 12.1 ms for keyword and 22.0 ms for hybrid.
- The full backend suite passed 81 tests. Frontend lint and the production build passed. Browser checks verified that an anonymous report attachment discloses no report or map result, its saved turn is redacted after reload, and the station overlay shows two actual stored observations. Owner and official report access were checked against isolated PostGIS records. Section 42 advances coverage to **32 complete and 17 partial, or 82.7%**. [Checklist](CURRENT_TASK.md)

## 2026-12-11 — Mixed-intent planning and live verification

- The Supervisor can compose independent requests into one investigation. Each tool gets its own validated time, category, review and geographic scope. A rejected subrequest leaves valid evidence in the response and adds a reason. Distinct requests can reuse the same tool with different filters. Existing role checks, bounded tool calls and alert authority remain in effect.
- Hybrid retrieval can admit a near match when the vector and most distinct query terms corroborate the same passage. Exact lexical results take precedence. The fallback skips financial, quantitative and negated questions. The 19 public PDF examples retained equal keyword and hybrid top-page correctness and abstention. The isolated regression covers corroborated retrieval and financial abstention.
- A stored station anomaly can be investigated again when its initial evidence check fails. The regression verifies one publication after retry and checks cooldown and recovery.
- Two live free-tier Gemini checks passed. The public educational answer returned Hindi without PDF retrieval, and the Chandigarh bus-budget synthesis passed grounding with a page 3 citation. Broader live acceptance and multilingual PDF answer validation remain open.
- The final backend suite passed 81 tests in 31.62 seconds. The pilot-data Copilot evaluation passed 12 of 12 cases. Sections 11 and 12 bring the checklist to **34 complete and 15 partial, or 84.7%**. Reviewed real anomaly and hotspot labels, duplicate pairs, and high-pollution forecast validation remain data dependencies. [Checklist](CURRENT_TASK.md)

## 2026-12-11 — Multilingual grounding and graceful failures

- Copilot can request Hindi and Punjabi translations of verified PDF claims and keeps the grounded English claim alongside them. The verifier checks script, digits, negation, and citation linkage. When translation validation fails, the cited English answer remains available. Plain multilingual references to the environment report or master plan can resolve mapped topics outside the original curated questions. Mixed public investigations can synthesize document portions independently of tool evidence.
- Live free-tier Gemini answered the three required general questions without PDF searches, including a successful direct retry for the digital-twin question after the original request was unavailable. Live Hindi PDF synthesis retained its page 3 citation. The Punjabi question retained page 3 and fell back to grounded English after the provider returned Hindi. Sections 7, 8 and 38 remain partial.
- Station polling isolates weather and forecast outages and records stale or unavailable inputs. An exception during station investigation preserves the stored observation for a later retry. A separate regression verifies that a timed-out weather tool leaves verified station evidence in the Copilot response.
- Sections 40 and 43 advance the checklist to **36 complete and 13 partial, or 86.7%**. Reviewed hotspot and anomaly events, labeled duplicate pairs and independent high-pollution forecast validation remain data dependencies. [Checklist](CURRENT_TASK.md)
- `python -m pytest -q -ra backend/tests --tb=short` passed 82 tests in 27.96 seconds. The pilot-data Copilot evaluation passed 12 of 12. The 19-case retrieval evaluation found all 13 answerable questions at the correct top page and abstained on all six unsupported questions with both methods. Median retrieval was 9.8 ms for keyword and 16.7 ms for hybrid.

## 2026-12-11 — Verified tool, hotspot and forecast acceptance

- Completed sections 18, 20 and 21. Copilot verifies typed city tool inputs and applies the existing access controls. Neighbourhood hotspot checks exercise date and category filtering, linked incident counts, inspection ranks and restricted map results. The priority tool exposes the provisional severity, reviewed facility proximity and unresolved time components. Missing evidence leaves the affected component and total unavailable.
- Completed sections 25 and 38. CAMS forecasts carry structured model, target, source, units and availability metadata. Station investigations keep CAMS prediction context alongside observed evidence. City evidence rejects invalid source links, and station evidence checks units and invalid observation timestamps or values before rendering. CAMS remains the serving forecast and custom models stay offline.
- Completed sections 51 and 52. `python -m pytest -q -ra backend/tests --tb=short` passed 83 tests in 27.88 seconds. The updated local Copilot evaluation passed 12 of 12 cases and verified all eight returned citations against indexed pages. Copilot met the expected result on three of three matched baseline questions. Direct retrieval met it on one of three. Median end-to-end Copilot latency was 64.7 ms with zero hosted-model calls in the evaluation.
- The checklist is **43 complete and six partial, or 93.9%**. Sections 7–8 still need broader independently judged multilingual answers and retrieval evidence. Sections 23–24 need weather-aligned inputs and a stronger independent high-pollution holdout. Sections 27–28 need reviewed anomaly events and sustained operational validation. [Checklist](CURRENT_TASK.md)

## 2026-12-12 — Grounded Punjabi answers and seasonal forecasting

- Sections 7, 23 and 28 advance the checklist to **46 complete and three partial, or 96.9%**. Copilot adds mapped multilingual query variants in hybrid retrieval. A reviewed Gurmukhi answer about new bus purchases is available when Gemini is unavailable or returns an invalid translation. The fallback requires a matching budget edition, page and passage. The 21-case PDF evaluation returned the correct top page for all 15 answerable questions and abstained on all six unsupported questions with both retrieval modes. The 12-case pilot suite passed, including the Punjabi answer. The latest free-tier Punjabi call used the local fallback after Gemini was unavailable.
- The offline forecast pipeline joins each completed PM2.5 hour with target-time weather from the Open-Meteo Previous Runs archive at a fixed 24-hour lead. Both frozen candidates beat persistence in the autumn holdout and fell short in summer. Summer MAE was 7.51 versus 6.84 µg/m³ at Sector 25 and 6.46 versus 6.36 at Sector 53. The autumn holdout contained three and two high-pollution episodes respectively, with large errors. CAMS remains active. [PM2.5 model card](model_cards/pm25-six-hour.md)
- Migration `0027` was applied locally. OpenAQ confirmed 15-minute periods on the two checked station readings. Worker baselines keep verified durations separate from unknown periods. Report investigations add available nearby facility evidence and inspection context to canonical-group and H3 checks.
- Sections 8, 24 and 27 remain partial. They need a larger independently judged multilingual evaluation, a consistently validated custom forecast with more quality-reviewed high-pollution episodes, and reviewed anomaly events with sustained operational monitoring. [Checklist](CURRENT_TASK.md)
- Station investigations can now compare a complete 24-hour average with the CPCB reference. The comparison requires 96 consecutive verified 15-minute observations from the same sensor. Missing, duplicate or incompatible intervals leave it unavailable. The comparison supplies context for investigations. [CPCB National Ambient Air Quality Standards](https://cpcb.nic.in/openpdffile.php?id=UHVibGljYXRpb25GaWxlLzk5OV8xNzM1NjIyNTA0X21lZGlhcGhvdG8xNjkzMC5wZGY%3D#page=7)
- The PM2.5 archive endpoint returns a controlled 503 if the database connection times out. The final `python -m pytest -q -ra backend/tests --tb=short` run passed 87 tests in 47.76 seconds, including the database timeout and incomplete 24-hour window regressions.
- A standalone live monitoring run completed successfully. It stored recent observations from both stations with zero failed checks and zero warnings. Neither station had a sufficient same-period historical baseline during the run.

## 2026-12-12 — Computer vision learning diagnostics

- RDD2022 preflight verified 3,187 training and 2,243 validation boxes. At both 416 and 512 pixels, every box had a short edge above one model-input pixel. The pretrained compatibility check verifies all non-classifier tensors and tolerates the expected six mismatched COCO classifier tensors.
- On the RTX 4050, the 24-image repeat fitted five of 16 annotated boxes with eight false positives at confidence 0.25. A four-image FP32 AdamW diagnostic fitted all four boxes with zero false positives and AP50 of 1.0 on the same images. The runner verified the diagnostic artifact hashes and declared gate before using the full benchmark. [Model card](model_cards/rdd2022-potholes-pilot.md)
- With archive-entry CRCs checked, the first two public footpath training pairs produced 14 and five mask components, covering 1.2851% and 0.1897% of their respective photographs. Those measurements describe annotated image area. Keep physical condition and inspection severity under official review. [Source manifest](data_manifest.md#indian-footpath-damage-segmentation-dataset-v2)
- Verified the complete 4,504,525,071-byte footpath archive against the publisher MD5. The development conversion kept 353 training images and 78 validation images, with 858 and 223 mask-derived boxes respectively. It quarantined 47 JPEG-encoded masks named `.png`, eight size mismatches and 10 duplicate photos. All retained images contain damage masks. Publisher test photos stayed outside development.
- The final backend suite, including the local PM2.5 archive test, returned `91 passed in 19.91s` with `python -m pytest -q -ra backend/tests --tb=short` against the existing PostGIS database. PowerShell parsing and Python compilation passed. The new source-preparation test confirms the publisher test images stay outside development.
- `train_potholes.ps1 -Phase Train` completed four full-data epochs in the existing CUDA image. The saved Japan report measured 4.17% AP50, 15.84% precision and 12.22% recall. This improved on the prior 0.00428% AP50 and remains too weak for release. Kept the Czech holdout outside the run. [Pothole model card](model_cards/rdd2022-potholes-pilot.md)
- `train_potholes.ps1 -Phase Footpath` completed six epochs. The saved publisher validation report measured 17.77% AP50, 44.68% precision and 18.83% recall. Both models stay offline. The next CV milestone needs an authorized, capture-grouped Chandigarh holdout with reviewed positives and negatives. A footpath follow-up also needs intact-path examples and better coverage of thin damage. [Footpath model card](model_cards/footpath-surface-defects-pilot.md)

## 2026-12-12 — Computer vision error analysis and training expansion

- Baseline footpath error analysis classified 31 localization, 15 background and six duplicate false positives at confidence 0.25. The 512-pixel baseline missed all 97 reference boxes with short edges under 12 input pixels. Added validation-only error attribution and inference resolution checks.
- Expanded training with 1,977 licensed RDD2022 China MotorBike images and 681 crops from the licensed footpath masks. Verified unchanged public validation annotation hashes and excluded test folds from the derived datasets. [Data manifest](data_manifest.md)
- Added balanced sampling, a configurable fine-tuning rate and resolution, AP50 checkpoint selection, and a YOLOX-S comparison using pinned pretrained weights. Chandigarh test runners accept the corresponding reviewed single-class holdout for potholes or footpaths and reuse the development threshold. The current three Chandigarh draft images still need authorized review and additional coverage.
- The final full backend suite returned `93 passed in 26.95s` against local PostGIS, including new tests for split preservation and error attribution. Python compilation and PowerShell parsing passed.
- Footpath's best follow-up reached 20.34% AP50, 42.11% precision and 21.52% recall. It drew more full-photo views and lowered the fine-tuning rate. YOLOX-S reached 15.64% AP50. Larger-input inference, crop-heavy tuning and tiled inference performed worse than the original baseline on AP50. The run remains offline. [Footpath model card](model_cards/footpath-surface-defects-pilot.md)
- Pothole's 640-pixel balance experiment reached 2.41% AP50. The 512-pixel motorbike expansion reached 3.60% AP50, 13.02% precision and 6.15% recall, below the original benchmark. Background detections represented 1,361 of 1,456 baseline false positives and 873 of 922 in the motorbike run. The final checkpoint hashes matched the saved reports. All candidates remain offline. The next milestone needs authorized Chandigarh capture groups, reviewed defects and intact scenes, with expectations fixed before opening the local holdout. [Pothole model card](model_cards/rdd2022-potholes-pilot.md)

## 2026-12-12 — Bounded CV alternatives and official maintenance reporting

- Ran `scripts/run_cv_trial.ps1` for two SSDLite epochs on 768 images and four LR-ASPP epochs on 192 masks, with matching validation comparisons. SSDLite reached 0.05% AP50 versus YOLOX's 4.62% on 1,024 Japan images. LR-ASPP reached 38.58% pixel IoU but 8.20% box AP50 versus 20.34% for the existing detector. It recovered 1.04% of thin-component pixels and matched none of 91 thin boxes. [Footpath model card](model_cards/footpath-surface-defects-pilot.md)
- Evaluated the pinned Apache-2.0 RF-DETR Nano ONNX release without training. On 512 MotorBike images, RF-DETR reached 10.13% AP50, 25.00% precision and 28.79% recall versus 7.27%, 16.67% and 10.61% for the frozen YOLOX baseline. Background false positives increased from 30 to 50. The publisher trains on Japan and Czech imagery, so its score uses only the separate MotorBike cohort. Checkpoints and reports are retained offline. Protected tests stayed outside the experiments. [Pothole model card](model_cards/rdd2022-potholes-pilot.md)
- Continued SRS FR-FEEDBACK-01 with an official maintenance summary. It groups verified, unresolved incidents by category, counts pending resolution reviews and compares recorded closure and reopening events over two 30-day windows. The view reads aggregates from the existing maintenance records.
- Full PostGIS suite `python -m pytest -q -ra backend/tests --tb=short` returned `93 passed in 24.19s`. The final targeted access and maintenance-window regression returned `1 passed in 4.91s`. Frontend lint and production build passed. CV prerequisites remain tighter background discrimination, thin-defect coverage and independent reviewed Chandigarh captures. Continue independent SRS work with manual review active.

## 2026-12-12 — Licensed CV review imagery

- Verified nine original Wikimedia Commons JPEGs against publisher checksums and recorded SHA-256, license and attribution in the Git-ignored batch manifest. Visual screening found six Chandigarh road and path scenes and three non-pilot road-damage examples. Pillow decoding, file hashes, six unassigned draft rows and Git ignore checks passed. [Data manifest](data_manifest.md#second-commons-review-batch)
- Two Leisure Valley photos share one capture group, and Jan Marg shares its earlier capture group. Local candidates need site and privacy review before annotation. The batch yielded no clear local defects, so no training or holdout scoring was run. Keep manual review active and seek eligible defect close-ups and intact comparisons from independent Chandigarh sites.

## 2026-12-12 — Chandigarh defect photo search

- Queried six KartaView coverage windows. Verified six decodable, hash-matched frames from one licensed capture sequence inside the candidate Chandigarh boundary. Staged one full-resolution 2,448 × 3,264 footpath frame for annotation review. Confirmed the metadata-free PNG preserves the orientation-corrected pixels and that the existing CVAT CSV reader accepts its draft row with the review and split still unset. [Data manifest](data_manifest.md#chandigarh-defect-photo-search)
- The shortlisted frame shows cracked paving adjacent to a drain and still needs class review. The search did not yield a licensed Chandigarh road-pothole positive. The new folder is separate from evaluation data. No split assignment, training or scoring ran. Manual review stays active.
- `python -m pytest -q backend/tests/test_import_cvat.py` returned `8 passed in 1.60s`. Git confirmed the screening and annotation assets are ignored. The documentation diff passed the whitespace check.

## 2026-12-13 — Shared environment and service recovery

- Confirmed that the repository-root `.env` is Git-ignored and had no duplicate definitions. Removed the PowerShell parser and setting list. FastAPI, the worker, Alembic and account tooling now apply the same root-file defaults and process precedence. Next.js loads only its three routing and origin settings. Compose continues to run the existing PostgreSQL service.
- Restarted the old FastAPI and Next.js processes and started the monitoring worker. FastAPI liveness and readiness, the frontend account page and the proxied grid returned HTTP 200. Alembic reported `0032 (head)`. The worker started its scheduler, registered private development mail capture and completed scheduled jobs. The existing PostgreSQL container stayed healthy.
- `python -m scripts.check_config --live --local-api` verified Gemini model access, both audited OpenAQ station endpoints and Cloudinary authentication. The live PM2.5 preview marked both latest readings stale. Local photo storage is PostgreSQL. Brevo and Google OAuth are disabled locally, and their credential entries were absent from the root and effective environments. The redacted diagnostic distinguishes those conditions from API unavailability and provider rejection.
- `python -m scripts.with_config pytest -q -ra backend/tests --tb=short` returned `109 passed in 29.89s`. The two PM2.5 default-setting tests now isolate the default from the enabled local preview. Frontend lint, the production build, PowerShell syntax and `docker compose --env-file .env config --quiet` passed. The next acceptance task is verifying the sender and completing a real Google consent and callback in the target environment where those integrations are configured.

## 2026-12-14 — Layered backend modular monolith

- Moved application code to `backend/src`. The app factory owns wiring, routing and request handling are separate for multi-step workflows, and repositories own the application queries. Services keep their original transaction scopes. LangGraph nodes, state, tools and memory have separate modules. Each external provider has a dedicated adapter. [Package tree and startup](architecture.md)
- Started the existing PostGIS container after the initial baseline found PostgreSQL unavailable. The baseline returned `109 passed in 45.45s`. Staged test runs returned 5 foundation, 11 account, 33 reporting and maintenance, 23 data and documents, 52 Copilot and provider, and 17 monitoring and mail passes. Fixed the UTF-8 fixture and stale imports found during the moves.
- Final `python -m scripts.with_config pytest -q -ra backend/tests --tb=short` returned `109 passed in 34.38s`. The OpenAPI document matched all 77 baseline paths and schemas. The application import graph had no cycles. Worker startup registered the existing 15-minute monitor and 30-second mail schedules in a stubbed scheduler check.
- The PowerShell API launcher and compatibility Uvicorn command both returned HTTP 200 for readiness. Next.js returned HTTP 200 for the account page and proxied pilot grid. Worker configuration, Compose validation, frontend lint and production build passed. Alembic reported `0032 (head)`. The root credential file, migration history and existing database volume were preserved.
- Live Brevo delivery and Google consent remain release acceptance checks when those providers are configured. This milestone used provider fixtures for those workflows.

## 2026-12-14 — Explicit local Brevo email

- Added `ACCOUNT_MAIL_TRANSPORT`. Development defaults to private capture and can explicitly select `brevo`. Staging and production retain Brevo and HTTPS requirements. The adapter accepts one sender mailbox, extracts the bare address, and passes it to Brevo with a separate display name. Account activation remains mandatory. A Brevo rejection never falls back to capture. IP restrictions use the existing bounded mail retry schedule.
- Added `ACCOUNT_MAIL_TRANSPORT=brevo` to the local root configuration without replacing its original contents. The prior local mail queue was empty. Restarted and verified the API and monitoring worker. API readiness and the registration page returned HTTP 200, and the worker registered the account mail job.
- The sender format validated locally. Brevo returned HTTP 401 on its account and senders endpoints and identified the authorized-IP restriction. The redacted follow-up diagnostic still reported `ip_restriction`. The active sender and transactional send permission remain unverified from this host. Actual inbox delivery is pending authorization of the worker’s outbound IP and confirmation of the test inbox.
- `python -m scripts.with_config pytest -q -ra backend/tests --tb=short` returned `112 passed in 47.88s`. The isolated registration test simulates an IP rejection followed by provider acceptance and verifies no file capture, a retry, and sign-in only after activation. Updated the environment example, README, and security notes. Frontend lint and the production build passed.

### Running application and existing account resend

- Confirmed that the latest local capture was at 9:39 PM IST on December 14, before the Brevo worker started at 10:15 PM. After the latest restart the API returned `local_capture: false`, and the worker logged `account_mail transport=brevo`. API readiness and the registration page returned HTTP 200. The registration page asks the API for the effective mail mode and shows capture instructions only when the API confirms capture.
- Confirmed the authorized account is an existing unverified citizen with one pending verification message that has a valid activation token. Its job remains in the retry queue. No duplicate job or account was created. The live worker logged redacted IP rejections, and Brevo's recipient-filtered transactional events API returned HTTP 401 for the same IP restriction. Acceptance and delivery verification remain pending Brevo approval of the worker's outbound IP.
- The full backend suite passed with `112 passed in 52.06s`. Frontend lint and production build passed.

### Live Brevo delivery confirmed

- Brevo account and transactional event requests succeeded after outbound IP authorization. The prior verification request appeared in the transactional log at 10:41 PM IST with a sender/domain error. The API key’s account listed one active sender, which matched the sender originally supplied by the user.
- Updated only `ACCOUNT_MAIL_FROM` in the root configuration and restarted the API and worker. The API returned HTTP 200 with local capture disabled, the worker reported Brevo transport, and the sender check passed. Queued one fresh verification for the existing unverified citizen account after confirming the prior delivery failed. Brevo accepted the resend and recorded delivery at **10:43:05 PM IST on December 14**. The account still requires the recipient to complete verification.

### Google OAuth localhost origin

- The running FastAPI and Next.js authorization requests both sent `http://127.0.0.1:3000/api/account/google/callback`, including when the browser used `localhost`. Set the shared local public origin to `http://localhost:3000` and verified that the other root settings remained intact. The server-to-server API address remains `http://127.0.0.1:8000`.
- The FastAPI flow seals the chosen callback with the existing state, nonce and PKCE verifier, and checks the callback against current configuration before using it in the token exchange. Next.js moves loopback aliases to the public origin before setting the host-only state cookie. Account links opened from a loopback alias carry their query and fragment to the canonical origin.
- The live localhost request used the configured Google client and reached Google’s sign-in screen. A bounded token endpoint probe reached grant validation. No real account sign-in or consent submission was needed. The full backend suite passed 112 tests, and the focused security suite passed 4 tests after strengthening the changed-origin assertion.
- Frontend lint and production build passed. After restarting the local services, the live proxy used the localhost callback, issued its state cookie only at the canonical host, and rejected a cross-site start request. FastAPI readiness and the monitoring scheduler were healthy.
