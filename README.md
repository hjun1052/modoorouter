<p align="center">
  <img src="./assets/banner.svg" alt="SKT 에이닷올 · 다음 이음큐브 · 카카오 톡톡박사 → ModooRouter (모두라우터)" width="840" />
</p>

# ModooRouter (모두라우터) — 한국 무료 AI 통합 API 게이트웨이 · CLI · MCP

[![CI](https://github.com/hjun1052/modoorouter/actions/workflows/ci.yml/badge.svg)](https://github.com/hjun1052/modoorouter/actions/workflows/ci.yml)
[![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Dependencies: Zero](https://img.shields.io/badge/dependencies-0%20(stdlib%20only)-2ea44f)](./pyproject.toml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](./LICENSE)

> **SKT 에이닷올**(`all.adot.ai`) · **다음 이음큐브**(`eeumcube.daum.net`) · **카카오 톡톡박사**(`ai4all.kakao.com`)를 **하나의 OpenRouter급 무료 OpenAI 호환 API(`:8790`), 로컬 웹 대시보드, 무료 한국어 TTS API, CLI(`mor`, 별칭 `modu`/`modoorouter`), MCP 서버**로 통합합니다.
>
> - **공식 문서 & API 가이드**: [한국어](https://hjun1052.github.io/modoorouter/) · [English](https://hjun1052.github.io/modoorouter/en/)
> - **의존성 0개**: 순수 Python 3.9+ 표준 라이브러리 (`macOS / Linux / Windows`)

---

## 핵심 기능 (v0.3.0)

- **로컬 웹 대시보드 (`http://127.0.0.1:8790/`)**: `modu serve` 실행 후 브라우저에서 실시간 3사 헬스/지연 모니터링, 채팅·3사 비교 플레이그라운드, 무료 한국어 TTS MP3 생성·재생, 쿠키 cURL 붙여넣기 인증까지 한 번에
- **OpenRouter 스타일 무료 한국어 AI API**:
  - 모델 ID: `modu/auto`, `modu/auto:fast`, `modu/auto:deep`, `modu/auto:race`, `skt/adot-all`, `daum/eeumcube(:speed|:balanced|:quality)`, `kakao/toktok`, `nc/varco-tts`
  - `POST /v1/chat/completions` (`models: [...]` 폴백 배열, `provider.order`, 스트리밍, `stop`, `response_format: json_object`)
  - `POST /v1/responses` (OpenAI Responses API, 스트리밍 지원)
  - `POST /v1/audio/speech` (**무료 한국어 NC 바르코 TTS API** 5종: `mina`, `marceline`, `leila`, `lucas`, `mathias`)
  - `POST /v1/compare`, `GET /v1/models`, `GET /v1/trends`, `GET /v1/stats`, `GET /v1/health`
- **서킷 브레이커 & 자동 폴백**: 403 익명 한도·429·5xx 발생 시 자동 쿨다운 후 다음 프로바이더로 무중단 전환
- **초기 설정 마법사(`modu setup`) & 선택적 API 키(`modu key create`)**: 로컬은 무인증(Ollama 방식)으로 즉시 쓰고, `--host 0.0.0.0` 외부 바인딩 시 `sk-modu-...` 키 자동 보호
- **원클릭 MCP(`modu mcp install`) & 상시 백그라운드 데몬(`modu service install`)**

---

## 10초 설치

```bash
curl -fsSL https://raw.githubusercontent.com/hjun1052/modoorouter/main/scripts/install.sh | bash
```

또는 직접 클론:

```bash
git clone https://github.com/hjun1052/modoorouter.git
mkdir -p ~/.local/bin
ln -sf "$PWD/modoorouter/bin/modu" ~/.local/bin/modu
```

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
    extra_body={"models": ["daum/eeumcube:quality", "skt/adot-all", "kakao/toktok"]},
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
