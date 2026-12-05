#!/usr/bin/env bash
# SubGuard installer for Termux (also works on most Linux hosts).
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PREFIX="${PREFIX:-/usr}"
FORCE=0
for arg in "$@"; do
  [[ "$arg" == "--force" ]] && FORCE=1
done

info() { printf '\033[1;32m[*]\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m[!]\033[0m %s\n' "$*"; }
die()  { printf '\033[1;31m[x]\033[0m %s\n' "$*" >&2; exit 1; }

# ---------------------------------------------------------------------------
# 1. Base packages
# ---------------------------------------------------------------------------
if command -v pkg >/dev/null 2>&1; then
  info "Termux detected (PREFIX=$PREFIX)"
  pkg update -y >/dev/null 2>&1 || warn "pkg update failed; continuing"
  pkg install -y python curl ca-certificates unzip coreutils >/dev/null
else
  info "Non-Termux host detected; using system package manager if needed"
fi

command -v python3 >/dev/null 2>&1 || die "python3 is required"
command -v curl    >/dev/null 2>&1 || die "curl is required"
command -v unzip   >/dev/null 2>&1 || die "unzip is required"

PYTHON="$(command -v python3)"
info "Python: $($PYTHON --version 2>&1)"

# Shared storage (needed to save the export text into /sdcard/Download/SubGuard).
if command -v termux-setup-storage >/dev/null 2>&1 && [[ ! -d /sdcard/Download ]]; then
  warn "Device storage is not visible yet. Run 'termux-setup-storage' once and grant permission"
  warn "to enable automatic saving to /sdcard/Download/SubGuard/subscription.txt"
fi

# ---------------------------------------------------------------------------
# 2. Xray-core (Android / Linux build, SHA-256 verified)
# ---------------------------------------------------------------------------
# Pin a version that still accepts plaintext VLESS + allowInsecure.  Xray 26
# aborts the whole config for such nodes, which would silently hide real
# working configs.  Override with SUBGUARD_XRAY_VERSION=vX.Y.Z if desired.
XRAY_TARGET="$HOME/.subguard/bin/xray"
XRAY_VERSION="${SUBGUARD_XRAY_VERSION:-v25.12.8}"
if [[ -x "$XRAY_TARGET" && "$FORCE" -eq 0 ]]; then
  info "xray-core already installed: $XRAY_TARGET (use --force to upgrade)"
else
  case "$(uname -m)" in
    aarch64|arm64)  ASSET="Xray-android-arm64-v8a.zip" ;;
    x86_64|amd64)   ASSET="Xray-android-amd64.zip" ;;
    armv7l|armv8l|arm) ASSET="Xray-linux-arm32-v7a.zip" ;;
    i386|i686)      ASSET="Xray-linux-32.zip" ;;
    *) die "unsupported architecture: $(uname -m)" ;;
  esac

  TAG="$XRAY_VERSION"
  BASE="https://github.com/XTLS/Xray-core/releases/download/${TAG}"

  TMP="$(mktemp -d "${TMPDIR:-/tmp}/subguard.XXXXXX")"
  trap 'rm -rf "$TMP"' EXIT
  info "Downloading ${ASSET} (${TAG})…"
  curl -fL --retry 3 --connect-timeout 20 -o "$TMP/xray.zip" "$BASE/$ASSET"
  curl -fsSL --retry 3 -o "$TMP/xray.zip.dgst" "$BASE/$ASSET.dgst"

  EXPECTED="$(awk -F'= *' '/^SHA2-256=/{print $2}' "$TMP/xray.zip.dgst" | tr -d '\r')"
  ACTUAL="$(sha256sum "$TMP/xray.zip" | awk '{print $1}')"
  [[ -n "$EXPECTED" ]] || die "missing SHA-256 in checksum file"
  if [[ "$EXPECTED" != "$ACTUAL" ]]; then
    die "checksum mismatch (expected $EXPECTED, got $ACTUAL)"
  fi
  info "Checksum verified"

  mkdir -p "$TMP/unpack"
  unzip -oq "$TMP/xray.zip" -d "$TMP/unpack"
  BIN="$(find "$TMP/unpack" -type f -name xray -perm -u+x | head -n1)"
  [[ -n "$BIN" ]] || die "xray binary not found in release archive"
  mkdir -p "$(dirname "$XRAY_TARGET")"
  install -m 0755 "$BIN" "$XRAY_TARGET"
  info "Installed xray-core to $XRAY_TARGET"
fi

"$XRAY_TARGET" version 2>/dev/null | head -n1 | sed 's/^/  /' || true

# ---------------------------------------------------------------------------
# 3. Launchers
# ---------------------------------------------------------------------------
mkdir -p "$PREFIX/bin" "$HOME/.subguard"
cat > "$PREFIX/bin/subguard" <<EOF
#!/usr/bin/env bash
exec "$PYTHON" "$PROJECT_DIR/subguard_cli.py" "\$@"
EOF
chmod 0755 "$PREFIX/bin/subguard"
chmod 0755 "$PROJECT_DIR/install.sh" "$PROJECT_DIR/run.sh" "$PROJECT_DIR/stop.sh"

# Optional convenience: plain Python entry points for editor/OS integration.
cat > "$PREFIX/bin/subguard-scan" <<EOF
#!/usr/bin/env bash
exec "$PYTHON" "$PROJECT_DIR/subguard_cli.py" scan "\$@"
EOF
chmod 0755 "$PREFIX/bin/subguard-scan"

info "Installation complete"
info "  Web GUI:  bash $PROJECT_DIR/run.sh  →  http://127.0.0.1:8765/"
info "  Splitter: open /splitter.html from the dashboard (button 'Open config splitter')"
info "  CLI:      subguard scan <subscription-url>"
info "  Check:    subguard check"
info "  Stop:     bash $PROJECT_DIR/stop.sh"
