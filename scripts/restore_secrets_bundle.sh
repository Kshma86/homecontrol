#!/usr/bin/env bash
set -Eeuo pipefail
umask 077

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
BASE="${BASE:-/srv/docker/homecontrol}"
BUNDLE="$BASE/secrets/homecontrol-secrets-latest.tar.gz.age"
AGE_IDENTITY_FILE="${AGE_IDENTITY_FILE:-$BASE/infra/ssh/homecontrol-secrets-age-key.txt}"
STAGING_ROOT="${HC_RESTORE_STAGING_DIR:-$BASE/restore_staging}"
APPLY=false
CONFIRM=false

fail() {
  echo "ERROR: $*" >&2
  exit 1
}

usage() {
  cat >&2 <<'EOF'
Usage:
  scripts/restore_secrets_bundle.sh [bundle.age]
  scripts/restore_secrets_bundle.sh --apply --confirm [bundle.age]

Alapbol stagingbe bont. Eles gepre csak --apply --confirm mellett ir vissza.
A kimeneti JSON journal es run_id mezoi a reszleges iras recovery-adatai.
EOF
}

while [ "$#" -gt 0 ]; do
  case "$1" in
    --apply)
      APPLY=true
      shift
      ;;
    --confirm)
      CONFIRM=true
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    --*)
      fail "Ismeretlen opcio: $1"
      ;;
    *)
      BUNDLE="$1"
      shift
      ;;
  esac
done

if ! command -v age >/dev/null 2>&1; then
  fail "age nem talalhato. Telepites Ubuntu alatt: sudo apt install age"
fi

[ -s "$BUNDLE" ] || fail "Secrets bundle nem talalhato: $BUNDLE"
[ -s "$AGE_IDENTITY_FILE" ] || fail "Age identity private key nem talalhato: $AGE_IDENTITY_FILE"
[ "$APPLY" != "true" ] || [ "$CONFIRM" = "true" ] || fail "Eles visszaallitashoz add meg: --apply --confirm"

# Never feed unauthenticated/partial decryption output into an extractor.
private_work="$(mktemp -d)"
trap 'rm -rf -- "$private_work"' EXIT
age -d -i "$AGE_IDENTITY_FILE" "$BUNDLE" > "$private_work/secrets.tar.gz"

mkdir -p "$STAGING_ROOT"
recovery_root="$STAGING_ROOT/secret-recovery"
if [ "$APPLY" = "true" ]; then
  echo "Eles secrets restore indul: $BUNDLE -> /"
  python3 "$SCRIPT_DIR/restore_archive.py" secrets "$private_work/secrets.tar.gz" / --apply --recovery-root "$recovery_root"
  echo "Eles secrets restore kesz"
else
  run="$(mktemp -d "$STAGING_ROOT/secrets-$(date +%F_%H-%M-%S)-XXXXXX")"
  target="$run/rootfs"
  echo "Staging secrets restore indul: $BUNDLE -> $target"
  python3 "$SCRIPT_DIR/restore_archive.py" secrets "$private_work/secrets.tar.gz" "$target" --recovery-root "$recovery_root"
  echo "Staging secrets restore kesz: $target"
  echo "Tartalomlista, ha elerheto: $target/SECRETS_BUNDLE_CONTENTS.txt"
fi
