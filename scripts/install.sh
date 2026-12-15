#!/usr/bin/env bash
set -euo pipefail

REPO_URL="https://github.com/hjun1052/modu-ai-cli.git"
INSTALL_DIR="${MODU_INSTALL_DIR:-$HOME/.local/share/modu-ai-cli}"
BIN_DIR="${MODU_BIN_DIR:-$HOME/.local/bin}"

if ! command -v python3 >/dev/null 2>&1; then
  echo "오류: python3 (3.9+)가 필요합니다." >&2
  exit 1
fi

mkdir -p "$(dirname "$INSTALL_DIR")" "$BIN_DIR"
if [ -d "$INSTALL_DIR/.git" ]; then
  git -C "$INSTALL_DIR" pull --ff-only
else
  git clone --depth 1 "$REPO_URL" "$INSTALL_DIR"
fi

chmod +x "$INSTALL_DIR/bin/modu"
ln -sfn "$INSTALL_DIR/bin/modu" "$BIN_DIR/modu"
echo "설치 완료: $BIN_DIR/modu"
"$BIN_DIR/modu" --version
