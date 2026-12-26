#!/usr/bin/env bash
# Start the production stack from two images and check that it actually works.
#
#   ops/smoke-test.sh <image-tag> [expected-version]
#
# Run by CI before an image may be pushed, and by hand after `make prod-build`
# (tag: local). It uses the real docker-compose.prod.yml, site.caddy and
# install-site.sh, laid out the way the server holds them, behind a stand-in for
# the Caddy shared there (ops/edge), so what passes here is what is deployed:
# a compose file that cannot start, a Caddy route that points nowhere or an
# image that needs something it does not contain all fail here, not in
# production.
#
# No provider is called: the keys are placeholders, and nothing in start-up
# or in /healthz makes a request to one.
set -euo pipefail

TAG="${1:?usage: smoke-test.sh <image-tag> [expected-version]}"
EXPECTED_VERSION="${2:-}"
PORT="${SMOKE_PORT:-18080}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
WORK="$(mktemp -d)"
BASE="http://127.0.0.1:${PORT}"

cp "$ROOT/docker-compose.prod.yml" "$ROOT/site.caddy" "$ROOT/ops/install-site.sh" "$WORK/"
# The deploy copies ops/backup.sh to the server as backup.sh, beside the
# compose file, which mounts it into the backup service.
cp "$ROOT/ops/backup.sh" "$WORK/backup.sh"
mkdir -p "$WORK/backups" "$WORK/sites"
chmod 755 "$WORK" "$WORK/sites"
cat > "$WORK/.env.prod" <<EOF
SITE_ADDRESS=:80
FRONTEND_URL=https://smoke.example.com
SECRET_KEY=$(openssl rand -hex 40)
POSTGRES_PASSWORD=$(openssl rand -hex 16)
FINANCIAL_MODELING_PREP_API_KEY=smoke-test-placeholder
STRIPE_SECRET_KEY=sk_test_placeholder
STRIPE_WEBHOOK_SECRET=whsec_placeholder
PREMIUM_EMAILS=
EOF

export EDGE_NETWORK=fa-smoke-edge EDGE_SITES_DIR="$WORK/sites"
export EDGE_CADDY_CONTAINER=fa-smoke-edge-caddy-1

edge() {
  HTTP_PORT="$PORT" docker compose --project-name fa-smoke-edge \
    -f "$ROOT/ops/edge/docker-compose.yml" "$@"
}
compose() {
  IMAGE_TAG="$TAG" \
    docker compose --project-name fa-smoke --project-directory "$WORK" \
    -f "$WORK/docker-compose.prod.yml" --env-file "$WORK/.env.prod" "$@"
}

failed=0
fail() { echo "FAIL: $*"; failed=1; }
pass() { echo "ok:   $*"; }

finish() {
  status=$?
  if [ "$status" -ne 0 ] || [ "$failed" -ne 0 ]; then
    echo "----- container status -----"; compose ps -a || true; edge ps -a || true
    echo "----- shared Caddy (last 40 lines) -----"; edge logs --no-color --tail 40 || true
    for service in api worker web backup; do
      echo "----- $service (last 40 lines) -----"
      compose logs --no-color --tail 40 "$service" 2>&1 | grep -v "alembic.runtime.plugins" || true
    done
  fi
  compose down --volumes --remove-orphans >/dev/null 2>&1 || true
  # Second: its network cannot be removed while the app is still on it.
  edge down --volumes >/dev/null 2>&1 || true
  # On Linux the dumps belong to the container's postgres user, so removing
  # them can fail. A leftover temp directory must not fail the test.
  rm -rf "$WORK" 2>/dev/null || true
  [ "$status" -eq 0 ] && [ "$failed" -eq 0 ] || exit 1
}
trap finish EXIT

# The public images (Postgres, Caddy) are fetched if this machine lacks them.
# The two app images never are: `--pull never` makes a missing one an error,
# so the test can only ever run the images just built, not whatever the
# registry has under the same tag.
compose pull --quiet db
edge pull --quiet
# The order on the server: the shared Caddy is there first, then the app
# starts, then its site is installed.
edge up -d
compose up -d --pull never
bash "$WORK/install-site.sh"

# "ok" means the database answers, the migrations ran and the worker is alive.
body=""
for _ in $(seq 1 60); do
  body="$(curl -fsS -m 5 "$BASE/healthz" 2>/dev/null || true)"
  if echo "$body" | grep -q '"status":"ok"'; then break; fi
  sleep 3
done
if echo "$body" | grep -q '"status":"ok"'; then pass "/healthz through Caddy: $body"
else fail "/healthz never reported ok. Last answer: ${body:-<none>}"; exit 1; fi

if [ -n "$EXPECTED_VERSION" ]; then
  if echo "$body" | grep -q "\"version\":\"$EXPECTED_VERSION\""; then pass "the image reports version $EXPECTED_VERSION"
  else fail "expected version $EXPECTED_VERSION in $body"; fi
fi

status_of() { curl -s -o /dev/null -m 10 -w '%{http_code}' "$@"; }

code="$(status_of "$BASE/")"
[ "$code" = "200" ] && pass "the frontend answers on /" || fail "GET / returned $code"

# The office is the default (#158). Behind Caddy, Next.js takes its own
# address as the site's, so a redirect must keep the one the browser used.
# Next.js writes 127.0.0.1 as localhost.
moved="$(curl -s -o /dev/null -m 10 -w '%{http_code} %{redirect_url}' "$BASE/dashboard")"
case "$moved" in
  "307 $BASE/office" | "307 http://localhost:$PORT/office") pass "/dashboard opens the office, on this site" ;;
  *) fail "GET /dashboard gave '$moved', expected '307 $BASE/office'" ;;
esac

# 401, not 404 or 502: the request reached the API and was refused for lack
# of a token, which proves the /api route.
code="$(status_of "$BASE/api/v1/auth/me")"
[ "$code" = "401" ] && pass "/api/* reaches the backend" || fail "GET /api/v1/auth/me returned $code, expected 401"

for path in /docs /openapi.json; do
  code="$(status_of "$BASE$path")"
  [ "$code" = "404" ] && pass "$path is not reachable from outside" || fail "GET $path returned $code, expected 404"
done

# The other site on the shared Caddy. Its address comes from a variable this
# app also has, so a site.caddy that used that variable would collide with it.
neighbour() { curl -s -m 5 -H 'Host: neighbour.test' "$BASE/" 2>/dev/null || true; }
[ "$(neighbour)" = "neighbour ok" ] && pass "the other site on the shared Caddy still answers" \
  || fail "the other site stopped answering: $(neighbour | head -c 200)"

# A bad site must be refused, put back as it was, and harm neither site, even
# if Caddy restarts afterwards and loads whatever is on disk.
refused() { # description, command...
  local what="$1" before after; shift
  before="$(cat "$WORK/sites/fundamental-agents.caddy")"
  if "$@" >/dev/null 2>&1; then fail "$what was accepted"; else pass "$what is refused"; fi
  after="$(cat "$WORK/sites/fundamental-agents.caddy")"
  [ "$before" = "$after" ] && pass "  and the previous site file is back" || fail "  but the site file was left changed"
}
refused "an address another site already uses" \
  env SITE_ADDRESS=http://neighbour.test bash "$WORK/install-site.sh"
refused "an address that is not one" \
  env SITE_ADDRESS='a.test { respond hi }' bash "$WORK/install-site.sh"
cp "$WORK/site.caddy" "$WORK/site.good"
echo "not_a_directive {" >> "$WORK/site.caddy"
refused "a site file Caddy cannot read" bash "$WORK/install-site.sh"
cp "$WORK/site.good" "$WORK/site.caddy"
edge restart >/dev/null 2>&1
for _ in $(seq 1 20); do [ "$(neighbour)" = "neighbour ok" ] && break; sleep 1; done
[ "$(neighbour)" = "neighbour ok" ] && [ "$(status_of "$BASE/healthz")" = "200" ] \
  && pass "both sites are up after Caddy restarts" || fail "a site is down after Caddy restarted"

# Only what Caddy has to reach is on the shared network.
on_edge="$(docker network inspect "$EDGE_NETWORK" --format '{{range .Containers}}{{.Name}} {{end}}' | tr ' ' '\n' | grep . | sort | tr '\n' ' ')"
[ "$on_edge" = "fa-smoke-api-1 fa-smoke-edge-caddy-1 fa-smoke-web-1 " ] \
  && pass "only api, web and Caddy are on the shared network" || fail "on the shared network: $on_edge"

for service in api worker web db backup; do
  limit="$(docker inspect "fa-smoke-$service-1" --format '{{.HostConfig.Memory}}')"
  [ "$limit" -gt 0 ] && pass "$service is limited to $((limit / 1048576)) MB" || fail "$service has no memory limit"
done

# A real request through the whole path: Caddy, the API, Postgres.
email="smoke-$(date +%s)@example.com"
code="$(status_of -X POST "$BASE/api/v1/auth/register" -H 'Content-Type: application/json' \
  -d "{\"email\":\"$email\",\"password\":\"SmokeTest123\"}")"
[ "$code" = "201" ] && pass "an account can be registered" || fail "register returned $code, expected 201"
code="$(status_of -X POST "$BASE/api/v1/auth/login" -d "username=$email&password=SmokeTest123")"
[ "$code" = "200" ] && pass "and can sign in" || fail "login returned $code, expected 200"

# A deploy replaces the containers one by one. What is asked for in between has
# to wait for the new one and then work, not get a 502. Both of these are sent
# while the container is stopped.
gap() { # service, then the curl arguments of each request, separated by --
  local service="$1" n=0 args=(); shift
  compose stop "$service" >/dev/null 2>&1
  rm -f "$WORK"/gap.*
  for arg in "$@" --; do
    if [ "$arg" != "--" ]; then args+=("$arg"); continue; fi
    n=$((n + 1))
    curl -s -o /dev/null -m 30 -w '%{http_code} after %{time_total}s' "${args[@]}" > "$WORK/gap.$n" &
    args=()
  done
  sleep 1
  compose start "$service" >/dev/null 2>&1
  wait
}
gap api "$BASE/api/v1/auth/me" -- -X POST "$BASE/api/v1/auth/login" -d "username=$email&password=SmokeTest123"
case "$(cat "$WORK/gap.1")" in "401 "*) pass "a read waits while the API is replaced ($(cat "$WORK/gap.1"))" ;;
  *) fail "a read while the API is replaced got $(cat "$WORK/gap.1"), expected 401" ;; esac
case "$(cat "$WORK/gap.2")" in "200 "*) pass "a sign-in waits while the API is replaced ($(cat "$WORK/gap.2"))" ;;
  *) fail "a sign-in while the API is replaced got $(cat "$WORK/gap.2"), expected 200" ;; esac
gap web "$BASE/login"
case "$(cat "$WORK/gap.1")" in "200 "*) pass "a page waits while the frontend is replaced ($(cat "$WORK/gap.1"))" ;;
  *) fail "a page while the frontend is replaced got $(cat "$WORK/gap.1"), expected 200" ;; esac

# A backup nobody has restored is a hope, not a backup. Take a dump of the
# database that now holds that account, restore it into a scratch database
# and compare every table with the live one.
if compose exec -T backup sh /backup.sh once >/dev/null 2>&1 \
   && compose exec -T backup sh /backup.sh verify 2>&1 | grep -q "restore check passed"; then
  pass "a dump can be taken and restored"
else
  fail "the backup could not be taken or did not restore"
  compose logs --no-color --tail 20 backup || true
fi

type="$(curl -s -o /dev/null -m 20 -w '%{content_type}' -H 'Accept: image/webp,*/*' \
  "$BASE/_next/image?url=%2Fmountain.jpg&w=640&q=75")"
[ "$type" = "image/webp" ] && pass "next/image resizes (sharp is present)" || fail "image optimisation returned '$type', expected image/webp"

for service in api worker web; do
  uid="$(compose exec -T "$service" id -u)"
  [ "$uid" != "0" ] && pass "$service runs as uid $uid" || fail "$service runs as root"
done

# What was tested is what is locked, and what is locked is what is running.
if packages="$(compose exec -T api pip freeze | python3 "$ROOT/ops/check-packages.py" "$ROOT/backend/requirements.txt" 2>&1)"; then
  pass "the image has the locked packages ($packages)"
else
  fail "the image does not match backend/requirements.txt: $packages"
fi

# The API address is compiled into the bundle. A localhost address there means
# every browser would call the visitor's own machine.
if compose exec -T web sh -c 'grep -rlq "localhost:8000" .next server.js' 2>/dev/null; then
  fail "the frontend bundle contains localhost:8000"
else
  pass "the frontend bundle has no localhost address"
fi

# A rehearsal of the worst day: an account is deleted, the API is replaced, and
# then an older backup is restored with the guide's own commands. The record of
# deleted accounts has its own storage, which only the real image and compose
# file can test: the app must be able to write to it, it must outlive the
# container, and a restore must not touch it.
healthy() {
  for _ in $(seq 1 60); do
    if curl -fsS -m 15 "$BASE/healthz" 2>/dev/null | grep -q '"status":"ok"'; then return 0; fi
    sleep 2
  done
  return 1
}
deleted_accounts() { compose exec -T api python -m app.manage deleted-accounts 2>/dev/null; }
sql() { compose exec -T db psql -U app -d app -qAtc "$1"; }

if report="$(deleted_accounts)" && echo "$report" | grep -q "Accounts in the record: 0"; then
  pass "the record of deleted accounts is open and empty"
else fail "the record of deleted accounts is not ready: $report"; fi

key="$(sql "select account_key from users where email = '$email'")"
compose exec -T backup sh /backup.sh once >/dev/null 2>&1
dump="$(compose exec -T backup sh -c 'ls -1t /backups/app-*.dump | head -1' | tr -d '\r')"
dump="$(basename "$dump" .dump)"
highest="$(sql "insert into users (email, hashed_password, subscription_status) values ('lost@example.com', 'x', 'free') returning id")"

token="$(curl -s -m 15 -X POST "$BASE/api/v1/auth/login" -d "username=$email&password=SmokeTest123" \
  | sed -E 's/.*"access_token":"([^"]+)".*/\1/')"
code="$(status_of -X POST "$BASE/api/v1/auth/delete-account" -H "Authorization: Bearer $token" \
  -H 'Content-Type: application/json' -d '{"password":"SmokeTest123"}')"
[ "$code" = "204" ] && pass "an account can be deleted, so the record can be written" \
  || fail "deleting an account returned $code, expected 204"

compose up -d --pull never --force-recreate --no-deps api >/dev/null 2>&1
healthy || fail "the site did not come back after the API was replaced"
if report="$(deleted_accounts)" && echo "$report" | grep -q "Accounts in the record: 1, confirmed: 1"; then
  pass "the record outlives the container, and nothing has come back"
else fail "after the API was replaced, the record says: $report"; fi

# Taken from the guide, so that what is tested is what someone would run.
awk '/^\*\*To restore for real/ {on=1} on && /^```bash/ {code=1; next} code && /^```/ {exit} code' \
  "$ROOT/docs/deployment.md" | sed "s#<file>#$dump#" > "$WORK/restore.sh"
grep -q "pg_restore.*$dump.dump" "$WORK/restore.sh" && grep -q setval "$WORK/restore.sh" \
  || fail "the restore commands were not found in docs/deployment.md"
# Not inside an `if`: there, bash ignores `set -e`, and a failed step would only
# show if it was the last one.
set +e
(C=compose; set -e; . "$WORK/restore.sh") >"$WORK/restore.log" 2>&1
restored=$?
set -e
if [ "$restored" = "0" ] && healthy; then pass "the guide's restore commands work"
else
  fail "the guide's restore commands failed: $(tail -5 "$WORK/restore.log")"
  compose start api worker >/dev/null 2>&1 || true
  healthy || true
fi

[ "$(sql "select count(*) from users where email = '$email'")" = "1" ] \
  && [ "$(sql "select count(*) from users where email = 'lost@example.com'")" = "0" ] \
  && pass "the database is the one from the backup" || fail "the backup was not what was restored"
if report="$(deleted_accounts)"; then
  fail "the command says nothing came back, but an account did: $report"
elif echo "$report" | grep -A1 "DELETED ACCOUNTS THAT ARE BACK" | grep -q "$key" \
  && ! echo "$report" | grep -q WARNING; then
  pass "the deleted account that came back is listed"
else fail "the deleted account that came back is not listed: $report"; fi
next="$(sql "insert into users (email, hashed_password, subscription_status) values ('next@example.com', 'x', 'free') returning id")"
[ "$next" -gt "$highest" ] && pass "no account number is used again ($highest, then $next)" \
  || fail "account number $next was used again"

# Last, because it stops the worker. Docker asks with SIGTERM and kills after
# the grace period; 137 means it had to, and what the worker had not stored yet
# was lost. `docker stop` is what a deploy does.
compose stop worker >/dev/null 2>&1
code="$(docker inspect fa-smoke-worker-1 --format '{{.State.ExitCode}}')"
[ "$code" = "0" ] && pass "the worker stops cleanly when asked" || fail "the worker exited with $code when asked to stop"

[ "$failed" -eq 0 ] && echo "Smoke test passed." || echo "Smoke test FAILED."
