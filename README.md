# modu-ai-cli (`modu`) — 한국 '모두의 AI' 3사 통합 CLI · OpenRouter급 게이트웨이 · MCP

> **SKT 에이닷올**(`all.adot.ai`) · **다음 이음큐브**(`eeumcube.daum.net`) · **카카오 톡톡박사**(`ai4all.kakao.com`)를 **하나의 터미널 CLI, OpenRouter급 OpenAI 호환 게이트웨이(`:8790`), 무료 한국어 TTS, MCP 서버**로 통합합니다.
>
> - **문서 페이지**: [한국어](https://hjun1052.github.io/modu-ai-cli/) · [English](https://hjun1052.github.io/modu-ai-cli/en/)
> - **의존성 0개**: 순수 Python 3.9+ 표준 라이브러리 (`macOS / Linux / Windows`)

---

## 핵심 기능 (v0.2.0)

- **OpenRouter 스타일 모델 라우팅**: `modu/auto`, `modu/auto:fast`, `modu/auto:deep`, `modu/auto:race`, `skt/adot-all`, `daum/eeumcube(:speed|:balanced|:quality)`, `kakao/toktok`, `nc/varco-tts`
- **서킷 브레이커 & 자동 폴백**: 403 익명 한도·429·5xx 발생 시 프로바이더를 자동 쿨다운 처리하고 다음 프로바이더로 무중단 전환
- **OpenRouter `models: [...]` 폴백 배열 & `provider.order`**: HTTP 요청 단위로 폴백 체인 제어
- **병렬 최속 응답(`modu race`) & 3사 동시 비교(`modu compare`)**
- **OpenAI 호환 엔드포인트 완비**:
  - `POST /v1/chat/completions` (스트리밍, `stop`, `response_format: json_object`, `models` 폴백)
  - `POST /v1/responses` (OpenAI Responses API, 스트리밍 지원)
  - `POST /v1/audio/speech` (무료 한국어 NC 바르코 TTS 5종: `mina`, `marceline`, `leila`, `lucas`, `mathias`)
  - `POST /v1/compare`, `GET /v1/models`, `GET /v1/models/<id>`, `GET /v1/trends`, `GET /v1/stats`, `GET /v1/health`
- **파일 첨부(`-f`) · 시스템 프롬프트(`-s`) · 환경 진단(`modu doctor`) · 설정(`modu config`)**
- **원클릭 MCP(`modu mcp install`) & 크로스플랫폼 백그라운드 데몬(`modu service install`)**

---

## 10초 설치

```bash
git clone https://github.com/hjun1052/modu-ai-cli.git
mkdir -p ~/.local/bin
ln -sf "$PWD/modu-ai-cli/bin/modu" ~/.local/bin/modu
```

Windows PowerShell:

```powershell
git clone https://github.com/hjun1052/modu-ai-cli.git
cd modu-ai-cli
python -m modu_cli "안녕하세요!"
```

---

## 빠른 사용법

```bash
# 1. 자동 폴백 질문 & 오픈라우터식 모델 지정
modu "한국 모두의 AI 3사 특징 요약해줘"
modu -M skt/adot-all "에이닷올로 질문"
modu -M daum/eeumcube:quality "2026 AI 반도체 동향 깊게 조사해줘"
modu -M modu/auto:race "가장 빠른 AI가 먼저 답해줘"

# 2. 파일 첨부 & 시스템 프롬프트
modu -f app.py -s "핵심 버그만 3줄로" "이 코드 리뷰해줘"

# 3. 3사 병렬 비교 / 최속 레이스 / 모델 목록 / 종합 진단
modu compare "파이썬 asyncio 장단점"
modu race "서울 날씨 요약"
modu models
modu doctor

# 4. 무료 한국어 TTS & 다음 실시간 트렌드 (무로그인)
modu tts "안녕하세요, 무료 한국어 음성 합성입니다." -v mina -o hello.mp3 --play
modu trend

# 5. OpenRouter급 OpenAI 호환 서버 & 백그라운드 데몬
modu serve --port 8790
modu service install

# 6. 세션 동기화 & 로그인 & MCP 원클릭 등록
modu auth sync
modu auth toktok import-curl --clipboard
modu mcp install
```

### OpenAI Python SDK 연동 (OpenRouter 스타일 폴백 + 무료 TTS)

```python
from openai import OpenAI

client = OpenAI(base_url="http://127.0.0.1:8790/v1", api_key="modu")

# OpenRouter 스타일 models 폴백 배열 사용 가능
resp = client.chat.completions.create(
    model="modu/auto",
    extra_body={"models": ["daum/eeumcube:quality", "skt/adot-all", "kakao/toktok"]},
    messages=[{"role": "user", "content": "한국어 RAG 핵심 설계 3가지"}],
)
print(resp.choices[0].message.content)

# 무료 한국어 NC 바르코 TTS
speech = client.audio.speech.create(
    model="tts-1",
    voice="mina",
    input="모두의 AI 게이트웨이로 무료 한국어 음성을 생성했습니다.",
)
speech.stream_to_file("briefing.mp3")
```

---

## 관련 프로젝트

- [adot-all-cli](https://github.com/hjun1052/adot-all-cli) — SKT 에이닷올 단독 CLI (노트 · 통화 내역 · MCP)
- [eeumcube-cli](https://github.com/hjun1052/eeumcube-cli) — 다음 이음큐브 단독 CLI (4단계 조사 · TTS · 트렌드)

MIT License · 비공식 오픈소스 프로젝트입니다.
