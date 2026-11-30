#!/usr/bin/env bash
# Let the live site send email (password resets, verification) through Gmail.
#
# Run it on your own computer, in a private terminal:
#   bash ops/setup-email.sh root@<server>
# Anything before the server goes to ssh (for example -i <key>).
#
# It asks for a Gmail address and an app password, which is not shown. Both go
# to the server through ssh's standard input, so they are in no command line.
# A test email has to be accepted before anything is saved. If the site is not
# healthy with the new settings, the old ones are put back.
#
# Do not run it during a deploy: both change .env.prod.
set -euo pipefail

die() { echo "setup-email: $*" >&2; exit 1; }
[ $# -ge 1 ] || die "usage: bash ops/setup-email.sh [ssh options] root@<server>"

# Runs on the server. Single-quoted: nothing in it is filled in here.
# shellcheck disable=SC2016
remote='
set -euo pipefail
umask 077
IFS= read -r address
IFS= read -r password
cd "${APP_DIR:-/opt/fundamental-agents}"
compose() { docker compose -f docker-compose.prod.yml --env-file .env.prod "$@"; }

echo "Sending a test email..."
printf "%s\n%s\n" "$address" "$password" | compose exec -T api python -m app.manage try-gmail \
  || { echo "Nothing was changed."; exit 1; }

work="$(mktemp -d)"
trap "rm -rf \"$work\"" EXIT
cp .env.prod "$work/old"
{
  grep -vE "^(SMTP_HOST|SMTP_PORT|SMTP_USER|SMTP_PASSWORD|EMAILS_FROM_ADDRESS)=" "$work/old"
  printf "SMTP_HOST=smtp.gmail.com\nSMTP_PORT=587\n"
  printf "SMTP_USER=%s\nSMTP_PASSWORD=%s\n" "$address" "$password"
  printf "EMAILS_FROM_ADDRESS=%s\n" "$address"
} > "$work/new"

# Written into the same file, which keeps its owner and permissions.
# Called for each step by name: an ERR trap does not run when the command that
# fails is inside a function.
restore() {
  cat "$work/old" > .env.prod
  compose up -d --no-deps --wait --wait-timeout 120 api < /dev/null || true
  echo "The site did not start properly, so the old settings were put back."
  exit 1
}
echo "Saving the settings and restarting the API..."
cat "$work/new" > .env.prod || restore
# Only the API sends email, so an analysis in the worker is not interrupted.
compose up -d --no-deps --wait --wait-timeout 120 api < /dev/null || restore
compose exec -T api python -c "
import sys
from app.core.email import can_deliver
sys.exit(not can_deliver())" < /dev/null || restore
echo "Done. The site can send email."
'

read -rp "Gmail address the site will send from: " address
read -rsp "App password for it (not shown): " password
echo
# Google shows app passwords with spaces, which are not part of them.
password="${password//[[:space:]]/}"
# Plain values only: the file they go in has its own rules for quotes and $.
[[ "$address" =~ ^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+$ ]] || die "that is not an email address"
[[ "$password" =~ ^[a-z]{16}$ ]] \
  || die "an app password is 16 letters. It is not your normal Gmail password"

printf '%s\n%s\n' "$address" "$password" | ssh -T "$@" "bash -c $(printf '%q' "$remote")"
