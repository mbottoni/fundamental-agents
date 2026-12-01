# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Commands

Everything routes through the `Makefile` (Docker Compose based). `make help` lists all targets.

```bash
make up                # build + start backend:8000, frontend:3000, postgres (host port 5433)
make up-d              # same, detached
make logs-backend      # tail one service
make shell-backend     # bash into the backend container
make restart-backend   # after dependency/env changes (code is bind-mounted + uvicorn --reload)
```

Backend tests:

```bash
make test-backend                          # pytest inside the container
make test-local                            # cd backend && pytest  (needs local deps)
cd backend && pytest tests/test_auth.py                              # one file
cd backend && pytest tests/test_auth.py::TestRegistration::test_x    # one test
cd backend && pytest -k "free_tier"                                  # by name
```

The agent tests (`test_valuation`, `test_risk`, `test_metrics`, `test_recommendation`, `test_peer_comparison`, `test_sentiment`, `test_data_gathering`, `test_synthesis`) are pure and fast — no network, no database. `conftest.py` still loads the app, so they need the full dependency set installed.

Python dependencies are declared in `backend/pyproject.toml` and locked in `backend/uv.lock`. `requirements.txt` and `requirements-dev.txt` are **generated** (exact versions, with hashes); never edit them:

```bash
cd backend && uv sync --frozen && uv run pytest   # tests with the locked versions
make lock                                         # after editing pyproject.toml; commit all the files
make lock-upgrade                                 # take newer versions, on purpose
```

Every push to `main` builds and deploys, so without the lock a release of any package could reach the live site without a change here. CI fails if the lock or the generated files are stale, and the smoke test fails if the image holds anything else (`ops/check-packages.py`). Use the uv version CI pins: another one may format the files differently.

Frontend checks (what CI runs — `.github/workflows/ci.yml`):

```bash
cd frontend && npm run lint && npm test && npm run build && npx tsc --noEmit
cd frontend && npx vitest run src/lib/api.test.ts   # one file
cd frontend && npm run build && npm run test:e2e    # browser tests, on the production build
```

Frontend tests (Vitest and Testing Library) sit beside the code as `*.test.ts(x)`. The **browser tests** (`frontend/e2e`, Playwright) test the production build, so build first or they test the old one. They cover signing up through to reading a report, and run axe on every main page at desktop and phone size: add new pages to that list. `e2e/api.ts` is a made-up API that reports any request it does not know. Give its answers the generated types, so that a renamed field fails the type check. Tests are not retried. Playwright has to support the Ubuntu version of GitHub's `ubuntu-latest` machines, which changes: 1.56 could not install its browser on 26.04. To run them locally, first run `npx playwright install --only-shell chromium`. **`next build` ignores type errors in test files**, but CI's `types-check` job does not: run `npx tsc --noEmit` before pushing. If it complains about files in `.next/types`, they are left over from another branch; build again first. The Vitest config is `.mjs` because the project's module settings cannot read its types. A `useRouter` mock must return the same object each time, or effects that depend on it restart for ever.

Database:

```bash
make migrate                                  # alembic upgrade head
make migrate-create MSG="add foo"             # autogenerate a revision
make db-tables / db-users / db-jobs           # quick psql inspections
make shell-db                                 # psql -U user -d stock-analyzer
```

Production stack, run locally from images built here (needs a `.env.prod`, see `.env.prod.example`):

```bash
make prod-up        # build both images, start api + worker + web + db + a stand-in Caddy on :8080
make prod-up PROD_PORT=18080
make smoke          # what CI runs before pushing an image (ops/smoke-test.sh)
make prod-logs / prod-down
```

## Architecture

**Stack:** FastAPI + SQLAlchemy 2 + Pydantic v2 (Python 3.11) / Next.js 15 App Router + TypeScript + Tailwind / PostgreSQL. Data comes from Financial Modeling Prep (FMP) and NewsAPI.

### The analysis pipeline

`POST /api/v1/analysis/` reuses a recent completed analysis where it can, and otherwise creates an `AnalysisJob` with status `pending` and returns. **Creating the row is the enqueue**: the job table doubles as the work queue (no Celery, no broker). A worker claims it, runs `Orchestrator.run_analysis`, and releases it.

`app/services/job_queue.py` owns the claim logic. A worker takes a row with `FOR UPDATE SKIP LOCKED` (Postgres only — SQLite serialises writers anyway), holds a **lease** by refreshing `locked_at` from a heartbeat thread, and releases it when finished. A lease that stops being refreshed expires and the job is reclaimed rather than abandoned, which is what lets an analysis survive a deploy. Failures are retried up to `ANALYSIS_MAX_ATTEMPTS`; the user-facing `error_message` is only set once a job is genuinely finished with, so a retry in progress does not surface a failure that is about to be undone.

`app/worker.py` is the loop. `main()` handles SIGTERM as Ctrl-C: without a handler, Docker's stop does nothing to a container's first process, and every deploy ended in a kill.  It runs **inline in the API process** by default (`ANALYSIS_WORKER_INLINE=true`) so `make up` still needs one container; production sets it false and runs `python -m app.worker` as its own service, so deploying the API does not interrupt an analysis. `ANALYSIS_WORKER_CONCURRENCY` caps parallel analyses. SEC requests are also spaced out within each process.

Anything the worker runs opens its **own** session (`SessionLocal`) — request-scoped `get_db()` sessions are closed by then, and the worker runs on threads outside the request lifecycle entirely.

`Orchestrator.run_analysis` (`backend/app/agents/orchestrator.py`) gets a company's statements from the SEC, builds the report with `sec_report.build`, and saves it. **It must make no FMP request, take no price and write no `AnalysisSnapshot`.** A snapshot would have neither a price nor a call, and before #125 an analysis without a call could stop the alert sweep for everyone, so it would also be unsafe after a rollback. No usable statements, or no `SEC_CONTACT_EMAIL`, is permanent; `SecUnavailable` is not. The narrative is not used, because its prompt expects a call.

**The agents below made the older reports, and analyses no longer use that pipeline.** It is still here only until it is removed (#67), but some of it is shared: the ratings, and so the new report, use `FinancialMetricsAgent`, `ValuationAgent` and `RecommendationEngine`, so check what uses each part before removing it. Each is a stateless class with a single `run()` that takes and returns plain dicts; they never touch the DB:

1. `DataGatheringAgent` — FMP statements/prices/TTM ratios/profile/segments/dividends + a benchmark series + NewsAPI articles → `raw_data`. The profile and then the income statement are fetched first, one after the other: a ticker without either cannot be analysed, and finding that out costs two requests instead of the whole fan-out (`raw_data["unavailable"]` says why). The rest are fanned out across a thread pool, retried with backoff on 429/5xx, and cached in-process per endpoint (`TTLCache`). A fresh analysis is 15 to 17 FMP requests plus 5 to 10 for peers
2. `FinancialMetricsAgent` — ~30 ratios nested under `metrics["groups"][...]`, computed from annual statements then overlaid with TTM figures where FMP supplies them (`metrics["ttm_metrics"]` lists which)
3. `TechnicalAnalysisAgent` — RSI, MACD, MAs, Bollinger, momentum
4. `RiskAssessmentAgent` — volatility, Sharpe/Sortino, VaR, drawdown over a trailing 252-session window, plus beta regressed against SPY
5. `NewsSentimentAgent` — VADER with a finance lexicon, relevance filtering, and recency weighting. **Optional, and off on the live site**: NewsAPI's free plan does not allow production use, so `NEWS_API_KEY` is unset there. With no articles its average is a placeholder 0: check `analyzed_articles_count` before showing it, because "Neutral" would be a reading nobody made. The pages must not promise news analysis while it is off
6. `ValuationAgent` — two-stage FCFF DCF: discount unlevered FCF at WACC, then bridge to equity via `EV − debt + cash`. It starts from newest revenue times the **median** FCFF margin of three to five years in a row, and grows at the rate revenue did, so one unusual year of cash flow cannot decide the value (#82). It warns when the start is over 2x away from earnings. Returns a sensitivity grid, not just a point estimate
7. `PeerComparisonAgent` — multiples against the peer median and the sector/industry P/E snapshots. Both sides come from FMP's `ratios-ttm` so the comparison is like for like; feeds a relative valuation score into the recommendation. The provider's peer list is alphabetical and mostly symbols the plan refuses, so `DataGatheringAgent` orders it (likeliest to be priced, then nearest in size) and walks down it until five are priced (`price_peers`). With fewer than two there is no comparison, and the summary says why
8. `EarningsAgent` — next report date and the recent surprise record; an imminent report lowers confidence
9. `RecommendationEngine` (`recommendation.py`) — scores six weighted factors into the buy/hold/sell call; run by the orchestrator, not by an agent
10. `NarrativeAgent` — the only model call in the pipeline. Explains the conclusions in prose; disabled without `ANTHROPIC_API_KEY`, and never fatal
11. `SynthesisReportingAgent` — renders the markdown report from all of the above

**Where to be careful:** the DCF must keep its equity bridge and its guard rails (negative FCF in the newest or the typical year, the WACC-vs-terminal-growth spread, negative equity value) — each exists because removing it produces confident nonsense. The recommendation is capped by the valuation factor so quality and growth cannot outvote price entirely.

The orchestrator writes job status at each stage (`pending → gathering_data → analyzing → generating_report → complete | failed`); the dashboard follows it with `GET /api/v1/analysis/{id}?wait_while=<status>` (`lib/followAnalysis.ts`), which waits up to 8 seconds for the status to change. A request that waits must hold no database connection (`_own_job` closes the session) and must be `async`, so that waiting uses no thread. It must also check `is_stopping()` (`core/shutdown.py`): Uvicorn waits for open requests before the app's own shutdown code runs, so a deploy would wait for it with the site down. An analysis already running when the page opens is followed too, but must not lock the form or open its report. Exceptions are caught and turned into a user-facing `error_message` on the job via `Orchestrator._failure_message`; raise `DataUnavailableError` with an explanatory message for anything the user could act on, and `permanent=True` when another attempt cannot change it (unknown ticker, no statements, SEC data not set up): `run_analysis` returns that to the worker, which then does not retry. A failed request is never permanent, even when it leaves the same data missing. Jobs left mid-flight by a restart are **reclaimed and retried** by `_recover_interrupted_jobs`, not failed — the user was charged a daily analysis when the job was created and should not have to spend another.

Reuse happens at two levels inside `start_analysis`, both bounded by `ANALYSIS_REUSE_HOURS` and both skipped when `force=true`: the user's own recent analysis is returned as-is, and failing that any user's recent analysis of the ticker is **copied** into a new job for the requester (`_reuse_existing_analysis`). Nothing in a report depends on who asked for it. **Only new reports are reused (`is_sec_report`)**: the older ones have a price and a call. So a test of reuse needs a job with a new report (`tests/sec_samples.py`), or it passes without testing anything. Give jobs different times when their order matters, because SQLite's are to the second. Rows are copied, never shared — `Report.job_id` is unique and every ownership check keys off the job's owner. The copy's job row is created already `complete`: a `pending` row is the queue entry, so a worker could claim it and run the pipeline anyway. A reused analysis still counts against the free-tier daily cap; exempting it would spend no quota but would turn the free tier into unlimited analyses for any popular ticker.

Each older analysis also wrote an `AnalysisSnapshot` — the recommendation, score and price at that moment. New ones do not. It backs `/api/v1/history/*` (per-ticker history, past-call performance, leaderboard) and the watchlist alerts, and cannot be reconstructed after the fact.

**Two outputs per job:** the markdown `Report.content`, and `Report.chart_data`, a JSON **string** built by `Orchestrator._build_chart_data()`. That dict is the contract for the report page's Recharts components; it is declared as `schemas.ChartData`, serialized in `crud.create_report` and deserialized by a `field_validator` on `schemas.Report`.

New reports get theirs from `sec_report.build` instead. The frontend no longer retypes that shape. `frontend/src/types/api.ts` is **generated** from the OpenAPI document and committed, and `types/index.ts` aliases it — so changing `_build_chart_data` means changing `schemas/chart_data.py` and running `make gen-types`, or CI's `types-check` job fails. `tests/test_chart_data_schema.py` asserts the schema drops nothing the producer emits: a field named wrongly there is silently discarded on serialization, which is worse than no schema at all.

To add something to a report, add it to `sec_report.py`: to the text, and to `chart_data` and `schemas/chart_data.py` if it has a chart. Do not add to the older pipeline. **The home and pricing pages must promise only what a report has**, so change them in the same PR. A browser test looks for old claims. It matches whole words, because "version" contains "rsi". Never show made-up figures for a real company.

**Health:** `GET /healthz` (`app/services/health.py`) is what the deploy gate, the container health check and the uptime check read. It answers 200 with `status` "ok" or "degraded" and says why: database reachable, schema `current` (or `ahead`, a rollback), and a worker alive. A standalone worker writes a `WorkerHeartbeat` row every `WORKER_HEARTBEAT_SECONDS`; an idle queue otherwise looks the same with a worker as without one. It makes no provider call, and must not gain one: it is polled every few seconds against a 250-request daily quota.

**Background work:** a periodic asyncio task in `lifespan` sweeps every watchlist for alerts (`ALERT_SWEEP_MINUTES`, 0 disables). It runs the blocking evaluation in a worker thread and survives its own failures. A changed call is told once: the last two analyses go on disagreeing until the next one, so the check is for an alert since the latest, as well as the 24-hour limit. An analysis without a call is skipped, so only older analyses can raise an alert. One error here stops the sweep for every user. **The sweep must make no FMP request.** Price-target alerts were removed (#128): `WatchlistItem` keeps the two target columns, unused, so that no saved target is deleted and a rollback still works. Saved alerts of that kind are still shown.

**Verifying against the live API:** unit tests stub all HTTP, so FMP field names and endpoint paths are only checked by running the pipeline for real. `Orchestrator(...).data_agent.run(ticker)` plus the agents, with no DB, is enough to catch a renamed field — that is how the `dividends` endpoint 404 and the zero-interest-coverage issue were found.

### Production stack

`docker-compose.prod.yml` runs four services (and a backup job): `api` and `worker` (the backend image; the worker is `python -m app.worker`), `web` (Next.js standalone) and `db`. It has no `build:` sections: the server holds the compose file, `site.caddy`, two scripts and `.env.prod`, and pulls `ghcr.io/mbottoni/fundamental-agents-{api,web}:${IMAGE_TAG}`.

- **The server and its Caddy are shared with terror-reco**, so a mistake here can take down someone else's site. terror-reco's stack owns ports 80 and 443, creates the `edge` network and imports `/opt/caddy-sites/*.caddy`; nothing here may publish a port. Only `api` and `web` join `edge`, under aliases of their own (`fundamental-agents-*`), and every service keeps a `mem_limit`.
- **`site.caddy` reaches that Caddy only through `ops/install-site.sh`**, which validates the whole configuration and puts the old file back on failure. Keep the `__SITE_ADDRESS__` placeholder: `{$SITE_ADDRESS}` would be terror-reco's address. `ops/edge` is the stand-in used locally and in CI, with a neighbour site the smoke test checks is never harmed.
- **Caddy waits up to 10 seconds for a container that is being replaced**, instead of answering 502. It may only try again when it could not connect, because then nothing was sent. Keep the `lb_retry_match` that allows no method: Caddy's own rule resends a `GET` whose connection drops, every 250 ms. That was 40 requests in a test, and some of ours spend the FMP quota. Anything that checks the site has to wait longer than 10 seconds, or a wait looks like no answer. Do not use a named snippet or a global option in `site.caddy`: the Caddy is shared.
- **One hostname.** Caddy sends `/api/*` and `/healthz` to the API and everything else to the frontend, so the browser never makes a cross-origin request and the backend's `/docs` and `/openapi.json` are not reachable from outside. `SITE_ADDRESS` in `.env.prod` is the only place the domain appears.
- **Nothing the frontend needs may be a `NEXT_PUBLIC_*` runtime variable.** Next.js writes those into the bundle at build time; setting them on the container does nothing. The API base is the relative path `/api/v1` (a build argument in `frontend/Dockerfile`), and checkout navigates to the URL the backend returns rather than loading Stripe with a publishable key. Both were bugs of exactly this kind.
- **One API process.** No gunicorn, no worker count: analyses run in the `worker` service, and the in-process cache, the alert sweep and the start-up migration each need to exist once.
- **Both Dockerfiles have a `dev` and a `prod` stage**; `prod` is last, so a plain `docker build` gives the deployable image, and `docker-compose.yml` asks for `dev`. Both production images run as an unprivileged user.
- `next/image` needs `sharp`, or it silently serves originals. Next 15 finds it by itself and ignores `NEXT_SHARP_PATH`, which 13.5 needed. Keep our version the same as the one Next installs, so that there is one copy. Only the smoke test checks that the image can resize.

### Deploying

`docs/deployment.md` is the guide. In short: a push to `main` runs `.github/workflows/ci.yml` (tests, then `images`, then `deploy`). `images` builds both images and runs `ops/smoke-test.sh`, which starts the real `docker-compose.prod.yml` behind the stand-in Caddy and checks health, routing, a register-and-sign-in round trip, image resizing and non-root users; nothing is pushed to GHCR unless it passes. `deploy` (skipped until the `DEPLOY_URL` variable exists) uses the composite action in `.github/actions/deploy`, shared with the manual deploy/rollback workflow `deploy.yml`, and waits for `/healthz` to report `ok` **with the version just deployed**: "ok" from the previous version is not success.

A change to the compose file, `site.caddy`, `install-site.sh` or either Dockerfile is tested by running `make prod-build && make smoke`, not by reading it.

### API layer

One module per resource in `app/api/v1/endpoints_*.py`, each exporting `router`, wired up with a prefix in `app/main.py`. Auth is JWT via `Depends(get_current_user)` from `app/api/deps.py`.

**Every provider-backed endpoint must require auth.** Without it the deployment is an open proxy to a paid market-data key; `tests/test_endpoint_auth.py` walks the route list, so a new unauthenticated one fails CI.

All FMP traffic goes through `app/core/market_data.py` — retries with backoff on 429/5xx, per-endpoint TTL caching, and an optional Redis backend via `REDIS_URL`. Do not add a local `_fmp()` helper to an endpoint module.

**Provider usage** is counted in `MarketDataClient.request`, once per attempt and before the answer is known: a retry spends quota, and a timeout may have. The client only touches an in-memory counter (`core/usage.py`). Each process runs a `UsageFlusher` (`services/provider_usage.py`) that adds its counts to the `providerusages` table every few seconds and when it stops, so the total covers the API and the worker. Rows are per hour and the total is the last 24 to 25 hours, because when the provider's own day ends is not known: it can overstate what was spent, never understate it for that reason. Keep the upsert adding in the database and the rows in sorted order; the PostgreSQL test fails on lost counts or a deadlock without them. `python -m app.manage usage` prints it.

**The provider budget** keeps `PROVIDER_PREMIUM_RESERVE` of `PROVIDER_DAILY_QUOTA` for premium accounts. It limits interactive requests. Analyses and the alert sweep make no FMP request, so it must not limit them:
- **Interactive requests** (`core/budget.py`) are refused at the moment a request would be sent, after the cache, so cached data keeps working. The default is *limited*. `note_premium` lifts it for a premium account's request, so **every router that can reach the provider needs it** (`spends_quota` in `main.py`; a test reads the modules). It must stay `async`, or what it sets never reaches the endpoint, and pool threads need `copy_context()`. `BudgetExhausted` becomes a 503; `get_many` turns it into a missing entry.

**SEC filings** (`core/sec.py`, `core/sec_statements.py`) are the source for new reports and ratings (#67): free to reuse, with the SEC named as the source. **Analyses, the ratings and DCF scenarios use them**; `python -m app.manage sec <ticker>` prints them.
- Nothing is sent without `SEC_CONTACT_EMAIL`. The address goes only to the two SEC hosts, so redirects are not followed, and it must never be logged or committed. Do not give the tests a real one. Requests are spaced out, and a 403 or 429 is never retried. After one, that process sends nothing for 15 minutes: users can now cause requests, and the next one would be a retry.
- `build_statements` turns raw facts into rows with the field names the agents read. **A figure that is not found is left out, never 0.** The agents follow the same rule: without debt or cash there is no DCF, EV/EBITDA or ROIC (a reported 0 is still used). Debt with no interest figure costs the risk-free rate, not 0%, and interest is added back to cash flow for every year or for none, because a change in what is reported would look like growth. Growth from a loss has no rate. Two loss-making years in a row get the lowest profit-growth score: left out, they would be scored on revenue alone.
- **A reported figure can be wrong for its name, so look at every year, not just the newest.** Oracle tagged `LongTermDebt` as 0 in 2022 while owing $75.9bn, and Flowserve tags `Revenues` as 0 every year beside $4.7bn of contract revenue (2025). So a revenue of 0 is used only when no other revenue tag has another figure; a net income of 0 is kept, because it can be right. `LongTermDebt` includes the part due within a year for Apple but not for Adobe. Sony's IFRS `Borrowings` leaves out its short-term ones. So a debt total is dropped when another debt figure for that day (or, under IFRS, its parts added up) is over 25% larger, or when that ambiguity matters. After changing these rules, compare every year of many real companies before and after: made-up facts found neither problem.
- Tags are tried for each year separately, flows must cover about a year, and the latest filed value wins. Rows can be in another currency (`reportedCurrency`): never combine them with a dollar price.
- **Rows are consecutive years**, because the agents work out growth by position: they stop at a missing year or a change of year end. When profit is newer than revenue there are no rows at all (Morgan Stanley's revenue stopped at 2014 under the tags then read). Nothing here checks the newest year against today's date.
- Only the years in the latest reports are restated for a stock split, so per-share figures stop where the share count changes by over 20% in a year. They also go when EPS times shares is ten times off net income (wrong unit), and gross profit and cost go when they do not add up to revenue.
- **The approved score is `agents/rating.py`. `/api/v1/ratings` uses it, and so do new analyses, through the new report (below).** It has a business rating, a price rating and a fixed table, with no call unless both exist. The price rating and the call come from one user's typed-in price: never put them in a report that can be shared. Companies with neither current assets nor current liabilities (all five banks and lenders among 39 companies, and no others) and statements over 550 days old get no rating. Statements not in dollars, and 20-F filers (a US-listed share may not equal one ordinary share), get no price rating. The DCF does not count: `estimate_value` shows it at 8% to 10%, with no market data, and there is no range unless all three rates give a value. It is in the currency of the statements and is compared only with a price that can be compared. The free cash flow yield uses newest revenue times the **median** margin of three years (the newest year alone with fewer), so one odd year cannot decide it: five years hid lasting falls (Oracle's calls improved), and plain averages marked down growing companies. The rating's cut-offs were chosen on the companies they were tried on, so do not describe the calls as validated.
- **DCF scenarios** (`agents/scenario.py`, `GET /ratings/{ticker}/scenario`) run `ValuationAgent` with a user's own assumptions, so its checks on the company still apply. An assumption out of range is refused with a reason, never moved to the nearest allowed one. That is a 200 with no value, not an error. Compare the two rates only through `too_close()`, which rounds: 0.0602 - 0.0302 is just under 0.03. The page works a value out on request, not as someone types, because the rate limit is 30 requests a minute for the whole site.
- **The new report is `agents/sec_report.py`, which every new analysis uses.** It must never take a price or hold a call: reports are copied between users. It asks for a price only if `rate_price` would accept one, and otherwise says why not. A company's name comes from outside, so it goes through `_plain`, or it could add a link or heading to the report. `ChartData.sec` is empty in older reports, and those still have to open. After changing the report, build it for many real companies and read a few, including one that cannot be rated: every test passed while Sony's asked for a price that would be refused.
- **Entered prices** (`EnteredPrice`, `endpoints_ratings.py`) are private. Every query needs a `user_id`, the price goes in the body (URLs are logged), and nothing else may read them, above all nothing that writes a report. A price must be from the last 30 days; one saved earlier gives no current call, only the saved one. Validation errors leave out the input, Sentry gets no bodies or local variables, and database errors hide their values (`hide_parameters`): keep all three.
- **Holdings** (`Holding`, `services/portfolio.py`, `/api/v1/portfolio`) are private in the same way, and no provider is asked for anything: the call shown is the one saved with the user's price. URLs name a holding by id, because a ticker in a logged URL would say what someone owns, and another user's holding gets the same 404 as one that does not exist. Totals and weights use only prices from the last 30 days, and leave out both the cost and the value of the rest. A price and its date are always sent together, even to clear them.
- **Agreeing with each other does not make figures right: compare them with the filing's visible tables**, and read the row labels. That found Salesforce's depreciation tag covering only its fixed assets ($1.2bn of $3.6bn). So the largest depreciation and amortisation total is used, and none when its parts add up to over 5% more. The parts are never added up to make a total. A negative cost of revenue, interest or depreciation is dropped, because it could be a wrong sign or a net figure. Known limit: an interest figure can be net of interest income (PepsiCo), and interest paid is too different to check it with.
- Raise `FORMAT` in `sec.py` when the rows change. For Apple's 2026 year, 15 of 16 ratios matched FMP's to within 0.1%; EBITDA margin did not (0.7% apart, probably a different definition). No other company has been compared.

**FMP gotchas:**
- The app targets the `/stable` API (`https://financialmodelingprep.com/stable`), which takes `?symbol=AAPL` query params, not the legacy `/api/v3/{path}/AAPL` form.
- Out-of-plan endpoints answer with **HTTP 200 and a plain-text body**, not an error status. The client detects those (`PLAN_RESTRICTED`) so a feature can say it needs a different plan instead of rendering "no results". `company-screener` and `batch-quote` are restricted on the current plan, and `earnings` caps `limit` at 5.
- **The plan covers only some symbols**, and a symbol outside it gets **HTTP 402** on an endpoint that works for others. That is `PLAN_RESTRICTED` too. It is not only foreign listings: `ratios-ttm` is refused for many ordinary US companies (KDP, ORCL, IBM), and for MNST so are `quote`, the income statement and prices, while `profile` answers. A profile is not evidence that a ticker can be analysed.
- **A wrong endpoint or field name does not raise; the value is just empty.** `.get("priceEarningsRatio")` returns None for ever. This left the whole market page, 11 of the comparison's values and four sections of the report's chart data empty while every test passed, because the stubs had made-up names too. The stub in `test_endpoints_data.py` answers only exact endpoint names, with the field names seen in real answers: check both against the provider before adding to it. In tests of the chart data, use the agents' real output.
- Names that differ from what one would guess: `biggest-gainers`, `biggest-losers`, `most-actives`, `sector-performance-snapshot` (needs a trading day as `date`). `quote` and `profile` say `changePercentage`, the movers `changesPercentage`. `search-symbol` matches symbols only and `search-name` names only. ROE, ROA, ROIC and EV/EBITDA are in `key-metrics`, not `ratios`. An `interestCoverageRatio` of 0 can mean there is no figure.
- Revenue segmentation rows hold the segments in `data`; the numbers beside it (`fiscalYear`) are not revenue. Read named fields, never "every number in the row".
- `profile` answers for many symbols whose quote the plan refuses, carries a price, and is cached for six hours: the curated lists use it.
- A refusal is cached for a day (`TTL_RESTRICTED`); failures are not cached at all. `PLAN_RESTRICTED` is falsy, so `if not data` still works, but **`data is None` does not catch it** and returning it from an endpoint serialises as `{}`: check for it by name.

### Auth, tiers, and payments

- Access token + refresh token, both HS256 (`app/core/security.py`); `generate_timed_token`/`verify_timed_token` back email verification and password reset (emails are logged to console when SMTP is unset).
- **Every kind of token is signed with the same key, so check what one is for**, not only its signature: use `decode_access_token`, `decode_refresh_token` or `verify_timed_token`, never `jwt.decode`. Refresh tokens and the tokens in emailed links used to work as logins (#41).
- **Setting a password ends the account's other sessions and cancels its reset links. Signing out everywhere ends every session and cancels the links too.** All of these raise `User.token_version`, which sign-in tokens and reset links carry as `ver`, so anything that makes one needs `user.token_version`. Verification links do not use it. A token without `ver` counts as 0, so the deploy that added it signed nobody out. When a password is set, compare and raise the version in one `UPDATE` (`set_user_password`), or two requests could both use one reset link. Changing a password on the Account page returns new tokens, and the page must keep them or that device is signed out too, so it uses `replaceTokens` (see Frontend). A wrong current password is a 400, because the website takes a 401 or 403 as being signed out. Code from before #130 ignores the version, so a rollback that far brings ended sessions back until their tokens expire.
- **A refresh token works once, except for a repeat soon after** (`crud_session.py`). Each sign-in has a `SignInSession` row. Its tokens carry its id (`sid`), and its refresh tokens also carry a `turn`, so anything that signs someone in must use `_start_session`. Give it the `token_version` that was checked, read before anything is saved: a commit makes SQLAlchemy read the account again, and a reset since the check would then let the new tokens live on. Deleting the row ends that session at once, because `get_current_user` looks for it.
  - The last token still works for two minutes after it is used (`REPEAT_ALLOWED`), because an answer can be lost. Keep this longer than the website's 30-second limit. A repeat must not extend it. A token used again after that, or one from an earlier turn, ends only that session.
  - Compare and raise the turn in one `UPDATE`. If it is read first, a slow request can move the session back, and only one test notices: overlapping requests on PostgreSQL pass, because they all write the same number.
  - Log Out ends its own session on the server (`POST /auth/log-out`). It takes the refresh token of any turn, because the access token may have run out, and always answers 204, so it shows nothing about a token.
  - A token without `sid` is from before #41's sessions, or from older code during a rollback. It still works, and refreshing it starts a session.
- **Never log an email address: use the user's id.** The rate limiter's key holds one too. Development prints unsent emails on purpose, so `tests/test_private_logs.py` runs as production.
- **An email address is one account, however it is capitalised.** `User` stores it stripped and lower-cased (a `validates` hook), `crud.get_user_by_email` normalises what it is given, and a unique index on `lower(email)` backs both. Look users up by address only through that function: tokens issued earlier may hold the original capitals.
- `get_current_user` has a deliberate side effect: **verified** accounts whose address is listed in `settings.PREMIUM_EMAILS` are force-upgraded to `subscription_status = "active"` on every request. The setting defaults to empty and must stay that way: a default address is published with the source and granted premium wherever the variable is forgotten. Verification is required because registering an address does not prove owning it.
- Free tier is capped at `FREE_TIER_DAILY_ANALYSES` (default 3) — enforced in `endpoints_analysis.start_analysis` via `crud.count_user_analyses_today`, returning 429. The frontend duplicates the number as `FREE_ANALYSIS_LIMIT` in `dashboard/page.tsx`.
- Stripe subscription status is updated through the webhook in `endpoints_stripe.py`.
- `REGISTRATION_MODE` (`open` / `invite` / `closed`) gates `POST /auth/register`; `invite` admits only `REGISTRATION_ALLOWLIST`. It exists because of the provider quota. The provider budget now keeps a reserve for premium accounts, but free accounts still share what is left of 250 requests a day. `GET /auth/registration` is public so the sign-up page can say so before the form is filled in.
- Rate limiting lives in `app/core/rate_limit.py`, not in slowapi: slowapi's middleware resolves routes by walking `app.routes` for an `.endpoint`, and this Starlette version nests included routers under `_IncludedRouter`, so it silently exempted every API route. `RateLimitMiddleware` counts per caller — per **user** when a valid access token is present, per client address otherwise. Anything added to `EXEMPT_PATHS` bypasses it entirely (health checks and the Stripe webhook). The address fallback is only meaningful when the app runs with `--forwarded-allow-ips`, which `docker-compose.prod.yml` sets; without it every request behind Caddy shares one bucket.

### Schema management

Models use `TableNameMixin` (auto `__tablename__` = lowercase class name + "s") and `TimestampMixin` from `app/db/base_class.py`; every model must be imported in `app/db/base.py` so `Base.metadata` and Alembic autogenerate see it.

**Alembic is the only thing that changes the schema.** The API's `lifespan` calls `upgrade_to_head()` (`app/db/migrate.py`) before anything else, so a deploy migrates itself, and a failed migration stops the process rather than serving requests against the wrong schema. `create_all()` survives only in `tests/conftest.py`, for the in-memory SQLite engine; do not bring it back to start-up, where it hid broken migrations by creating whatever they missed.

Adding or changing a column means a new revision: `make migrate-create MSG="..."`, then read what autogenerate wrote. `make migrate-check` (`alembic check`) fails on drift, and `tests/test_migrations.py` does the same in CI against real PostgreSQL with nothing ignored — SQLite hides differences in types, defaults and constraints.

Three things about `migrate.py` that are easy to undo by accident:
- **A database newer than the code is left alone** (`schema_state() == "ahead"`). That is what a rollback looks like; Alembic cannot upgrade from a revision it cannot find, and refusing to start would make every rollback an outage.
- **The app opts out of `alembic.ini`'s logging config** (`config.attributes["configure_logger"]`). Applied inside the running app it replaces the app's handlers.
- **Only the API migrates.** The standalone worker waits for the schema (`worker.wait_for_schema`); `env.py` also takes a PostgreSQL advisory lock, so two processes starting together cannot both run a revision.

Revisions 0001–0004 are idempotent (they skip what already exists) because the first databases were built by `create_all()`. New revisions do not need to be.

### Frontend

- Never call `axios` directly — import the configured singleton from `@/lib/api`. It attaches the bearer token from `localStorage` and, on 401, refreshes the token once while queueing concurrent failures; a failed refresh forces logout and redirect to `/login`.
- **Tabs share the tokens, so they take turns to replace them** (`inTurn` in `lib/api.ts`, with the browser's locks). A tab first checks whether another has already saved new ones, so one refresh serves them all. Send anything that ends this session and answers with new tokens through `replaceTokens`: it keeps its turn until they are saved. Otherwise another tab could be refused in between, fail to refresh and sign this browser out, as a password change did (#131). **Never refresh inside a turn**, because it would wait for itself, and keep the time limit on the refresh, because every tab waits for it. After an answer, check that the saved tokens have not changed: saving over them could sign someone back in after they signed out. Older browsers have no locks and rely on these checks.
- **`logout` ends the session on the server too; `forget` only forgets it in this browser**, for when the server has already ended or refused it. `logout` must not wait for the server: the tokens go at once, and `endSession` reads the refresh token before that. It uses `fetch` with `keepalive`, so that closing the tab should not stop it.
- Surface API errors with `getErrorMessage` from `@/lib/errors` (it flattens both FastAPI `detail` strings and Pydantic validation arrays).
- **The site runs React 19, but the unit tests run React 18.** Next 15's App Router has its own React, and the installed one is still 18, because `@headlessui/react` (unused) does not accept 19. So a difference between the two can only show in the browser tests.
- **To compare pages before and after a change, make the window tall enough and take a normal screenshot.** A full-page one changes the window's size. The Chart page's charts are animated, and it caught them part of the way through being drawn, so lines, areas and bars looked missing. Compare pixels too, and take the "before" picture twice to see what varies by itself.
- A page that calls `useSearchParams` needs a `<Suspense>` around the part that does, or the build fails.
- **Load a page's data with `useApi`** (`hooks/useApi.ts`, on SWR), and make changes with `api`. What it loads stays in memory after a sign-out, so **every key starts with the user's id**. Without it, the next person on the same tab sees the last one's portfolio: never call `useSWR` directly. If loading again fails, what is on the page stays, so **after a delete, take the data off the page with `setData` before reloading**. `setData` also cancels a load in progress, so do not use it to add to a list that may still be loading. Only an outage (no answer, a 502 or a 504) is tried again: a 429 or 503 is sent on purpose. Use `fixed` for what never changes, such as a report. Market, Screener, Compare, Lists and Chart still load their own data, because they are due to be rebuilt or removed (#67).
- **Only a 401 or 403 signs a user out** (`isSignInRefused`), both when checking who is signed in and when refreshing the token. Any failure used to, so a deploy's brief 502 deleted the login of anyone loading a page. Other failures are retried, then `isUnavailable` makes `RequireAuth` show a message with "Try again". Use `RequireAuth` on signed-in pages rather than checking `isAuthenticated`: it is also false when the check failed.
- The report's charts are in `src/components/charts/`, one per file. Their shared colours, grid and axis text are in `chartTheme.ts`, and their number formats in `format.ts`. To check that a change there does not alter the report, compare its HTML and a screenshot before and after in a browser.
- **The report's charts are a separate download** (`ReportCharts.tsx`, through `next/dynamic`), which takes a report's first load from 310 to 181 kB. Do not import anything that uses Recharts into the report page itself. Keep the `.catch` on the import: a deploy replaces these files, and without it a page that is already open would fail as a whole. They load when the page opens, not on scrolling, because of printing.
- **A calendar day, such as `2026-06-01`, is not a time.** `new Date` reads it as midnight UTC, which is the day before in the Americas. Use `monthAndDay`, or show it as it is. CI runs in UTC, so test dates in other time zones too (`dates.test.ts`).
- **Every field needs a name**: a `<label>` connected with `htmlFor`, or an `aria-label`. axe accepts example text (`placeholder`) as one, but it disappears as someone types, so axe will not find these for you. `globals.css` outlines whatever the keyboard is on. Tailwind's `outline-none` is a solid, see-through outline, not `none`: a check for a visible one has to look at its colour.
- **Bars must start at 0, so use `barDomain` for their scale.** When every value is negative, Recharts leaves 0 out, and Snowflake's smallest losses looked far too small. Draw the zero line (`ZERO_LINE`) too when there are losses: on a phone, Recharts can leave out the number 0. A missing value has no bar, and is named beside the chart.
- **A report with `chart_data.sec` is a new one**, and `SecReportCharts` shows its charts. The rest of `ReportCharts` is for older reports, which must still open, and change only where a chart was misleading. New reports can be in any currency: use `fmtAmount`, because `fmtCurrency` and `fmtLarge` assume dollars. Years are placed by their whole date, because two can end in one calendar year.
- **A chart needs its figures as text too.** Use `ChartTable`, unless they are already shown. Pass `isAnimationActive={!reducedMotion}` (`useReducedMotion`) to anything Recharts animates: it does not check the device's setting, and the CSS rule cannot stop JavaScript.
- For small text, the lightest grey for a white background is `text-gray-500`, and the darkest for a dark one is `text-gray-400`. Coloured text on white needs the 700 shade. The browser tests run axe.
- A `page.tsx` may export only the page. `tsc` finds another export only after a build has run, so put components that tests import in `src/components`.
- The menu's links are in `AppNav` once. After adding one, check it in a browser at 1024 to 1300 pixels as well as on a phone: a seventh link pushed "Log Out" off the screen at 1100, and neither the tests nor the phone check noticed.
- Auth state lives in the `useAuth` context (`src/hooks/useAuth.tsx`); pages are client components that redirect to `/login` when `!isLoading && !isAuthenticated`.
- Two visual modes share one stylesheet: app pages (dashboard, report, chart) are dark and use the `.glass-card` / `.input-field` / `.text-gradient` component classes in `src/styles/globals.css`; marketing pages (landing, pricing) are light and use `.btn-primary` / `.btn-secondary` with the `brand-*` palette.

## Configuration

`app/core/config.py` is a `pydantic-settings` model with **no defaults** for `SECRET_KEY` (≥32 chars), `DATABASE_URL`, the FMP key, and the two Stripe keys — a missing one raises at import time, before FastAPI starts. The root `.env` is what `docker-compose` feeds to the backend container; `backend/.env` is for running outside Docker.

**Production is explicit.** `ENVIRONMENT=production` (set by `docker-compose.prod.yml`) makes `Settings` refuse to start on a value left at its development default — a non-https `FRONTEND_URL`, a placeholder `SECRET_KEY`, SQLite, or a Stripe key that disagrees with `STRIPE_LIVE` — and reports every problem at once. It also turns off the interactive docs, the localhost CORS origins, and the printing of unsent emails to the log (their bodies carry working reset and verification links). Add to `production_settings_must_be_real` when a new setting has a default that would be wrong on a live site. Without email configured, an operator verifies an account with `python -m app.manage verify <email>` and resets a password with `reset-link <email>`, whose output is a working link: never run it where the output is recorded. Anything whose only result is an email must first check `email.can_deliver()` (503 if not), before looking up the account, so it never says an email was sent when it was not and never shows whether an account exists. Do not log addresses there. The reset email is sent **after** the answer (`BackgroundTasks`): otherwise the time taken shows whether an account exists. `deliver()` keeps its timeout and checks the certificate, which `starttls()` does not do by default. `ops/setup-email.sh` turns email on with Gmail: the password goes through standard input, never a command line. Each of its steps calls `restore` by name, because an `ERR` trap does not run when the command that fails is inside a function.

`tests/conftest.py` therefore sets those env vars via `os.environ.setdefault` **before** importing the app, then swaps in an in-memory SQLite engine through `app.dependency_overrides[get_db]`. Keep those two blocks ahead of any app import when editing test setup.

## Notes

`README.md` predates the current code: it documents 5 agents (there are 7) and omits the dashboard, watchlist, compare, screener, chart, and market endpoints. Prefer the source.
