# Deployment

How this project is deployed: Docker Compose on the server it shares with [terror-reco](https://github.com/mbottoni/terror-reco), shipped by GitHub Actions on every push to `main`.

`docker-compose.prod.yml` runs the API, the analysis worker, the Next.js frontend and Postgres 17. It has no Caddy: **terror-reco's Caddy** owns ports 80 and 443, obtains the certificates, and serves both sites.

## Sharing the server

| | |
|---|---|
| Shared | The machine and its backups, the Caddy container, and the Docker network `edge`, which terror-reco's stack creates |
| Separate | Compose project, database, database dumps, `.env.prod`, directory, deploy user and SSH key |

- Only `api` and `web` join `edge`, under the aliases `fundamental-agents-api` and `fundamental-agents-web`. If the network does not exist this stack refuses to start.
- `site.caddy` is this app's site. On each deploy `ops/install-site.sh` fills in `SITE_ADDRESS`, writes the result to `/opt/caddy-sites/fundamental-agents.caddy`, runs `caddy validate` on the **whole** configuration and reloads Caddy. If either step fails it puts the old file back and the deploy fails. This matters because a broken file there would stop Caddy from starting the next time it restarts, and take terror-reco down with it. Do not edit that file by hand.
- `site.caddy` must never use Caddy's own `{$SITE_ADDRESS}`: in the shared Caddy that is terror-reco's address.
- Each service has a memory limit, 2.4 GB in total. The server had 2.8 GB available when they were set (2026-11-28). Measured locally: about 260 MB for the whole stack when idle, and a 106 MB peak for one process gathering AAPL's data and running the metrics, technical, risk and peer agents.

What sharing costs: if the server or that Caddy is down, both sites are. Rolling **terror-reco** back to a version from before it had the import and the network takes this site offline. And the separate deploy users keep the two deploys out of each other's way, but do not isolate the apps: access to Docker is access to the whole server, so either deploy key can control both.

## Deploying

**Deploying is `git push origin main`.** The CI workflow (`.github/workflows/ci.yml`) then runs:

| Job | What it does |
|-----|--------------|
| `backend-test` | The test suite, with a PostgreSQL service for the tests only PostgreSQL can run (queue locking, exact schema drift) |
| `frontend-build` | Lint and build |
| `types-check` | Regenerates the frontend's API types and fails if the committed file is stale |
| `images` | Builds both images, then runs `ops/smoke-test.sh`: the real compose file and site behind a stand-in for the shared Caddy, with production settings. Pushes to GHCR only from `main`, and only if the smoke test passed |
| `deploy` | Copies `docker-compose.prod.yml`, `site.caddy`, `ops/backup.sh` and `ops/install-site.sh` to the server, pulls the new images, restarts the stack, installs the site, and fails the run unless `/healthz` reports `ok` **for the commit just deployed** |

The `deploy` job is skipped until the `DEPLOY_URL` variable is set, so the repository can be worked on before a server exists.

The images are `ghcr.io/mbottoni/fundamental-agents-api` and `ghcr.io/mbottoni/fundamental-agents-web`, tagged with the commit sha and `latest`. The API and the worker are the same image.

### What the smoke test checks

`ops/smoke-test.sh <tag> [expected-version]` starts the stack from a scratch directory laid out like the server and requires:

- a second site on the same Caddy to keep answering, including after Caddy restarts, while a duplicate address, an invalid address and a broken site file are each refused and the old file put back;
- only `api`, `web` and Caddy to be on the shared network, and every service to have a memory limit;
- `/healthz` through Caddy to report `ok`: database reachable, migrations applied, worker alive;
- the version reported to be the commit that was built;
- `/` to answer, `/api/*` to reach the backend, `/docs` and `/openapi.json` not to;
- an account to register and sign in (Caddy, API and Postgres in one request);
- the worker to stop cleanly when Docker asks, instead of being killed;
- `next/image` to return a resized image;
- the API image to hold exactly the locked Python packages;
- every app container to run as a non-root user;
- no `localhost:8000` in the frontend bundle.

Run it by hand after `make prod-build` with `make smoke`.

## Rolling back, or deploying without a commit

Actions → *Deploy a chosen version* → *Run workflow*, and enter the full commit sha of a green run on `main`. Or:

```bash
gh workflow run deploy.yml -f image_tag=<sha>
```

It runs the images CI already built for that commit, with that commit's compose file and site, and applies the same health check. Commits from before the shared server are refused: their stack has its own Caddy, which would fight the running one for ports 80 and 443. Images from the last three days stay on the server, so a recent rollback downloads nothing.

**It does not roll the database back.** Migrations only run forward. An older image on a newer schema starts: the app leaves a database newer than itself alone, and `/healthz` reports `"migrations": "ahead"`, which counts as healthy. It works as long as the revisions in between only added things. Before rolling back across a revision that removed or renamed something, read `backend/alembic/versions/` between the two commits.

## What lives where

| Thing | Location |
|-------|----------|
| Code, compose file, `site.caddy` | this repository |
| Ports 80 and 443, the `edge` network, the import of `/opt/caddy-sites` | the terror-reco repository |
| This app's installed site | `/opt/caddy-sites/fundamental-agents.caddy` on the server |
| `DEPLOY_HOST`, `DEPLOY_SSH_KEY`, `DEPLOY_KNOWN_HOSTS` | GitHub Actions secrets |
| `DEPLOY_URL` (the site's origin; the health check uses it) | GitHub Actions variable |
| App secrets, `SITE_ADDRESS`, the database password | `/opt/fundamental-agents/.env.prod` on the server |
| Database | `fundamental-agents_pgdata` Docker volume on the server |
| Database dumps | `/opt/fundamental-agents/backups/` on the server, and the bucket once configured |
| TLS certificates, for both sites | `terror-reco_caddy_data` Docker volume on the server |

## Setting up the server

terror-reco's side comes first: its stack must be deployed with the `edge` network and the `/opt/caddy-sites` import (see "Other apps on this server" in its deployment guide). That deploy recreates Caddy, so terror-reco is unreachable for a few seconds.

1. Check it is in place:

   ```bash
   docker network inspect edge --format '{{.Name}}'
   docker exec terror-reco-caddy-1 grep import /etc/caddy/Caddyfile
   ```

2. A `deploy-fa` user in the `docker` group, owning `/opt/fundamental-agents` and `/opt/caddy-sites`. It is not terror-reco's `deploy` user: `docker login` and `docker logout` share one file per user, so two deploys at once could log each other out halfway through a pull. Docker may already have created `/opt/caddy-sites` as root; this also changes its owner:

   ```bash
   adduser --disabled-password --gecos "" deploy-fa
   usermod -aG docker deploy-fa
   install -d -o deploy-fa -g deploy-fa /opt/fundamental-agents /opt/caddy-sites
   install -d -m 700 -o deploy-fa -g deploy-fa /home/deploy-fa/.ssh
   ```

3. A key pair for deploys. The private half becomes the `DEPLOY_SSH_KEY` secret; the public half goes in `/home/deploy-fa/.ssh/authorized_keys` (mode 600, owned by `deploy-fa`). Not terror-reco's key:

   ```bash
   ssh-keygen -t ed25519 -N "" -C "github-deploy" -f deploy_key
   ssh-keyscan -t ed25519 <server address>     # this output is DEPLOY_KNOWN_HOSTS
   ```

4. `/opt/fundamental-agents/.env.prod`, mode 600, owned by `deploy-fa`. Start from `.env.prod.example`. The stack needs at least:

   ```bash
   SITE_ADDRESS=example.com
   FRONTEND_URL=https://example.com
   SECRET_KEY=<python3 -c "import secrets; print(secrets.token_urlsafe(64))">
   POSTGRES_PASSWORD=<openssl rand -hex 24>
   FINANCIAL_MODELING_PREP_API_KEY=...
   STRIPE_SECRET_KEY=sk_test_...
   STRIPE_WEBHOOK_SECRET=whsec_...
   PREMIUM_EMAILS=
   REGISTRATION_MODE=invite
   REGISTRATION_ALLOWLIST=you@example.com
   ```

   `POSTGRES_PASSWORD` is placed inside the database URL, so keep it to letters and digits. Use Stripe **test** keys until the go-live checklist is done.

5. Point the name's `A` record at the server. Caddy asks for the certificate as soon as the site is installed, so the name must resolve first.
6. In GitHub: the three `DEPLOY_*` secrets, the `DEPLOY_URL` variable (`https://example.com`), and an environment named `production`.
7. Push to `main`, or run the `CI` workflow by hand.

**To move to a server of its own**, something there has to play terror-reco's part: a Caddy on ports 80 and 443 that creates `edge` and imports `/opt/caddy-sites/*.caddy`. `ops/edge` is a minimal example of one, for local use: it publishes plain HTTP only and keeps no certificates. `EDGE_CADDY_CONTAINER` and `EDGE_SITES_DIR` in `.env.prod` tell `install-site.sh` where to find it.

The first start creates the database and applies every migration. Then run one real analysis: the test suite stubs every provider call, so this is the first time the deployed code talks to the market-data provider.

When the domain changes, update `SITE_ADDRESS`, `FRONTEND_URL`, `DEPLOY_URL` and the Stripe webhook endpoint together.

## Settings

Read from `.env.prod`. The app refuses to start without the ones marked Yes.

| Variable | Required | Default | Description |
|----------|----------|---------|-------------|
| `SECRET_KEY` | Yes | -- | Signs access, refresh, reset and verification tokens. At least 32 characters |
| `FINANCIAL_MODELING_PREP_API_KEY` | Yes | -- | Market data. The current plan allows 250 requests a day; a fresh analysis costs 20 to 27 |
| `NEWS_API_KEY` | No | empty | Headlines for the sentiment stage. **Leave it empty unless the NewsAPI plan allows production use; the free plan does not.** Empty: analyses leave news out, and its weight in the score goes to the other factors |
| `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET` | Yes | -- | Stripe. The webhook endpoint is `https://<domain>/api/v1/stripe/webhook`. Send it `checkout.session.completed`; `customer.subscription.` `created`, `updated`, `deleted`, `paused` and `resumed`; and `invoice.` `paid`, `payment_succeeded` and `payment_failed`. Others are ignored. A restricted key also has to be able to read subscriptions. The customer portal has to be turned on in Stripe's dashboard. Give each deployment its own Stripe account or sandbox: this version matches accounts by random keys, but older ones use account numbers, which are only unique within one database. With those, an event from another deployment could change the wrong account |
| `POSTGRES_PASSWORD` | Yes | -- | Used by the `db` service and to build `DATABASE_URL` for the API and worker |
| `SITE_ADDRESS` | Yes | -- | The hostname Caddy serves. No scheme |
| `FRONTEND_URL` | Yes in practice | `http://localhost:3000` | The site's origin. Links in emails and Stripe return URLs are built from it; left at the default, they point at localhost |
| `STRIPE_LIVE` | No | `false` | Set to `true` only with live keys. The app refuses to start if this and the key disagree, so test keys are a decision and a live key cannot slip in |
| `STRIPE_PREMIUM_PRICE_ID` | For payments | -- | The Stripe Price of the premium plan. Without it checkout answers 503 |
| `PREMIUM_EMAILS` | Optional | empty | Comma-separated addresses that always get premium, once the address is verified. Without email configured, verify it by hand (see *What production refuses*) |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `EMAILS_FROM_ADDRESS` | Optional | -- | Outgoing email. Unset, nothing is sent: no verification, no password reset. See *What production refuses* for verifying by hand |
| `ANTHROPIC_API_KEY` | Optional | -- | Turns on the written summary at the top of each report |
| `SENTRY_DSN` | Optional | -- | Error tracking. Unset means off |
| `REGISTRATION_MODE` | Set it | `open` | `open`, `invite` (only the addresses in `REGISTRATION_ALLOWLIST`) or `closed`. Start a new deployment on `invite` |
| `REGISTRATION_ALLOWLIST` | With `invite` | empty | Comma-separated addresses allowed to sign up |
| `FREE_TIER_DAILY_ANALYSES` | No | `3` | Daily analyses for a free account |
| `RATE_LIMIT_PER_MINUTE` | No | `30` | Requests a minute per signed-in user, or per address when signed out |
| `ANALYSIS_REUSE_HOURS` | No | `12` | A completed analysis of a ticker is reused, for anyone, for this long |
| `ANALYSIS_WORKER_CONCURRENCY` | No | `2` | Analyses the worker runs at once |
| `SEC_CONTACT_EMAIL` | **For analyses and ratings** | empty | The contact the SEC [asks automated clients to give](https://www.sec.gov/os/accessing-edgar-data). Sent to the SEC, and nowhere else, with every request. Empty: no request is made |
| `PROVIDER_DAILY_QUOTA` | No | `250` | Requests a day the FMP plan allows. Change it with the plan; `0` turns off the warning and the limits |
| `PROVIDER_PREMIUM_RESERVE` | No | `100` | How many of them are kept for premium accounts |
| `PROVIDER_USAGE_WARN_PERCENT` | No | `80` | Log a warning when this share has been used |
| `PROVIDER_USAGE_FLUSH_SECONDS` | No | `5` | How often each process stores its counts |
| `DELETION_RECORD_DIR` | Set by the compose file | -- | Where the record of deleted accounts is kept. Without it, no account can be deleted in production |
| `ALERT_SWEEP_MINUTES` | No | `60` | How often watchlists are checked for alerts. The compose file sets 0 on the worker so only the API sweeps |
| `LOG_LEVEL` | No | `INFO` | |
| `REDIS_URL` | No | -- | Not needed with one API process |

Set by the compose file, not by hand: `ENVIRONMENT=production`, `DATABASE_URL`, `ANALYSIS_WORKER_INLINE=false`, and `IMAGE_TAG`, which each deploy appends to `.env.prod` so a reboot brings back the deployed version.

### What production refuses

With `ENVIRONMENT=production` the API and the worker stop at start-up, naming every problem at once, if:

- `FRONTEND_URL` is not an `https://` origin;
- `SECRET_KEY` is a placeholder from an example file;
- `DATABASE_URL` points at SQLite;
- `STRIPE_SECRET_KEY` is a live key without `STRIPE_LIVE=true`, or the reverse.

Production also serves no `/docs`, `/redoc` or `/openapi.json`, allows no localhost CORS origin, and never writes an unsent email to the log: those emails carry working reset and verification links. Without email configured, asking for a password reset answers that nothing was sent.

**To turn email on with Gmail**, which needs no domain, create a Gmail account for the site, turn on 2-Step Verification, and create an app password at <https://myaccount.google.com/apppasswords>. An app password gives access to the whole mailbox, so do not use your own. Then, on your own computer and in a private terminal:

```bash
bash ops/setup-email.sh root@<server>
```

It asks for both, without showing the password. A test email has to be accepted before anything is saved, and the old settings go back if the API is not healthy afterwards. Do not run it during a deploy. Gmail limits how much it sends and does not tell the site about bounces, so use a provider with your own domain if there are many users.

Until then, do these by hand:

```bash
$C exec api python -m app.manage verify you@example.com
$C exec api python -m app.manage reset-link you@example.com
$C exec api python -m app.manage users
```

`reset-link` prints a link that sets a new password and works once, within an hour. Whoever has it can take over the account, so run it in a private terminal and give the link only to the account's owner. Setting a new password signs the account out everywhere and cancels its other reset links.

## Operating it

On the server, from `/opt/fundamental-agents`:

```bash
C="docker compose -f docker-compose.prod.yml --env-file .env.prod"
$C ps                         # what is running, and whether it is healthy
$C logs -f api worker         # the app's logs
$C exec db psql -U app app    # the database
curl -s https://<domain>/healthz
```

`/healthz` answers 200 with `"status": "ok"` or `"degraded"` and says which part is wrong:

| Field | Values |
|-------|--------|
| `database` | `true` / `false` |
| `migrations` | `current`, `behind` (the API has not migrated it; look at the API's log), `ahead` (a rollback) |
| `worker` | `ok`, `stale` (not seen for 90 seconds), `missing` (never seen: is the `worker` container running?) |
| `version` | the commit the running image was built from |

With no worker, every analysis stays `pending`. `$C up -d worker` starts it; jobs that were claimed by a worker that died are picked up again once their lease expires (five minutes).

### Provider requests

```bash
$C exec api python -m app.manage usage
```

This prints how many requests went to FMP over the last 24 hours, across the API and the worker, and for each endpoint how many were throttled, refused by the plan or failed, and how often the cache answered instead. The count can be up to an hour generous, since it is kept by the hour. When it passes `PROVIDER_USAGE_WARN_PERCENT` of `PROVIDER_DAILY_QUOTA`, the log says so once. It is this app's own count: anything else using the same API key is not in it. A process that is killed loses its last few seconds of counts.

Part of the quota is kept for premium accounts (`PROVIDER_PREMIUM_RESERVE`). Once the last 24 hours' total reaches the rest:

- free accounts get cached data only. A page that needs a new request says the shared allowance is used up;
- premium accounts carry on, and are never refused here, so they can use up the whole quota.

Analyses use SEC filings, and the alert sweep needs no market data, so neither is limited by this. Analyses need `SEC_CONTACT_EMAIL`: without it, every new analysis fails and says that company filings are not set up.

## Backups

The `backup` service (`ops/backup.sh`) runs `pg_dump` every night at 03:00 UTC into `/opt/fundamental-agents/backups/` on the server, keeps the newest 14, and takes one at start-up if there is none from today. Each dump is written under a temporary name and checked with `pg_restore --list` before it is kept, so an interrupted dump never looks like a finished one.

The database holds accounts, subscription state and the `AnalysisSnapshot` history: what the model recommended and the price at that moment. Those rows cannot be rebuilt afterwards.

**These dumps are on the same server as the database.** They cover a bad migration or a mistaken delete, not the loss of the server. For an off-box copy, create a bucket on S3-compatible storage and add to `.env.prod`:

```bash
BACKUP_S3_BUCKET=fundamental-agents-backups
BACKUP_S3_ENDPOINT=https://<account id>.r2.cloudflarestorage.com
BACKUP_S3_ACCESS_KEY_ID=...
BACKUP_S3_SECRET_ACCESS_KEY=...
# BACKUP_S3_PROVIDER=Cloudflare   # or AWS, Backblaze, Other
```

then `$C up -d backup`. Every later dump is uploaded too, and copies older than 60 days are removed.

```bash
$C exec backup sh /backup.sh once      # take a dump now
$C exec backup sh /backup.sh verify    # restore the newest dump into a scratch database and compare
$C logs backup                         # what ran, and any UPLOAD FAILED / BACKUP FAILED
```

The first dump after a brand-new deploy can be of an empty database, taken before the API had created the tables. Run `once` after the first deploy, or wait for 03:00.

**To restore for real** (this replaces the live data; stop everything that writes first):

```bash
$C stop api worker
$C exec -e PGHOST=db -e PGUSER=app backup sh -c 'dropdb app && createdb app && pg_restore --no-owner -d app /backups/<file>.dump'
$C exec -T -e PGHOST=db -e PGUSER=app backup psql -v ON_ERROR_STOP=1 -d app <<'SQL'
SELECT setval('users_id_seq', greatest((SELECT last_value FROM users_id_seq), extract(epoch FROM now())::bigint - 1700000000));
SQL
# Stop here unless that printed a number in the tens of millions or more.
$C start api worker
```

Only `backup.sh` knows where the database is, so these commands need `PGHOST` and `PGUSER`. Stop if one of them fails.

**Do not skip the `setval`, and run it before starting the site.** A restore also puts back PostgreSQL's counter for account numbers. Without this, a new account gets the number of one made after the backup, which is now missing. Stripe's events are now matched by a random key, which is never used again, and never by the number. But versions from before the key use the number, so if you roll back to one, the new account could be given **someone else's premium and billing page** (#142). Logs use the number too. The new numbers come from the time, so that a second restore of the same backup does not use the first one's numbers again. Stripe sends an event again for a while if the site does not answer, so stopping it for this is safe.

CI takes a dump and restores it on every run, as part of the smoke test. It also runs **the commands above, taken from this guide**, against the real images, and checks that a deleted account that came back is listed and that no account number is used again. So keep the line "To restore for real" with its code block just below it.

**Never remove the `records` volume** (`docker compose down -v` does). Without it, nothing shows which accounts were deleted. If the app cannot write to it, no account can be deleted. It is on this server only, so it is lost with the server (#32).

**Restoring a backup brings back accounts that were deleted after it was made**, and their data with them. Accounts made after the backup are missing, though their owners may still be paying. So after a restore:

1. Check that the `setval` above was run before the site started. If not, stop the site: new accounts may have numbers that were used before.
2. See which deleted accounts came back:

   ```bash
   $C exec api python -m app.manage deleted-accounts
   ```

   It compares the accounts' random keys with a record of deleted accounts. The record is in storage of its own (the `records` volume), which a restore does not touch. The command changes nothing, and ends with an error if anything needs looking into.
   - **"Deleted accounts that are back"** were deleted, and the restore brought them back. **There is no safe tool to delete them again yet.** Do not delete rows by hand, because that cancels nothing at Stripe.
   - **"Unconfirmed"** accounts may never have been deleted, because the server may have stopped in between. Check each one.
   - **A warning about other keys** means that the backup may be from before account keys (#144). Then every account has a new key, and deleted ones could be back **without being listed**.
   - **"Record kept since"** is when the record began. Accounts deleted before that are not in it. If this date is later than you expect, the record was lost.

   **Never delete an account by its number**, such as one from a log.
3. Compare the subscriptions in Stripe with the accounts. The app never cancels one only because its account is missing.

The site tells people that copies in backups are deleted as newer ones replace them, normally within 60 days. Change that text (`DeleteAccount.tsx` and `account-deleted/page.tsx`) if backups are kept for longer. Both limits only apply when new backups are made: if backups stop, old copies stay.

## Running the production stack locally

```bash
cp .env.prod.example .env.prod     # then set SITE_ADDRESS=:80 and FRONTEND_URL=http://localhost:8080
make prod-up                       # builds both images, starts the stack on :8080
make prod-up PROD_PORT=18080       # if 8080 is taken
make smoke                         # the checks CI runs, against the images just built
make prod-down
```

`SITE_ADDRESS=:80` makes Caddy serve plain HTTP and ask for no certificate. The Caddy is the stand-in in `ops/edge`, which also serves a second site: `curl -H 'Host: neighbour.test' localhost:8080`.

## Uptime check

`.github/workflows/uptime.yml` asks `<DEPLOY_URL>/healthz` for a healthy answer every five minutes, from GitHub's network. Three failed attempts over about a minute open an issue labelled `outage`, assigned to the repository owner, so GitHub sends an email. While the site stays down it adds one comment an hour; the first healthy check records the recovery time and closes the issue. It does nothing until `DEPLOY_URL` is set.

It is a floor, not a full monitor: GitHub often runs scheduled workflows several minutes late, and stops scheduling them after 60 days without a commit. To test the alert:

```bash
gh workflow run uptime.yml -f url=https://example.invalid/healthz
```

## Not set up yet

Tracked in the [roadmap](https://github.com/mbottoni/fundamental-agents/issues/54): off-box backup storage, the data plan (#67) and its licences (#46), and the Stripe webhook (#45). Until then, keep `REGISTRATION_MODE` on `invite` or `closed`, and Stripe test keys.
