<p align="center">
  <img src="./assets/banner.svg" alt="SKT 에이닷올 · 다음 이음큐브 · 카카오 톡톡박사 → ModooRouter (모두라우터)" width="840" />
</p>

# ModooRouter (모두라우터) — 한국 무료 AI 통합 API 게이트웨이 · CLI · MCP

[![CI](https://github.com/hjun1052/modoorouter/actions/workflows/ci.yml/badge.svg)](https://github.com/hjun1052/modoorouter/actions/workflows/ci.yml)
[![Live Healthcheck (Hourly)](https://github.com/hjun1052/modoorouter/actions/workflows/live-healthcheck.yml/badge.svg)](https://github.com/hjun1052/modoorouter/actions/workflows/live-healthcheck.yml)
[![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Dependencies: Zero](https://img.shields.io/badge/dependencies-0%20(stdlib%20only)-2ea44f)](./pyproject.toml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](./LICENSE)

> **SKT 에이닷올**(`all.adot.ai`) · **다음 이음큐브**(`eeumcube.daum.net`) · **카카오 톡톡박사**(`ai4all.kakao.com`)를 **하나의 OpenRouter급 무료 OpenAI 호환 API(`:8790`), 로컬 웹 대시보드, 무료 한국어 TTS API, CLI(`mor`, 별칭 `modu`/`modoorouter`), MCP 서버**로 통합합니다.
>
> - **공식 문서 & API 가이드**: [한국어](https://hjun1052.github.io/modoorouter/) · [English](https://hjun1052.github.io/modoorouter/en/)
> - **의존성 0개**: 순수 Python 3.9+ 표준 라이브러리 (`macOS / Linux / Windows`)

---

## 핵심 기능 (v0.5.0)

- **OpenRouter 스타일 로컬 웹 대시보드 (`http://127.0.0.1:8790/`)**: 모델 카탈로그 & 상세 페이지, 실시간 SSE 스트리밍 채팅방, 3사 Compare Arena, 무료 한국어 TTS 스튜디오, Open WebUI·Cursor·Continue·Claude Desktop 앱별 연동 프리셋 내장
- **OpenRouter 스타일 무료 한국어 AI API**:
  - 모델 ID: `mor/auto`, `mor/auto:fast`, `mor/auto:deep`, `mor/auto:race`, `skt/adot-all`, `daum/eeumcube(:speed|:balanced|:quality)`, `kakao/talktalk`, `nc/varco-tts`
  - `POST /v1/chat/completions` (`models: [...]` 폴백 배열, `provider.order`, 스트리밍, `stop`, `response_format: json_object`)
  - `POST /v1/responses` (OpenAI Responses API, 스트리밍 지원)
  - `POST /v1/audio/speech` (**무료 한국어 NC 바르코 TTS API** 5종: `mina`, `marceline`, `leila`, `lucas`, `mathias`)
  - `POST /v1/compare`, `GET /v1/models`, `GET /v1/trends`, `GET /v1/stats`, `GET /v1/health`
- **서킷 브레이커 & 자동 폴백**: 403 익명 한도·429·5xx 발생 시 자동 쿨다운 후 다음 프로바이더로 무중단 전환
- **브라우저 자동 로그인(`mor setup`) & 자가 업데이트(`mor update`)**: Chrome/Arc/Brave/Edge/Whale/Firefox 자동 쿠키 추출 + 한 줄 업데이트

<p align="center">
  <img src="./assets/dashboard.png" alt="모두라우터 로컬 대시보드의 모델 화면" width="840" />
</p>

---

## 10초 설치

**macOS / Linux**:

```bash
curl -fsSL https://raw.githubusercontent.com/hjun1052/modoorouter/main/scripts/install.sh | bash
```

**Windows (PowerShell)**:

```powershell
irm https://raw.githubusercontent.com/hjun1052/modoorouter/main/scripts/install.ps1 | iex
```

---

## 실전 킬러 레시피 3종

1. **Open WebUI / 뉴스 브리핑 봇용 무료 한국어 TTS API** (로그인·결제 불필요)
   - Open WebUI `Audio → Text-to-Speech`에서 `Engine: OpenAI`, `URL: http://127.0.0.1:8790/v1`, `Model: tts-1`, `Voice: mina` 입력하면 끝!
2. **Claude Desktop · Cursor에 “한국 실시간 검색 + 다음 트렌드” 장착**
   - `mor mcp install` 한 줄로 5종 MCP 도구(`modu_chat`, `modu_compare`, `modu_models`, `modu_trend`, `modu_tts`) 자동 등록.
3. **비싼 토큰 아끼는 커밋 메시지·요약·번역 보조 모델**
   - `git diff | mor -s "Conventional Commits 한 줄" "커밋 메시지 작성해줘"` 또는 `mor update`로 언제든 최신 유지.

---

## 빠른 사용법 (`mor`, 별칭 `modu` / `modoorouter`)

```bash
# 1. OpenAI 호환 API 게이트웨이 + 로컬 웹 대시보드 시작 (http://127.0.0.1:8790/)
mor serve --port 8790
mor dashboard

# 2. 초기 로그인·쿠키 연동 마법사 (Chrome/Arc/Brave/Edge/Whale/Firefox 자동 쿠키 추출!)
mor setup

# 3. 오픈라우터식 모델 호출 · 병렬 레이스 · 3사 비교 · 파일 첨부
mor "한국 모두의 AI 3사 특징 요약해줘"
mor -M daum/eeumcube:quality "2026 AI 반도체 동향 깊게 조사해줘"
mor race "가장 빠른 AI가 먼저 답해줘"
mor compare "파이썬 asyncio 장단점"
mor -f app.py -s "핵심 버그만 3줄로" "이 코드 리뷰해줘"

# 4. 무료 한국어 TTS & 다음 실시간 트렌드 (무로그인)
mor tts "안녕하세요, 모두라우터 무료 한국어 음성입니다." -v mina -o hello.mp3 --play
mor trend

# 5. 환경 진단 · 상시 데몬 · MCP 원클릭 등록 · 선택적 API 키 발급
mor doctor
mor service install
mor mcp install
mor key create
```

### OpenAI Python SDK 연동 (무료 한국어 Chat API + 무료 한국어 TTS API)

```python
from openai import OpenAI

client = OpenAI(base_url="http://127.0.0.1:8790/v1", api_key="modu")

# 1. OpenRouter 스타일 폴백 배열로 무료 한국어 LLM API 호출
resp = client.chat.completions.create(
    model="modu/auto",
    extra_body={"models": ["daum/eeumcube:quality", "skt/adot-all", "kakao/talktalk"]},
    messages=[{"role": "user", "content": "한국어 RAG 핵심 설계 3가지"}],
)
print(resp.choices[0].message.content)

# 2. 무료 한국어 NC 바르코 TTS API (OpenAI TTS 드롭인 대체)
speech = client.audio.speech.create(
    model="tts-1",
    voice="mina",
    input="모두라우터 API로 무료 한국어 음성을 생성했습니다.",
)
speech.stream_to_file("briefing.mp3")
```

---

## 개별 전용 CLI

- [adot-all-cli](https://github.com/hjun1052/adot-all-cli) — SKT 에이닷올 전용 CLI (AI 노트 · 통화 내역 · 9종 MCP)
- [eeumcube-cli](https://github.com/hjun1052/eeumcube-cli) — 다음 이음큐브 전용 CLI (4단계 조사 · 무료 TTS · 트렌드)

> ⚠️ **면책 조항**: 비공식 오픈소스 커뮤니티 프로젝트이며 SK텔레콤·다음·카카오와 공식 제휴 관계가 아닙니다. 각 서비스 이용약관 범위 내에서 개인 개발·연구 목적으로 사용해 주세요. (MIT License)
