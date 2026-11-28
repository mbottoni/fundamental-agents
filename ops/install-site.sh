#!/usr/bin/env bash
# Put this app's site into the Caddy it shares, without risking the other site.
#
# Run by the deploy, on the server, from the directory holding site.caddy and
# .env.prod. Caddy loads one configuration for every site it serves, so a
# mistake here could take down someone else's: the file is checked together
# with the rest of the configuration before Caddy is asked to load it, and the
# previous file is put back if either step fails.
#
# Settings, from the environment or .env.prod:
#   SITE_ADDRESS          this app's hostname (required)
#   EDGE_CADDY_CONTAINER  the shared Caddy (default: terror-reco-caddy-1)
#   EDGE_SITES_DIR        the directory it imports (default: /opt/caddy-sites)
set -euo pipefail

APP_DIR="${APP_DIR:-$(cd "$(dirname "$0")" && pwd)}"

setting() { # name, default
  local value="${!1:-}"
  if [ -z "$value" ] && [ -f "$APP_DIR/.env.prod" ]; then
    value="$(sed -n "s/^$1=//p" "$APP_DIR/.env.prod" | tail -n 1 | tr -d "\"'\r")"
  fi
  printf '%s' "${value:-$2}"
}
die() { echo "install-site: $*" >&2; exit 1; }

address="$(setting SITE_ADDRESS "")"
caddy="$(setting EDGE_CADDY_CONTAINER terror-reco-caddy-1)"
sites="$(setting EDGE_SITES_DIR /opt/caddy-sites)"

[ -n "$address" ] || die "SITE_ADDRESS is not set"
# One plain address. It is pasted into the configuration, so nothing that
# means something to Caddy or sed may be in it.
[[ "$address" =~ ^[A-Za-z0-9:/._-]+$ ]] || die "SITE_ADDRESS is not a plain address: $address"
[ -d "$sites" ] || die "$sites does not exist"
docker exec "$caddy" grep -q '^import /etc/caddy/sites/' /etc/caddy/Caddyfile \
  || die "$caddy is not running, or does not import /etc/caddy/sites"

target="$sites/fundamental-agents.caddy"
work="$(mktemp -d)"
had_previous=no
installed=no
done_ok=no
if [ -f "$target" ]; then cp "$target" "$work/previous"; had_previous=yes; fi

check()  { docker exec "$caddy" caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile; }
reload() { docker exec "$caddy" caddy reload --config /etc/caddy/Caddyfile --adapter caddyfile; }

finish() {
  status=$?
  if [ "$installed" = yes ] && [ "$done_ok" = no ]; then
    if [ "$had_previous" = yes ]; then cp "$work/previous" "$target"; else rm -f "$target"; fi
    echo "install-site: the previous configuration was put back" >&2
    # A failed reload leaves the old configuration running, so this only
    # makes sure that what is running and what is on disk agree.
    reload >/dev/null 2>&1 || echo "install-site: WARNING: Caddy could not reload the restored configuration" >&2
  fi
  rm -rf "$work"
  exit "$status"
}
trap finish EXIT

# Written beside the target under a name Caddy does not import, then renamed,
# so Caddy can never read half a file.
sed "s|__SITE_ADDRESS__|$address|g" "$APP_DIR/site.caddy" > "$target.new"
chmod 644 "$target.new"
installed=yes
mv -f "$target.new" "$target"

docker exec "$caddy" test -f /etc/caddy/sites/fundamental-agents.caddy \
  || die "$caddy does not see $sites: is it mounted at /etc/caddy/sites?"
check > "$work/log" 2>&1 || { tail -n 5 "$work/log" >&2; die "the configuration is not valid"; }
reload > "$work/log" 2>&1 || { tail -n 5 "$work/log" >&2; die "Caddy refused the configuration"; }
done_ok=yes
echo "install-site: $address is served by $caddy"
