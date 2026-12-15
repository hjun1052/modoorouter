# modu-ai-cli (`modu`)

[![CI](https://github.com/hjun1052/modu-ai-cli/actions/workflows/ci.yml/badge.svg)](https://github.com/hjun1052/modu-ai-cli/actions/workflows/ci.yml)
[![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Dependencies: Zero](https://img.shields.io/badge/dependencies-0%20(stdlib%20only)-2ea44f)](./pyproject.toml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](./LICENSE)

한국 **"모두의 AI" 3사 통합 CLI · 로컬 OpenAI 호환 게이트웨이 · MCP 서버**입니다.
외부 패키지 **0개(Python 3.9+ 표준 라이브러리)** 로 **SKT 에이닷올 · 다음 이음큐브 · 카카오 톡톡박사**를 하나의 도구로 묶고, **자동 폴백 · 동시 비교 · 무료 한국어 TTS · 실시간 트렌드**까지 한 번에 제공합니다.

| 프로바이더 | 서비스 | 인증 | 핵심 강점 |
| --- | --- | :---: | --- |
| `adot` | **SKT 에이닷올** (`all.adot.ai`) | 무로그인 | 빠른 실시간 한국어 검색·범용 대화 |
| `eeum` | **다음 이음큐브** (`eeumcube.daum.net`) | 무로그인 | 4단계 조사모드(`speed`~`quality`), **무료 NC 바르코 TTS**, **실시간 트렌드** |
| `toktok` | **카카오 톡톡박사** (`ai4all.kakao.com`) | 카카오 쿠키 | ChatKit 대화, 예약 브리핑(`schedules`), 메모리 |
| `auto` | **자동 폴백 라우터** | 무로그인 | `adot → eeum → toktok` 장애/429 시 자동 전환 |

> ⚠️ **비공식·개인 학습 목적 프로젝트**: SKT, 카카오/다음과 무관합니다.

---

## 설치

**macOS / Linux:**
```bash
curl -fsSL https://raw.githubusercontent.com/hjun1052/modu-ai-cli/main/scripts/install.sh | bash
```

**Windows (PowerShell):**
```powershell
irm https://raw.githubusercontent.com/hjun1052/modu-ai-cli/main/scripts/install.ps1 | iex
```

---

## 사용 예시

```bash
# 1) 자동 폴백 질문 (무로그인 즉시 실행)
modu "오늘 서울 날씨 한 줄로 알려줘"

# 2) 특정 프로바이더 / 조사모드 지정
modu -p adot "파이썬 데코레이터 설명해줘"
modu -p eeum -m quality "2026년 한국 AI 반도체 시장 분석"
modu -p toktok "오늘 주요 뉴스 요약해줘"

# 3) 3사 동시 병렬 비교! (응답 속도 + 답변 나란히 출력)
modu compare "2026년 코스피 전망"

# 4) 실시간 트렌드 & 무료 한국어 TTS (무로그인!)
modu trend
modu tts "안녕하세요, 모두의 AI 통합 CLI입니다." -o hi.mp3 --play

# 5) 통합 대화형 REPL (/p 프로바이더 전환, /mode, /compare, /trend, /tts)
modu

# 6) 통합 OpenAI 호환 게이트웨이 (Chat + /v1/audio/speech 무료 TTS + /v1/trends)
modu serve --port 8790
modu service install    # macOS / Linux / Windows 백그라운드 상시 실행

# 7) Claude Desktop / Cursor / Claude Code / Antigravity MCP 원클릭 등록
modu mcp install
```

### 톡톡박사 카카오 쿠키 등록 (선택)
```bash
# 브라우저에서 ai4all.kakao.com 로그인 -> DevTools /api/v1/users/me Copy as cURL 복사 후:
modu auth toktok import-curl --clipboard
modu status
```

### Python `openai` SDK 연동
```python
from openai import OpenAI

client = OpenAI(base_url="http://127.0.0.1:8790/v1", api_key="not-needed")

# 모델명 하나로 3사 스위칭: modu-auto | adot-all | eeumcube(-speed|-balanced|-quality) | toktok
resp = client.chat.completions.create(
    model="modu-auto",
    messages=[{"role": "user", "content": "오늘 서울 날씨 알려줘"}],
)
print(resp.choices[0].message.content)

# OpenAI 호환 무료 한국어 TTS (/v1/audio/speech)
with client.audio.speech.with_streaming_response.create(
    model="tts-1",
    voice="mina",
    input="모두의 AI 통합 게이트웨이입니다.",
) as audio:
    audio.stream_to_file("out.mp3")
```
