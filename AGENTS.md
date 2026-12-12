# UrbanMind AI — Repository instructions

## Mission and scope
Build a reliable, evidence-backed Agentic City Intelligence and strictly 2D Digital Twin platform. Proposed pilot: Chandigarh UT, subject to boundary and source validation. Address heterogeneous city data integration, citizen crowdsourcing and infrastructure assessment, and accessible city visualization. No 3D, navigation, or unrelated features.

## Source of truth
Full SRS and development playbook: https://docs.google.com/document/d/1nl6z44HbqkSt5Az4rtGNpU1mERrRJDV0NTkwHT4pdIE/edit
Original charter: https://docs.google.com/document/d/15dJKAkIebKDId-GJ0FZXW-VvepU6-kklnIKgaPGlg1A/edit
Read `docs/SRS.md` and `docs/PROGRESS.md` before implementation. The local SRS includes agreed repository updates made after export, including the switch to JavaScript and JSX. If the local SRS is missing and the Google Doc is inaccessible, ask for a local export. Use the progress log for implementation status.

## Architecture
- Frontend uses Next.js on Node.js, React, JavaScript (`.js`, `.mjs`) and JSX (`.jsx`), Tailwind CSS, and MapLibre GL JS. Citizen and official views share one application. Next.js route handlers forward browser requests to FastAPI where needed.
- Backend: Python, FastAPI, Pydantic, SQLAlchemy, Alembic; modular monolith.
- Storage: PostgreSQL with PostGIS and pgvector; private media/document storage; persistent database volumes and backups.
- GIS: OpenStreetMap, OSMnx, GeoPandas, Shapely, H3 v4, GeoJSON; resolution 8 overview and 9 detail; preserve precise geometry, check boundary overlap and coordinate order.
- Agentic AI: LangGraph with Supervisor, Geospatial, Urban Data and Verification nodes; configurable pretrained LLM; typed, allowlisted tools and bounded execution.
- RAG: PyMuPDF, OCR when needed, Sentence Transformers, pgvector and page-level citations.
- ML: YOLO transfer learning for supported infrastructure defects, OpenCV, PyTorch; XGBoost for station-level PM2.5 forecasting conditional on adequate history and validation; Pandas, NumPy, scikit-learn.
- Scheduling: APScheduler in one dedicated process; deterministic monitoring, event-triggered investigations.
- Development uses Git, Docker Compose, Pytest, Playwright, ESLint, and the Next.js production build. Pin tested compatible dependencies.

## Required modules
1. Data integration and provenance: raw snapshots, validation, normalization, idempotent loads, source freshness.
2. Geospatial intelligence and 2D digital twin: verified real boundary, H3 layers, selectable cells, exact points and source details.
3. Citizen reporting: text, photo, consent-based GPS or manual pin, own-report tracking and privacy.
4. Computer vision: potholes and footpath surface defects only where suitable training labels exist; return class, box, confidence, model version and review status.
5. Duplicate detection: spatial candidates, semantic similarity and review; preserve original submissions and canonical incidents separately.
6. Explainable inspection priority: reviewed severity, critical-facility proximity and unresolved duration; no invented inputs.
7. Government RAG: source/page/version/date metadata, hybrid retrieval, cited answers and abstention.
8. Shared agent engine and reactive City Copilot: actual authorized SQL/GIS/RAG/ML tool calls, evidence and validated map actions.
9. Predictive ML: six-hour station-level PM2.5 forecast; chronological validation against persistence; external model forecast fallback if custom model fails.
10. Proactive Early Warning Center: deterministic anomaly candidates, agent verification, evidence-backed alerts, cooldown and retraction.
11. Maintenance what-if: isolated snapshot of N actual eligible incidents, hypothetical k repairs, N-k remaining; never mutate live state.
12. Feedback: human-approved internal maintenance tasks, resolution evidence, closure/reopening, audit history and refreshed map aggregates.

## Data sources (validate coverage, access, licensing and quotas before use)
- https://www.openstreetmap.org/ and https://download.geofabrik.de/asia/india/index.html
- https://sidewalk-chandigarh.cs.washington.edu/api (historical accessibility labels, not live defects)
- https://doi.org/10.6084/m9.figshare.21431547.v1 (RDD2022 road damage; not a footpath detector dataset)
- https://huggingface.co/projectsidewalk/datasets (candidate footpath training data; check annotation and image rights)
- https://docs.openaq.org/ (API key required); station listings https://explore.openaq.org/locations/10914 and https://explore.openaq.org/locations/278418
- https://airquality.cpcb.gov.in/
- https://open-meteo.com/en/docs and https://open-meteo.com/en/docs/historical-forecast-api
- https://mcchandigarh.gov.in/ and https://chandigarh.gov.in/
- https://data.gov.in/ and https://data.opencity.in/

## Non-negotiable rules
- No invented live measurements, complaints, model scores or training results. Display unknown as N/A, stale explicitly. Separate measured, reported, estimated, predicted and simulated data; preserve source, time, units, coverage and verification. Test fixtures must be isolated and labeled.
- Sparse monitoring stations do not provide independent readings for every H3 cell. Model confidence is not physical severity. Historical reports are not verified current conditions. No claim of real municipal dispatch without authorized integration.
- Enforce RBAC on server, parameterized SQL, input validation, consent, private media access, safe uploads and human approval for consequential actions. Never execute arbitrary LLM-generated SQL or JS. Treat documents as untrusted. Never commit secrets or private data.
- Agent tools must use real backend functions. Verify evidence, limit retries and tool calls, disclose missing data. Record tool execution metadata, not private reasoning.

## Docker and training
Start with database in Docker Compose; initially run frontend/backend locally for easy debugging, then containerize frontend, backend and worker. Use bind mounts for development and named volumes for database persistence. Never delete volumes without explicit approval. Train models separately on local or permitted cloud GPU/CPU environments. Export validated artifacts and metadata for inference. No LLM training required. For YOLO, inspect labels, group splits by capture/location, evaluate precision, recall and mAP on held-out local images. For XGBoost, regular hourly station series, lag features, archived weather forecasts, chronological splits with horizon gaps, MAE/RMSE against persistence; avoid leakage. Do not deploy models that fail validation.

## Development order
1. Verify environment and initialize repository, Next.js, FastAPI, database and migrations.
2. Validate actual Chandigarh boundary and generate H3 grid; interactive MapLibre map.
3. Validate and integrate source samples; actual sidewalk labels, weather and available pollution.
4. Citizen reporting, incident schema, authorization and media handling.
5. CV dataset preparation, transfer learning, evaluation and inference.
6. Spatial/semantic deduplication and deterministic priority.
7. Government PDF ingestion and RAG.
8. LangGraph agents, typed tools, reactive Copilot and validated map actions.
9. PM2.5 model training and baseline evaluation (conditional).
10. Scheduled monitoring, anomaly detection and proactive warnings.
11. Isolated maintenance scenarios and verified feedback.
12. Integration, security, tests, deployment, documentation and demo.

## Working method
When a milestone introduces a secret or deployment-specific setting, read it from the environment. Document the variable name, purpose, whether it is required, and its local setup in the README and the relevant `.env.example` template. Add available local values to the appropriate Git-ignored environment file. Tell the user which variables were added and which values they need to supply. Keep secret values out of source code, Git, chat, logs, and Next.js variables prefixed with `NEXT_PUBLIC_`.

Inspect existing files and instructions before changes. Work on one milestone at a time. Explain approach and affected files, implement small reviewed changes, run appropriate tests, fix reproducible failures, report actual results and limitations. Obtain approval before major installations, destructive operations or external paid services. Update docs/PROGRESS.md with completed work, commands, actual test outputs, blockers and next task; create it if absent. Do not mark an untested feature complete. Stop at each milestone for user review. Maintain README, local SRS export, data manifest, API contracts, database migrations, model cards and decision log as implementation progresses.

## First task
Inspect local repository and verify Python, Node.js, npm, Git, Docker and Docker Compose. Report missing dependencies. Initialize only the foundation milestone after approval. Do not scaffold every feature or download large datasets yet.
