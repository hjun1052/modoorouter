<div align="center">

<img src="./assets/logo.svg" alt="" width="72" />

# 모두라우터 ModooRouter

**모두의 AI 세 곳을 API 하나로**

에이닷올, 이음큐브, 톡톡박사를 OpenAI 호환 API 하나로 연결합니다.<br />
한 곳이 막히면 다른 곳이 이어서 답합니다.

[![CI](https://github.com/hjun1052/modoorouter/actions/workflows/ci.yml/badge.svg)](https://github.com/hjun1052/modoorouter/actions/workflows/ci.yml) [![Live](https://github.com/hjun1052/modoorouter/actions/workflows/live-healthcheck.yml/badge.svg)](https://github.com/hjun1052/modoorouter/actions/workflows/live-healthcheck.yml) [![Release](https://img.shields.io/github/v/release/hjun1052/modoorouter?color=474bd1)](https://github.com/hjun1052/modoorouter/releases) [![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-474bd1)](https://www.python.org/) [![License: MIT](https://img.shields.io/badge/license-MIT-474bd1)](./LICENSE)

[홈페이지](https://hjun1052.github.io/modoorouter/) | [English](https://hjun1052.github.io/modoorouter/en/) | [빠른 시작](#빠른-시작) | [연결하기](#쓰던-도구에-연결하기) | [API](#api)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="./assets/dashboard-dark.png" />
  <img src="./assets/dashboard.png" alt="모두라우터 대시보드. 자동 선택 순서와 모델 목록이 보인다" width="840" />
</picture>

</div>

## 한눈에 보기

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="./assets/how-it-works-dark.svg" />
  <img src="./assets/how-it-works.svg" alt="내 코드, 채팅 앱, 터미널의 요청이 모두라우터로 모인다. 에이닷올이 막히면 이음큐브가 이어서 답하고 톡톡박사는 대기한다" width="900" />
</picture>

앱은 모두라우터 주소 하나만 알면 됩니다. 에이닷올이 한도에 걸리면 같은 요청을 이음큐브가 이어서 처리합니다.

쓰던 OpenAI 코드에서는 주소만 바꾸면 됩니다.

```diff
- client = OpenAI()
+ client = OpenAI(base_url="http://127.0.0.1:8790/v1", api_key="mor")
```

- **로그인 없이 시작합니다.** 에이닷올 대화와 한국어 음성은 계정도 API 키도 필요 없습니다.
- **막혀도 이어집니다.** 한도 초과나 서버 오류가 나면 다음 AI로 자동 전환합니다. 답변이 나가기 시작한 뒤에는 전환하지 않습니다.
- **한국어 음성을 만듭니다.** NC 바르코 목소리 5종을 OpenAI 음성 API 형식으로 씁니다.
- **추가 패키지가 없습니다.** Python 표준 라이브러리만으로 실행됩니다.

## 빠른 시작

Python 3.9 이상과 Git이 필요합니다.

**macOS, Linux**

```bash
curl -fsSL https://raw.githubusercontent.com/hjun1052/modoorouter/main/scripts/install.sh | bash
```

**Windows PowerShell**

```powershell
irm https://raw.githubusercontent.com/hjun1052/modoorouter/main/scripts/install.ps1 | iex
```

설치가 끝나면 바로 물어볼 수 있습니다.

```bash
mor "오늘 서울 날씨 어때?"
```

API와 대시보드를 쓰려면 서버를 켭니다. 설치할 때 백그라운드 서비스를 등록했다면 이미 켜져 있습니다.

```bash
mor serve
```

브라우저에서 <http://127.0.0.1:8790>을 열면 대시보드가 나옵니다.

## 연결되는 AI

| 서비스 | 로그인 | 잘하는 일 | 모델 ID |
| --- | --- | --- | --- |
| <img src="./assets/adot-logo.svg" alt="SKT 에이닷올" height="30" /> | 필요 없음 | 일상 대화, 웹 검색 | `skt/adot-all` |
| <picture><source media="(prefers-color-scheme: dark)" srcset="./docs/assets/eeum-dark-logo.svg" /><img src="./docs/assets/eeum-light-logo.svg" alt="다음 이음큐브" height="32" /></picture> | 선택 | 깊이를 조절하는 웹 조사, 한국어 음성, 실시간 트렌드 | `daum/eeumcube` |
| <img src="./assets/toktok-logo.svg" alt="카카오 톡톡박사" height="24" /> | 필요 | 나를 기억하는 대화, 예약 브리핑 | `kakao/talktalk` |

이음큐브 대화는 로그인 없이 5회까지 됩니다. 로그인하면 한도가 풀립니다.

> **톡톡박사 사용 전에 알아 두세요.** 카카오 서비스 이용약관 제12조 2항 3호는 자동화 프로그램을 통한 기계적 접근을 이용 제한 사유로 정하고 있습니다. 모두라우터로 톡톡박사를 호출하면 카카오 계정의 이용이 제한될 수 있고, 책임은 사용자에게 있습니다. 그래서 톡톡박사는 로그인해도 자동 선택, `race`, `council`, `compare`에 들어가지 않습니다. 위험을 이해하고 포함하려면 `mor config set talktalk_in_auto true`를 실행합니다. `kakao/talktalk` 모델이나 `-p talktalk`로 직접 고르면 이 설정과 관계없이 호출됩니다.

서비스를 직접 고르지 않아도 됩니다. 아래 모델을 쓰면 모두라우터가 고릅니다.

| 모델 ID | 동작 |
| --- | --- |
| `mor/auto` | 정해 둔 순서대로 시도하고, 막히면 다음으로 넘어갑니다 |
| `mor/auto:fast` | 빠른 답을 우선합니다 |
| `mor/auto:deep` | 이음큐브의 깊은 조사를 먼저 씁니다 |
| `mor/auto:race` | 동시에 묻고 먼저 끝난 답을 씁니다 |

## 쓰던 도구에 연결하기

### OpenAI SDK

```python
from openai import OpenAI

client = OpenAI(base_url="http://127.0.0.1:8790/v1", api_key="mor")

resp = client.chat.completions.create(
    model="mor/auto",
    messages=[{"role": "user", "content": "한국어 RAG 설계 핵심 3가지"}],
)
print(resp.choices[0].message.content)
```

Open WebUI, Cursor, Continue처럼 OpenAI 주소를 바꿀 수 있는 앱에도 같은 값을 넣습니다.

### Claude Desktop, Cursor, Claude Code

```bash
mor mcp install
```

설치된 앱을 찾아 MCP 도구 아홉 가지를 등록합니다.

| 도구 | 하는 일 |
| --- | --- |
| `modu_chat` | 질문과 웹 검색 |
| `modu_compare` | 여러 AI의 답 비교 |
| `modu_models` | 모델과 상태 조회 |
| `modu_trend` | 다음 실시간 트렌드 |
| `modu_tts` | 한국어 음성 생성 |
| `modu_generate_image` | 에이닷올로 이미지를 만들어 파일로 저장 |
| `modu_transcribe_audio` | 오디오 파일을 한국어 글로 전사 |
| `modu_manage_schedule` | 톡톡박사 예약 브리핑 관리 |
| `modu_manage_memory` | 톡톡박사 장기 기억 관리 |

### 한국어 음성

```bash
curl http://127.0.0.1:8790/v1/audio/speech \
  -H "Content-Type: application/json" \
  -d '{"model":"tts-1","voice":"mina","input":"안녕하세요, 반갑습니다."}' \
  --output hello.mp3
```

목소리는 `mina`, `marceline`, `leila`, `lucas`, `mathias`입니다. Open WebUI에서는 음성 엔진을 OpenAI로 두고 같은 주소를 넣으면 됩니다.

## 터미널에서 쓰기

```bash
# 세 AI의 답을 나란히 비교
mor compare "파이썬 asyncio 장단점"

# 먼저 끝난 답 하나만
mor race "정규식으로 이메일 찾는 법"

# 여러 출처를 깊게 조사
mor -M daum/eeumcube:quality "2026 AI 반도체 동향"

# 파일을 붙여서 질문
mor -f app.py "버그가 있는지 봐줘"

# 변경 내용으로 커밋 메시지 작성
git diff | mor "커밋 메시지를 한 줄로 써줘"

# 음성 파일 만들고 바로 재생
mor tts "안녕하세요" -v mina -o hello.mp3 --play
```

<details>
<summary><b>관리 명령어</b></summary>

| 명령어 | 하는 일 |
| --- | --- |
| `mor setup` | 브라우저에서 로그인 정보를 가져와 연결 |
| `mor status` | 연결 상태 확인 |
| `mor doctor` | 실행 환경 진단 |
| `mor models` | 모델 목록 |
| `mor trend` | 다음 실시간 트렌드 |
| `mor service install` | 로그인할 때 서버 자동 실행 |
| `mor key create` | 서버 접속용 API 키 발급 |
| `mor update` | 최신 버전으로 업데이트 |

`mor service install`로 등록한 서버는 컴퓨터를 켤 때가 아니라 로그인할 때 시작됩니다. Linux에서 로그아웃한 뒤에도 계속 실행하려면 `loginctl enable-linger`를 실행해 주세요.

`modu`와 `modoorouter`로도 같은 명령을 실행할 수 있습니다.

</details>

## API

| 주소 | 설명 |
| --- | --- |
| `POST /v1/chat/completions` | 대화. 스트리밍과 도구 호출 지원 |
| `POST /v1/responses` | OpenAI Responses API 형식 |
| `POST /v1/audio/speech` | 한국어 음성 MP3 |
| `POST /v1/audio/transcriptions` | 한국어 음성 전사 |
| `POST /v1/images/generations` | 이미지 생성 |
| `POST /v1/compare` | 여러 AI의 답 비교 |
| `GET /v1/models` | 모델 목록 |
| `GET /v1/trends` | 다음 실시간 트렌드 |
| `GET /v1/activity` | 최근 요청과 실제로 답한 AI |
| `GET /v1/stats` | 서비스별 상태와 자동 선택 순서 |

요청마다 순서를 바꾸려면 `models`에 원하는 모델을 차례로 넣습니다.

```json
{
  "model": "mor/auto",
  "models": ["daum/eeumcube:quality", "skt/adot-all"],
  "messages": [{"role": "user", "content": "안녕하세요"}]
}
```

도구 호출은 요청을 프롬프트로 바꿔 처리합니다. 모델이 형식을 지키지 않으면 도구를 부르지 못할 수 있습니다.

### 입력 길이 한계

서비스마다 한 번에 받을 수 있는 입력 길이가 정해져 있습니다. 직접 측정한 값은 아래와 같습니다.

| 서비스 | 한 번에 받는 입력 |
| --- | --- |
| 에이닷올 | 약 4만 자 |
| 이음큐브 | 약 1만 1천 자 |
| 톡톡박사 | 1,000자 |

입력이 어떤 서비스의 한도를 넘으면 그 서비스는 호출하지 않고 건너뜁니다. 쓸 수 있는 서비스가 하나도 없으면 HTTP 400(`invalid_request_error`)으로 응답합니다. 모든 서비스가 실패했을 때도 HTTP 200이 아니라 오류 상태 코드로 응답합니다. 단, 답변이 한 글자라도 나간 뒤에 실패하면 스트림 안에서 `error` 이벤트로 알립니다.

코딩 에이전트는 첫 요청에서 시스템 프롬프트와 도구 목록만으로 수만 자를 보내는 경우가 많습니다. 이런 도구에서는 에이닷올만 쓸 수 있고, 대화가 길어지면 에이닷올의 한도에도 닿습니다. 코딩 에이전트의 주 모델로 쓰기보다는 짧은 질의응답이나 검색 용도로 쓰는 것을 권합니다.

## 자주 묻는 질문

<details>
<summary><b>자동 전환은 어떻게 동작하나요?</b></summary>

기본 순서는 에이닷올, 이음큐브, 톡톡박사입니다. 톡톡박사는 로그인했더라도 `talktalk_in_auto`를 켜기 전에는 건너뜁니다. 막힌 서비스는 잠시 뒤로 미룹니다. 한도 초과는 10분, 속도 제한은 1분, 서버 오류는 30초입니다. 순서는 대시보드에서 바꿀 수 있습니다.

</details>

<details>
<summary><b>내 질문과 로그인 정보는 어디로 가나요?</b></summary>

질문은 답하는 서비스로 전송됩니다. 자동 전환, 비교, `race`를 쓰면 여러 서비스로 전송될 수 있습니다. 로그인 쿠키는 내 컴퓨터에 저장하고, 해당 서비스에 요청할 때만 씁니다.

</details>

<details>
<summary><b>다른 기기에서도 접속할 수 있나요?</b></summary>

기본 설정에서는 내 컴퓨터에서만 접속됩니다. `mor serve --host 0.0.0.0`으로 열 수 있으며, 이때 API 키가 없으면 임시 키를 자동으로 만듭니다. 대화 내용과 계정이 걸린 서버이므로 인터넷에 직접 공개하지 않는 것이 좋습니다.

</details>

<details>
<summary><b>다른 웹 앱이나 프록시에서 호출하면 403이 나옵니다</b></summary>

모두라우터는 브라우저가 다른 웹페이지를 거쳐 호출하는 것을 막기 위해, 기본적으로 자기 주소(`127.0.0.1`, `localhost`, `::1`, `host.docker.internal`)에서 온 요청만 받습니다. 다른 출처의 웹 앱이나 Host를 바꾸는 프록시를 쓴다면 환경 변수로 허용할 주소를 쉼표로 구분해 추가합니다.

```bash
MODU_ALLOWED_ORIGINS=http://localhost:3000 MODU_ALLOWED_HOSTS=router.example.com mor serve
```

JSON 본문을 보내는 요청에는 `Content-Type: application/json` 헤더가 필요합니다. 헤더 없이 `curl -d`로 보내면 HTTP 415가 나옵니다. OpenAI SDK는 이 헤더를 자동으로 붙입니다.

</details>

<details>
<summary><b>공식 프로젝트인가요?</b></summary>

아닙니다. SK텔레콤, 다음, 카카오와 제휴 관계가 없습니다. 각 서비스가 바뀌면 일부 기능이 동작하지 않을 수 있습니다.

</details>

## 함께 만들기

버그 제보와 제안은 [이슈](https://github.com/hjun1052/modoorouter/issues)로 보내주시면 됩니다. 코드를 고쳤다면 테스트를 실행해 주시기 바랍니다.

```bash
python3 -m unittest discover -s tests
```

서비스 하나만 쓴다면 전용 CLI도 있습니다.

- [adot-all-cli](https://github.com/hjun1052/adot-all-cli): 에이닷올 전용. AI 노트와 통화 내역 지원
- [eeumcube-cli](https://github.com/hjun1052/eeumcube-cli): 이음큐브 전용. 4단계 조사와 음성 지원

유용하게 쓰셨다면 Star를 눌러주세요. 다른 분들이 프로젝트를 찾는 데 도움이 됩니다.

---

비공식 오픈소스 프로젝트입니다. 각 서비스의 이용약관을 지키는 범위에서 개인 개발과 연구 용도로 사용해 주시기 바랍니다. [MIT License](./LICENSE)

## Star History

<a href="https://www.star-history.com/?repos=hjun1052%2Fmodoorouter&type=date&legend=top-left">
 <picture>
   <source media="(prefers-color-scheme: dark)" srcset="https://api.star-history.com/chart?repos=hjun1052/modoorouter&type=date&theme=dark&legend=top-left" />
   <source media="(prefers-color-scheme: light)" srcset="https://api.star-history.com/chart?repos=hjun1052/modoorouter&type=date&legend=top-left" />
   <img alt="Star History Chart" src="https://api.star-history.com/chart?repos=hjun1052/modoorouter&type=date&legend=top-left" />
 </picture>
</a>
