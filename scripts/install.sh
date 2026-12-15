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
ln -sfn "$INSTALL_DIR/bin/modu" "$BIN_DIR/modoorouter"

echo ""
echo "✓ ModooRouter (모두라우터) 설치 완료: $BIN_DIR/modu (별칭: modoorouter)"
"$BIN_DIR/modu" --version
echo ""
echo "안내: 비공식 오픈소스 커뮤니티 프로젝트이며 SKT·다음·카카오와 공식 제휴 관계가 아닙니다."
echo "      각 서비스 이용약관 범위 내에서 개인 개발·연구 목적으로 사용해 주세요."
echo ""
echo "다음 단계:"
echo "  modu setup               # 서비스별 로그인·쿠키 연동 마법사 (선택)"
echo "  modu \"안녕!\"             # 무로그인 즉시 질문"
echo "  modu serve --port 8790   # OpenAI API + 웹 대시보드 (http://127.0.0.1:8790/)"
