# UrbanMind AI

See [the SRS](docs/SRS.md) for the requirements and development sequence.
See the [backend architecture](docs/architecture.md) for the package map and startup commands.

Next.js runs on Node.js and uses React with JavaScript and JSX. FastAPI is the
Python application backend. PostgreSQL with PostGIS and pgvector runs in
Docker Compose. Model training runs in a separate local or cloud environment.

## Environment configuration

Use the Git-ignored `.env` beside `compose.yaml` as the local configuration.
FastAPI, the monitoring worker, Alembic and account commands resolve it from
the repository path. The Next.js npm commands read only `APP_ENV`,
`APP_PUBLIC_ORIGIN` and `API_BASE_URL` from it for server routing and cookies.
Use the current project Node LTS for these commands.

Process variables override root-file entries, including explicitly empty
overrides. Remove stale shell or service overrides to use the file. Give each
setting one definition. Use UTF-8 and single-quote literal values containing
`$` or significant whitespace so Compose uses the same password as Python.
Compose currently runs PostgreSQL only. Use `docker compose --env-file .env`
from the repository root. Python derives the local PostgreSQL connection from
`POSTGRES_PASSWORD` unless `DATABASE_URL` is explicitly set. For deployments,
inject `DATABASE_URL` and provider credentials into the Python services and
set shared origins on both Python and Next.js. Restart affected processes
after editing settings. See [.env.example](.env.example).

Run the redacted diagnostic from the repository root.

```powershell
.\.venv\Scripts\python.exe -m scripts.check_config --live --local-api
```

The diagnostic reports credential presence by source, effective settings,
integration mode, provider checks and localhost API readiness. Drop
`--live` for local inspection only. A failed authorization indicates
provider rejection or insufficient access. A failed response indicates an
unusable provider response or connection. Live checks inspect Gemini model
metadata, OpenAQ station metadata, Cloudinary ping and Brevo account and sender
metadata. The Google token endpoint check cannot complete consent or establish
that the callback works in a browser. To finish OAuth acceptance, register the
exact `APP_PUBLIC_ORIGIN/api/account/google/callback` in Google Cloud and sign
in with an authorized test account. The checks send no email and upload no data.
[Google OAuth setup](https://developers.google.com/identity/protocols/oauth2/web-server)

## Standard accounts

Use `/account` for citizen registration and sign-in. Password setup follows email verification. The citizen, official and administrator workspaces all use the account session. Legacy JWT setup in this README applies to development API compatibility.

Keep `ACCOUNT_CRYPTO_KEY` in the Python server environment for email challenges,
MFA and OAuth state. See [.env.example](.env.example) and [SECURITY.md](SECURITY.md)
for live configuration.

`python -m scripts.manage_accounts deliver` runs one email delivery pass using the configured transport. The monitoring worker normally handles delivery. Development defaults to `ACCOUNT_MAIL_TRANSPORT=capture`, which saves private `.eml` files under `data/private/account-mail/`. The operator can queue an administrator invite with `python -m scripts.manage_accounts provision --role admin --email <approved-email> --name <display-name>`. Include `--existing-account-id <uuid>` to keep an authorized existing reporting account and its history.

From a second PowerShell window, run `.\scripts\start_local_api.ps1 -DeliverAccountMail` to capture pending development email using the same root `.env` as the API. Open the verification link before trying password sign-in. Use the same browser origin throughout, for example `http://localhost:3000`.

To opt into real email locally, set `ACCOUNT_MAIL_TRANSPORT=brevo` in the root `.env` and restart FastAPI and the monitoring worker. Keep `APP_ENV=development`. Keep `BREVO_API_KEY` server-side and use a Brevo-verified sender in `ACCOUNT_MAIL_FROM`. The preferred format is a bare email address. A single display-name mailbox also works, and Brevo receives the extracted address. Email verification still applies. With a loopback public origin, open the verification link on the computer running UrbanMind.

Run `python -m scripts.check_config --live --provider brevo` for a redacted account and sender check. If Brevo reports `ip_restriction`, approve the worker's actual outbound public IP with Brevo Authorized IPs. The worker retries IP restrictions with bounded backoff. The live transport never captures messages locally. Disable click tracking for one-time account links. [Brevo IP security](https://developers.brevo.com/docs/ip-security) · [Brevo transactional email](https://developers.brevo.com/docs/send-a-transactional-email)

For local Compose backups, use `python -m scripts.database_archive backup <private-archive-path>`. Use `inspect` to verify the archive catalog and `restore <archive> --target urbanmind_restore_<name>` for a new database. Store production archives in encrypted, access-controlled storage.

## City profile ingestion

Install the document packages with `python -m pip install -r backend/requirements-documents.txt`.
The government administration page provides source registration, previews and
human publication review. Run database migrations before using these routes.

`TESSDATA_PREFIX` is optional. Set it in the local `.env` or service
environment to a directory containing `eng.traineddata` to enable English OCR
for scans. The example directory is `data/raw/city-profile`. Searchable PDFs
and structured files work without OCR. [English language data](https://github.com/tesseract-ocr/tessdata_fast/blob/4.1.0/eng.traineddata)

Use `python -m scripts.import_city_profile <folder> --source <source_key>`
with the reviewed files identified in the [data manifest](docs/data_manifest.md)
and a configured `DATABASE_URL`. The command verifies the expected file hash.

## Run the local API

From the project root in PowerShell, start Docker Desktop. On first setup,
generate a local database password. `.env.example` lists the required setting.
Keep the generated `.env` so the password matches the initialized database volume.

```powershell
if (-not (Test-Path -LiteralPath '.env')) {
    $dbPassword = python -c 'import secrets; print(secrets.token_hex(24))'
    if ($LASTEXITCODE -ne 0 -or -not $dbPassword) { throw 'Could not generate the database password.' }
    Set-Content -LiteralPath '.env' -Value "POSTGRES_PASSWORD=$dbPassword" -Encoding ASCII
}
```

Start the database, install the backend dependencies, and apply migrations.

```powershell
docker compose --env-file .env up --build -d --wait db
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt

.\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini upgrade head
.\scripts\start_local_api.ps1
```

Open `http://127.0.0.1:8000/health` or run `Invoke-RestMethod` against it in a
second terminal. Reachable PostgreSQL returns HTTP 200 with `{"status":"ok"}`.
An unavailable database returns HTTP 503.

The PowerShell launcher uses `backend.src.main:create_app`. Existing direct
commands with `uvicorn backend.main:create_app --factory` continue to work.

## Run backend tests

With the database running and the Chandigarh grid, sidewalk and weather
samples loaded, run:

```powershell
.\.venv\Scripts\python.exe -m pip install -r backend/requirements-dev.txt
.\.venv\Scripts\python.exe -m scripts.with_config pytest -q backend/tests
```

Use `python -m scripts.with_config MODULE [ARGS ...]` for older operator
utilities that expect settings in their process environment.

## Local Google OAuth

Use a Google Cloud OAuth client of type **Web application**. Set `APP_PUBLIC_ORIGIN=http://localhost:3000` in the root `.env`, and register these values on the same client as `GOOGLE_CLIENT_ID`.

| Google Cloud setting | Value |
| --- | --- |
| Authorized JavaScript origins | `http://localhost:3000` |
| Authorized redirect URIs | `http://localhost:3000/api/account/google/callback` |

Restart Next.js, FastAPI, and the worker after changing the public origin. The backend API address stays on loopback port 8000. Use [UrbanMind on localhost](http://localhost:3000) for sign-in and verification links. [Google OAuth web server setup](https://developers.google.com/identity/protocols/oauth2/web-server)

## Run the local frontend

Leave the API running in its PowerShell window. From the project root in a
second PowerShell window, run:

```powershell
Set-Location frontend
npm.cmd ci
npm.cmd run dev -- --hostname 127.0.0.1 --port 3000
```

Open `http://localhost:3000`. The page checks `/health` on each request and shows
**Connected** or **Unavailable**. Load the pilot grid using the commands below
if you are setting up a fresh database. Use **Overview · 8** or **Detail · 9**,
then click a map cell or choose an H3 ID in the list to inspect it. The map uses
OpenFreeMap for basemap context and can display the pilot grid without it.

The default API address is `http://127.0.0.1:8000`. To use another address,
set `API_BASE_URL` in the root configuration and restart Next.js.
See the [API contract](docs/api_contracts.md) for direct GeoJSON requests.

The frontend uses JavaScript and JSX. From `frontend/`, run `npm.cmd run lint`
and `npm.cmd run build` to check it.

## Load the Chandigarh H3 pilot grid

From the project root, start PostgreSQL and set `DATABASE_URL` as shown in the
local API setup. Run these commands in the same PowerShell window before starting
Uvicorn, or use a separate window with `DATABASE_URL` set.

```powershell
npm.cmd ci --prefix scripts
.\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini upgrade head
.\.venv\Scripts\python.exe scripts/load_chandigarh_grid.py
```

The loader uses the versioned OpenStreetMap snapshot already in the repository.
Both resolutions are refreshed in one transaction. PostgreSQL stores the full
hexagons and the shapes clipped to the approximate pilot outline. Results are
available in `geo_boundaries` and `geo_cells` for `city_id = 'IN-CH'`.
See the [data manifest](docs/data_manifest.md) for source and attribution.

```powershell
docker compose exec -T db psql -U urbanmind -d urbanmind -c "SELECT resolution, count(*) FROM geo_cells WHERE city_id = 'IN-CH' GROUP BY resolution ORDER BY resolution;"
```

## Load the historical sidewalk sample

After loading the grid, run these commands from the project root with
`DATABASE_URL` set. The loader reads the versioned public sample included in
the repository. It validates the sample and original label IDs before storing
it. Repeating the command leaves the same rows in place.

```powershell
.\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini upgrade head
.\.venv\Scripts\python.exe scripts/load_sidewalk_sample.py
```

If the original ignored snapshot is available, add `--prepare` to reproduce the
allowlisted public file from its checked source hash. The map's **Zoom to
sidewalk sample** control moves to Sector 28, where you can select a historical
point and read its source dates and review status. See the [data manifest](docs/data_manifest.md#project-sidewalk-chandigarh-historical-sample).

## Load and check the Chandigarh weather sample

From the project root, start PostgreSQL and set `DATABASE_URL` as shown in the
local API setup. Load the Chandigarh H3 grid first if the database is new.

```powershell
.\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini upgrade head
.\.venv\Scripts\python.exe scripts/load_weather_sample.py
```

The loader checks the included public snapshot and its location. A repeat
load inserts zero additional rows. It needs no API key or new environment
variable. Restart FastAPI if it was running before the weather route was added.

With Next.js and FastAPI running, open [Chandigarh historical weather](http://localhost:3000/#weather)
and expand **View hourly estimates**. The panel shows 24 hourly estimates for
August 10, 2025 UTC with source attribution and coordinates. Precipitation is
shown as **N/A** because the snapshot did not supply it.

```powershell
$weather = Invoke-RestMethod 'http://127.0.0.1:8000/api/cities/IN-CH/weather-sample'
$weather.provenance
$weather.hours.Count
```

## Run Chandigarh government document search

From the project root, load `DATABASE_URL` and start PostgreSQL using the
[local API setup](#run-the-local-api). Install the optional PDF extractor,
apply the migration, and import the reviewed public snapshot. A checksum
mismatch prevents import. Keep downloaded PDFs under Git-ignored
`data/raw/government/`.

```powershell
.\.venv\Scripts\python.exe -m pip install -r backend/requirements-documents.txt
.\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini upgrade head
$governmentPdf = 'data/raw/government/budget-2025-26-demand-53.pdf'
if (-not (Test-Path -LiteralPath $governmentPdf)) {
    New-Item -ItemType Directory -Force 'data/raw/government' | Out-Null
    curl.exe --fail --location 'https://www.indiabudget.gov.in/budget2025-26/doc/eb/sbe53.pdf' --output $governmentPdf
    if ($LASTEXITCODE -ne 0) { throw 'Budget PDF download failed.' }
}
.\.venv\Scripts\python.exe -m scripts.import_government_pdf --source budget-2025-26-demand-53 --pdf $governmentPdf
```

Start or restart FastAPI and Next.js. Go to
[Government documents](http://localhost:3000/government) for the catalog of
indexed PDFs and their source links. Choose **Notes on Demands for Grants
2025–26, Demand No. 53 — Chandigarh** under **Search within** and ask
**What does the budget say about new buses?** The result should cite PDF
page 3. Use **All indexed PDFs** with an unsupported question to check
the abstention behavior.

```powershell
$governmentApi = 'http://127.0.0.1:8000/api/cities/IN-CH/government/ask'
Invoke-RestMethod -Method Post -Uri $governmentApi -ContentType 'application/json' -Body (@{
    question = 'What does the budget say about new buses?'
    financial_year = '2025-26'
} | ConvertTo-Json -Compress) | ConvertTo-Json -Depth 6
Invoke-RestMethod 'http://127.0.0.1:8000/api/cities/IN-CH/government/documents' |
    Format-Table title, indexed_pages, page_count
```

To restore the full reviewed corpus into a fresh local database, download and
import the sources listed in `data/samples/government/sources.json`. The
catalog displays an entry only after its import succeeds.

```powershell
$sources = Get-Content 'data/samples/government/sources.json' -Raw -Encoding UTF8 | ConvertFrom-Json
New-Item -ItemType Directory -Force 'data/raw/government' | Out-Null
foreach ($source in $sources.PSObject.Properties) {
    $pdf = Join-Path 'data/raw/government' ($source.Name + '.pdf')
    if (-not (Test-Path -LiteralPath $pdf)) {
        curl.exe --fail --location --proto '=https' --max-filesize 20971520 --max-time 90 $source.Value.source_url --output "$pdf.partial"
        if ($LASTEXITCODE -ne 0) { throw "PDF download failed for $($source.Name)." }
        if ((Get-FileHash -LiteralPath "$pdf.partial" -Algorithm SHA256).Hash -ne $source.Value.sha256) {
            throw "PDF checksum changed for $($source.Name). Review the source before importing."
        }
        Move-Item -LiteralPath "$pdf.partial" -Destination $pdf
    }
    .\.venv\Scripts\python.exe -m scripts.import_government_pdf --source $source.Name --pdf $pdf
    if ($LASTEXITCODE -ne 0) { throw "PDF import failed for $($source.Name)." }
}
```

This workflow needs no new environment variables. For optional pgvector
reranking, use the environment and model from
[local multilingual duplicate matching](#enable-local-multilingual-duplicate-matching).
Install the PDF extractor into that environment and rerun the same import
command using its Python executable with `REPORT_EMBEDDING_MODEL_PATH`
loaded. Run FastAPI with that same environment and setting. The import
indexes the PDF's text layer. Scanned documents require an OCR review
before adding a source. Answers are short source excerpts.

### Manage PDFs as an administrator

Run the [local API setup](#run-the-local-api) through the Alembic upgrade,
which adds the `admin` role in revision `0015`. With `DATABASE_URL`
and the existing `REPORT_JWT_SECRET` loaded, issue a local admin token:

```powershell
.\.venv\Scripts\python.exe -m scripts.provision_report_access admin
```

The command writes `.env.report-admin.local`, which is Git-ignored. It
contains a 24-hour access token. Paste its `REPORT_ACCESS_TOKEN` value into
[Manage government PDFs](http://localhost:3000/government/admin). The
administrator session is separate from citizen and official sessions.

1. Upload a text-searchable PDF up to 4 MiB. Enter its key, title, publisher,
   version and official HTTPS PDF link. Check the review box after comparing
   the upload with the official source. The service records its checksum and
   makes it searchable immediately.
2. Open [City Copilot](http://localhost:3000/copilot), choose the new source
   under **Search within**, and ask about a specific phrase or topic in it.
   Check that the result links to the correct PDF page.
3. Choose **Confirm removal from public search** and **Remove from search**.
   The source disappears from the public list and Copilot retrieval.
   **Restore to search** publishes it again. Uploaded snapshots remain
   private in PostgreSQL, and each change leaves an audit event.

The administrator attests to the source match. Browser uploads currently
index the text layer for full-text search. Use the existing command-line
importer for larger curated snapshots.

## Run and test City Copilot

City Copilot uses LangGraph to route requests through the Supervisor,
Geospatial, Urban Data, and Verification nodes. It answers general
questions, searches Chandigarh government PDFs, reads current modeled
weather and station PM2.5, and inspects selected H3 cells. The API attaches
links from verified retrieval and falls back to checked excerpts when a
cited synthesis is unavailable. Hybrid questions show PDF and city
evidence with each source's own scope and freshness.

For hosted answers, configure the following in the Git-ignored root
`.env` and restart the API. The existing PDF search works with a blank key.

| Setting | Local value |
| --- | --- |
| `LLM_PROVIDER` | `gemini` |
| `LLM_MODEL` | `gemini-3.5-flash-lite`, or a compatible Gemini model available to your account |
| `GEMINI_API_KEY` | Your Gemini API key, kept server-side |

When enabled, the service sends general questions and eligible public PDF
excerpts to Gemini for generation. Reporting credentials and private
reporting results stay in the application. Test general answers using
**What is artificial intelligence?** and **What is PM2.5?** The UI labels
these answers as general model knowledge and presents no PDF citation.
[Gemini structured output](https://ai.google.dev/gemini-api/docs/structured-output)

From the project root, run the following in a PowerShell terminal. The API
launcher loads the Git-ignored `.env` for that process. Keep the terminal
open while FastAPI runs. If an earlier backend is running on port 8000,
stop it before starting this version. If the index is empty, first use the
[government PDF import steps](#run-chandigarh-government-document-search).

```powershell
docker compose up -d --wait db
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
.\scripts\start_local_api.ps1
```

In another PowerShell terminal at the project root:

```powershell
Set-Location frontend
npm.cmd run dev
```

Open [City Copilot](http://localhost:3000/copilot) with **All indexed PDFs**
selected and ask **Tell me about chandigrah**. With the hosted model
disabled, verify the three overview headings and their citations. Select **Chandigarh
Master Plan 2031 — Master Plan Area** and ask **What area does the
Chandigarh Master Plan cover?** Check that the excerpt mentions approximately
114 sq km and the link opens PDF page 1. With the same source selected, ask
**Does this plan describe an offshore wind farm?** to verify an abstention.

With **All indexed PDFs** selected, choose a cell on the map and ask
**Summarize this cell**, then **What about its neighbours?** The selected
cell and its mapped neighbours are highlighted. Request **What is the
latest Chandigarh PM2.5 measurement?** to see each enabled station's
freshness and timestamps. A combined weather and budget question can
return the available evidence even if one source is unavailable.

Sign in through Citizen Reports to ask **What are my reports?** Sign in
through Official Review to ask **Show the inspection priority queue** or
**Compare verified incidents in this cell with its neighbours**. Existing
browser reporting sessions created before this change need one fresh
sign-in to establish the path-scoped Copilot session.

```powershell
$copilotUrl = 'http://127.0.0.1:8000/api/copilot/query'
$context = @{ city_id = 'IN-CH'; source_key = 'master-plan-area' }
foreach ($message in @(
    'What area does the Chandigarh Master Plan cover?',
    'Does this plan describe an offshore wind farm?'
)) {
    $body = @{ message = $message; context = $context } | ConvertTo-Json -Compress
    Invoke-RestMethod -Method Post -Uri $copilotUrl -ContentType 'application/json' -Body $body |
        ConvertTo-Json -Depth 7
}
```

## Check current Chandigarh weather

With FastAPI and Next.js running, open
[Current Chandigarh weather](http://localhost:3000/#current-weather).
The card shows the model estimate and its valid time in IST. Reload the
page to check again. The API serves its cached estimate for up to 15
minutes before requesting an update. The card labels stale estimates and
shows **N/A** for unavailable values. It needs no weather API key or
database migration.

```powershell
$current = Invoke-RestMethod 'http://127.0.0.1:8000/api/cities/IN-CH/weather-current'
$current | Select-Object city_id, status, valid_at, retrieved_at
$current.values
```

## Recheck the Chandigarh PM2.5 station audit

From the project root, with the two original archive files in
`data/raw/openaq/`, run:

```powershell
python scripts/audit_openaq_sample.py
```

Expect 91 of 96 quarter-hour timestamps for Sector 25 and 68 of 96 for
Sector 53 on August 10, 2025 (IST). The command checks checksums, station and
sensor identity, units, timestamps, and concentration validity. It performs
no network or database writes. The [data manifest](docs/data_manifest.md#chandigarh-pm25-station-audit)
includes the archive download links and the status of source reuse checks.

## Run the local Chandigarh PM2.5 preview

With the original archive files present, set `DATABASE_URL` as shown in
the local API setup, then run these commands from the project root:

```powershell
.\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini upgrade head
.\.venv\Scripts\python.exe scripts/load_pm25_sample.py
$env:ENABLE_LOCAL_PM25_SAMPLE = '1'
.\.venv\Scripts\python.exe -m uvicorn backend.main:create_app --factory --host 127.0.0.1 --port 8000
```

`ENABLE_LOCAL_PM25_SAMPLE` enables the PM2.5 endpoint on FastAPI. It is
optional and defaults to disabled. Record the local setting in the root
`.env` and export it in the FastAPI PowerShell session as shown above.
Use `1` only for the loopback preview while provider-specific reuse terms
are being confirmed. The archive load uses no credentials.

With Next.js running, open [Chandigarh archived PM2.5](http://localhost:3000/#air-quality)
and expand **View station readings**. Check **91 of 96** for Sector 25 and
**68 of 96** for Sector 53. Missing values display as **N/A**.

```powershell
$pm25 = Invoke-RestMethod 'http://127.0.0.1:8000/api/cities/IN-CH/pm25-sample'
$pm25.stations | Select-Object station_name, sensor_id, reading_count
```

To include the PM2.5 integration case in the backend test suite, load the
sample and set `ENABLE_LOCAL_PM25_SAMPLE=1` in the test terminal.

## Validate the current OpenAQ PM2.5 feed

Get a key from your [OpenAQ account](https://explore.openaq.org/account)
and paste it after `OPENAQ_API_KEY=` in the Git-ignored root `.env` without
quotes. The key is required for this check and for the latest-reading preview.
From the project root, run:

```powershell
.\.venv\Scripts\python.exe -m scripts.with_config scripts.check_current_pm25
```

The command reports each audited sensor as recent, stale, or unavailable.
Exit code `0` means both readings passed and are recent, `1` means a
station is stale, unavailable, or failed validation, and `2` means no key
was supplied. The command does not print the key or change the app.

Set `ENABLE_LOCAL_PM25_SAMPLE=1` in the root configuration and restart FastAPI.
With Next.js running, open [Latest Chandigarh station PM2.5](http://localhost:3000/#current-pm25).
Reload the page to check again. FastAPI reuses its snapshot for ten minutes.
The preview reports an old or failed refresh as **Stale** and missing values as **N/A**.

```powershell
$latest = Invoke-RestMethod 'http://127.0.0.1:8000/api/cities/IN-CH/pm25-current'
$latest.stations | Select-Object name, status, concentration_ug_m3, valid_at
```

## Run the local citizen-reporting API

The signing secret is required for legacy report JWTs. Keep its 64 hexadecimal characters
in the root, Git-ignored `.env`. For a fresh setup with no existing
`REPORT_JWT_SECRET` entry, generate and save it without printing it:

```powershell
if (-not (Select-String -Quiet -LiteralPath .env -Pattern '^REPORT_JWT_SECRET=')) {
    $reportSecret = .\.venv\Scripts\python.exe -c 'import secrets; print(secrets.token_hex(32))'
    if ($LASTEXITCODE -ne 0 -or $reportSecret -notmatch '^[0-9a-f]{64}$') { throw 'Could not generate the reporting signing secret.' }
    Add-Content -LiteralPath .env -Value "`nREPORT_JWT_SECRET=$reportSecret"
}
```

Issue only the local prototype roles you need:

```powershell
.\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini upgrade head
.\.venv\Scripts\python.exe -m scripts.with_config scripts.provision_report_access citizen
.\.venv\Scripts\python.exe -m scripts.with_config scripts.provision_report_access official
```

These commands write `REPORT_ACCOUNT_ID` and the signed JWT in
`REPORT_ACCESS_TOKEN` to
Git-ignored `.env.report-citizen.local` and `.env.report-official.local`
files. PostgreSQL keeps the hash and expiry of each JWT and the account role.
JWTs expire after 24 hours. Reissue a role with the same file present
to keep its account ID and existing reports. Sign in again with the reissued
token after switching from the earlier opaque token. Keep credentials on
your machine.

In the official review queue, choose **Compare nearby reports or view incident
history**. An active report with a confirmed pin and a specific category can
show up to ten reports in the same category within a provisional 20 m radius.
The comparison shows matching English infrastructure concepts alongside
distance, observation time and GPS accuracy. Use the combined evidence to
decide whether the reports describe the same issue.

To exercise the workflow in a local development or isolated test database:

1. Apply the latest migrations from the project root after loading the
   existing `DATABASE_URL` setting. Restart FastAPI and Next.js with the
   [local API setup commands](#run-the-local-api) and
   [frontend setup commands](#run-the-local-frontend).
2. At `http://localhost:3000/reports`, sign in as a citizen. In an isolated
   test database, submit two clearly labeled test reports under **Pothole**
   with confirmed pins around latitude `30.733300` and longitudes
   `76.779400` and `76.779450`. Example text includes **TEST pothole on the
   road** and **TEST crater on the street**.
3. At `http://localhost:3000/reports/official`, sign in with an official JWT.
   Open a report's comparison, confirm distance and shared concepts, enter
   a reason, and select **Link reports**. Both reports should show the
   same incident and a link entry in the history.
4. Enter a reason and choose **Unlink selected report**. That report should
   have no incident. The other retains its incident, and the selected
   report's history shows both decisions. Both submissions remain readable.

```powershell
.\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini upgrade head
```

Start FastAPI with the local API command above. [API documentation](http://127.0.0.1:8000/docs)
shows the protected routes. To check account access with an empty report list
on a new database, read the bearer token into a PowerShell variable and call
the corresponding endpoint.

```powershell
$citizenToken = ((Get-Content '.env.report-citizen.local' | Where-Object { $_ -like 'REPORT_ACCESS_TOKEN=*' }) -split '=', 2)[1]
$officialToken = ((Get-Content '.env.report-official.local' | Where-Object { $_ -like 'REPORT_ACCESS_TOKEN=*' }) -split '=', 2)[1]
Invoke-RestMethod 'http://127.0.0.1:8000/api/me/reports' -Headers @{ Authorization = "Bearer $citizenToken" }
Invoke-RestMethod 'http://127.0.0.1:8000/api/reports' -Headers @{ Authorization = "Bearer $officialToken" }
```

Citizens can submit their own observations with `POST /api/reports`. Supply
a UUID in `Idempotency-Key` and reuse it only when retrying the same request.
See the [reporting API contract](docs/api_contracts.md#reporting-foundation)
for accepted fields and permissions.

### Enable local multilingual duplicate matching

`REPORT_EMBEDDING_MODEL_PATH` is an optional, server-only directory in the
Git-ignored `.env`. Leave it blank to use the spatial comparison and English
concept evidence. With the local model installed, the official comparison
also shows a cosine score from −1 to 1. It is an uncalibrated text signal for a
human reviewer. The backend embeds up to ten PostGIS candidates per request
and retains the existing distance order. Inference does not send report text
to a hosted service or persist embeddings.

From the project root, use a separate Python environment and the pinned
[Sentence Transformers multilingual MiniLM ONNX export](https://huggingface.co/sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2/tree/e8f8c211226b894fcb81acc59f3b34ba3efd5f42).
The AVX2 export targets compatible x86-64 CPUs.

```powershell
python -m venv data/ml/report-embedding-venv
$embeddingPython = '.\data\ml\report-embedding-venv\Scripts\python.exe'
& $embeddingPython -m pip install -r backend/requirements.txt -r backend/requirements-embeddings.txt
$embeddingFolder = 'data/ml/report-embeddings'
New-Item -ItemType Directory -Force "$embeddingFolder/onnx" | Out-Null
$modelSource = 'https://huggingface.co/sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2/resolve/e8f8c211226b894fcb81acc59f3b34ba3efd5f42'
curl.exe --fail --location "$modelSource/tokenizer.json" --output "$embeddingFolder/tokenizer.json"
curl.exe --fail --location "$modelSource/onnx/model_quint8_avx2.onnx" --output "$embeddingFolder/onnx/model_quint8_avx2.onnx"
```

Set `REPORT_EMBEDDING_MODEL_PATH=data/ml/report-embeddings` in `.env`.
Use the [local API startup steps](#run-the-local-api) to load the environment
and run Uvicorn with `& $embeddingPython` as the Python executable. The
backend verifies both artifact checksums before loading them. In the official
review queue, open a report with a nearby same-category candidate and look
for **Multilingual text similarity**.

With `DATABASE_URL` and `REPORT_EMBEDDING_MODEL_PATH` loaded in the same
terminal, run `python -m scripts.backfill_government_embeddings` with the
embedding environment's Python. It resumes from missing or incompatible
public passage vectors. Compare retrieval modes with
`python -m scripts.evaluate_government_retrieval`.

To measure accuracy, prepare a private UTF-8 JSON Lines file containing
reviewed Chandigarh pairs. Each row has `pair_id`, `left`, `right`, and a
boolean `duplicate`. Include reports of different defects with similar
wording. Keep capture sites and incidents disjoint between cutoff selection
and the holdout. Use a cutoff chosen on the separate calibration set, then
run the following command and record the aggregate results.

```powershell
& $embeddingPython -m scripts.evaluate_report_matching --model $embeddingFolder --pairs data/ml/chandigarh-duplicate-holdout.jsonl --threshold $calibratedThreshold
```

### Test the inspection priority queue

1. Start the database, FastAPI, and Next.js using the local setup above.
   Apply Alembic migrations through revision `0013`.
2. Sign in to [Official report review](http://localhost:3000/reports/official).
   Verify a report with a confirmed pin and a specific category. In an
   isolated test database, use a clearly labeled fixture.
3. Expand **Record inspection evidence**, choose a severity, enter a reason,
   and save with facility proximity **Unknown**. Open the
   [inspection priority queue](http://localhost:3000/reports/official/priority)
   and confirm the report shows **Score N/A**.
4. For a scored review, supply a verified facility within 500 m and its
   source, or document source-backed coverage of the full 500 m area. Use
   clearly labeled simulated facility evidence only in an isolated test
   database. The queue displays the resulting score and its evidence.
   For the pilot, consider hospitals and emergency response facilities with
   location evidence appropriate to the report.

### Submit and track reports in the browser

With FastAPI and Next.js running, open [Citizen reporting](http://localhost:3000/reports)
or use the link on the dashboard. Paste the value of `REPORT_ACCESS_TOKEN`
from your local `.env.report-citizen.local` into the sign-in field.
Run the citizen provisioning command above again when the credential expires.

Enter a description and add a category or the time you observed the issue
if available. Observation times are entered in IST. To attach a location,
choose **Use device location**, place a pin inside the Chandigarh pilot
outline, or enter coordinates. Confirm that the pin marks the incident.
The browser asks for location permission only when requested. If you move
the device pin, it becomes a manual pin and the device accuracy is cleared.

You can attach a JPEG or PNG photo up to 4 MiB. The server decodes the
image and keeps a private JPEG with metadata removed. The
owner and officials can use **View private photo** under **Report details**.
Submit the report and look for it in **My reports**. Sign out to end the
browser session.

The reporting page uses an HttpOnly cookie for the local prototype JWT.
FastAPI verifies the JWT and checks the active token registration, account
role, and report ownership. Next.js needs no signing secret.

### Review reports as an official

With the API running and `REPORT_JWT_SECRET` loaded in your PowerShell
session, issue an official token using the command in the local API setup
above. Open the [official review queue](http://localhost:3000/reports/official)
and sign in with the JWT from `.env.report-official.local`. Open any
report details or attached photo, pick a decision, and enter a reason
the citizen can read. The citizen's own tracking page shows the updated
verification status and latest reason. Decisions are internal to UrbanMind.

Choose **Open report map** from the official queue to view the Chandigarh
H3 detail grid. Select a highlighted cell on the map or choose one from the
list to see its review-status breakdown. **Refresh counts** reads the
latest submissions and review decisions. Separate totals account for
unpinned reports and pins with no match in the current detail grid.
Counts describe submissions and may include multiple reports of the same
issue. The map is available only with official access.

Run `python -m alembic -c backend/alembic.ini upgrade head` using the project
virtual environment and restart FastAPI after updating from an earlier
revision. These features use the existing environment settings.

### Use Cloudinary for new report photos

PostgreSQL is the default for local development. To use Cloudinary, get
the cloud name, API key, and API secret from the Cloudinary Console and
set these values in the Git-ignored root `.env`:

```dotenv
REPORT_PHOTO_STORAGE=cloudinary
CLOUDINARY_CLOUD_NAME=
CLOUDINARY_API_KEY=
CLOUDINARY_API_SECRET=
```

Install the updated backend requirements and run
`python -m alembic -c backend/alembic.ini upgrade head` in the project
virtual environment. Restart FastAPI using the local setup commands so
they load the settings. Next.js needs no Cloudinary credentials.

FastAPI uploads only the normalized JPEG as an authenticated Cloudinary
image. The existing **View private photo** link still checks report
ownership or official access in FastAPI. Existing PostgreSQL photos stay
in PostgreSQL and remain readable. Switching new uploads back to
`postgres` leaves Cloudinary records readable while the matching cloud
credentials remain available.

For a provider smoke test, use a non-sensitive image in an isolated cloud
and database. Verify that the owner and an official can view it and another
citizen cannot. A retry with the original submission ID and contents reuses
the same object. If Cloudinary accepts a file and the database transaction
fails, that retry can attach the object. Reconcile any unattached asset
under `urbanmind-report-` against the database before deleting it.
[Cloudinary authenticated media](https://cloudinary.com/documentation/control_access_to_media)

### Prepare and evaluate defect training data

#### Collect and review the Chandigarh images

1. Put authorized Chandigarh JPEG or PNG photos in
   `data/raw/defects/chandigarh/`. Use a mix of visible defects and intact
   surfaces from different sites. Normalize orientation and handle faces,
   plates, and private details before drawing boxes. Keep all photos of the
   same site or capture sequence in one split.
2. In an approved CVAT workspace, use rectangles named `pothole` or
   `footpath_surface_defect`. Draw a tight box around each visible target.
   Review every image, including positives and intact surfaces. Exclude
   ambiguous images until reviewed. Export **CVAT for images 1.1** and
   extract `annotations.xml` next to the photos. Keep the XML image names
   identical to each photo's path relative to the manifest folder.
3. Make `reviews.csv` in the same folder with this header. Enter one row
   per exported image and record the actual scope of permission in
   `rights`. Set `use_authorized` to `true` only after checking permission.
   Choose `train`, `val`, or `test` for `split` and `positive` or `negative`
   for `review`. Only mark a reviewed image as negative when it contains
   none of the target defects.

```csv
path,capture_group,split,rights,use_authorized,review
```

Run this command from the project root to create the manifest. The
importer uses the existing Python environment and records the CVAT XML
checksum in the manifest. Existing manifests are protected from overwrites.

```powershell
.\.venv\Scripts\python.exe -m ml.import_cvat --xml .\data\raw\defects\chandigarh\annotations.xml --reviews .\data\raw\defects\chandigarh\reviews.csv --output .\data\raw\defects\chandigarh\manifest.json
```

[CVAT for images 1.1 format](https://docs.cvat.ai/docs/dataset_management/formats/format-cvat/)

#### Build the dataset and evaluate a detector

Keep images and the manifest under `data/raw/defects/`. Set `capture_group`
consistently for each site or capture sequence, including nearby or repeated
views that could reveal the same defect. Review boxes and near-duplicates
before choosing splits. The builder also rejects groups and exact decoded
images that cross splits. The manifest records authorization already obtained
for the images.

Each entry in the manifest's `images` array has this shape. The example
is illustrative. Replace it with authorized and reviewed Chandigarh records
and include separate training, validation and held-out test groups.

```json
{
  "path": "photos/example.jpg",
  "capture_group": "example-site",
  "split": "train",
  "city": "Chandigarh",
  "rights": "Example only. Record the actual permission and its scope.",
  "use_authorized": true,
  "boxes": [{"category": "pothole", "xyxy": [20, 30, 110, 100]}]
}
```

From the project root, use the existing backend environment for dataset
preparation. Coordinates are pixel edges from the image's top-left, in
`[xmin, ymin, xmax, ymax]` order. Use an empty `boxes` array for a reviewed
negative. Only enable `--class footpath_surface_defect` when each split has
reviewed examples for that class. For pothole-only training, optionally
append `--rdd-india-zip` and the path to the official **India ZIP nested
inside the full archive**. The India images only enter the training split.

```powershell
.\.venv\Scripts\python.exe -m ml.defect_dataset --manifest .\data\raw\defects\chandigarh\manifest.json --output .\data\ml\chandigarh-defects-v1
.\.venv\Scripts\python.exe -m pytest -q backend/tests/test_defect_dataset.py backend/tests/test_import_cvat.py
```

Training requires a separate CUDA-enabled PyTorch environment and the
YOLOX checkout at `6ddff4824372906469a7fae2dc3206c7aa4bbaee`. The detector
has no verified training runtime or checkpoint yet. Verify the installation
and CUDA availability there. Verify the source, license and hash of the
pretrained weights before loading a checkpoint. Once approved, place the
checkout under `data/ml/YOLOX` and the verified YOLOX-Tiny checkpoint under
`data/ml/checkpoints/`. From the project root in the training environment
use the following commands. These variables belong in the training shell.

```powershell
python -c "import torch; assert torch.cuda.is_available(); print(torch.cuda.get_device_name(0))"
$env:PYTHONPATH = (Get-Location).Path
$env:URBANMIND_DEFECT_DATASET = (Resolve-Path .\data\ml\chandigarh-defects-v1).Path
python .\data\ml\YOLOX\tools\train.py -f .\ml\yolox_exp.py -d 1 -b 4 --fp16 -c .\data\ml\checkpoints\yolox_tiny.pth
python .\data\ml\YOLOX\tools\eval.py -f .\ml\yolox_exp.py -d 1 -b 4 -c .\data\ml\runs\urbanmind-defects-tiny\best_ckpt.pth eval_split val
```

Select and freeze the operating confidence on validation images. The
example below uses the provisional 0.25 default. Substitute the value
selected on validation before evaluating the Chandigarh test set. Retain
the dataset and checkpoint hashes, evaluation log and class-level errors.

```powershell
python .\data\ml\YOLOX\tools\eval.py -f .\ml\yolox_exp.py -d 1 -b 4 -c .\data\ml\runs\urbanmind-defects-tiny\best_ckpt.pth eval_split test report_confidence 0.25
```

[YOLOX custom training documentation](https://yolox.readthedocs.io/en/latest/train_custom_data.html)
· [Pinned YOLOX source](https://github.com/Megvii-BaseDetection/YOLOX/tree/6ddff4824372906469a7fae2dc3206c7aa4bbaee)

#### Run the public RDD2022 pothole benchmark

Place the official India, Japan and Czech ZIPs under
`data/raw/defects/rdd2022-benchmark/`. The importer uses each country's
publicly labeled portion. It trains on India, selects settings on Japan,
and reserves the Czech subset for held-out evaluation. Its metadata records
archive SHA-256 digests and the country used for each split.

```powershell
$rdd = '.\data\raw\defects\rdd2022-benchmark'
.\.venv\Scripts\python.exe -m ml.defect_dataset --rdd-benchmark "$rdd\RDD2022_India.zip" "$rdd\RDD2022_Japan.zip" "$rdd\RDD2022_Czech.zip" --output .\data\ml\rdd2022-potholes-v1
```

Use a separate CUDA environment and the verified checkpoint. The Windows
Python 3.14 wheels install in a separate virtual environment. The GPU check
must succeed before using that environment for training.

```powershell
.\.venv\Scripts\python.exe -m venv .\data\ml\training-venv
$trainPython = '.\data\ml\training-venv\Scripts\python.exe'
& $trainPython -m pip install --index-url https://download.pytorch.org/whl/cu128 'torch==2.10.0+cu128' 'torchvision==0.25.0+cu128'
& $trainPython -m pip install -r .\ml\requirements-training.txt
& $trainPython -c "import torch; assert torch.cuda.is_available(); print(torch.cuda.get_device_name(0))"
```

Add the pinned YOLOX checkout to the training shell's Python path when
running directly from source. Select the operating confidence on Japan
before running the Czech test command. The example uses a provisional
threshold of 0.25.

```powershell
$root = (Get-Location).Path
$env:PYTHONPATH = "$root;$root\data\ml\YOLOX"
$env:URBANMIND_DEFECT_DATASET = (Resolve-Path .\data\ml\rdd2022-potholes-v1).Path
$trainPython = '.\data\ml\training-venv\Scripts\python.exe'
& $trainPython .\data\ml\YOLOX\tools\train.py -f .\ml\yolox_exp.py -d 1 -b 4 --fp16 -c .\data\ml\checkpoints\yolox_tiny.pth max_epoch 50 eval_interval 5
& $trainPython .\data\ml\YOLOX\tools\eval.py -f .\ml\yolox_exp.py -d 1 -b 4 -c .\data\ml\runs\urbanmind-rdd2022-potholes-tiny\best_ckpt.pth eval_split val
& $trainPython .\data\ml\YOLOX\tools\eval.py -f .\ml\yolox_exp.py -d 1 -b 4 -c .\data\ml\runs\urbanmind-rdd2022-potholes-tiny\best_ckpt.pth eval_split test report_confidence 0.25
```

This is a country-held-out benchmark on the public labeled portion of
RDD2022. Chandigarh accuracy still requires an independent local test set.
[Official RDD2022 release](https://doi.org/10.6084/m9.figshare.21431547.v1)

##### Run training in Docker Desktop with WSL2

On the development machine, Windows Application Control blocked the native
PyTorch DLL. Docker Desktop with WSL2 provides a Linux CUDA environment for
the same dataset, weights and experiment code. The container receives only
the training inputs and writes logs and checkpoints to `data/ml/runs/`.

The project machine already has the three country ZIPs, the prepared
dataset, the pinned YOLOX source and the pretrained weights. For a fresh
dataset download, use the country links in the authors' repository.
If those links are unavailable, download the Figshare archive and extract
only its nested `India.zip`, `Japan.zip` and `Czech.zip`. Save the nested
ZIPs as `RDD2022_India.zip`, `RDD2022_Japan.zip` and `RDD2022_Czech.zip`
under the benchmark folder, then run the preparation command above.
[Country downloads](https://github.com/sekilab/RoadDamageDetector)
· [Figshare archive](https://doi.org/10.6084/m9.figshare.21431547.v1)

On a fresh checkout, restore the YOLOX source and pretrained weights as well.

```powershell
New-Item -ItemType Directory -Force .\data\ml\checkpoints | Out-Null
git clone https://github.com/Megvii-BaseDetection/YOLOX.git .\data\ml\YOLOX
git -C .\data\ml\YOLOX checkout --detach 6ddff4824372906469a7fae2dc3206c7aa4bbaee
$weights = '.\data\ml\checkpoints\yolox_tiny.pth'
Invoke-WebRequest -UseBasicParsing 'https://github.com/Megvii-BaseDetection/storage/releases/download/0.0.1/yolox_tiny.pth' -OutFile $weights
$expected = '9083e8c9e2388c0c1ddde44a97f0304a10f8ffc2219943a4b5280d9791b96d9998129c8ba34b5dd2902cfd715fcd8138'
if ((Get-FileHash -LiteralPath $weights -Algorithm SHA384).Hash -ne $expected) { throw 'Unexpected pretrained checkpoint checksum.' }
```

[Published checkpoint checksum](https://github.com/openvinotoolkit/open_model_zoo/blob/master/models/public/yolox-tiny/model.yml)

With Docker Desktop running, use the PowerShell runner from the project root.
If the image is missing, build it with
`docker build -f ml/Dockerfile.training -t urbanmind-rdd-training:2.10-cu128 ml`.
Start with a training-only fit check. The full run requires a matching fit
checkpoint with at least 75% precision, recall and AP50 on the same four
training images. Use a new dataset or run name for each repeated experiment.

```powershell
.\scripts\train_potholes.ps1 -Phase Check
.\.venv\Scripts\python.exe -m ml.defect_dataset --fit-from data/ml/rdd2022-potholes-v1 --output data/ml/pothole-fit-four-v1
.\scripts\train_potholes.ps1 -Phase Fit -RunName pothole-fit-four-v1 -DatasetDirectory data/ml/pothole-fit-four-v1 -Epochs 200
.\scripts\train_potholes.ps1 -Phase Train -RunName rdd2022-adamw-512-v1 -FitRunName pothole-fit-four-v1 -FitDatasetDirectory data/ml/pothole-fit-four-v1 -Epochs 4 -BatchSize 12
Get-Content .\data\ml\runs\rdd2022-adamw-512-v1\japan-validation.json
```

Review the Japan metrics before running the Czech holdout. The test command
reuses the checkpoint and confidence stored in the Japan report.

```powershell
.\scripts\train_potholes.ps1 -Phase Test -RunName rdd2022-adamw-512-v1 -BatchSize 4
```

The training folder contains the evaluated checkpoint (usually
`best_ckpt.pth`), logs and `japan-validation.json`. The separate
`rdd2022-adamw-512-v1-czech` folder contains `czech-test.json` and its log.
[Docker Desktop GPU setup](https://docs.docker.com/desktop/features/gpu/)

##### Evaluate the frozen benchmark checkpoint in Chandigarh

Use a separate authorized set of Chandigarh images with reviewed pothole
boxes and reviewed negatives. Keep the sites out of checkpoint and
confidence selection. Export the CVAT annotations and reviews using the
steps above, with every image marked `test`.

```powershell
.\.venv\Scripts\python.exe -m ml.defect_dataset --manifest .\data\raw\defects\chandigarh\manifest.json --holdout-only --output .\data\ml\chandigarh-pothole-holdout-v1
.\scripts\train_potholes.ps1 -Phase Chandigarh -RunName rdd2022-adamw-512-v1 -BatchSize 4
```

The runner requires a saved Japan validation report with a true positive
and verifies the saved checkpoint and benchmark dataset hashes. A true
positive is only the minimum prerequisite for this evaluation. Review
precision, recall, false positives and mAP before making a deployment
decision. The runner reuses the Japan confidence and writes
`data/ml/runs/rdd2022-adamw-512-v1-chandigarh/chandigarh-test.json` with metrics
and hashes for the checkpoint and holdout metadata. It refuses to reuse
an existing results directory.

##### Footpath development benchmark

Save the Indian Footpath Damage Segmentation Dataset v2 ZIP under the
Git-ignored data directory. The converter verifies the publisher checksum and
uses only the training and validation pairs. [Source and attribution](docs/data_manifest.md#indian-footpath-damage-segmentation-dataset-v2)

```powershell
.\.venv\Scripts\python.exe -m ml.footpath_dataset data/raw/defects/indian-footpath-v2/footpath-v2-verified.zip data/ml/footpath-external-v2
.\scripts\train_potholes.ps1 -Phase Footpath -RunName footpath-pilot-v1 -DatasetDirectory data/ml/footpath-external-v2 -Epochs 6 -BatchSize 8
```

The report is `development-validation.json`. Image-area fractions describe
the annotated pixels. This benchmark needs independent, reviewed Chandigarh
validation before detections can appear in citizen reports or official tools.

##### Refine and compare checkpoints on development data

`-Phase Diagnose` reports localization, duplicate and background errors and recall by box thickness on validation. `-WarmStartRun` verifies the previous report and checkpoint before training with less mosaic and a balanced sampler where backgrounds are available. Refinement defaults to 640 pixels and accepts `-TrainingSize 512` or `-TrainingSize 768`. Refinement selects the checkpoint by validation AP50 and the operating confidence by validation F1. `-Variant Small` uses the verified official YOLOX-S pretrained weights. Keep the same validation images for comparisons.

```powershell
.\scripts\train_potholes.ps1 -Phase Diagnose -RunName footpath-pilot-v1 -DatasetDirectory data/ml/footpath-external-v2 -BatchSize 8
.\.venv\Scripts\python.exe -m ml.footpath_dataset data/raw/defects/indian-footpath-v2/footpath-v2-verified.zip data/ml/footpath-crops-v1 --training-crops-from data/ml/footpath-external-v2
.\.venv\Scripts\python.exe -m ml.defect_training_data merge data/ml/footpath-external-v2 data/ml/footpath-crops-v1 data/ml/footpath-refinement-v1
.\scripts\train_potholes.ps1 -Phase Footpath -RunName footpath-crops-tiny-640-v1 -DatasetDirectory data/ml/footpath-refinement-v1 -WarmStartRun footpath-pilot-v1 -Epochs 6 -BatchSize 8
```

For the pothole expansion, prepare only the China MotorBike training labels and merge them with the original development split. Preserve the original dataset for the reserved Czech fold. [Source and provenance](docs/data_manifest.md#rdd2022-country-benchmark)

```powershell
.\.venv\Scripts\python.exe -m ml.defect_training_data rdd China_MotorBike data/raw/defects/rdd2022-expansion/RDD2022_China_MotorBike.zip data/ml/rdd2022-motorbike-training-v1
.\.venv\Scripts\python.exe -m ml.defect_training_data merge data/ml/rdd2022-potholes-v1 data/ml/rdd2022-motorbike-training-v1 data/ml/rdd2022-potholes-motorbike-v1
```

##### Prepare protected Chandigarh evaluation data

Record the source, reuse permission and capture group for each authorized image. Group repeat views by road segment or footpath, location and capture session. Review each image for the chosen class and retain clearly reviewed negatives, including repairs, shadows, surface markings and intact paths. Keep incomplete reviews out of the holdout. Freeze and record the development checkpoint, confidence and evaluation criteria before opening the local set. Report false positives on negatives as well as AP50, precision and recall. Existing Commons candidates are drafts pending annotation.

Prepare separate single-class `--holdout-only` datasets. Use `-Phase Chandigarh` for potholes and `-Phase FootpathChandigarh` for footpath damage. Pass the separately prepared holdout through `-HoldoutDirectory`. These phases read only the test fold and use the confidence saved on development validation.

## Forecast readiness, early warnings and internal maintenance

Apply the current Alembic migrations and install the pinned backend
requirements. Run the worker from the project root with the project Python.
For a one-shot real-source check, run
`python -m backend.monitoring_worker --once`. Omit `--once` to run the
dedicated APScheduler process. Use `--check-config` to inspect settings without
starting jobs. Set `ENABLE_LOCAL_PM25_SAMPLE=1` and `OPENAQ_API_KEY` in the root
configuration to enable station monitoring. The existing command delegates to
`backend.src.workers.monitoring`. The
PostgreSQL lock prevents a second worker from running concurrently.

`python -m scripts.train_pm25_forecast` checks available hourly history
before training. The home page and Copilot use the coarse CAMS fallback
while a custom station model is unavailable.

For local model research, install `backend/requirements-forecast.txt` in
the existing virtual environment. Use `python -m scripts.collect_pm25_archive`
with `--from` and `--through` to collect bounded, completed archive dates.
Run the trainer with `--residual`, `--output` and `--report` for a
chronological candidate evaluation. See the [model card](docs/model_cards/pm25-six-hour.md) for the observed performance and serving decision.

Open **Early warnings** from the pilot home page. Open **Maintenance**
from Official Review after signing in to simulate repairs, draft and
approve internal tasks, and submit verified resolution evidence.
