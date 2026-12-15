#!/usr/bin/env bash
set -euo pipefail

REPO_URL="https://github.com/hjun1052/modoorouter.git"
INSTALL_DIR="${MODU_INSTALL_DIR:-$HOME/.local/share/modoorouter}"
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

chmod +x "$INSTALL_DIR/bin/mor" "$INSTALL_DIR/bin/modu"
ln -sfn "$INSTALL_DIR/bin/mor" "$BIN_DIR/mor"
ln -sfn "$INSTALL_DIR/bin/mor" "$BIN_DIR/modu"
ln -sfn "$INSTALL_DIR/bin/mor" "$BIN_DIR/modoorouter"

echo ""
echo "✓ ModooRouter (모두라우터) 설치 완료: $BIN_DIR/mor (별칭: modu, modoorouter)"
"$BIN_DIR/mor" --version
echo ""
echo "안내: 비공식 오픈소스 커뮤니티 프로젝트이며 SKT·다음·카카오와 공식 제휴 관계가 아닙니다."
echo "      각 서비스 이용약관 범위 내에서 개인 개발·연구 목적으로 사용해 주세요."

case ":$PATH:" in
  *":$BIN_DIR:"*) ;;
  *)
    echo ""
    echo "참고: PATH에 $BIN_DIR 이 없습니다. 셸 설정(~/.zshrc 등)에 아래 줄을 추가하세요:"
    echo "  export PATH=\"$BIN_DIR:\$PATH\""
    ;;
esac

# Interactive onboarding when a real TTY is available (skipped automatically in CI or MODU_NONINTERACTIVE=1)
if [ -z "${CI:-}" ] && [ -z "${MODU_NONINTERACTIVE:-}" ] && [ -r /dev/tty ] && [ -w /dev/tty ]; then
  echo ""
  printf "[1/3] 지금 브라우저 자동 로그인(mor setup)을 진행할까요? (Chrome/Arc/Brave/Edge/Firefox) [Y/n]: " >/dev/tty
  read -r ans_setup </dev/tty || ans_setup="n"
  case "${ans_setup:-y}" in
    [Yy]*)
      "$BIN_DIR/mor" setup </dev/tty || true
      ;;
  esac

  echo ""
  printf "[2/3] 로컬 API 게이트웨이 + 웹 대시보드(:8790)를 상시 백그라운드 서비스로 등록할까요? [Y/n]: " >/dev/tty
  read -r ans_svc </dev/tty || ans_svc="n"
  case "${ans_svc:-y}" in
    [Yy]*)
      "$BIN_DIR/mor" service install || true
      echo "      웹 대시보드: http://127.0.0.1:8790/"
      ;;
  esac

  echo ""
  printf "[3/3] Claude Desktop · Cursor · Claude Code · Antigravity에 MCP 서버를 자동 등록할까요? [y/N]: " >/dev/tty
  read -r ans_mcp </dev/tty || ans_mcp="n"
  case "${ans_mcp:-n}" in
    [Yy]*)
      "$BIN_DIR/mor" mcp install || true
      ;;
  esac

  if "$BIN_DIR/mor" omniroute status --check-unregistered >/dev/null 2>&1; then
    echo ""
    printf "⚡ OmniRoute가 감지되었습니다! ModooRouter를 무료 한국어 AI 프로바이더로 자동 등록할까요? [Y/n]: " >/dev/tty
    read -r ans_omni </dev/tty || ans_omni="n"
    case "${ans_omni:-y}" in
      [Yy]*)
        "$BIN_DIR/mor" omniroute install || true
        ;;
    esac
  fi

  if command -v gh >/dev/null 2>&1 && gh auth status >/dev/null 2>&1; then
    if ! gh api /user/starred/hjun1052/modoorouter >/dev/null 2>&1; then
      echo ""
      printf "★ GitHub 저장소(hjun1052/modoorouter)에 Star를 눌러 응원해 주시겠어요? [Y/n]: " >/dev/tty
      read -r ans_star </dev/tty || ans_star="n"
      case "${ans_star:-y}" in
        [Yy]*)
          if gh api -X PUT /user/starred/hjun1052/modoorouter >/dev/null 2>&1; then
            echo "✓ Star 감사합니다!"
          fi
          ;;
      esac
    fi
  fi
fi

echo ""
echo "바로 시작하기:"
echo "  mor \"안녕!\"             # 무로그인 즉시 질문"
echo "  mor dashboard           # OpenRouter 스타일 웹 대시보드 (http://127.0.0.1:8790/)"
echo "  mor race \"질문\"         # 가용 AI 병렬 호출 후 최속 응답"
