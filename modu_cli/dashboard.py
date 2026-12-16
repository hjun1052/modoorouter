"""Zero-dependency local web dashboard for ModooRouter (:8790)."""

from __future__ import annotations

from . import __version__


def render_dashboard_html(api_key_required: bool = False) -> str:
    return _PAGE.replace("__VERSION__", __version__).replace(
        "__KEY_REQUIRED__", "true" if api_key_required else "false"
    )


# Raw string with literal placeholders, so the CSS and JS below need no brace or backslash escaping.
_PAGE = r"""<!doctype html>
<html lang="ko">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover" />
  <meta name="color-scheme" content="light dark" />
  <title>ModooRouter 모두라우터</title>
  <link rel="icon" type="image/svg+xml" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='16 20 96 86'%3E%3Cdefs%3E%3ClinearGradient id='l' x1='30' y1='94' x2='64' y2='34' gradientUnits='userSpaceOnUse'%3E%3Cstop offset='0%25' stop-color='%2338BDF8'/%3E%3Cstop offset='100%25' stop-color='%236366F1'/%3E%3C/linearGradient%3E%3ClinearGradient id='m' x1='64' y1='48' x2='64' y2='96' gradientUnits='userSpaceOnUse'%3E%3Cstop offset='0%25' stop-color='%23A855F7'/%3E%3Cstop offset='100%25' stop-color='%23FB7185'/%3E%3C/linearGradient%3E%3ClinearGradient id='r' x1='98' y1='94' x2='64' y2='34' gradientUnits='userSpaceOnUse'%3E%3Cstop offset='0%25' stop-color='%23FACC15'/%3E%3Cstop offset='100%25' stop-color='%23FB7185'/%3E%3C/linearGradient%3E%3C/defs%3E%3Cpath d='M30 92V46c0-9 10-13 17-7l17 16' fill='none' stroke='url(%23l)' stroke-width='12' stroke-linecap='round' stroke-linejoin='round'/%3E%3Cpath d='M98 92V46c0-9-10-13-17-7L64 55' fill='none' stroke='url(%23r)' stroke-width='12' stroke-linecap='round' stroke-linejoin='round'/%3E%3Cpath d='M64 55v39' fill='none' stroke='url(%23m)' stroke-width='12' stroke-linecap='round'/%3E%3C/svg%3E" />
  <style>
    :root {
      color-scheme: light dark;
      --ground: #ffffff; --side: #f3f4fa; --field: #ffffff;
      --text: #1b1d2a; --text-2: #565b70;
      --line: #dfe2ec; --line-field: #868ca3;
      --accent: #474bd1; --on-accent: #ffffff; --tint: #ecedfc;
      --ok: #16734a; --warn: #8a5300; --bad: #b3263c;
      --fs-s: 12px; --fs-m: 14px; --fs-l: 16px; --fs-xl: 22px;
      --r-s: 6px; --r-m: 10px; --r-pill: 999px;
      --mono: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
      --sans: "Pretendard Variable", Pretendard, -apple-system, BlinkMacSystemFont, "Apple SD Gothic Neo", "Malgun Gothic", "Segoe UI", sans-serif;
      --bottom: 0px; --top: 0px;
    }
    @media (prefers-color-scheme: dark) {
      :root {
        --ground: #1a1c27; --side: #13151e; --field: #13151e;
        --text: #eceef6; --text-2: #a6acc1;
        --line: #313548; --line-field: #6c7390;
        --accent: #a3a7ff; --on-accent: #13151e; --tint: #282b45;
        --ok: #66d19e; --warn: #f0b95a; --bad: #ff8b9a;
      }
    }
    *, *::before, *::after { box-sizing: border-box; }
    body {
      margin: 0; background: var(--ground); color: var(--text);
      font: 400 var(--fs-m)/1.6 var(--sans); word-break: keep-all; overflow-wrap: anywhere;
      -webkit-font-smoothing: antialiased;
    }
    button, input, select, textarea { font: inherit; color: inherit; }
    a { color: var(--accent); text-underline-offset: 3px; }
    h1, h2, p, ol, ul, dl, dd { margin: 0; }
    h1 { font-size: var(--fs-xl); font-weight: 700; line-height: 1.3; letter-spacing: -0.02em; }
    h2 { font-size: var(--fs-l); font-weight: 650; line-height: 1.4; }
    code, pre { font-family: var(--mono); }
    [hidden] { display: none !important; }
    :focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
    .sr { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); white-space: nowrap; }
    .sub { color: var(--text-2); }
    .small { font-size: var(--fs-s); }
    .ok { color: var(--ok); } .warn { color: var(--warn); } .bad { color: var(--bad); }

    /* Shell */
    .shell { display: grid; grid-template-columns: 208px minmax(0, 1fr); min-height: 100dvh; }
    .side {
      position: sticky; top: 0; height: 100dvh; padding: 20px 12px; background: var(--side);
      display: flex; flex-direction: column; gap: 20px;
    }
    .brand { display: flex; align-items: center; gap: 10px; padding: 0 10px; font-size: var(--fs-l); font-weight: 700; color: var(--text); text-decoration: none; }
    .nav { display: grid; gap: 2px; }
    .nav a { padding: 8px 10px; border-radius: var(--r-s); color: var(--text-2); text-decoration: none; font-weight: 550; }
    .nav a:hover { color: var(--text); }
    .nav a[aria-current] { background: var(--tint); color: var(--accent); }
    .side-foot { margin-top: auto; padding: 0 10px; display: grid; gap: 4px; }
    .main { padding: 32px 40px calc(48px + var(--bottom)); width: 100%; max-width: 1080px; }
    .head { display: flex; align-items: center; justify-content: space-between; gap: 12px 20px; flex-wrap: wrap; margin-bottom: 24px; }
    .section { margin-top: 32px; }
    .section > h2 { margin-bottom: 10px; }
    .notice { padding: 12px 14px; border-radius: var(--r-m); background: var(--tint); margin-bottom: 24px; }

    /* Controls */
    .field, .btn { min-height: 40px; border-radius: var(--r-s); }
    .field { width: 100%; padding: 8px 12px; background: var(--field); border: 1px solid var(--line-field); }
    .field::placeholder { color: var(--text-2); opacity: 1; }
    textarea.field { display: block; resize: vertical; line-height: 1.6; }
    .label { display: block; margin-bottom: 6px; font-weight: 600; }
    .btn {
      display: inline-flex; align-items: center; justify-content: center; padding: 0 16px; border: 1px solid var(--line-field);
      background: transparent; color: var(--text); font-weight: 600; text-decoration: none; white-space: nowrap; cursor: pointer;
    }
    .btn:hover { border-color: var(--accent); color: var(--accent); }
    .btn.primary { background: var(--accent); border-color: var(--accent); color: var(--on-accent); }
    .btn.primary:hover { filter: brightness(1.08); }
    .btn.stop { border-color: var(--bad); color: var(--bad); background: transparent; }
    .btn:disabled { opacity: .6; cursor: default; }
    .copy { border: 0; padding: 2px 0; background: none; color: var(--text-2); font-family: var(--mono); font-size: var(--fs-s); text-align: left; cursor: pointer; }
    .copy:hover { color: var(--accent); text-decoration: underline; }
    .actions { display: flex; align-items: center; gap: 10px 16px; flex-wrap: wrap; }
    .spread { justify-content: space-between; }

    /* Routing order */
    .route { list-style: none; padding: 0; display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); border: 1px solid var(--line); border-radius: var(--r-m); overflow: hidden; }
    .route li { padding: 14px 16px 16px; min-width: 0; }
    .route li + li { border-left: 1px solid var(--line); }
    .route li.next { background: var(--tint); }
    .route .place { display: flex; align-items: center; justify-content: space-between; gap: 6px; margin-bottom: 8px; font-size: var(--fs-s); color: var(--text-2); }
    .route .next .place { color: var(--accent); font-weight: 650; }
    .route-ctl { display: inline-flex; gap: 4px; }
    .route-ctl button {
      min-width: 24px; height: 24px; padding: 0 5px; border: 1px solid var(--line); border-radius: 5px;
      background: var(--ground); color: var(--text-2); font-size: 12px; line-height: 1; cursor: pointer;
    }
    .route-ctl button:hover:not(:disabled) { border-color: var(--accent); color: var(--accent); }
    .route-ctl button:disabled { opacity: .35; cursor: default; }
    .who { display: flex; align-items: center; gap: 8px; font-weight: 650; }
    .who svg { flex: none; }

    /* Activity log */
    .act-list { list-style: none; padding: 0; border: 1px solid var(--line); border-radius: var(--r-m); overflow: hidden; }
    .act-row { display: grid; grid-template-columns: 76px minmax(0, 1fr) auto; gap: 6px 14px; align-items: center; padding: 12px 16px; }
    .act-row + .act-row { border-top: 1px solid var(--line); }
    .act-row:hover { background: var(--side); }
    .act-tags { display: inline-flex; flex-wrap: wrap; gap: 6px; align-items: center; }
    .act-tag { padding: 2px 7px; border-radius: 999px; background: var(--side); border: 1px solid var(--line); font-size: 12px; color: var(--text-2); white-space: nowrap; }
    .act-tag.accent { background: var(--tint); border-color: transparent; color: var(--accent); font-weight: 600; }
    .act-tag.bad { border-color: var(--bad); color: var(--bad); }

    /* Model list */
    .models { list-style: none; padding: 0; border: 1px solid var(--line); border-radius: var(--r-m); overflow: hidden; }
    .row { position: relative; display: grid; grid-template-columns: 24px minmax(0, 1fr) 220px 72px; gap: 0 14px; align-items: center; padding: 12px 10px 12px 16px; }
    .row + .row { border-top: 1px solid var(--line); }
    .row:hover { background: var(--side); }
    .row > svg { width: 24px; height: 24px; color: var(--accent); }
    .row .name { color: var(--text); font-weight: 650; text-decoration: none; }
    .row .name::after { content: ""; position: absolute; inset: 0; }
    .row .name:focus-visible { outline: none; }
    .row .name:focus-visible::after { outline: 2px solid var(--accent); outline-offset: -2px; border-radius: var(--r-m); }
    .row .state { margin-left: 8px; font-size: var(--fs-s); }
    .row .copy, .row .go { position: relative; z-index: 1; }
    .row .copy { justify-self: start; display: inline-flex; align-items: center; gap: 6px; min-height: 32px; }
    .row .copy svg { opacity: 0; }
    .row:hover .copy svg, .row .copy:focus-visible svg { opacity: 1; }
    .row .go { display: grid; place-items: center; min-height: 36px; border-radius: var(--r-s); font-weight: 600; text-decoration: none; }
    .row:hover .go, .row .go:hover { background: var(--tint); }
    .facts { display: grid; grid-template-columns: max-content minmax(0, 1fr); gap: 8px 24px; }
    .facts dt { color: var(--text-2); }
    .facts .copy { margin-right: 12px; }

    /* Code samples */
    .tabs { display: flex; gap: 4px; flex-wrap: wrap; }
    .tabs button { min-height: 32px; padding: 0 12px; border: 0; border-radius: var(--r-pill); background: none; color: var(--text-2); font-weight: 550; cursor: pointer; }
    .tabs button:hover { color: var(--text); }
    .tabs button[aria-pressed=true] { background: var(--tint); color: var(--accent); }
    pre.code, .answer pre { margin: 10px 0 0; padding: 16px; border-radius: var(--r-m); background: var(--side); font-size: 12px; line-height: 1.65; overflow-x: auto; white-space: pre; overflow-wrap: normal; }

    /* Chat */
    .view-chat { display: flex; flex-direction: column; height: calc(100dvh - 56px - var(--top) - var(--bottom)); max-width: 800px; }
    .view-chat .head { margin-bottom: 12px; }
    .view-chat .head .field { width: auto; max-width: 100%; }
    .log { flex: 1; min-height: 0; overflow-y: auto; padding: 12px 4px 20px; display: flex; flex-direction: column; gap: 24px; }
    .ask { align-self: flex-end; max-width: 85%; padding: 10px 14px; border-radius: var(--r-m); background: var(--tint); white-space: pre-wrap; }
    .reply .answer { font-size: var(--fs-l); line-height: 1.75; }
    .meta { margin-top: 10px; font-size: var(--fs-s); color: var(--text-2); }
    .empty { margin: auto 0; display: grid; gap: 14px; justify-items: start; }
    .examples { display: flex; flex-wrap: wrap; gap: 8px; }
    .examples button { min-height: 36px; padding: 6px 14px; border: 1px solid var(--line); border-radius: var(--r-pill); background: none; text-align: left; cursor: pointer; }
    .examples button:hover { border-color: var(--accent); color: var(--accent); }
    .compose { display: flex; align-items: flex-end; gap: 10px; }
    .compose .field { flex: 1; min-width: 0; min-height: 46px; max-height: 200px; resize: none; field-sizing: content; padding: 10px 12px; }
    .compose .btn { min-height: 46px; }
    .attach-bar { display: flex; flex-wrap: wrap; gap: 8px; padding: 6px 0 10px; }
    .attach-chip { display: inline-flex; align-items: center; gap: 6px; padding: 4px 10px; border: 1px solid var(--line); border-radius: var(--r-pill); background: var(--tint); font-size: var(--fs-s); }
    .attach-chip button { border: 0; background: none; color: var(--text-2); cursor: pointer; padding: 0 2px; font-size: 14px; line-height: 1; }
    .attach-chip button:hover { color: var(--bad); }
    .stt-box { margin-top: 14px; padding: 14px 16px; border: 1px solid var(--line); border-radius: var(--r-m); background: var(--side); white-space: pre-wrap; line-height: 1.65; }
    .browser-box { padding: 14px 16px; border: 1px solid var(--line); border-radius: var(--r-m); background: var(--side); margin-bottom: 18px; }
    dialog.modal { max-width: 440px; width: calc(100% - 32px); padding: 22px 24px; border: 1px solid var(--line); border-radius: var(--r-m); background: var(--ground); color: var(--text); box-shadow: 0 20px 60px rgba(0,0,0,.45); }
    dialog.modal::backdrop { background: rgba(0,0,0,.55); backdrop-filter: blur(2px); }
    dialog.modal h3 { margin: 0 0 8px; font-size: 16px; }
    .modal-list { display: grid; gap: 8px; margin: 16px 0; }
    .modal-list .btn { justify-content: space-between; width: 100%; text-align: left; }

    /* Rendered answers */
    .answer > :first-child { margin-top: 0; }
    .answer p, .answer ul, .answer ol, .answer blockquote, .answer .tbl { margin: 12px 0 0; }
    .answer h3, .answer h4, .answer h5, .answer h6 { margin: 20px 0 0; font-size: inherit; font-weight: 700; }
    .answer h3 { font-size: 1.12em; }
    .answer ul, .answer ol { padding-left: 1.5em; }
    .answer li { margin-top: 4px; }
    .answer li > ul, .answer li > ol { margin-top: 0; }
    .answer :not(pre) > code { padding: 1px 5px; border-radius: 4px; background: var(--side); font-size: .88em; }
    .answer blockquote { padding-left: 14px; border-left: 2px solid var(--line-field); color: var(--text-2); }
    .answer hr { margin: 20px 0; border: 0; border-top: 1px solid var(--line); }
    .answer .tbl { overflow-x: auto; }
    .answer table { border-collapse: collapse; font-size: var(--fs-m); line-height: 1.5; }
    .answer th, .answer td { padding: 7px 12px; border: 1px solid var(--line); text-align: left; vertical-align: top; min-width: 84px; }
    .answer th { background: var(--side); }

    /* Compare */
    .cols { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); margin-top: 28px; border-top: 1px solid var(--line); }
    .cols article { padding: 16px 20px 24px; min-width: 0; }
    .cols article:first-child { padding-left: 0; }
    .cols article:last-child { padding-right: 0; }
    .cols article + article { border-left: 1px solid var(--line); }
    .cols header { display: flex; align-items: center; justify-content: space-between; gap: 8px; margin-bottom: 12px; }
    .time { font-size: var(--fs-s); color: var(--text-2); font-variant-numeric: tabular-nums; white-space: nowrap; }

    /* Speech */
    .voices { display: grid; grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); gap: 8px; border: 0; padding: 0; margin: 0 0 24px; min-width: 0; }
    .voices legend { padding: 0; margin-bottom: 8px; font-weight: 600; }
    .voices label { display: grid; grid-template-columns: auto 1fr; column-gap: 10px; align-items: center; padding: 10px 12px; border: 1px solid var(--line); border-radius: var(--r-m); cursor: pointer; }
    .voices label:has(:checked) { border-color: var(--accent); background: var(--tint); }
    .voices span { grid-column: 2; }
    input[type=radio], input[type=range] { accent-color: var(--accent); }
    audio { width: 100%; margin-top: 20px; }
    .narrow { max-width: 720px; }
    .msg { min-height: 1.6em; margin-top: 10px; }

    @media (max-width: 760px) {
      :root { --bottom: calc(57px + env(safe-area-inset-bottom)); --top: 53px; }
      .shell { display: block; }
      .side { position: static; height: 53px; padding: 0 16px; justify-content: center; background: var(--ground); border-bottom: 1px solid var(--line); }
      .brand { padding: 0; }
      .side-foot { display: none; }
      .nav { position: fixed; z-index: 10; inset: auto 0 0; grid-template-columns: repeat(7, 1fr); gap: 2px; padding: 6px 6px calc(6px + env(safe-area-inset-bottom)); background: var(--ground); border-top: 1px solid var(--line); }
      .nav a { min-height: 44px; display: grid; place-items: center; padding: 0; }
      .main { padding: 20px 16px calc(32px + var(--bottom)); }
      .main:has(.view-chat:not([hidden])) { padding-bottom: 0; }
      .view-chat { height: calc(100dvh - 32px - var(--top) - var(--bottom)); }
      .head .search { width: 100%; }
      .route, .cols { grid-template-columns: minmax(0, 1fr); }
      .route li { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 2px 12px; padding: 12px 14px; }
      .route .place { grid-column: 1 / -1; margin: 0; }
      .route li + li { border-left: 0; border-top: 1px solid var(--line); }
      .row { grid-template-columns: 24px minmax(0, 1fr) 64px; padding: 12px 6px 12px 14px; gap: 0 12px; }
      .row .copy { display: none; }
      .row .go { min-height: 44px; }
      .cols article, .cols article:first-child, .cols article:last-child { padding: 16px 0 20px; }
      .cols article + article { border-left: 0; border-top: 1px solid var(--line); }
      .field { font-size: 16px; }
    }
    @media (prefers-reduced-motion: no-preference) {
      .wait { animation: wait 1.4s ease-in-out infinite alternate; }
      @keyframes wait { from { opacity: 1; } to { opacity: .55; } }
    }
  </style>
</head>
<body>
  <div class="shell">
    <div class="side">
      <a class="brand" href="#models">
        <svg width="26" height="24" viewBox="16 20 96 86" fill="none" aria-hidden="true" stroke-width="12" stroke-linecap="round" stroke-linejoin="round">
          <defs>
            <linearGradient id="tbL" x1="30" y1="94" x2="64" y2="34" gradientUnits="userSpaceOnUse"><stop stop-color="#38BDF8"/><stop offset="1" stop-color="#6366F1"/></linearGradient>
            <linearGradient id="tbM" x1="64" y1="48" x2="64" y2="96" gradientUnits="userSpaceOnUse"><stop stop-color="#A855F7"/><stop offset="1" stop-color="#FB7185"/></linearGradient>
            <linearGradient id="tbR" x1="98" y1="94" x2="64" y2="34" gradientUnits="userSpaceOnUse"><stop stop-color="#FACC15"/><stop offset="1" stop-color="#FB7185"/></linearGradient>
          </defs>
          <path d="M30 92V46c0-9 10-13 17-7l17 16" stroke="url(#tbL)"/>
          <path d="M98 92V46c0-9-10-13-17-7L64 55" stroke="url(#tbR)"/>
          <path d="M64 55v39" stroke="url(#tbM)"/>
        </svg>
        모두라우터
      </a>
      <nav class="nav" aria-label="주 메뉴">
        <a href="#models">모델</a>
        <a href="#chat">채팅</a>
        <a href="#compare">비교</a>
        <a href="#speech">음성</a>
        <a href="#image">이미지</a>
        <a href="#activity">활동</a>
        <a href="#connect">연결</a>
      </nav>
      <div class="side-foot small sub">
        <span>API 주소</span>
        <button class="copy base-url" type="button"></button>
        <span>버전 __VERSION__</span>
      </div>
    </div>

    <main class="main">
      <p class="notice" id="notice" role="status" hidden></p>

      <section data-view="models">
        <div class="head">
          <h1>모델</h1>
          <input class="field search" id="search" type="search" style="max-width:280px" placeholder="이름이나 기능으로 검색" aria-label="모델 검색" />
        </div>
        <h2 style="margin-bottom:10px">자동 선택 순서</h2>
        <ol class="route" id="route"></ol>
        <div id="model-list"><p class="section sub">모델을 불러오는 중입니다.</p></div>
      </section>

      <section data-view="detail" hidden>
        <p style="margin-bottom:16px"><a href="#models">모델 목록으로</a></p>
        <div id="detail"></div>
      </section>

      <section data-view="chat" class="view-chat" hidden>
        <div class="head">
          <h1>채팅</h1>
          <div class="actions">
            <select class="field" id="chat-model" aria-label="채팅 모델"><option value="mor/auto">자동</option></select>
            <button class="btn" id="chat-clear" type="button">새 대화</button>
          </div>
        </div>
        <div class="log" id="chat-log" role="log" tabindex="0" aria-label="대화 내용"></div>
        <div class="attach-bar" id="chat-attach-bar" hidden></div>
        <form class="compose" id="chat-form">
          <input type="file" id="chat-file" accept=".jpg,.jpeg,.png,.pdf,.doc,.docx,.hwp,.hwpx" hidden />
          <button class="btn" id="chat-file-btn" type="button" title="이미지·PDF·HWP·DOCX 첨부" aria-label="파일 첨부">📎</button>
          <textarea class="field" id="chat-input" rows="1" placeholder="무엇이든 물어보세요 (이미지·PDF·HWP 첨부 가능)" aria-label="메시지"></textarea>
          <button class="btn primary" id="chat-send">보내기</button>
        </form>
      </section>

      <section data-view="compare" hidden>
        <div class="head"><h1>비교</h1></div>
        <form id="cmp-form">
          <label class="label" for="cmp-input">세 AI에 같은 질문을 보냅니다</label>
          <textarea class="field" id="cmp-input" rows="3" placeholder="비교해 보고 싶은 질문"></textarea>
          <div class="actions spread" style="margin-top:12px">
            <div class="examples" id="cmp-examples"></div>
            <button class="btn primary" id="cmp-send">비교하기</button>
          </div>
        </form>
        <div class="cols" id="cmp-out"></div>
      </section>

      <section data-view="speech" hidden>
        <div class="narrow">
          <div class="head"><h1>음성</h1></div>
          <form id="tts-form">
            <fieldset class="voices">
              <legend>목소리</legend>
              <label><input type="radio" name="voice" value="mina" checked />미나<span class="small sub">청년 여성, 부드러움</span></label>
              <label><input type="radio" name="voice" value="marceline" />마르셀린<span class="small sub">청년 여성, 차분함</span></label>
              <label><input type="radio" name="voice" value="leila" />레일라<span class="small sub">중년 여성, 차분함</span></label>
              <label><input type="radio" name="voice" value="lucas" />루카스<span class="small sub">청년 남성, 부드러움</span></label>
              <label><input type="radio" name="voice" value="mathias" />마티아스<span class="small sub">중년 남성, 부드러움</span></label>
              <label><input type="radio" name="voice" value="nana_ai" />나나 AI<span class="small sub">카카오 뉴톤 Deep (로그인)</span></label>
            </fieldset>
            <label class="label" for="tts-input">읽을 문장</label>
            <textarea class="field" id="tts-input" rows="4">안녕하세요. 모두라우터로 만든 한국어 음성입니다.</textarea>
            <div class="actions spread" style="margin-top:14px">
              <label class="actions">속도 <input id="tts-speed" type="range" min="0.5" max="2" step="0.1" value="1" /><output id="tts-speed-out" for="tts-speed">1.0배</output></label>
              <button class="btn primary" id="tts-send">음성 만들기</button>
            </div>
          </form>
          <p class="msg sub" id="tts-msg" role="status"></p>
          <audio id="tts-audio" controls hidden></audio>
          <p style="margin-top:12px"><a id="tts-dl" download="modoorouter.mp3" hidden>MP3 내려받기</a></p>

          <div class="section">
            <h2>음성 → 텍스트 전사 (무료 한국어 STT)</h2>
            <p class="sub" style="margin:4px 0 14px">로그인한 SKT 에이닷올 노트로 오디오 파일(MP3·M4A·WAV·OGG)을 화자 분리와 함께 전사합니다. (<code>POST /v1/audio/transcriptions</code>)</p>
            <form id="stt-form">
              <div class="actions spread">
                <input type="file" id="stt-file" class="field" accept="audio/*,.mp3,.m4a,.wav,.ogg" style="max-width:420px" />
                <button class="btn primary" id="stt-send">전사하기</button>
              </div>
            </form>
            <p class="msg sub" id="stt-msg" role="status"></p>
            <div id="stt-wrap" hidden>
              <div class="stt-box" id="stt-out"></div>
              <p style="margin-top:10px"><button class="btn" id="stt-copy" type="button">전사 텍스트 복사</button></p>
            </div>
          </div>
        </div>
      </section>

      <section data-view="image" hidden>
        <div class="narrow">
          <div class="head"><h1>이미지 생성</h1></div>
          <p class="sub" style="margin-bottom:18px">로그인한 SKT 에이닷올 계정으로 무료 AI 이미지를 생성합니다. (<code>POST /v1/images/generations</code>)</p>
          <form id="img-form">
            <label class="label" for="img-input">이미지 프롬프트</label>
            <textarea class="field" id="img-input" rows="3" placeholder="예: 해질녘 한강 위로 날아가는 종이비행기, 따뜻한 수채화 일러스트"></textarea>
            <div class="actions spread" style="margin-top:14px">
              <label class="actions">비율
                <select class="field" id="img-size" style="width:auto">
                  <option value="1024x1024">정사각형 (1024×1024)</option>
                  <option value="1792x1024">가로형 (1792×1024)</option>
                  <option value="1024x1792">세로형 (1024×1792)</option>
                </select>
              </label>
              <button class="btn primary" id="img-send">이미지 만들기</button>
            </div>
          </form>
          <p class="msg sub" id="img-msg" role="status"></p>
          <div id="img-out" style="margin-top:16px"></div>
        </div>
      </section>

      <section data-view="activity" hidden>
        <div class="head">
          <h1>활동</h1>
          <button class="btn" id="act-refresh" type="button">새로고침</button>
        </div>
        <p class="sub" style="margin:-12px 0 18px">이 라우터로 들어온 최근 API 요청 기록입니다. 자동 폴백, 도구 호출, 멀티턴 재사용 여부를 바로 확인할 수 있습니다.</p>
        <div id="act-root"><p class="sub">기록을 불러오는 중입니다.</p></div>
      </section>

      <section data-view="connect" hidden>
        <div class="head"><h1>연결</h1></div>
        <div>
          <h2>앱에서 쓰기</h2>
          <p class="sub" style="margin:4px 0 14px">OpenAI 호환 앱에 이 주소를 넣으면 됩니다. <button class="copy base-url" type="button"></button></p>
          <div id="connect-code"></div>
        </div>
        <div class="section narrow">
          <h2>AI 계정 연결</h2>
          <p class="sub" style="margin:4px 0 14px">톡톡박사는 로그인이 필요합니다. 에이닷올과 이음큐브는 로그인 없이도 쓸 수 있으며, 로그인하면 이미지 생성·파일 분석·STT·무제한 대화가 열립니다.</p>
          <form id="auth-form">
            <label class="label" for="auth-prov">서비스</label>
            <select class="field" id="auth-prov" style="max-width:240px">
              <option value="adot">SKT 에이닷올</option>
              <option value="eeum">다음 이음큐브</option>
              <option value="talktalk">카카오 톡톡박사</option>
            </select>
            <div class="browser-box" style="margin-top:14px">
              <div style="display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap">
                <div>
                  <strong>브라우저로 원클릭 로그인</strong>
                  <p class="small sub" id="browser-detected" style="margin:2px 0 0">현재 브라우저 감지 중...</p>
                </div>
                <div class="actions">
                  <button class="btn primary" id="auth-browser-open" type="button">브라우저에서 로그인 열기</button>
                  <button class="btn" id="auth-browser-import" type="button">로그인 완료 · 쿠키 가져오기</button>
                </div>
              </div>
            </div>
            <label class="label" for="auth-raw" style="margin-top:14px">직접 붙여넣기 (쿠키 또는 cURL)</label>
            <textarea class="field" id="auth-raw" rows="3" spellcheck="false" autocomplete="off" aria-describedby="auth-help"></textarea>
            <p class="small sub" id="auth-help" style="margin-top:6px">위 원클릭 로그인이 어렵다면 개발자 도구 네트워크 탭에서 요청을 "cURL로 복사"해 붙여넣으세요. 이 라우터에만 저장됩니다.</p>
            <div class="actions" style="margin-top:14px">
              <button class="btn">cURL로 계정 연결</button>
              <button class="btn" id="auth-sync" type="button">기존 CLI 로그인 가져오기</button>
            </div>
          </form>
          <p class="msg" id="auth-msg" role="status"></p>
        </div>
        <dialog class="modal" id="browser-modal" aria-labelledby="browser-modal-title">
          <h3 id="browser-modal-title">다른 브라우저로 로그인하기</h3>
          <p class="sub small" id="browser-modal-msg" style="margin:0"></p>
          <div class="modal-list" id="browser-modal-list"></div>
          <div class="actions spread" style="margin-top:14px">
            <button class="btn" id="browser-modal-curl" type="button">직접 cURL 붙여넣기</button>
            <button class="btn" id="browser-modal-close" type="button">닫기</button>
          </div>
        </dialog>
        <div class="section narrow">
          <h2>이음큐브 출처 표시</h2>
          <p class="sub" style="margin:4px 0 14px">이음큐브 답변의 <code>[cite-N]</code> 표기를 어떻게 보여줄지 선택할 수 있습니다.</p>
          <select class="field" id="cite-style" aria-label="이음큐브 출처 표시 방식" style="max-width:280px">
            <option value="links">링크로 변환 — [1](출처) (추천)</option>
            <option value="strip">본문에서 숨김 (깔끔한 텍스트)</option>
            <option value="raw">원본 그대로 유지 ([cite-N])</option>
          </select>
          <p class="msg small sub" id="cite-msg" role="status"></p>
        </div>
        <div class="section narrow">
          <h2>라우터 API 키</h2>
          <p class="sub" style="margin:4px 0 14px" id="key-help">이 라우터는 API 키 없이 열려 있습니다.</p>
          <input class="field" id="api-key" type="password" autocomplete="off" placeholder="sk-modu-..." aria-label="라우터 API 키" style="max-width:360px" />
        </div>
      </section>
    </main>
  </div>

  <script>
    const KEY_REQUIRED = __KEY_REQUIRED__;
    const $ = id => document.getElementById(id);
    const origin = location.origin;

    // md:start  Everything is HTML-escaped before any markup is added: answers are untrusted text.
    function esc(s) {
      return String(s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
    }
    function mdInline(raw) {
      const kept = [];
      const keep = html => '\u0000' + (kept.push(html) - 1) + '\u0000';
      return esc(raw)
        .replace(/`([^`]+)`/g, (_, c) => keep('<code>' + c + '</code>'))
        .replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g, (_, t, u) => keep('<a href="' + u + '" target="_blank" rel="noopener noreferrer">') + t + keep('</a>'))
        .replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
        .replace(/(^|[^*\w])\*([^*\s](?:[^*]*[^*\s])?)\*(?![*\w])/g, '$1<em>$2</em>')
        .replace(/~~(.+?)~~/g, '<del>$1</del>')
        .replace(/\u0000(\d+)\u0000/g, (_, i) => kept[i]);
    }
    function md(src) {
      const lines = String(src).replace(/\u0000/g, '').replace(/\r\n?/g, '\n').split('\n');
      const ITEM = /^(\s*)([-*+]|\d+[.)])\s+(.*)$/;
      const FENCE = /^\s*```/;
      const HEAD = /^\s{0,3}(#{1,6})\s+(.*)$/;
      const RULE = /^\s*([-*_])(?:\s*\1){2,}\s*$/;
      const QUOTE = /^\s*>\s?/;
      const isTable = n => (lines[n] || '').includes('|') && /^\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)+\|?\s*$/.test(lines[n + 1] || '');
      const cells = l => l.trim().replace(/^\||\|$/g, '').split('|').map(c => mdInline(c.trim()));
      const starts = n => FENCE.test(lines[n]) || HEAD.test(lines[n]) || RULE.test(lines[n]) || QUOTE.test(lines[n]) || ITEM.test(lines[n]) || isTable(n);
      let i = 0;

      function list() {
        const [, pad, mark] = ITEM.exec(lines[i]);
        const ordered = /\d/.test(mark);
        const items = [];
        while (i < lines.length) {
          if (!lines[i].trim()) {
            if (ITEM.test(lines[i + 1] || '')) { i++; continue; }
            break;
          }
          const m = RULE.test(lines[i]) ? null : ITEM.exec(lines[i]);
          if (!m) {
            if (!/^\s+/.test(lines[i]) || FENCE.test(lines[i])) break;
            items[items.length - 1] += '<br>' + mdInline(lines[i++].trim());
          } else if (m[1].length > pad.length + 1) {
            items[items.length - 1] += list();
          } else if (m[1].length < pad.length || /\d/.test(m[2]) !== ordered) {
            break;
          } else {
            items.push(mdInline(m[3]));
            i++;
          }
        }
        const body = items.map(t => '<li>' + t + '</li>').join('');
        return ordered ? '<ol start="' + parseInt(mark, 10) + '">' + body + '</ol>' : '<ul>' + body + '</ul>';
      }

      let out = '';
      while (i < lines.length) {
        const line = lines[i];
        let m;
        if (!line.trim()) { i++; }
        else if (FENCE.test(line)) {
          const code = [];
          i++;
          while (i < lines.length && !FENCE.test(lines[i])) code.push(lines[i++]);
          i++;
          out += '<pre><code>' + esc(code.join('\n')) + '</code></pre>';
        }
        else if ((m = HEAD.exec(line))) { const n = Math.min(6, m[1].length + 2); out += `<h${n}>${mdInline(m[2])}</h${n}>`; i++; }
        else if (RULE.test(line)) { out += '<hr>'; i++; }
        else if (isTable(i)) {
          const head = cells(line);
          const rows = [];
          i += 2;
          while (i < lines.length && lines[i].includes('|')) rows.push(cells(lines[i++]));
          const tr = (r, t) => '<tr>' + r.map(c => `<${t}>${c}</${t}>`).join('') + '</tr>';
          out += '<div class="tbl"><table><thead>' + tr(head, 'th') + '</thead><tbody>' + rows.map(r => tr(r, 'td')).join('') + '</tbody></table></div>';
        }
        else if (QUOTE.test(line)) {
          const q = [];
          while (i < lines.length && QUOTE.test(lines[i])) q.push(mdInline(lines[i++].replace(QUOTE, '')));
          out += '<blockquote>' + q.join('<br>') + '</blockquote>';
        }
        else if (ITEM.test(line)) { out += list(); }
        else {
          const p = [mdInline(lines[i++])];
          while (i < lines.length && lines[i].trim() && !starts(i)) p.push(mdInline(lines[i++]));
          out += '<p>' + p.join('<br>') + '</p>';
        }
      }
      return out;
    }
    // md:end

    /* Providers and models */
    const PROVIDERS = {
      adot: { name: '에이닷올', model: 'skt/adot-all' },
      eeum: { name: '이음큐브', model: 'daum/eeumcube' },
      talktalk: { name: '톡톡박사', model: 'kakao/talktalk' },
    };
    // Shorter display copy than the API catalog; models missing here fall back to their catalog text.
    const COPY = {
      'mor/auto': ['자동', '응답이 막히면 다음 AI로 넘어갑니다'],
      'mor/auto:fast': ['빠른 답변', '짧게 조사하고 빨리 답합니다'],
      'mor/auto:deep': ['깊은 조사', '이음큐브로 여러 출처를 먼저 조사합니다'],
      'mor/auto:race': ['가장 빠른 응답', '동시에 묻고 먼저 끝난 답을 씁니다'],
      'mor/auto:council': ['3사 합의', '여러 AI에 동시에 묻고 교차검증해 하나로 종합합니다'],
      'skt/adot-all': ['에이닷올', '로그인 없이 대화하고 웹을 검색합니다'],
      'daum/eeumcube': ['이음큐브', '질문에 맞춰 조사 깊이를 조절합니다'],
      'daum/eeumcube:speed': ['이음큐브 빠르게', '짧게 조사합니다'],
      'daum/eeumcube:balanced': ['이음큐브 균형', '조사 깊이와 속도를 맞춥니다'],
      'daum/eeumcube:quality': ['이음큐브 깊게', '더 많은 웹 출처를 교차 조사합니다'],
      'kakao/talktalk': ['톡톡박사', '카카오 계정의 메모리와 예약 브리핑을 씁니다'],
      'nc/varco-tts': ['NC 바르코', '한국어 목소리 5종으로 MP3를 만듭니다'],
    };
    const EXAMPLES = ['오늘 한국 주요 뉴스 세 가지 요약해줘', '전세와 월세 장단점을 표로 비교해줘', '회의 일정을 미루는 메일 써줘'];

    let models = [];
    let stats = {};
    let order = null;
    let configuredOrder = ['adot', 'eeum', 'talktalk'];
    let actItems = [];

    const provOf = m => ({ skt: 'adot', daum: 'eeum', nc: 'eeum', kakao: 'talktalk' }[m.id.split('/')[0]] || 'auto');
    const isSpeech = m => m.capabilities.includes('tts') && !m.capabilities.includes('chat');
    const needsLogin = p => models.some(m => provOf(m) === p && m.status === 'auth_required');
    const seconds = ms => (ms / 1000).toFixed(1) + '초';

    let svgUid = 0;
    function icon(p) {
      const open = '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" aria-hidden="true">';
      if (p === 'adot') return open + '<path d="M5 17.5c0-2.8 2.8-4.5 6.8-4.5h2.4M10.5 17.5L13.2 6.5c.4-1.3 1.5-1.3 1.9 0l3.2 11" stroke="#4F7CFF" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/><circle cx="19.5" cy="17.2" r="1.6" fill="#A855F7"/></svg>';
      if (p === 'eeum') {
        const g = 'eg' + (++svgUid);
        return open + `<defs><linearGradient id="${g}" x1="3" y1="3" x2="21" y2="21" gradientUnits="userSpaceOnUse"><stop stop-color="#FF4F6D"/><stop offset=".55" stop-color="#F97316"/><stop offset="1" stop-color="#22D3EE"/></linearGradient></defs><path d="M12 3C7.2 3 4 8.2 4 14.5c0 2.6 1.2 4.5 2.8 4.5 1.1 0 1.8-.8 2.4-1.8.6 1 1.6 1.8 2.8 1.8s2.2-.8 2.8-1.8c.6 1 1.3 1.8 2.4 1.8 1.6 0 2.8-1.9 2.8-4.5C20 8.2 16.8 3 12 3Z" fill="url(#${g})"/><path d="M12 7.5l1.3 3.2 3.2 1.3-3.2 1.3L12 16.5l-1.3-3.2-3.2-1.3 3.2-1.3L12 7.5Z" fill="#0D0F14"/></svg>`;
      }
      if (p === 'talktalk') return open + '<path d="M12 3.5C6.8 3.5 2.5 6.8 2.5 10.9c0 2.6 1.7 4.9 4.3 6.2l-1.1 3.9 4.5-3c.6.1 1.2.1 1.8.1 5.2 0 9.5-3.3 9.5-7.2S17.2 3.5 12 3.5Z" fill="#FEE500"/><g fill="#191919"><circle cx="8.8" cy="11" r="1.2"/><circle cx="12" cy="11" r="1.2"/><circle cx="15.2" cy="11" r="1.2"/></g></svg>';
      return '<svg width="20" height="20" viewBox="16 20 96 86" fill="none" stroke-width="13" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M30 92V46c0-9 10-13 17-7l17 16" stroke="#4F7CFF"/><path d="M98 92V46c0-9-10-13-17-7L64 55" stroke="#EAB308"/><path d="M64 55v39" stroke="#FB7185"/></svg>';
    }

    const GLYPHS = {
      'mor/auto': '<path d="M4 12h5l6-6h5M9 12l6 6h5M17 3l3 3-3 3M17 15l3 3-3 3"/>',
      'mor/auto:fast': '<path d="M13 3L5 14h6l-1 7 8-11h-6l1-7Z"/>',
      'mor/auto:deep': '<circle cx="11" cy="11" r="7"/><path d="M16 16l5 5M8 11h6M11 8v6"/>',
      'mor/auto:race': '<path d="M4 6h9M4 12h16M4 18h6M17 9l3 3-3 3"/>',
      'mor/auto:council': '<circle cx="6" cy="7" r="2.5"/><circle cx="6" cy="17" r="2.5"/><circle cx="18" cy="12" r="2.8"/><path d="M8.5 8l7 3M8.5 16l7-3"/>',
    };
    const glyph = (d, size, width) => `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="${width}" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${d}</svg>`;
    const COPY_ICON = glyph('<rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15V6a2 2 0 0 1 2-2h8"/>', 14, 2);
    const modelIcon = m => GLYPHS[m.id] ? glyph(GLYPHS[m.id], 20, 1.8) : icon(provOf(m));

    function statusHtml(p) {
      const s = stats[p];
      if (needsLogin(p)) return '<a href="#connect">로그인 필요</a>';
      if (!s) return '<span class="sub">확인 중</span>';
      if (s.cooldown_remaining_sec > 0) return `<span class="warn">${s.cooldown_remaining_sec}초 뒤 재시도</span>`;
      return '<span class="ok">사용 가능</span>';
    }

    function renderRoute() {
      const live = order || [];
      const base = (configuredOrder && configuredOrder.length ? configuredOrder : Object.keys(PROVIDERS));
      const all = [...base, ...Object.keys(PROVIDERS).filter(p => !base.includes(p))];
      $('route').innerHTML = all.map((p, i) => {
        const s = stats[p] || {};
        const liveIdx = live.indexOf(p);
        const place = !order ? '확인 중' : liveIdx < 0 ? '자동 선택에서 제외' : liveIdx === 0 ? '먼저 시도' : (liveIdx + 1) + '순위';
        const used = s.requests ? `요청 ${s.requests}건${s.avg_latency_ms ? ', 평균 ' + seconds(s.avg_latency_ms) : ''}` : '아직 요청 없음';
        return `<li class="${order && liveIdx === 0 ? 'next' : ''}"><div class="place"><span>${place}</span><span class="route-ctl"><button type="button" data-move="${p}" data-dir="-1" title="우선순위 올리기" aria-label="${PROVIDERS[p].name} 우선순위 올리기" ${i === 0 ? 'disabled' : ''}>←</button><button type="button" data-move="${p}" data-dir="1" title="우선순위 내리기" aria-label="${PROVIDERS[p].name} 우선순위 내리기" ${i === all.length - 1 ? 'disabled' : ''}>→</button></span></div><div class="who">${icon(p)}${PROVIDERS[p].name}</div><div>${statusHtml(p)}</div><div class="small sub">${used}</div></li>`;
      }).join('');
    }

    async function moveProvider(prov, dir) {
      const base = [...(configuredOrder && configuredOrder.length ? configuredOrder : ['adot', 'eeum', 'talktalk'])];
      const idx = base.indexOf(prov);
      const next = idx + dir;
      if (idx < 0 || next < 0 || next >= base.length) return;
      [base[idx], base[next]] = [base[next], base[idx]];
      try {
        const r = await fetch('/v1/config/fallback-order', { method: 'POST', headers: hdrs(), body: JSON.stringify({ order: base }) });
        if (!r.ok) { notice(await httpError(r)); return; }
        const d = await r.json();
        configuredOrder = d.configured_order || base;
        order = d.fallback_order || order;
        lastData = '';
        renderRoute();
      } catch (e) { notice(failText(e)); }
    }

    function fmtTime(ts) {
      if (!ts) return '';
      const d = new Date(ts * 1000);
      return d.toLocaleTimeString('ko-KR', { hour12: false, hour: '2-digit', minute: '2-digit', second: '2-digit' });
    }

    function renderActivity() {
      const root = $('act-root');
      if (!actItems.length) {
        root.innerHTML = '<p class="sub">아직 기록된 API 요청이 없습니다. 채팅, 비교, 음성 또는 외부 앱에서 요청을 보내 보세요.</p>';
        return;
      }
      root.innerHTML = `<ul class="act-list">${actItems.map(it => {
        const prov = PROVIDERS[it.provider]?.name || it.provider || '-';
        const tags = [];
        if (it.status >= 400) tags.push(`<span class="act-tag bad">HTTP ${it.status}</span>`);
        if (it.fallback_used) tags.push('<span class="act-tag accent">폴백</span>');
        if (it.tool_calls > 0) tags.push(`<span class="act-tag accent">도구 ${it.tool_calls}</span>`);
        if (it.session_reused) tags.push('<span class="act-tag">멀티턴</span>');
        if (it.stream) tags.push('<span class="act-tag">SSE</span>');
        const preview = it.error ? `<span class="bad">${esc(it.error)}</span>` : `<span class="sub">${esc(it.prompt_preview || it.endpoint)}</span>`;
        return `<li class="act-row"><span class="small sub" style="font-family:var(--mono)">${fmtTime(it.ts)}</span><div style="min-width:0"><div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap"><strong class="small" style="font-family:var(--mono)">${esc(it.model)}</strong><span class="small sub">→ ${esc(prov)}</span><span class="act-tags">${tags.join('')}</span></div><div class="small" style="margin-top:3px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${preview}</div></div><span class="time">${seconds(it.latency_ms)}</span></li>`;
      }).join('')}</ul>`;
    }

    async function refreshActivity() {
      try {
        const r = await fetch('/v1/activity?limit=50', { headers: hdrs() });
        if (!r.ok) return;
        const d = await r.json();
        actItems = d.items || [];
        renderActivity();
      } catch (_) {}
    }
    $('cite-style').addEventListener('change', async () => {
      const style = $('cite-style').value;
      const msg = $('cite-msg');
      msg.textContent = '저장하는 중...';
      try {
        const r = await fetch('/v1/config/citations', { method: 'POST', headers: hdrs(), body: JSON.stringify({ style }) });
        if (!r.ok) { msg.textContent = await httpError(r); return; }
        msg.textContent = '저장했습니다. 다음 이음큐브 답변부터 적용됩니다.';
      } catch (e) { msg.textContent = failText(e); }
    });

    $('act-refresh').addEventListener('click', refreshActivity);

    let lastList = '';
    function renderModels() {
      const q = $('search').value.trim().toLowerCase();
      const hit = models.filter(m => [m.id, m.name, m.description, m.label, m.summary, ...m.capabilities, ...m.aliases].join(' ').toLowerCase().includes(q));
      const key = JSON.stringify([models.length, hit.map(m => [m.id, m.status])]);
      if (key === lastList) return;  // cooldown seconds tick often but the list stays the same: keep its focus
      lastList = key;
      const groups = [
        ['자동 모델', hit.filter(m => provOf(m) === 'auto')],
        ['개별 모델', hit.filter(m => provOf(m) !== 'auto' && !isSpeech(m))],
        ['음성 모델', hit.filter(isSpeech)],
      ].filter(g => g[1].length);
      $('model-list').innerHTML = groups.map(([title, list]) => `<div class="section"><h2>${title}</h2><ul class="models">${list.map(m => {
        const id = esc(m.id);
        const login = m.status === 'auth_required';
        const go = login ? ['#connect', '로그인'] : isSpeech(m) ? ['#speech', '만들기'] : ['#chat/' + id, '채팅'];
        const state = login ? '<span class="state sub">로그인 필요</span>' : m.status === 'cooldown' ? '<span class="state warn">잠시 대기 중</span>' : '';
        return `<li class="row">${modelIcon(m)}<div><a class="name" href="#model/${id}">${esc(m.label)}</a>${state}<div class="sub">${esc(m.summary)}</div></div><button class="copy" type="button" data-copy="${id}" aria-label="모델 ID ${id} 복사">${id}${COPY_ICON}</button><a class="go" href="${go[0]}" aria-label="${esc(m.label)} ${go[1]}">${go[1]}</a></li>`;
      }).join('')}</ul></div>`).join('') || `<p class="section sub">${models.length ? '검색 결과가 없습니다. 다른 이름이나 기능으로 찾아보세요.' : '모델을 아직 불러오지 못했습니다.'}</p>`;
    }

    function renderModelSelect() {
      const sel = $('chat-model');
      const cur = sel.value;
      const opts = list => list.map(m => `<option value="${esc(m.id)}">${esc(m.label)}</option>`).join('');
      const chat = models.filter(m => !isSpeech(m));
      sel.innerHTML = `<optgroup label="자동 모델">${opts(chat.filter(m => provOf(m) === 'auto'))}</optgroup><optgroup label="개별 모델">${opts(chat.filter(m => provOf(m) !== 'auto'))}</optgroup>`;
      sel.value = cur;
      if (!sel.value) sel.selectedIndex = 0;
    }

    function renderDetail(id) {
      const m = models.find(x => x.id === id);
      if (!m) { $('detail').innerHTML = `<p class="sub">${models.length ? '이 모델을 찾을 수 없습니다.' : '모델을 불러오는 중입니다.'}</p>`; return; }
      const speech = isSpeech(m);
      const p = provOf(m);
      const safe = esc(m.id);
      const copies = [m.id, ...m.aliases].map(a => `<button class="copy" type="button" data-copy="${esc(a)}">${esc(a)}</button>`);
      $('detail').innerHTML = `
        <div class="head"><div><h1 class="who">${modelIcon(m)}${esc(m.label)}</h1><p class="sub" style="margin-top:4px">${esc(m.summary)}</p></div>
          <a class="btn primary" href="${speech ? '#speech' : '#chat/' + safe}">${speech ? '음성 만들기' : '이 모델로 채팅'}</a></div>
        <dl class="facts">
          <dt>모델 ID</dt><dd>${copies[0]}</dd>
          ${copies.length > 1 ? `<dt>다른 이름</dt><dd>${copies.slice(1).join(' ')}</dd>` : ''}
          ${p === 'auto' ? '' : `<dt>상태</dt><dd>${statusHtml(p)}</dd>`}
          ${m.context_length ? `<dt>문맥 길이</dt><dd>${Math.round(m.context_length / 1024)}K 토큰</dd>` : ''}
        </dl>
        <div class="section"><h2>코드로 쓰기</h2><div id="detail-code"></div></div>`;
      mountSnippets($('detail-code'), speech ? [
        ['Python', `from openai import OpenAI\n\nclient = OpenAI(base_url="${origin}/v1", api_key="mor")\nspeech = client.audio.speech.create(\n    model="tts-1",\n    voice="mina",\n    input="안녕하세요!",\n)\nspeech.stream_to_file("out.mp3")`],
        ['cURL', `curl -X POST ${origin}/v1/audio/speech \\\n  -H "Content-Type: application/json" \\\n  -d '{"model":"tts-1","voice":"mina","input":"안녕하세요!"}' \\\n  --output out.mp3`],
        ['터미널', `mor tts "안녕하세요!" -v mina -o out.mp3 --play`],
      ] : [
        ['Python', `from openai import OpenAI\n\nclient = OpenAI(base_url="${origin}/v1", api_key="mor")\nresp = client.chat.completions.create(\n    model="${m.id}",\n    messages=[{"role": "user", "content": "안녕하세요!"}],\n)\nprint(resp.choices[0].message.content)`],
        ['cURL', `curl -X POST ${origin}/v1/chat/completions \\\n  -H "Content-Type: application/json" \\\n  -d '{"model":"${m.id}","messages":[{"role":"user","content":"안녕하세요!"}]}'`],
        ['터미널', `mor -M ${m.id} "안녕하세요!"`],
      ]);
    }

    function mountSnippets(root, list) {
      root.innerHTML = `<div class="actions spread"><div class="tabs">${list.map(([t]) => `<button type="button">${t}</button>`).join('')}</div><button class="btn" type="button">복사</button></div><pre class="code" tabindex="0"></pre>`;
      const tabs = [...root.querySelectorAll('.tabs button')];
      const pick = n => {
        tabs.forEach((b, i) => b.setAttribute('aria-pressed', i === n));
        root.querySelector('pre').textContent = list[n][1];
        root.querySelector('.btn').dataset.copy = list[n][1];
      };
      tabs.forEach((b, i) => b.addEventListener('click', () => pick(i)));
      pick(0);
    }

    document.addEventListener('click', async e => {
      const mv = e.target.closest('[data-move]');
      if (mv) { moveProvider(mv.dataset.move, Number(mv.dataset.dir)); return; }
      const b = e.target.closest('[data-copy]');
      if (!b || b.dataset.busy) return;
      const label = b.innerHTML;
      b.dataset.busy = '1';
      try { await navigator.clipboard.writeText(b.dataset.copy); b.textContent = '복사됨'; }
      catch (_) { b.textContent = '복사하지 못함'; }
      setTimeout(() => { b.innerHTML = label; delete b.dataset.busy; }, 1200);
    });

    /* Views: the URL hash is the only state, so back and reload work. */
    function route() {
      let hash = location.hash.slice(1);
      try { hash = decodeURIComponent(hash); } catch (_) {}
      const cut = hash.indexOf('/');
      const name = cut < 0 ? hash : hash.slice(0, cut);
      const arg = cut < 0 ? '' : hash.slice(cut + 1);
      const view = name === 'model' ? 'detail' : ['chat', 'compare', 'speech', 'image', 'activity', 'connect'].includes(name) ? name : 'models';
      document.querySelectorAll('[data-view]').forEach(v => { v.hidden = v.dataset.view !== view; });
      document.querySelectorAll('.nav a').forEach(a => {
        if (a.hash === '#' + (view === 'detail' ? 'models' : view)) a.setAttribute('aria-current', 'page');
        else a.removeAttribute('aria-current');
      });
      if (view === 'detail') renderDetail(arg);
      if (view === 'activity') refreshActivity();
      if (view === 'connect') refreshBrowserDetect();
      if (view === 'chat' && [...$('chat-model').options].some(o => o.value === arg)) $('chat-model').value = arg;
      if (view === 'chat' && matchMedia('(hover: hover)').matches) $('chat-input').focus();
      scrollTo(0, 0);
    }
    addEventListener('hashchange', route);
    document.addEventListener('keydown', e => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        location.hash = 'models';
        route();
        $('search').focus();
      }
    });

    /* Data */
    function hdrs() {
      const h = { 'Content-Type': 'application/json' };
      const k = $('api-key').value.trim();
      if (k) h.Authorization = 'Bearer ' + k;
      return h;
    }
    function notice(html) {
      if ($('notice').dataset.html === html) return;
      $('notice').dataset.html = html;
      $('notice').innerHTML = html;
      $('notice').hidden = !html;
    }
    async function httpError(r) {
      if (r.status === 401) return '라우터 API 키가 맞지 않습니다. 연결 화면에서 키를 확인하세요.';
      const body = await r.text();
      try { return JSON.parse(body).error.message; } catch (_) { return `요청이 실패했습니다 (HTTP ${r.status}).`; }
    }
    const failText = e => e instanceof TypeError ? '라우터에 연결할 수 없습니다. mor serve가 실행 중인지 확인하세요.' : e.message;

    let lastData = '';
    async function refreshAll() {
      try {
        const [rs, rm] = await Promise.all(['/v1/stats', '/v1/models'].map(u => fetch(u, { headers: hdrs() })));
        if (rs.status === 401) { notice('이 라우터는 API 키가 필요합니다. <a href="#connect">연결 화면</a>에서 키를 입력하세요.'); return; }
        if (!rs.ok || !rm.ok) throw new Error();
        const data = [await rs.json(), await rm.json()];
        notice('');
        const key = JSON.stringify([data[0].providers, data[0].fallback_order, data[0].configured_order, data[1].data.map(m => [m.id, m.status])]);
        if (key === lastData) return;  // unchanged: keep focus and selection in the list
        lastData = key;
        const first = !models.length;
        stats = data[0].providers;
        order = data[0].fallback_order;
        if (Array.isArray(data[0].configured_order) && data[0].configured_order.length) configuredOrder = data[0].configured_order;
        if (data[0].citation_style && $('cite-style')) $('cite-style').value = data[0].citation_style;
        models = data[1].data.filter(m => m.name).map(m => {
          const [label, summary] = COPY[m.id] || [m.name, m.description];
          return { ...m, label, summary };
        });
        renderRoute();
        renderModels();
        if (first) { renderModelSelect(); route(); }
        if (!cmpAbort && !cmpDone) resetCompare();
        if (!$('act-root').closest('[data-view]').hidden) refreshActivity();
      } catch (_) {
        notice('라우터에 연결할 수 없습니다. 터미널에서 <code>mor serve</code>가 실행 중인지 확인하세요.');
      }
    }

    /* Streaming */
    async function streamChat({ model, messages, signal, onDelta, onStatus, onProvider }) {
      const r = await fetch('/v1/chat/completions', { method: 'POST', headers: hdrs(), signal, body: JSON.stringify({ model, stream: true, messages }) });
      if (!r.ok) throw new Error(await httpError(r));
      const line = ln => {
        const s = ln.trim();
        if (s.startsWith(': status ')) { onStatus(s.slice(9).trim()); return; }
        if (!s.startsWith('data:')) return;
        let obj;
        try { obj = JSON.parse(s.slice(5)); } catch (_) { return; }  // [DONE]
        if (obj.provider) onProvider(obj.provider);
        const delta = obj.choices?.[0]?.delta?.content;
        if (delta) onDelta(delta);
      };
      const reader = r.body.getReader();
      const dec = new TextDecoder();
      let buf = '';
      for (;;) {
        const { done, value } = await reader.read();
        buf += done ? dec.decode() : dec.decode(value, { stream: true });
        const lines = buf.split('\n');
        buf = done ? '' : lines.pop();
        lines.forEach(line);
        if (done) return;
      }
    }

    // Streams one answer into `el`. Resolves to { text, provider, ms, failed }.
    async function answerInto(el, { model, messages, signal, onPaint = () => {} }) {
      const t0 = performance.now();
      let text = '', provider = '', failed = false;
      const say = (msg, cls) => { el.innerHTML = `<p class="${cls}"></p>`; el.firstChild.textContent = msg; onPaint(); };
      say('답변을 기다리는 중', 'sub wait');
      try {
        // ponytail: re-renders the whole answer per chunk; batch with requestAnimationFrame if very long answers stutter
        await streamChat({
          model, messages, signal,
          onStatus: s => { if (!text) say(s, 'sub wait'); },
          onProvider: p => { provider = p; },
          onDelta: d => { text += d; el.innerHTML = md(text); onPaint(); },
        });
        if (!text) { failed = true; say('답변이 비어 있습니다. 다시 보내거나 다른 모델을 골라보세요.', 'sub'); }
        else if (text.startsWith('[오류]')) { failed = true; say(text.slice(4).trim(), 'bad'); }
      } catch (e) {
        failed = !text;
        const stopped = e.name === 'AbortError';
        if (!text) say(stopped ? '중단했습니다.' : failText(e), stopped ? 'sub' : 'bad');
        else el.insertAdjacentHTML('beforeend', `<p class="small ${stopped ? 'sub' : 'bad'}">${stopped ? '여기서 중단했습니다.' : '연결이 끊겨 답변이 중간에 멈췄습니다.'}</p>`);
        onPaint();
      }
      return { text, provider, failed, ms: performance.now() - t0 };
    }

    // Enter sends, Shift+Enter adds a line. Ignores the Enter that commits Korean IME text (Safari fires it after compositionend).
    function bindEnterSubmit(el, onSubmit) {
      let composing = false, endedAt = -Infinity;
      el.addEventListener('compositionstart', () => { composing = true; });
      el.addEventListener('compositionend', () => { composing = false; endedAt = performance.now(); });
      el.addEventListener('keydown', e => {
        if (e.key !== 'Enter' || e.shiftKey || e.isComposing || e.keyCode === 229 || composing || performance.now() - endedAt < 60) return;
        e.preventDefault();
        onSubmit();
      });
    }
    function setBusy(btn, busy, idle) {
      btn.textContent = busy ? '중단' : idle;
      btn.classList.toggle('stop', busy);
      btn.classList.toggle('primary', !busy);
    }
    function exampleButtons(root, onPick) {
      root.innerHTML = EXAMPLES.map(t => `<button type="button">${t}</button>`).join('');
      root.querySelectorAll('button').forEach((b, i) => b.addEventListener('click', () => onPick(EXAMPLES[i])));
    }

    /* Chat */
    let history = [];
    let chatAbort = null;
    let pendingAttach = null; // { name, mime, isImage, dataUrl, base64 }
    const log = $('chat-log');

    function renderAttachBar() {
      const bar = $('chat-attach-bar');
      if (!pendingAttach) { bar.hidden = true; bar.innerHTML = ''; return; }
      bar.hidden = false;
      bar.innerHTML = `<span class="attach-chip">📎 ${esc(pendingAttach.name)} <button type="button" id="chat-attach-rm" aria-label="첨부 취소">×</button></span>`;
      $('chat-attach-rm').addEventListener('click', () => { pendingAttach = null; $('chat-file').value = ''; renderAttachBar(); });
    }
    $('chat-file-btn').addEventListener('click', () => $('chat-file').click());
    $('chat-file').addEventListener('change', () => {
      const file = $('chat-file').files && $('chat-file').files[0];
      if (!file) return;
      const reader = new FileReader();
      reader.onload = () => {
        const dataUrl = String(reader.result || '');
        const comma = dataUrl.indexOf(',');
        const base64 = comma >= 0 ? dataUrl.slice(comma + 1) : '';
        const mime = file.type || 'application/octet-stream';
        const isImage = mime.startsWith('image/') || /\.(png|jpe?g|webp|gif)$/i.test(file.name);
        pendingAttach = { name: file.name, mime, isImage, dataUrl, base64 };
        renderAttachBar();
      };
      reader.readAsDataURL(file);
    });

    function resetChat() {
      if (chatAbort) chatAbort.abort();
      history = [];
      pendingAttach = null;
      $('chat-file').value = '';
      renderAttachBar();
      log.innerHTML = '<div class="empty"><p class="sub">질문을 입력하거나 예시로 시작하세요.</p><div class="examples"></div></div>';
      exampleButtons(log.querySelector('.examples'), t => { $('chat-input').value = t; sendChat(); });
    }
    async function sendChat() {
      if (chatAbort) { chatAbort.abort(); return; }
      const inp = $('chat-input');
      const text = inp.value.trim();
      const att = pendingAttach;
      if (!text && !att) return;
      inp.value = '';
      pendingAttach = null;
      $('chat-file').value = '';
      renderAttachBar();
      const turns = history;  // a new chat started mid-answer replaces `history`, not this array
      if (att) {
        const parts = [{ type: 'text', text: text || '이 파일 내용을 요약해줘.' }];
        if (att.isImage) parts.push({ type: 'image_url', image_url: { url: att.dataUrl } });
        else parts.push({ type: 'file', file: { filename: att.name, mime_type: att.mime, data_base64: att.base64 } });
        turns.push({ role: 'user', content: parts });
      } else {
        turns.push({ role: 'user', content: text });
      }
      log.querySelector('.empty')?.remove();
      const ask = document.createElement('div');
      ask.className = 'ask';
      ask.textContent = (att ? `📎 ${att.name}\n` : '') + (text || '이 파일 내용을 요약해줘.');
      const reply = document.createElement('div');
      reply.className = 'reply';
      reply.innerHTML = '<div class="answer"></div>';
      log.append(ask, reply);
      log.scrollTop = log.scrollHeight;

      const ctl = chatAbort = new AbortController();
      setBusy($('chat-send'), true, '보내기');
      const model = $('chat-model').value;
      let follow = true;
      const onScroll = () => { follow = log.scrollHeight - log.scrollTop - log.clientHeight < 60; };
      log.addEventListener('scroll', onScroll);
      const res = await answerInto(reply.firstChild, { model, messages: turns, signal: ctl.signal, onPaint: () => { if (follow) log.scrollTop = log.scrollHeight; } });
      log.removeEventListener('scroll', onScroll);
      if (res.failed) {
        turns.pop();  // keep failed questions out of the context, and hand the text back for a retry
        if (turns === history && !inp.value) inp.value = text;
      } else {
        turns.push({ role: 'assistant', content: res.text });
        const meta = document.createElement('p');
        meta.className = 'meta';
        meta.textContent = [PROVIDERS[res.provider]?.name, seconds(res.ms)].filter(Boolean).join(', ');
        reply.append(meta);
        if (follow) log.scrollTop = log.scrollHeight;
      }
      chatAbort = null;
      setBusy($('chat-send'), false, '보내기');
      refreshAll();
    }
    $('chat-clear').addEventListener('click', () => { resetChat(); $('chat-input').focus(); });
    $('chat-form').addEventListener('submit', e => { e.preventDefault(); sendChat(); });
    bindEnterSubmit($('chat-input'), sendChat);

    /* Compare */
    let cmpAbort = null;
    let cmpDone = false;
    function resetCompare() {
      $('cmp-out').innerHTML = Object.entries(PROVIDERS).map(([p, v]) => `<article data-p="${p}" aria-label="${v.name} 답변"><header><h2 class="who">${icon(p)}${v.name}</h2><span class="time"></span></header><div class="answer"><p class="sub">${needsLogin(p) ? '로그인하면 함께 비교할 수 있습니다. <a href="#connect">계정 연결</a>' : '답변이 여기에 나타납니다.'}</p></div></article>`).join('');
    }
    async function runCompare() {
      if (cmpAbort) { cmpAbort.abort(); return; }
      const prompt = $('cmp-input').value.trim();
      if (!prompt) { $('cmp-input').focus(); return; }
      cmpAbort = new AbortController();
      resetCompare();
      setBusy($('cmp-send'), true, '비교하기');
      await Promise.all(Object.keys(PROVIDERS).filter(p => !needsLogin(p)).map(async p => {
        const col = $('cmp-out').querySelector(`[data-p=${p}]`);
        const time = col.querySelector('.time');
        const t0 = performance.now();
        const timer = setInterval(() => { time.textContent = seconds(performance.now() - t0); }, 100);
        const res = await answerInto(col.querySelector('.answer'), { model: PROVIDERS[p].model, messages: [{ role: 'user', content: prompt }], signal: cmpAbort.signal });
        clearInterval(timer);
        time.textContent = res.failed ? '' : seconds(res.ms);
      }));
      cmpAbort = null;
      cmpDone = true;
      setBusy($('cmp-send'), false, '비교하기');
      refreshAll();
    }
    $('cmp-form').addEventListener('submit', e => { e.preventDefault(); runCompare(); });
    bindEnterSubmit($('cmp-input'), runCompare);
    exampleButtons($('cmp-examples'), t => { $('cmp-input').value = t; $('cmp-input').focus(); });

    /* Speech */
    $('tts-speed').addEventListener('input', e => { $('tts-speed-out').textContent = Number(e.target.value).toFixed(1) + '배'; });
    $('tts-form').addEventListener('submit', async e => {
      e.preventDefault();
      const input = $('tts-input').value.trim();
      const say = (t, cls) => { $('tts-msg').textContent = t; $('tts-msg').className = 'msg ' + cls; };
      if (!input) { say('읽을 문장을 입력하세요.', 'bad'); return; }
      const audio = $('tts-audio'), dl = $('tts-dl');
      $('tts-send').disabled = true;
      say('음성을 만드는 중', 'sub');
      try {
        const voice = document.querySelector('[name=voice]:checked').value;
        const r = await fetch('/v1/audio/speech', { method: 'POST', headers: hdrs(), body: JSON.stringify({ model: 'tts-1', input, voice, speed: Number($('tts-speed').value) }) });
        if (!r.ok) throw new Error(await httpError(r));
        if (dl.href) URL.revokeObjectURL(dl.href);
        audio.src = dl.href = URL.createObjectURL(await r.blob());
        audio.hidden = dl.hidden = false;
        audio.play().catch(() => {});
        say('음성을 만들었습니다.', 'ok');
      } catch (err) { say(failText(err), 'bad'); }
      $('tts-send').disabled = false;
    });

    /* Free Korean STT (SKT Adot Note) */
    $('stt-form').addEventListener('submit', async e => {
      e.preventDefault();
      const file = $('stt-file').files && $('stt-file').files[0];
      const say = (t, cls) => { $('stt-msg').textContent = t; $('stt-msg').className = 'msg ' + cls; };
      if (!file) { say('전사할 오디오 파일을 선택하세요.', 'bad'); return; }
      $('stt-send').disabled = true;
      $('stt-wrap').hidden = true;
      say('에이닷올 노트에서 음성을 전사하는 중입니다...', 'sub');
      try {
        const fd = new FormData();
        fd.append('file', file, file.name);
        fd.append('model', 'whisper-1');
        fd.append('response_format', 'verbose_json');
        const h = {};
        const k = $('api-key').value.trim();
        if (k) h.Authorization = 'Bearer ' + k;
        const r = await fetch('/v1/audio/transcriptions', { method: 'POST', headers: h, body: fd });
        if (!r.ok) throw new Error(await httpError(r));
        const d = await r.json();
        const text = (d.text || '').trim();
        if (!text) throw new Error('전사 결과가 비어 있습니다.');
        $('stt-out').textContent = text;
        $('stt-wrap').hidden = false;
        say('음성 전사를 완료했습니다.', 'ok');
      } catch (err) { say(failText(err), 'bad'); }
      $('stt-send').disabled = false;
    });
    $('stt-copy').addEventListener('click', () => {
      const txt = $('stt-out').textContent || '';
      if (txt) navigator.clipboard?.writeText(txt).catch(() => {});
      $('stt-copy').textContent = '복사됨 ✓';
      setTimeout(() => { $('stt-copy').textContent = '전사 텍스트 복사'; }, 1500);
    });

    /* Image Generation (SKT Adot All) */
    $('img-form').addEventListener('submit', async e => {
      e.preventDefault();
      const prompt = $('img-input').value.trim();
      const say = (t, cls) => { $('img-msg').textContent = t; $('img-msg').className = 'msg ' + cls; };
      if (!prompt) { say('생성할 이미지 설명을 입력하세요.', 'bad'); return; }
      $('img-send').disabled = true;
      say('에이닷올에서 이미지를 그리는 중입니다...', 'sub');
      $('img-out').innerHTML = '';
      try {
        const r = await fetch('/v1/images/generations', {
          method: 'POST',
          headers: hdrs(),
          body: JSON.stringify({ model: 'skt/adot-image', prompt, size: $('img-size').value, response_format: 'b64_json' }),
        });
        if (!r.ok) throw new Error(await httpError(r));
        const d = await r.json();
        const items = d.data || [];
        if (!items.length) throw new Error('생성된 이미지가 없습니다.');
        $('img-out').innerHTML = items.map((it, idx) => {
          const mime = String(it.mime_type || 'image/png').replace(/[^a-zA-Z0-9/+-]/g, '');
          const src = it.b64_json ? `data:${mime};base64,${it.b64_json}` : String(it.url || '');
          const safeSrc = esc(src);
          return `<div style="margin-bottom:16px"><img src="${safeSrc}" alt="생성된 이미지 ${idx + 1}" style="max-width:100%;border-radius:12px;border:1px solid var(--line)" /><p style="margin-top:10px"><a class="btn" href="${safeSrc}" download="adot-image-${idx + 1}.png">PNG 내려받기</a></p></div>`;
        }).join('');
        say('이미지를 생성했습니다.', 'ok');
      } catch (err) { say(failText(err), 'bad'); }
      $('img-send').disabled = false;
    });

    /* Connect */
    document.querySelectorAll('.base-url').forEach(b => { b.dataset.copy = origin + '/v1'; b.textContent = b.closest('.side-foot') ? location.host + '/v1' : origin + '/v1'; });
    if (KEY_REQUIRED) $('key-help').textContent = '이 라우터는 API 키가 필요합니다. mor serve를 실행할 때 쓴 키를 입력하세요. 새로고침하면 지워집니다.';
    $('api-key').addEventListener('change', refreshAll);
    async function authCall(url, body, done) {
      const msg = $('auth-msg');
      msg.className = 'msg sub';
      msg.textContent = '처리하는 중';
      try {
        const r = await fetch(url, { method: 'POST', headers: hdrs(), body: JSON.stringify(body) });
        if (!r.ok) throw new Error(await httpError(r));
        msg.textContent = done(await r.json());
        msg.className = 'msg ok';
        refreshAll();
        return true;
      } catch (e) { msg.textContent = failText(e); msg.className = 'msg bad'; return false; }
    }
    $('auth-form').addEventListener('submit', async e => {
      e.preventDefault();
      const provider = $('auth-prov').value;
      const raw = $('auth-raw').value.trim();
      if (!raw) { $('auth-msg').textContent = '쿠키나 cURL을 붙여넣으세요.'; $('auth-msg').className = 'msg bad'; return; }
      if (await authCall('/v1/auth/import-curl', { provider, raw }, () => PROVIDERS[provider].name + ' 계정을 연결했습니다.')) $('auth-raw').value = '';
    });
    $('auth-sync').addEventListener('click', () => authCall('/v1/auth/sync', {}, d =>
      d.synced.length ? d.synced.map(p => PROVIDERS[p].name).join(', ') + ' 로그인을 가져왔습니다.' : '가져올 로그인이 없습니다.'));

    let detectedBrowser = null;
    async function refreshBrowserDetect() {
      const el = $('browser-detected');
      if (!el) return;
      try {
        const r = await fetch('/v1/auth/browser-detect', { headers: hdrs() });
        if (!r.ok) return;
        const d = await r.json();
        detectedBrowser = d.browser || null;
        const label = d.browser_name || d.browser || '알 수 없는 브라우저';
        const via = d.detected_via === 'tcp_pid' ? 'TCP PID 자동 감지' : 'User-Agent 감지';
        if (d.cdp_supported) {
          el.textContent = `${label} (${via}) · 로그인 창을 열고 쿠키를 바로 가져올 수 있습니다.`;
        } else {
          el.textContent = `${label} (${via}) · 로그인 창을 열어드립니다. 쿠키는 크롬/엣지/아크/브레이브에서 자동 가져오기가 지원됩니다.`;
        }
      } catch (_) {}
    }
    async function openBrowserLogin(provider, browserChoice) {
      const msg = $('auth-msg');
      msg.className = 'msg sub';
      msg.textContent = (browserChoice ? browserChoice + '에서 ' : '') + '로그인 창을 여는 중...';
      try {
        const r = await fetch('/v1/auth/browser-login', {
          method: 'POST',
          headers: hdrs(),
          body: JSON.stringify({ provider, browser: browserChoice, action: 'open' }),
        });
        if (!r.ok) throw new Error(await httpError(r));
        const d = await r.json();
        if (!d.ok && d.reason === 'cdp_unavailable') {
          msg.textContent = d.message || '브라우저 자동 연결에 실패했습니다.';
          msg.className = 'msg bad';
          showBrowserPickerModal(provider, d);
          return;
        }
        if (!d.ok) throw new Error(d.message || '브라우저 실행 실패');
        msg.textContent = d.message || (PROVIDERS[provider].name + ' 로그인 페이지를 열었습니다.');
        msg.className = 'msg ok';
      } catch (e) {
        msg.textContent = failText(e);
        msg.className = 'msg bad';
      }
    }
    function showBrowserPickerModal(provider, info) {
      const dlg = $('browser-modal');
      $('browser-modal-msg').textContent = info.message || '현재 브라우저에서 원격 로그인을 열지 못했습니다. 아래 브라우저 중 하나를 선택하세요.';
      const list = $('browser-modal-list');
      const alts = Array.isArray(info.alternatives) ? info.alternatives : [];
      if (alts.length) {
        list.innerHTML = alts.map(a =>
          `<button class="btn primary" type="button" data-pick="${esc(a.name)}"><span>${esc(a.name)}로 로그인 창 열기</span><span class="small">${a.mode === 'firefox' ? '쿠키 자동 읽기' : 'CDP 원클릭'}</span></button>`
        ).join('');
        list.querySelectorAll('[data-pick]').forEach(btn => {
          btn.addEventListener('click', () => {
            dlg.close();
            openBrowserLogin(provider, btn.dataset.pick);
          });
        });
      } else {
        list.innerHTML = `<p class="small sub" style="margin:4px 0">설치된 다른 지원 브라우저를 찾지 못했습니다. 아래 버튼으로 로그인 페이지를 열고 cURL을 붙여넣어 주세요.</p>` +
          (info.login_url ? `<a class="btn primary" href="${esc(info.login_url)}" target="_blank" rel="noopener noreferrer">새 탭에서 로그인 페이지 열기</a>` : '');
      }
      if (typeof dlg.showModal === 'function') dlg.showModal();
    }
    $('browser-modal-close').addEventListener('click', () => $('browser-modal').close());
    $('browser-modal-curl').addEventListener('click', () => {
      $('browser-modal').close();
      $('auth-raw').focus();
    });
    $('auth-browser-open').addEventListener('click', () => openBrowserLogin($('auth-prov').value, detectedBrowser));
    $('auth-browser-import').addEventListener('click', () => {
      const provider = $('auth-prov').value;
      authCall('/v1/auth/browser-login', { provider, browser: detectedBrowser, action: 'import' }, d =>
        d.message || (PROVIDERS[provider].name + ' 쿠키를 가져왔습니다.'));
    });

    mountSnippets($('connect-code'), [
      ['Claude Code', `# Anthropic Messages API 네이티브 호환 (무료 국내 AI로 Claude Code 실행)
ANTHROPIC_BASE_URL=${origin} ANTHROPIC_API_KEY=mor claude

# 또는 영구 설정 (~/.zshrc)
export ANTHROPIC_BASE_URL="${origin}"
export ANTHROPIC_API_KEY="mor"`],
      ['Python', `from openai import OpenAI

client = OpenAI(base_url="${origin}/v1", api_key="mor")

# 앞에서부터 시도하고, 막히면 다음 모델로 넘어갑니다
resp = client.chat.completions.create(
    model="mor/auto",
    extra_body={"models": ["daum/eeumcube:quality", "skt/adot-all", "kakao/talktalk"]},
    messages=[{"role": "user", "content": "한국어 RAG 설계 핵심 3가지"}],
)
print(resp.choices[0].message.content)

# 한국어 음성
speech = client.audio.speech.create(model="tts-1", voice="mina", input="안녕하세요!")
speech.stream_to_file("hello.mp3")`],
      ['Node.js', `import OpenAI from "openai";

const client = new OpenAI({ baseURL: "${origin}/v1", apiKey: "mor" });
const resp = await client.chat.completions.create({
  model: "mor/auto",
  messages: [{ role: "user", content: "한국 최신 AI 뉴스 요약해줘" }],
});
console.log(resp.choices[0].message.content);`],
      ['Open WebUI', `# 관리자 설정 > 연결 > OpenAI API
URL     : ${origin}/v1
API Key : mor
Models  : mor/auto, skt/adot-all, daum/eeumcube:quality, kakao/talktalk

# 관리자 설정 > 오디오 > 음성 합성
Engine  : OpenAI
URL     : ${origin}/v1
API Key : mor
Model   : tts-1
Voice   : mina   (marceline, leila, lucas, mathias)`],
      ['Cursor', `// Cursor: Settings > Models > Override OpenAI Base URL
Base URL : ${origin}/v1
API Key  : mor
Model    : mor/auto

// Continue: ~/.continue/config.json
{
  "models": [
    {
      "title": "ModooRouter",
      "provider": "openai",
      "model": "mor/auto",
      "apiBase": "${origin}/v1",
      "apiKey": "mor"
    }
  ]
}`],
      ['Claude (MCP)', `# 터미널에서 자동 등록
mor mcp install

# 직접 등록: claude_desktop_config.json 또는 ~/.cursor/mcp.json
{
  "mcpServers": {
    "modu-ai": {
      "command": "mor",
      "args": ["mcp"]
    }
  }
}`],
    ]);

    $('search').addEventListener('input', renderModels);
    resetChat();
    resetCompare();
    renderRoute();
    route();
    refreshAll();
    setInterval(() => { if (!document.hidden) refreshAll(); }, 8000);
  </script>
</body>
</html>
"""
