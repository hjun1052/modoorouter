"""Zero-dependency OpenRouter-inspired local Web Dashboard for ModooRouter (:8790)."""

from __future__ import annotations

from . import __version__


def render_dashboard_html(api_key_required: bool = False) -> str:
    auth_badge = "API Key Active" if api_key_required else "Localhost Open"
    return f"""<!doctype html>
<html lang="ko">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>ModooRouter — 모두라우터 Dashboard v{__version__}</title>
  <link rel="icon" type="image/svg+xml" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='16 20 96 86'%3E%3Cdefs%3E%3ClinearGradient id='l' x1='30' y1='94' x2='64' y2='34' gradientUnits='userSpaceOnUse'%3E%3Cstop offset='0%25' stop-color='%2338BDF8'/%3E%3Cstop offset='100%25' stop-color='%236366F1'/%3E%3C/linearGradient%3E%3ClinearGradient id='m' x1='64' y1='48' x2='64' y2='96' gradientUnits='userSpaceOnUse'%3E%3Cstop offset='0%25' stop-color='%23A855F7'/%3E%3Cstop offset='100%25' stop-color='%23FB7185'/%3E%3C/linearGradient%3E%3ClinearGradient id='r' x1='98' y1='94' x2='64' y2='34' gradientUnits='userSpaceOnUse'%3E%3Cstop offset='0%25' stop-color='%23FACC15'/%3E%3Cstop offset='100%25' stop-color='%23FB7185'/%3E%3C/linearGradient%3E%3C/defs%3E%3Cpath d='M30 92V46c0-9 10-13 17-7l17 16' fill='none' stroke='url(%23l)' stroke-width='12' stroke-linecap='round' stroke-linejoin='round'/%3E%3Cpath d='M98 92V46c0-9-10-13-17-7L64 55' fill='none' stroke='url(%23r)' stroke-width='12' stroke-linecap='round' stroke-linejoin='round'/%3E%3Cpath d='M64 55v39' fill='none' stroke='url(%23m)' stroke-width='12' stroke-linecap='round'/%3E%3C/svg%3E" />
  <style>
    :root {{
      --bg: #090a0d;
      --bg-sub: #0d0f14;
      --card: #101218;
      --card-hover: #151821;
      --border: #1e212b;
      --border-strong: #2d3242;
      --text: #f3f4f6;
      --text-2: #9ca3af;
      --text-3: #6b7280;
      --accent: #a3e635;
      --indigo: #6366f1;
      --blue: #60a5fa;
      --rose: #fb7185;
      --amber: #facc15;
      --emerald: #34d399;
      --mono: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
      --sans: "Pretendard Variable", "Pretendard", -apple-system, BlinkMacSystemFont, "Apple SD Gothic Neo", "Segoe UI", sans-serif;
    }}
    *, *::before, *::after {{ box-sizing: border-box; }}
    html, body {{
      margin: 0; height: 100%; background: var(--bg); color: var(--text);
      font-family: var(--sans); font-size: 14px; line-height: 1.55;
      -webkit-font-smoothing: antialiased; word-break: keep-all;
    }}
    button, input, select, textarea {{ font-family: inherit; color: inherit; }}
    code {{ font-family: var(--mono); }}

    /* Top Bar (OpenRouter 52px slim chrome) */
    .topbar {{
      position: sticky; top: 0; z-index: 40; height: 54px;
      display: flex; align-items: center; justify-content: space-between; gap: 16px;
      padding: 0 20px; background: rgba(9, 10, 13, 0.92);
      backdrop-filter: blur(14px); border-bottom: 1px solid var(--border);
    }}
    .tb-left {{ display: flex; align-items: center; gap: 10px; min-width: 0; }}
    .brand-home {{
      display: inline-flex; align-items: center; gap: 9px; cursor: pointer;
      padding: 4px 8px 4px 4px; border-radius: 8px; border: none; background: transparent;
      color: var(--text); transition: background 0.14s;
    }}
    .brand-home:hover {{ background: rgba(255,255,255,0.05); }}
    .logo-box {{
      width: 26px; height: 26px; border-radius: 7px; display: grid; place-items: center;
      background: linear-gradient(135deg, #3b82f6, #8b5cf6 55%, #ec4899);
      font-family: var(--mono); font-size: 12px; font-weight: 800; color: #fff; flex-shrink: 0;
    }}
    .crumb {{ display: flex; align-items: center; gap: 8px; font-size: 13.5px; font-weight: 600; }}
    .crumb .sep {{ color: var(--text-3); }}
    .crumb .ws {{ color: var(--text-2); font-weight: 500; }}
    .live-pill {{
      display: inline-flex; align-items: center; gap: 6px; padding: 2px 8px; border-radius: 999px;
      font-size: 11px; font-weight: 600; font-family: var(--mono);
      background: rgba(52, 211, 153, 0.1); color: var(--emerald); border: 1px solid rgba(52, 211, 153, 0.25);
    }}
    .live-dot {{ width: 6px; height: 6px; border-radius: 50%; background: var(--emerald); }}

    .tb-search {{
      flex: 1; max-width: 340px; position: relative; display: flex; align-items: center;
    }}
    .tb-search input {{
      width: 100%; height: 32px; padding: 0 42px 0 32px; border-radius: 8px;
      background: var(--bg-sub); border: 1px solid var(--border);
      font-size: 12.5px; color: var(--text); outline: none;
    }}
    .tb-search input:focus {{ border-color: var(--border-strong); background: var(--card); }}
    .tb-search svg {{
      position: absolute; left: 10px; width: 14px; height: 14px; color: var(--text-3); pointer-events: none;
    }}
    .kbd {{
      position: absolute; right: 8px; font-family: var(--mono); font-size: 10.5px;
      color: var(--text-3); padding: 1px 5px; border-radius: 4px; border: 1px solid var(--border);
    }}

    .tb-nav {{ display: flex; align-items: center; gap: 4px; }}
    .nav-btn {{
      height: 32px; padding: 0 11px; border-radius: 7px; border: 1px solid transparent;
      background: transparent; color: var(--text-2); font-size: 13px; font-weight: 550;
      cursor: pointer; transition: color 0.14s, background 0.14s;
    }}
    .nav-btn:hover {{ color: var(--text); background: rgba(255,255,255,0.04); }}
    .nav-btn.active {{ color: var(--text); background: var(--card-hover); border-color: var(--border); }}

    /* Shell Layout */
    .shell {{
      display: grid; grid-template-columns: 244px 1fr; min-height: calc(100vh - 54px);
    }}
    .sidebar {{
      border-right: 1px solid var(--border); padding: 18px 16px; background: var(--bg);
      display: flex; flex-direction: column; gap: 20px;
    }}
    .sb-sec h4 {{
      margin: 0 0 10px; font-size: 11.5px; font-weight: 650; color: var(--text-3);
      text-transform: uppercase; letter-spacing: 0.06em; display: flex; align-items: center; justify-content: space-between;
    }}
    .sb-list {{ display: grid; gap: 4px; }}
    .sb-chk {{
      display: flex; align-items: center; justify-content: space-between; gap: 8px;
      padding: 6px 8px; border-radius: 7px; cursor: pointer; font-size: 13px; color: var(--text-2);
    }}
    .sb-chk:hover {{ background: rgba(255,255,255,0.035); color: var(--text); }}
    .sb-chk-l {{ display: flex; align-items: center; gap: 8px; }}
    .sb-chk input {{ accent-color: var(--indigo); cursor: pointer; }}
    .p-dot {{ width: 7px; height: 7px; border-radius: 50%; flex-shrink: 0; }}
    .p-dot.ready {{ background: var(--emerald); }}
    .p-dot.cool {{ background: var(--amber); }}
    .p-dot.auth {{ background: var(--text-3); }}
    .p-lat {{ font-family: var(--mono); font-size: 11px; color: var(--text-3); }}

    .sb-stat-grid {{ display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }}
    .sb-stat {{
      padding: 10px; border-radius: 9px; background: var(--card); border: 1px solid var(--border);
    }}
    .sb-stat span {{ display: block; font-size: 11px; color: var(--text-3); }}
    .sb-stat strong {{ font-family: var(--mono); font-size: 15px; font-weight: 700; color: var(--text); }}

    .sb-key {{
      width: 100%; height: 32px; padding: 0 10px; border-radius: 7px;
      background: var(--bg-sub); border: 1px solid var(--border);
      font-family: var(--mono); font-size: 11.5px; color: var(--text); outline: none;
    }}
    .sb-key:focus {{ border-color: var(--border-strong); }}

    /* Main Workspace */
    .main {{ padding: 24px 32px 60px; max-width: 1120px; width: 100%; }}
    .view {{ display: none; }}
    .view.active {{ display: block; }}

    .page-head {{
      display: flex; align-items: center; justify-content: space-between; gap: 14px;
      margin-bottom: 18px; flex-wrap: wrap;
    }}
    .page-head h1 {{ margin: 0; font-size: 22px; font-weight: 700; letter-spacing: -0.02em; }}
    .head-actions {{ display: flex; align-items: center; gap: 8px; }}

    .btn {{
      display: inline-flex; align-items: center; gap: 6px; height: 34px; padding: 0 13px;
      border-radius: 8px; border: 1px solid var(--border); background: var(--card);
      color: var(--text); font-size: 12.5px; font-weight: 600; cursor: pointer;
      transition: background 0.14s, border-color 0.14s;
    }}
    .btn svg {{ width: 14px; height: 14px; stroke: currentColor; fill: none; stroke-width: 2; stroke-linecap: round; stroke-linejoin: round; flex-shrink: 0; }}
    .btn:hover {{ background: var(--card-hover); border-color: var(--border-strong); }}
    .btn.primary {{ background: #f3f4f6; color: #090a0d; border-color: #f3f4f6; }}
    .btn.primary:hover {{ background: #ffffff; }}
    .btn.danger {{ background: rgba(251, 113, 133, 0.14); color: var(--rose); border-color: rgba(251, 113, 133, 0.35); }}
    .btn.danger:hover {{ background: rgba(251, 113, 133, 0.22); }}
    .btn.sm {{ height: 28px; padding: 0 10px; font-size: 12px; }}
    @keyframes blink {{ 0%, 49% {{ opacity: 1; }} 50%, 100% {{ opacity: 0; }} }}
    .stream-cursor {{
      display: inline-block; width: 7px; height: 14px; margin-left: 3px; vertical-align: -2px;
      border-radius: 1.5px; background: var(--accent); animation: blink 0.9s infinite;
    }}
    .msg-status {{
      display: inline-flex; align-items: center; gap: 6px; font-family: var(--mono);
      font-size: 12px; color: var(--text-3);
    }}

    /* OpenRouter Search + Underline Category Bar */
    .filter-row {{
      display: flex; align-items: center; gap: 10px; margin-bottom: 14px; flex-wrap: wrap;
    }}
    .filter-search {{
      flex: 1; min-width: 220px; height: 36px; padding: 0 12px; border-radius: 8px;
      background: var(--bg-sub); border: 1px solid var(--border); color: var(--text); font-size: 13px; outline: none;
    }}
    .filter-search:focus {{ border-color: var(--border-strong); }}

    .cat-bar {{
      display: flex; align-items: center; gap: 18px; border-bottom: 1px solid var(--border);
      margin-bottom: 18px; overflow-x: auto;
    }}
    .cat-tab {{
      position: relative; padding: 8px 2px 10px; border: none; background: transparent;
      color: var(--text-2); font-size: 13px; font-weight: 550; cursor: pointer; white-space: nowrap;
      display: inline-flex; align-items: center; gap: 6px;
    }}
    .cat-tab:hover {{ color: var(--text); }}
    .cat-tab.active {{ color: var(--text); }}
    .cat-tab.active::after {{
      content: ""; position: absolute; left: 0; right: 0; bottom: -1px; height: 2px;
      background: var(--accent); border-radius: 2px;
    }}
    .cat-cnt {{ font-family: var(--mono); font-size: 11.5px; color: var(--text-3); }}

    /* OpenRouter Model List Cards */
    .model-list {{ display: grid; gap: 10px; }}
    .m-card {{
      padding: 16px 18px; border-radius: 11px; background: var(--card);
      border: 1px solid var(--border); transition: border-color 0.14s, background 0.14s; cursor: pointer;
    }}
    .spec-grid {{
      display: grid; grid-template-columns: repeat(4, 1fr); gap: 10px; margin-bottom: 18px;
    }}
    .spec-card {{
      padding: 14px 16px; border-radius: 10px; background: var(--card); border: 1px solid var(--border);
    }}
    .spec-card span {{ display: block; font-size: 11.5px; color: var(--text-3); margin-bottom: 4px; }}
    .spec-card strong {{ font-family: var(--mono); font-size: 15px; font-weight: 700; color: var(--text); }}
    .snip-tabs {{ display: flex; gap: 6px; margin-bottom: 10px; flex-wrap: wrap; }}
    .snip-tab {{
      height: 28px; padding: 0 11px; border-radius: 7px; border: 1px solid var(--border);
      background: var(--bg-sub); color: var(--text-2); font-size: 12px; font-weight: 600; cursor: pointer;
    }}
    .snip-tab.active {{ background: rgba(163,230,53,0.12); border-color: rgba(163,230,53,0.4); color: var(--accent); }}
    @media (max-width: 720px) {{ .spec-grid {{ grid-template-columns: repeat(2, 1fr); }} }}
    .m-card:hover {{ border-color: var(--border-strong); background: var(--card-hover); }}
    .m-top {{
      display: flex; align-items: center; justify-content: space-between; gap: 12px; margin-bottom: 8px; flex-wrap: wrap;
    }}
    .m-title-wrap {{ display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }}
    .m-ico {{
      width: 24px; height: 24px; border-radius: 6px; display: grid; place-items: center;
      font-family: var(--mono); font-size: 11px; font-weight: 800; flex-shrink: 0;
    }}
    .m-ico.adot {{ background: rgba(59,130,246,0.18); color: #60a5fa; border: 1px solid rgba(96,165,250,0.3); }}
    .m-ico.eeum {{ background: rgba(251,113,133,0.16); color: #fb7185; border: 1px solid rgba(251,113,133,0.3); }}
    .m-ico.talktalk {{ background: rgba(250,204,21,0.16); color: #facc15; border: 1px solid rgba(250,204,21,0.3); }}
    .m-ico.auto, .m-ico.race {{ background: rgba(139,92,246,0.18); color: #c4b5fd; border: 1px solid rgba(167,139,250,0.3); }}
    .m-title {{ font-size: 14.5px; font-weight: 680; color: var(--text); }}
    .m-id {{
      font-family: var(--mono); font-size: 11.5px; padding: 2px 7px; border-radius: 5px;
      background: rgba(255,255,255,0.05); color: var(--text-2); border: 1px solid var(--border);
      cursor: pointer;
    }}
    .m-id:hover {{ color: var(--text); border-color: var(--border-strong); }}
    .m-right {{ display: flex; align-items: center; gap: 8px; }}
    .st-pill {{
      font-family: var(--mono); font-size: 11px; padding: 2px 8px; border-radius: 999px;
      background: rgba(52,211,153,0.12); color: var(--emerald);
    }}
    .st-pill.warn {{ background: rgba(250,204,21,0.12); color: var(--amber); }}
    .st-pill.dim {{ background: rgba(156,163,175,0.12); color: var(--text-2); }}

    .m-tags {{ display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 8px; }}
    .m-tag {{
      display: inline-flex; align-items: center; gap: 5px; padding: 2px 8px; border-radius: 999px;
      background: rgba(255,255,255,0.035); border: 1px solid var(--border);
      font-size: 11.5px; color: var(--text-2);
    }}
    .m-tag i {{ width: 5px; height: 5px; border-radius: 50%; display: inline-block; }}
    .m-desc {{ margin: 0 0 10px; font-size: 13px; color: var(--text-2); }}
    .m-meta {{
      display: flex; align-items: center; gap: 14px; flex-wrap: wrap;
      font-size: 12px; color: var(--text-3); font-family: var(--mono);
    }}

    /* Chat Room (OpenRouter Chat Style) */
    .chat-wrap {{
      display: flex; flex-direction: column; height: calc(100vh - 150px); min-height: 460px;
      border-radius: 12px; background: var(--card); border: 1px solid var(--border); overflow: hidden;
    }}
    .chat-bar {{
      display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap;
      padding: 10px 16px; border-bottom: 1px solid var(--border); background: var(--bg-sub);
    }}
    .chat-sel {{
      height: 32px; padding: 0 10px; border-radius: 7px; background: var(--card);
      border: 1px solid var(--border); font-family: var(--mono); font-size: 12.5px; color: var(--text);
    }}
    .chat-log {{
      flex: 1; overflow-y: auto; padding: 20px; display: flex; flex-direction: column; gap: 16px;
    }}
    .msg {{ max-width: 86%; padding: 12px 15px; border-radius: 12px; font-size: 13.5px; white-space: pre-wrap; line-height: 1.65; }}
    .msg.user {{
      align-self: flex-end; background: #1d2230; border: 1px solid #2b3246; color: #f8fafc;
    }}
    .msg.assistant {{
      align-self: flex-start; background: var(--bg-sub); border: 1px solid var(--border); color: #e5e7eb;
    }}
    .msg-meta {{
      margin-top: 8px; font-family: var(--mono); font-size: 11px; color: var(--text-3);
      display: flex; gap: 10px; flex-wrap: wrap;
    }}
    .chat-compose {{
      display: flex; gap: 10px; padding: 12px 16px; border-top: 1px solid var(--border); background: var(--bg-sub);
    }}
    .chat-compose textarea {{
      flex: 1; min-height: 42px; max-height: 140px; padding: 10px 12px; border-radius: 9px;
      background: var(--card); border: 1px solid var(--border); resize: none; font-size: 13.5px; outline: none;
    }}
    .chat-compose textarea:focus {{ border-color: var(--border-strong); }}

    /* Compare & TTS & Connect */
    .box {{
      padding: 18px 20px; border-radius: 12px; background: var(--card); border: 1px solid var(--border);
      margin-bottom: 16px;
    }}
    .cmp-grid {{
      display: grid; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); gap: 12px; margin-top: 14px;
    }}
    .cmp-card {{
      padding: 16px; border-radius: 11px; background: var(--bg-sub); border: 1px solid var(--border);
    }}
    .cmp-head {{
      display: flex; align-items: center; justify-content: space-between; margin-bottom: 10px;
      padding-bottom: 8px; border-bottom: 1px solid var(--border);
    }}
    .cmp-body {{ white-space: pre-wrap; font-size: 13px; color: #e5e7eb; margin: 0; }}
    .voice-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 8px; margin-bottom: 14px; }}
    .v-card {{
      padding: 10px 12px; border-radius: 9px; background: var(--bg-sub); border: 1px solid var(--border);
      cursor: pointer; text-align: left;
    }}
    .v-card.active {{ border-color: var(--accent); background: rgba(163, 230, 53, 0.06); }}
    .v-card strong {{ display: block; font-size: 13px; }}
    .v-card span {{ font-size: 11.5px; color: var(--text-3); }}
    pre.code {{
      margin: 10px 0 0; padding: 14px; border-radius: 9px; background: #07080b;
      border: 1px solid var(--border); font-family: var(--mono); font-size: 12px; overflow-x: auto; color: #d1d5db;
    }}

    @media (max-width: 900px) {{
      .shell {{ grid-template-columns: 1fr; }}
      .sidebar {{ display: none; }}
      .main {{ padding: 18px 16px 48px; }}
      .tb-search {{ display: none; }}
    }}
  </style>
</head>
<body>
  <header class="topbar">
    <div class="tb-left">
      <button class="brand-home" type="button" onclick="switchView('models')" title="홈 (Models)으로 이동">
        <svg width="26" height="24" viewBox="16 20 96 86" style="flex-shrink:0;" aria-label="ModooRouter">
          <defs>
            <linearGradient id="tbL" x1="30" y1="94" x2="64" y2="34" gradientUnits="userSpaceOnUse"><stop offset="0%" stop-color="#38BDF8"/><stop offset="100%" stop-color="#6366F1"/></linearGradient>
            <linearGradient id="tbM" x1="64" y1="48" x2="64" y2="96" gradientUnits="userSpaceOnUse"><stop offset="0%" stop-color="#A855F7"/><stop offset="100%" stop-color="#FB7185"/></linearGradient>
            <linearGradient id="tbR" x1="98" y1="94" x2="64" y2="34" gradientUnits="userSpaceOnUse"><stop offset="0%" stop-color="#FACC15"/><stop offset="100%" stop-color="#FB7185"/></linearGradient>
          </defs>
          <path d="M30 92V46c0-9 10-13 17-7l17 16" fill="none" stroke="url(#tbL)" stroke-width="12" stroke-linecap="round" stroke-linejoin="round"/>
          <path d="M98 92V46c0-9-10-13-17-7L64 55" fill="none" stroke="url(#tbR)" stroke-width="12" stroke-linecap="round" stroke-linejoin="round"/>
          <path d="M64 55v39" fill="none" stroke="url(#tbM)" stroke-width="12" stroke-linecap="round"/>
        </svg>
        <span style="font-size:14px;font-weight:700;letter-spacing:-0.01em;">ModooRouter</span>
      </button>
      <div class="crumb">
        <span class="sep">/</span>
        <span class="ws" id="ep-host">Local</span>
      </div>
      <span class="live-pill"><span class="live-dot"></span>{auth_badge}</span>
    </div>

    <div class="tb-search">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="11" cy="11" r="8"/><line x1="21" y1="21" x2="16.65" y2="16.65"/></svg>
      <input id="global-search" type="text" placeholder="Search models..." />
      <span class="kbd">Ctrl K</span>
    </div>

    <nav class="tb-nav">
      <button class="nav-btn active" type="button" data-view="models">Models</button>
      <button class="nav-btn" type="button" data-view="chat">Chat</button>
      <button class="nav-btn" type="button" data-view="compare">Compare</button>
      <button class="nav-btn" type="button" data-view="tts">TTS</button>
      <button class="nav-btn" type="button" data-view="connect">Connect</button>
    </nav>
  </header>

  <div class="shell">
    <aside class="sidebar">
      <div class="sb-sec">
        <h4>Providers <button class="btn sm" id="refresh-btn" type="button" title="Refresh" style="height:22px;padding:0 6px;"><svg viewBox="0 0 24 24" style="width:12px;height:12px;"><polyline points="23 4 23 10 17 10"/><path d="M20.49 15a9 9 0 1 1-2.12-9.36L23 10"/></svg></button></h4>
        <div class="sb-list" id="sb-providers">
          <label class="sb-chk"><span class="sb-chk-l"><input type="checkbox" value="auto" checked /><span class="p-dot ready"></span>ModooRouter Auto</span></label>
          <label class="sb-chk"><span class="sb-chk-l"><input type="checkbox" value="adot" checked /><span class="p-dot ready" id="dot-adot"></span>SKT 에이닷올</span><span class="p-lat" id="lat-adot">-</span></label>
          <label class="sb-chk"><span class="sb-chk-l"><input type="checkbox" value="eeum" checked /><span class="p-dot ready" id="dot-eeum"></span>다음 이음큐브</span><span class="p-lat" id="lat-eeum">-</span></label>
          <label class="sb-chk"><span class="sb-chk-l"><input type="checkbox" value="talktalk" checked /><span class="p-dot auth" id="dot-talktalk"></span>카카오 톡톡박사</span><span class="p-lat" id="lat-talktalk">-</span></label>
        </div>
      </div>

      <div class="sb-sec">
        <h4>Gateway Telemetry</h4>
        <div class="sb-stat-grid">
          <div class="sb-stat"><span>Requests</span><strong id="tot-req">0</strong></div>
          <div class="sb-stat"><span>Success</span><strong id="tot-ok">0</strong></div>
        </div>
      </div>

      <div class="sb-sec">
        <h4>API Key (Optional)</h4>
        <input class="sb-key" id="api-key" type="password" placeholder="sk-modu-... (optional)" />
      </div>

      <div class="sb-sec" style="margin-top:auto;">
        <div style="font-family:var(--mono);font-size:11px;color:var(--text-3);">
          ModooRouter v{__version__}<br/>
          Zero-dep Python Gateway
        </div>
      </div>
    </aside>

    <main class="main">
      <!-- 1. Models Catalog View (OpenRouter style) -->
      <section class="view active" data-pane="models">
        <div class="page-head">
          <h1>Models</h1>
          <div class="head-actions">
            <button class="btn" type="button" onclick="switchView('compare')"><svg viewBox="0 0 24 24"><rect x="3" y="3" width="7" height="18" rx="1.5"/><rect x="14" y="3" width="7" height="18" rx="1.5"/></svg>Compare</button>
            <button class="btn primary" type="button" onclick="switchView('chat')">Open Chat<svg viewBox="0 0 24 24"><line x1="5" y1="12" x2="19" y2="12"/><polyline points="12 5 19 12 12 19"/></svg></button>
          </div>
        </div>

        <div class="filter-row">
          <input class="filter-search" id="model-search" type="text" placeholder="Search models by name, provider, or capability (e.g. quality, tts, race)..." />
        </div>

        <div class="cat-bar">
          <button class="cat-tab active" type="button" data-cat="all">All <span class="cat-cnt" id="cnt-all">0</span></button>
          <button class="cat-tab" type="button" data-cat="chat">Text &amp; Chat</button>
          <button class="cat-tab" type="button" data-cat="reasoning">Deep Research</button>
          <button class="cat-tab" type="button" data-cat="tts">Speech / TTS</button>
          <button class="cat-tab" type="button" data-cat="fallback">Auto Router</button>
        </div>

        <div class="model-list" id="model-list">
          <div class="m-card" style="color:var(--text-3);">모델 카탈로그 불러오는 중...</div>
        </div>
      </section>

      <!-- 1b. Model Detail View (OpenRouter Model Page) -->
      <section class="view" data-pane="detail">
        <div style="margin-bottom:14px;">
          <button class="btn sm" type="button" onclick="switchView('models')"><svg viewBox="0 0 24 24"><line x1="19" y1="12" x2="5" y2="12"/><polyline points="12 19 5 12 12 5"/></svg>Back to Models</button>
        </div>
        <div id="detail-root"></div>
      </section>

      <!-- 2. Chat Room View -->
      <section class="view" data-pane="chat">
        <div class="page-head">
          <h1>Chat</h1>
          <div class="head-actions">
            <button class="btn" id="chat-clear" type="button">Clear Chat</button>
          </div>
        </div>
        <div class="chat-wrap">
          <div class="chat-bar">
            <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
              <span style="font-size:12px;color:var(--text-3);">Model</span>
              <select class="chat-sel" id="chat-model">
                <option value="mor/auto">mor/auto (Auto Fallback)</option>
                <option value="mor/auto:fast">mor/auto:fast (Low Latency)</option>
                <option value="mor/auto:deep">mor/auto:deep (Deep Research)</option>
                <option value="mor/auto:race">mor/auto:race (Fastest Wins)</option>
                <option value="skt/adot-all">skt/adot-all (SKT 에이닷올)</option>
                <option value="daum/eeumcube">daum/eeumcube (다음 이음큐브)</option>
                <option value="daum/eeumcube:quality">daum/eeumcube:quality (Deep Research)</option>
                <option value="kakao/talktalk">kakao/talktalk (카카오 톡톡박사)</option>
              </select>
            </div>
            <span style="font-family:var(--mono);font-size:11.5px;color:var(--text-3);" id="chat-status">SSE Streaming Ready</span>
          </div>
          <div class="chat-log" id="chat-log">
            <div class="msg assistant">안녕하세요! ModooRouter 로컬 채팅방입니다. 상단에서 원하는 한국 무료 AI 모델(또는 자동 폴백/병렬 레이스)을 고르고 바로 질문해 보세요.<div class="msg-meta"><span>ModooRouter</span><span>₩0 / 1M tokens</span></div></div>
          </div>
          <div class="chat-compose">
            <textarea id="chat-input" placeholder="메시지를 입력하세요... (Enter 전송, Shift+Enter 줄바꿈)"></textarea>
            <button class="btn primary" id="chat-send" type="button" style="height:42px;padding:0 18px;">Send</button>
          </div>
        </div>
      </section>

      <!-- 3. Compare Arena View -->
      <section class="view" data-pane="compare">
        <div class="page-head">
          <h1>Compare Arena</h1>
        </div>
        <div class="box">
          <textarea id="cmp-input" class="filter-search" style="width:100%;height:84px;padding:12px;resize:vertical;" placeholder="SKT 에이닷올 · 다음 이음큐브 · 카카오 톡톡박사에 동시에 물어볼 질문을 입력하세요... (Enter 전송, Shift+Enter 줄바꿈)"></textarea>
          <div style="display:flex;align-items:center;justify-content:space-between;gap:10px;margin-top:10px;flex-wrap:wrap;">
            <span style="font-family:var(--mono);font-size:11.5px;color:var(--text-3);" id="cmp-status">3-Way Parallel SSE Streaming Ready</span>
            <button class="btn primary" id="cmp-send" type="button">Run Parallel Compare</button>
          </div>
        </div>
        <div class="cmp-grid" id="cmp-out"></div>
      </section>

      <!-- 4. Free Korean TTS Studio -->
      <section class="view" data-pane="tts">
        <div class="page-head">
          <h1>Free Korean TTS Studio</h1>
          <span class="st-pill">NC Varco · ₩0 Free · No Login</span>
        </div>
        <div class="box">
          <div class="voice-grid" id="voice-grid">
            <button class="v-card active" type="button" data-voice="mina"><strong>mina · 미나</strong><span>여성 · 청년 · 부드러운</span></button>
            <button class="v-card" type="button" data-voice="marceline"><strong>marceline · 마르셀린</strong><span>여성 · 청년 · 차분한</span></button>
            <button class="v-card" type="button" data-voice="leila"><strong>leila · 레일라</strong><span>여성 · 중년 · 차분한</span></button>
            <button class="v-card" type="button" data-voice="lucas"><strong>lucas · 루카스</strong><span>남성 · 청년 · 부드러운</span></button>
            <button class="v-card" type="button" data-voice="mathias"><strong>mathias · 마티아스</strong><span>남성 · 중년 · 부드러운</span></button>
          </div>
          <textarea id="tts-input" class="filter-search" style="width:100%;height:96px;padding:12px;resize:vertical;">안녕하세요, 모두라우터 무료 한국어 음성 합성 스튜디오입니다.</textarea>
          <div style="display:flex;align-items:center;justify-content:space-between;gap:12px;margin-top:12px;flex-wrap:wrap;">
            <div style="display:flex;align-items:center;gap:8px;">
              <span style="font-size:12.5px;color:var(--text-2);">Speed</span>
              <input id="tts-speed" type="text" value="1.0" class="filter-search" style="width:68px;min-width:68px;height:32px;text-align:center;" />
            </div>
            <div style="display:flex;gap:8px;">
              <a id="tts-dl" class="btn" style="display:none;text-decoration:none;" download="modoorouter_tts.mp3">Download MP3</a>
              <button class="btn primary" id="tts-send" type="button">Generate MP3</button>
            </div>
          </div>
          <audio id="tts-audio" controls style="width:100%;margin-top:14px;display:none;"></audio>
          <div id="tts-meta" style="margin-top:8px;font-family:var(--mono);font-size:12px;color:var(--text-3);"></div>
        </div>
      </section>

      <!-- 5. Connect & Auth View -->
      <section class="view" data-pane="connect">
        <div class="page-head">
          <h1>Connect &amp; Auth</h1>
        </div>
        <div class="box">
          <div style="font-weight:650;margin-bottom:8px;">쿠키 / cURL 간편 등록 (로컬 전용)</div>
          <div style="display:flex;gap:8px;margin-bottom:10px;flex-wrap:wrap;">
            <select class="chat-sel" id="auth-prov">
              <option value="adot">SKT 에이닷올 (adot)</option>
              <option value="eeum">다음 이음큐브 (eeum)</option>
              <option value="talktalk">카카오 톡톡박사 (talktalk)</option>
            </select>
            <button class="btn primary" id="auth-save" type="button">Save Cookie</button>
            <button class="btn" id="auth-sync" type="button">Sync Standalone CLI Cookies</button>
          </div>
          <textarea id="auth-raw" class="filter-search" style="width:100%;height:78px;padding:10px;resize:vertical;" placeholder="브라우저 개발자도구 Network 탭에서 Copy as cURL 한 문자열을 그대로 붙여넣으세요..."></textarea>
          <div id="auth-msg" style="margin-top:8px;font-family:var(--mono);font-size:12px;color:var(--emerald);"></div>
        </div>

        <div class="box">
          <div style="display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;margin-bottom:10px;">
            <div class="snip-tabs" id="connect-tabs">
              <button class="snip-tab active" type="button" data-ct="py">OpenAI Python SDK</button>
              <button class="snip-tab" type="button" data-ct="openwebui">Open WebUI (Chat + TTS)</button>
              <button class="snip-tab" type="button" data-ct="cursor">Cursor / Continue</button>
              <button class="snip-tab" type="button" data-ct="mcp">Claude Desktop (MCP)</button>
              <button class="snip-tab" type="button" data-ct="node">Node.js / TS</button>
            </div>
            <button class="btn sm" id="copy-sdk" type="button">Copy</button>
          </div>
          <pre class="code" id="sdk-code"></pre>
        </div>
      </section>
    </main>
  </div>

  <script>
    const origin = window.location.origin;
    document.getElementById('ep-host').textContent = window.location.host;
    const connectSnippets = {{
      py: `from openai import OpenAI

client = OpenAI(base_url="${{origin}}/v1", api_key="mor")

# 1. OpenRouter-style fallback chain
resp = client.chat.completions.create(
    model="mor/auto",
    extra_body={{"models": ["daum/eeumcube:quality", "skt/adot-all", "kakao/talktalk"]}},
    messages=[{{"role": "user", "content": "한국어 RAG 설계 핵심 3가지"}}],
)
print(resp.choices[0].message.content)

# 2. Free Korean NC Varco TTS (drop-in OpenAI TTS replacement)
speech = client.audio.speech.create(model="tts-1", voice="mina", input="안녕하세요!")
speech.stream_to_file("hello.mp3")`,
      openwebui: `# Open WebUI 설정 (Admin Settings -> Connections / Audio)
# 1) OpenAI API Connection:
URL     : ${{origin}}/v1
API Key : mor
Models  : mor/auto, skt/adot-all, daum/eeumcube:quality, kakao/talktalk

# 2) Audio -> Text-to-Speech (무료 한국어 NC 바르코 TTS):
Engine  : OpenAI
URL     : ${{origin}}/v1
API Key : mor
Model   : tts-1
Voice   : mina   (mina | marceline | leila | lucas | mathias)`,
      cursor: `// Cursor (Settings -> Models -> Override OpenAI Base URL)
Base URL : ${{origin}}/v1
API Key  : mor
Model    : mor/auto   (또는 daum/eeumcube:quality, skt/adot-all)

// Continue.dev (~/.continue/config.json)
{{
  "models": [
    {{
      "title": "ModooRouter Auto (Free KR AI)",
      "provider": "openai",
      "model": "mor/auto",
      "apiBase": "${{origin}}/v1",
      "apiKey": "mor"
    }}
  ]
}}`,
      mcp: `# 터미널에서 한 줄로 자동 등록 (Claude Desktop · Cursor · Claude Code · Antigravity)
mor mcp install

# 수동 등록 시 (claude_desktop_config.json / ~/.cursor/mcp.json):
{{
  "mcpServers": {{
    "modu-ai": {{
      "command": "mor",
      "args": ["mcp"]
    }}
  }}
}}`,
      node: `import OpenAI from "openai";

const client = new OpenAI({{ baseURL: "${{origin}}/v1", apiKey: "mor" }});
const resp = await client.chat.completions.create({{
  model: "mor/auto",
  messages: [{{ role: "user", content: "한국 최신 AI 뉴스 요약해줘" }}],
}});
console.log(resp.choices[0].message.content);`,
    }};
    let activeConnectTab = 'py';
    document.getElementById('sdk-code').textContent = connectSnippets.py;
    document.querySelectorAll('#connect-tabs .snip-tab').forEach(btn => {{
      btn.addEventListener('click', () => {{
        activeConnectTab = btn.dataset.ct;
        document.querySelectorAll('#connect-tabs .snip-tab').forEach(b => b.classList.toggle('active', b === btn));
        document.getElementById('sdk-code').textContent = connectSnippets[activeConnectTab];
      }});
    }});

    function hdrs() {{
      const h = {{ 'Content-Type': 'application/json' }};
      const k = document.getElementById('api-key').value.trim();
      if (k) h['Authorization'] = 'Bearer ' + k;
      return h;
    }}

    function switchView(name) {{
      document.querySelectorAll('.nav-btn').forEach(b => b.classList.toggle('active', b.dataset.view === name));
      document.querySelectorAll('.view').forEach(v => v.classList.toggle('active', v.dataset.pane === name));
    }}
    document.querySelectorAll('.nav-btn').forEach(b => b.addEventListener('click', () => switchView(b.dataset.view)));

    // Cmd+K shortcut
    document.addEventListener('keydown', e => {{
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {{
        e.preventDefault();
        switchView('models');
        document.getElementById('model-search').focus();
      }}
    }});
    document.getElementById('global-search').addEventListener('input', e => {{
      switchView('models');
      document.getElementById('model-search').value = e.target.value;
      renderModels();
    }});

    let allModels = [];
    let lastProviderStats = {{}};
    let activeCat = 'all';
    const tagColors = {{ chat: '#60a5fa', search: '#34d399', reasoning: '#c084fc', tts: '#fb7185', trends: '#f59e0b', fallback: '#a3e635', fast: '#38bdf8', race: '#f472b6', memory: '#facc15', schedules: '#fbbf24' }};

    function provKey(m) {{
      const id = (m.id || '').toLowerCase();
      if (id.startsWith('skt/')) return 'adot';
      if (id.startsWith('daum/') || id.startsWith('nc/')) return 'eeum';
      if (id.startsWith('kakao/')) return 'talktalk';
      return 'auto';
    }}

    const SVG_ARROW_R = '<svg viewBox="0 0 24 24"><line x1="5" y1="12" x2="19" y2="12"/><polyline points="12 5 19 12 12 19"/></svg>';
    const SVG_CHECK = '<svg viewBox="0 0 24 24" style="width:12px;height:12px;stroke:currentColor;fill:none;stroke-width:2.5;vertical-align:-1px;margin-right:3px;"><polyline points="20 6 9 17 4 12"/></svg>';
    let _svgUid = 0;

    function provIconSvg(pk, size) {{
      const s = size || 18;
      if (pk === 'adot') {{
        return `<svg width="${{s}}" height="${{s}}" viewBox="0 0 24 24" fill="none"><path d="M5 17.5c0-2.8 2.8-4.5 6.8-4.5h2.4M10.5 17.5L13.2 6.5c.4-1.3 1.5-1.3 1.9 0l3.2 11" stroke="#60A5FA" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/><circle cx="19.5" cy="17.2" r="1.6" fill="#A855F7"/></svg>`;
      }}
      if (pk === 'eeum') {{
        const gid = 'eg_' + (++_svgUid);
        return `<svg width="${{s}}" height="${{s}}" viewBox="0 0 24 24" fill="none"><defs><linearGradient id="${{gid}}" x1="3" y1="3" x2="21" y2="21" gradientUnits="userSpaceOnUse"><stop offset="0%" stop-color="#FF4F6D"/><stop offset="55%" stop-color="#F97316"/><stop offset="100%" stop-color="#22D3EE"/></linearGradient></defs><path d="M12 3C7.2 3 4 8.2 4 14.5c0 2.6 1.2 4.5 2.8 4.5 1.1 0 1.8-.8 2.4-1.8.6 1 1.6 1.8 2.8 1.8s2.2-.8 2.8-1.8c.6 1 1.3 1.8 2.4 1.8 1.6 0 2.8-1.9 2.8-4.5C20 8.2 16.8 3 12 3Z" fill="url(#${{gid}})"/><path d="M12 7.5l1.3 3.2 3.2 1.3-3.2 1.3L12 16.5l-1.3-3.2-3.2-1.3 3.2-1.3L12 7.5Z" fill="#0D0F14"/></svg>`;
      }}
      if (pk === 'talktalk' || pk === 'toktok') {{
        return `<svg width="${{s}}" height="${{s}}" viewBox="0 0 24 24" fill="none"><path d="M12 3.5C6.8 3.5 2.5 6.8 2.5 10.9c0 2.6 1.7 4.9 4.3 6.2l-1.1 3.9 4.5-3c.6.1 1.2.1 1.8.1 5.2 0 9.5-3.3 9.5-7.2S17.2 3.5 12 3.5Z" fill="#FEE500"/><circle cx="8.8" cy="11" r="1.2" fill="#191919"/><circle cx="12" cy="11" r="1.2" fill="#191919"/><circle cx="15.2" cy="11" r="1.2" fill="#191919"/></svg>`;
      }}
      return `<svg width="${{s}}" height="${{s}}" viewBox="16 20 96 86" fill="none"><path d="M30 92V46c0-9 10-13 17-7l17 16" stroke="#60A5FA" stroke-width="13" stroke-linecap="round" stroke-linejoin="round"/><path d="M98 92V46c0-9-10-13-17-7L64 55" stroke="#FACC15" stroke-width="13" stroke-linecap="round" stroke-linejoin="round"/><path d="M64 55v39" stroke="#FB7185" stroke-width="13" stroke-linecap="round"/></svg>`;
    }}

    function renderModels() {{
      const q = (document.getElementById('model-search').value || '').trim().toLowerCase();
      const checked = new Set([...document.querySelectorAll('#sb-providers input:checked')].map(i => i.value));
      const canonical = allModels.filter(m => m.name && m.description);
      document.getElementById('cnt-all').textContent = canonical.length;

      const filtered = canonical.filter(m => {{
        const pk = provKey(m);
        if (!checked.has(pk)) return false;
        const caps = m.capabilities || [];
        if (activeCat !== 'all' && !caps.includes(activeCat)) return false;
        if (q) {{
          const hay = (m.id + ' ' + m.name + ' ' + m.description + ' ' + caps.join(' ') + ' ' + (m.aliases || []).join(' ')).toLowerCase();
          if (!hay.includes(q)) return false;
        }}
        return true;
      }});

      const box = document.getElementById('model-list');
      if (!filtered.length) {{
        box.innerHTML = '<div class="m-card" style="color:var(--text-3);">조건에 맞는 모델이 없습니다.</div>';
        return;
      }}
      box.innerHTML = filtered.map(m => {{
        const pk = provKey(m);
        const stClass = m.status === 'ready' ? '' : (m.status === 'cooldown' ? 'warn' : 'dim');
        const stLabel = m.status === 'ready' ? 'Ready' : (m.status === 'cooldown' ? 'Cooldown' : 'Auth Required');
        const tags = (m.capabilities || []).map(c => `<span class="m-tag"><i style="background:${{tagColors[c] || '#9ca3af'}}"></i>${{c}}</span>`).join('');
        const ctx = m.context_length ? `${{Math.round(m.context_length/1024)}}K context` : 'Audio MP3';
        const isTts = (m.capabilities || []).includes('tts') && !(m.capabilities || []).includes('chat');
        const actBtn = isTts
          ? `<button class="btn sm" type="button" onclick="event.stopPropagation();switchView('tts')">Open TTS${{SVG_ARROW_R}}</button>`
          : `<button class="btn sm" type="button" onclick="event.stopPropagation();launchChat('${{m.id}}')">Chat${{SVG_ARROW_R}}</button>`;
        return `<div class="m-card" onclick="openModelDetail('${{m.id}}')">
          <div class="m-top">
            <div class="m-title-wrap">
              <span class="m-ico ${{pk}}">${{provIconSvg(pk, 16)}}</span>
              <span class="m-title">${{m.name}}</span>
              <span class="m-id" title="Click to copy model ID" onclick="event.stopPropagation();copyText('${{m.id}}', this)">${{m.id}}</span>
            </div>
            <div class="m-right">
              <span class="st-pill ${{stClass}}">${{stLabel}}</span>
              ${{actBtn}}
            </div>
          </div>
          <div class="m-tags">${{tags}}</div>
          <p class="m-desc">${{m.description}}</p>
          <div class="m-meta">
            <span>by ${{m.owned_by}}</span>
            <span>${{ctx}}</span>
            <span>₩0/M input</span>
            <span>₩0/M output</span>
          </div>
        </div>`;
      }}).join('');
    }}

    function openModelDetail(modelId) {{
      const m = allModels.find(x => x.id === modelId);
      if (!m) return;
      const pk = provKey(m);
      const stClass = m.status === 'ready' ? '' : (m.status === 'cooldown' ? 'warn' : 'dim');
      const stLabel = m.status === 'ready' ? 'Ready' : (m.status === 'cooldown' ? 'Cooldown' : 'Auth Required');
      const isTts = (m.capabilities || []).includes('tts') && !(m.capabilities || []).includes('chat');
      const ctx = m.context_length ? `${{Math.round(m.context_length/1024)}}K tokens` : 'MP3 Audio';
      const tags = (m.capabilities || []).map(c => `<span class="m-tag"><i style="background:${{tagColors[c] || '#9ca3af'}}"></i>${{c}}</span>`).join('');
      const aliases = (m.aliases || []).map(a => `<span class="m-id" onclick="copyText('${{a}}', this)">${{a}}</span>`).join(' ');
      const pstat = lastProviderStats[pk] || null;

      const pyCode = isTts
        ? `from openai import OpenAI\n\nclient = OpenAI(base_url="${{origin}}/v1", api_key="mor")\nspeech = client.audio.speech.create(\n    model="tts-1",\n    voice="mina",\n    input="안녕하세요, 모두라우터 무료 한국어 음성입니다.",\n)\nspeech.stream_to_file("out.mp3")`
        : `from openai import OpenAI\n\nclient = OpenAI(base_url="${{origin}}/v1", api_key="mor")\nresp = client.chat.completions.create(\n    model="${{m.id}}",\n    messages=[{{"role": "user", "content": "안녕하세요!"}}],\n)\nprint(resp.choices[0].message.content)`;
      const curlCode = isTts
        ? `curl -X POST ${{origin}}/v1/audio/speech \\\n  -H "Content-Type: application/json" \\\n  -d '{{"model":"tts-1","voice":"mina","input":"안녕하세요!"}}' \\\n  --output out.mp3`
        : `curl -X POST ${{origin}}/v1/chat/completions \\\n  -H "Content-Type: application/json" \\\n  -d '{{"model":"${{m.id}}","messages":[{{"role":"user","content":"안녕하세요!"}}]}}'`;
      const cliCode = isTts
        ? `mor tts "안녕하세요, 모두라우터 무료 한국어 음성입니다." -v mina -o out.mp3 --play`
        : `mor -M ${{m.id}} "안녕하세요!"`;

      const primaryCta = isTts
        ? `<button class="btn primary" type="button" onclick="switchView('tts')">Open TTS Studio${{SVG_ARROW_R}}</button>`
        : `<button class="btn primary" type="button" onclick="launchChat('${{m.id}}')">Chat with this model${{SVG_ARROW_R}}</button>`;

      const root = document.getElementById('detail-root');
      root.innerHTML = `
        <div class="page-head" style="margin-bottom:14px;">
          <div class="m-title-wrap">
            <span class="m-ico ${{pk}}" style="width:34px;height:34px;">${{provIconSvg(pk, 22)}}</span>
            <div>
              <h1 style="margin:0;font-size:21px;">${{m.name}}</h1>
              <div style="display:flex;align-items:center;gap:8px;margin-top:4px;flex-wrap:wrap;">
                <span class="m-id" onclick="copyText('${{m.id}}', this)">${{m.id}}</span>
                <span class="st-pill ${{stClass}}">${{stLabel}}</span>
              </div>
            </div>
          </div>
          <div class="head-actions">
            ${{primaryCta}}
          </div>
        </div>

        <p class="m-desc" style="font-size:14px;margin-bottom:16px;">${{m.description}}</p>

        <div class="spec-grid">
          <div class="spec-card"><span>Context Window</span><strong>${{ctx}}</strong></div>
          <div class="spec-card"><span>Input Pricing</span><strong style="color:var(--emerald);">₩0 / 1M</strong></div>
          <div class="spec-card"><span>Output Pricing</span><strong style="color:var(--emerald);">₩0 / 1M</strong></div>
          <div class="spec-card"><span>Provider</span><strong>${{m.owned_by}}</strong></div>
        </div>

        <div class="box">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap;margin-bottom:10px;">
            <strong>Capabilities &amp; Aliases</strong>
            ${{pstat ? `<span style="font-family:var(--mono);font-size:12px;color:var(--text-3);">requests=${{pstat.requests}} · avg=${{pstat.avg_latency_ms}}ms</span>` : ''}}
          </div>
          <div class="m-tags" style="margin-bottom:10px;">${{tags}}</div>
          ${{aliases ? `<div style="font-size:12px;color:var(--text-3);">Aliases: ${{aliases}}</div>` : ''}}
        </div>

        <div class="box">
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px;flex-wrap:wrap;gap:8px;">
            <div class="snip-tabs">
              <button class="snip-tab active" type="button" data-s="py">Python (OpenAI SDK)</button>
              <button class="snip-tab" type="button" data-s="curl">cURL</button>
              <button class="snip-tab" type="button" data-s="cli">CLI (mor)</button>
            </div>
            <button class="btn sm" id="detail-copy" type="button">Copy Snippet</button>
          </div>
          <pre class="code" id="detail-code"></pre>
        </div>
      `;
      const snips = {{ py: pyCode, curl: curlCode, cli: cliCode }};
      let curSnip = 'py';
      const codeEl = document.getElementById('detail-code');
      codeEl.textContent = snips.py;
      root.querySelectorAll('.snip-tab').forEach(b => {{
        b.addEventListener('click', () => {{
          curSnip = b.dataset.s;
          root.querySelectorAll('.snip-tab').forEach(x => x.classList.toggle('active', x === b));
          codeEl.textContent = snips[curSnip];
        }});
      }});
      document.getElementById('detail-copy').addEventListener('click', function() {{ copyText(snips[curSnip], this); }});
      switchView('detail');
      document.querySelectorAll('.nav-btn').forEach(b => b.classList.toggle('active', b.dataset.view === 'models'));
    }}

    function copyText(txt, el) {{
      navigator.clipboard.writeText(txt).then(() => {{
        if (!el) return;
        const orig = el.innerHTML;
        el.innerHTML = SVG_CHECK + 'Copied';
        setTimeout(() => {{ el.innerHTML = orig; }}, 1200);
      }});
    }}

    function launchChat(modelId) {{
      const sel = document.getElementById('chat-model');
      if (![...sel.options].some(o => o.value === modelId)) {{
        const opt = document.createElement('option');
        opt.value = modelId; opt.textContent = modelId;
        sel.appendChild(opt);
      }}
      sel.value = modelId;
      switchView('chat');
      document.getElementById('chat-input').focus();
    }}

    document.getElementById('model-search').addEventListener('input', renderModels);
    document.querySelectorAll('#sb-providers input').forEach(el => el.addEventListener('change', renderModels));
    document.querySelectorAll('.cat-tab').forEach(btn => {{
      btn.addEventListener('click', () => {{
        activeCat = btn.dataset.cat;
        document.querySelectorAll('.cat-tab').forEach(b => b.classList.toggle('active', b === btn));
        renderModels();
      }});
    }});

    async function refreshAll() {{
      try {{
        const [rh, rm] = await Promise.all([
          fetch('/v1/health'),
          fetch('/v1/models', {{ headers: hdrs() }}),
        ]);
        const dh = await rh.json();
        const provs = dh.providers || {{}};
        lastProviderStats = provs;
        let totReq = 0, totOk = 0;
        for (const p of ['adot', 'eeum', 'talktalk']) {{
          const s = provs[p] || {{}};
          totReq += s.requests || 0;
          totOk += s.successes || 0;
          const dot = document.getElementById('dot-' + p);
          const lat = document.getElementById('lat-' + p);
          if (dot) dot.className = 'p-dot ' + (s.cooldown_remaining_sec > 0 ? 'cool' : 'ready');
          if (lat) lat.textContent = s.cooldown_remaining_sec > 0 ? `${{s.cooldown_remaining_sec}}s` : (s.avg_latency_ms ? `${{s.avg_latency_ms}}ms` : 'ready');
        }}
        document.getElementById('tot-req').textContent = totReq;
        document.getElementById('tot-ok').textContent = totOk;

        if (rm.ok) {{
          const dm = await rm.json();
          allModels = dm.data || [];
          renderModels();
        }}
      }} catch (e) {{}}
    }}
    refreshAll();
    setInterval(refreshAll, 8000);
    document.getElementById('refresh-btn').addEventListener('click', refreshAll);

    // Korean IME-safe Enter submit helper (handles Chrome, Safari/WebKit, Arc, Firefox)
    function bindEnterSubmit(el, onSubmit) {{
      let composing = false;
      let compEndAt = 0;
      el.addEventListener('compositionstart', () => {{ composing = true; }});
      el.addEventListener('compositionend', () => {{
        composing = false;
        compEndAt = performance.now();
      }});
      el.addEventListener('keydown', e => {{
        if (e.isComposing || e.keyCode === 229 || composing) return;
        if (e.key === 'Enter' && performance.now() - compEndAt < 60) return;
        if (e.key === 'Enter' && !e.shiftKey) {{
          e.preventDefault();
          onSubmit();
        }}
      }});
    }}

    // Reusable OpenAI SSE stream consumer
    async function streamChatCompletion({{ model, messages, signal, onDelta, onStatus, onMeta }}) {{
      const r = await fetch('/v1/chat/completions', {{
        method: 'POST',
        headers: hdrs(),
        signal,
        body: JSON.stringify({{ model, stream: true, messages }}),
      }});
      if (!r.ok) {{
        const err = await r.text();
        throw new Error('HTTP ' + r.status + ': ' + err);
      }}
      const reader = r.body.getReader();
      const dec = new TextDecoder();
      let buf = '';
      const processLine = ln => {{
        const s = ln.trim();
        if (!s) return;
        if (s.startsWith(': status ')) {{
          if (onStatus) onStatus(s.slice(9).trim());
          return;
        }}
        if (!s.startsWith('data:')) return;
        const d = s.slice(5).trim();
        if (!d || d === '[DONE]') return;
        try {{
          const obj = JSON.parse(d);
          if (obj.provider && onMeta) onMeta({{ provider: obj.provider }});
          const delta = obj.choices?.[0]?.delta?.content || '';
          if (delta && onDelta) onDelta(delta);
        }} catch (_) {{}}
      }};
      while (true) {{
        const {{ done, value }} = await reader.read();
        if (done) break;
        buf += dec.decode(value, {{ stream: true }});
        const lines = buf.split('\\n');
        buf = lines.pop() || '';
        for (const ln of lines) processLine(ln);
      }}
      buf += dec.decode();
      if (buf) {{
        for (const ln of buf.split('\\n')) processLine(ln);
      }}
    }}

    // Streaming Chat Room
    let chatMessages = [];
    let chatAbort = null;
    const chatSendBtn = document.getElementById('chat-send');

    function setChatBusy(busy) {{
      if (busy) {{
        chatSendBtn.textContent = 'Stop';
        chatSendBtn.classList.remove('primary');
        chatSendBtn.classList.add('danger');
      }} else {{
        chatSendBtn.textContent = 'Send';
        chatSendBtn.classList.remove('danger');
        chatSendBtn.classList.add('primary');
      }}
    }}

    document.getElementById('chat-clear').addEventListener('click', () => {{
      if (chatAbort) {{ chatAbort.abort(); chatAbort = null; setChatBusy(false); }}
      chatMessages = [];
      document.getElementById('chat-log').innerHTML = '';
      document.getElementById('chat-status').textContent = 'SSE Streaming Ready';
    }});

    async function sendChat() {{
      if (chatAbort) {{
        chatAbort.abort();
        return;
      }}
      const inp = document.getElementById('chat-input');
      const txt = inp.value.trim();
      if (!txt) return;
      inp.value = '';
      const model = document.getElementById('chat-model').value;
      const log = document.getElementById('chat-log');
      const st = document.getElementById('chat-status');

      chatMessages.push({{ role: 'user', content: txt }});
      const uEl = document.createElement('div');
      uEl.className = 'msg user';
      uEl.textContent = txt;
      log.appendChild(uEl);

      const aEl = document.createElement('div');
      aEl.className = 'msg assistant';
      const bodySpan = document.createElement('span');
      const statusSpan = document.createElement('span');
      statusSpan.className = 'msg-status';
      statusSpan.textContent = '연결 중...';
      const cursorSpan = document.createElement('span');
      cursorSpan.className = 'stream-cursor';
      aEl.appendChild(statusSpan);
      aEl.appendChild(bodySpan);
      aEl.appendChild(cursorSpan);
      log.appendChild(aEl);
      log.scrollTop = log.scrollHeight;

      st.textContent = 'Streaming ' + model + '...';
      const t0 = performance.now();
      chatAbort = new AbortController();
      setChatBusy(true);

      let acc = '';
      let resolvedProv = '';
      try {{
        await streamChatCompletion({{
          model,
          messages: chatMessages,
          signal: chatAbort.signal,
          onStatus: msg => {{
            if (!acc) statusSpan.textContent = msg;
            st.textContent = model + ' · ' + msg;
          }},
          onMeta: meta => {{
            if (meta.provider) resolvedProv = meta.provider;
          }},
          onDelta: delta => {{
            if (!acc) statusSpan.remove();
            acc += delta;
            bodySpan.textContent = acc;
            log.scrollTop = log.scrollHeight;
          }},
        }});
        cursorSpan.remove();
        if (!acc) {{ statusSpan.remove(); bodySpan.textContent = '(빈 응답)'; }}
        chatMessages.push({{ role: 'assistant', content: acc }});
        const ms = Math.round(performance.now() - t0);
        const meta = document.createElement('div');
        meta.className = 'msg-meta';
        const provBadge = resolvedProv ? `${{model}} → ${{resolvedProv}}` : model;
        meta.innerHTML = `<span>${{provBadge}}</span><span>${{(ms/1000).toFixed(1)}}s</span><span>₩0</span>`;
        aEl.appendChild(meta);
        st.textContent = 'Done (' + (ms/1000).toFixed(1) + 's)';
        refreshAll();
      }} catch (e) {{
        cursorSpan.remove();
        statusSpan.remove();
        if (e && e.name === 'AbortError') {{
          if (acc) chatMessages.push({{ role: 'assistant', content: acc }});
          else bodySpan.textContent = '(스트리밍 중단됨)';
          st.textContent = 'Stopped';
        }} else {{
          bodySpan.textContent = '오류: ' + (e?.message || e);
          st.textContent = 'Error';
        }}
      }} finally {{
        chatAbort = null;
        setChatBusy(false);
      }}
    }}
    chatSendBtn.addEventListener('click', sendChat);
    bindEnterSubmit(document.getElementById('chat-input'), sendChat);

    // Compare Arena (3-way Parallel Live SSE Streaming)
    let cmpAbort = null;
    const cmpSendBtn = document.getElementById('cmp-send');
    const cmpProviders = [
      {{ id: 'skt/adot-all', key: 'adot', label: 'SKT 에이닷올' }},
      {{ id: 'daum/eeumcube', key: 'eeum', label: '다음 이음큐브' }},
      {{ id: 'kakao/talktalk', key: 'talktalk', label: '카카오 톡톡박사' }},
    ];

    function setCmpBusy(busy) {{
      if (busy) {{
        cmpSendBtn.textContent = 'Stop All';
        cmpSendBtn.classList.remove('primary');
        cmpSendBtn.classList.add('danger');
      }} else {{
        cmpSendBtn.textContent = 'Run Parallel Compare';
        cmpSendBtn.classList.remove('danger');
        cmpSendBtn.classList.add('primary');
      }}
    }}

    async function runCompare() {{
      if (cmpAbort) {{
        cmpAbort.abort();
        return;
      }}
      const prompt = document.getElementById('cmp-input').value.trim();
      if (!prompt) return;
      const box = document.getElementById('cmp-out');
      const st = document.getElementById('cmp-status');
      box.innerHTML = '';
      cmpAbort = new AbortController();
      setCmpBusy(true);
      st.textContent = '3사 병렬 스트리밍 중...';

      const cards = cmpProviders.map(p => {{
        const card = document.createElement('div');
        card.className = 'cmp-card';
        card.innerHTML = `<div class="cmp-head"><span class="m-title-wrap"><span class="m-ico ${{p.key}}">${{provIconSvg(p.key, 15)}}</span><strong>${{p.label}}</strong></span><span class="st-pill warn">0.0s</span></div>`;
        const pre = document.createElement('pre');
        pre.className = 'cmp-body';
        const bodySpan = document.createElement('span');
        const statusSpan = document.createElement('span');
        statusSpan.className = 'msg-status';
        statusSpan.textContent = '연결 중...';
        const cursorSpan = document.createElement('span');
        cursorSpan.className = 'stream-cursor';
        pre.appendChild(statusSpan);
        pre.appendChild(bodySpan);
        pre.appendChild(cursorSpan);
        card.appendChild(pre);
        box.appendChild(card);
        return {{ p, pill: card.querySelector('.st-pill'), bodySpan, statusSpan, cursorSpan }};
      }});

      const tasks = cards.map(async c => {{
        const t0 = performance.now();
        const timer = setInterval(() => {{
          c.pill.textContent = ((performance.now() - t0) / 1000).toFixed(1) + 's';
        }}, 120);
        let acc = '';
        try {{
          await streamChatCompletion({{
            model: c.p.id,
            messages: [{{ role: 'user', content: prompt }}],
            signal: cmpAbort.signal,
            onStatus: msg => {{ if (!acc) c.statusSpan.textContent = msg; }},
            onDelta: delta => {{
              if (!acc) c.statusSpan.remove();
              acc += delta;
              c.bodySpan.textContent = acc;
            }},
          }});
          c.pill.className = 'st-pill';
          if (!acc) {{ c.statusSpan.remove(); c.bodySpan.textContent = '(빈 응답)'; }}
        }} catch (e) {{
          c.statusSpan.remove();
          if (e && e.name === 'AbortError') {{
            c.pill.className = 'st-pill dim';
            if (!acc) c.bodySpan.textContent = '(중단됨)';
          }} else {{
            c.pill.className = 'st-pill dim';
            c.bodySpan.textContent = '오류: ' + (e?.message || e);
          }}
        }} finally {{
          clearInterval(timer);
          c.cursorSpan.remove();
          c.pill.textContent = ((performance.now() - t0) / 1000).toFixed(1) + 's';
        }}
      }});

      await Promise.allSettled(tasks);
      st.textContent = cmpAbort && cmpAbort.signal.aborted ? 'Stopped' : '3-Way Compare Done';
      cmpAbort = null;
      setCmpBusy(false);
      refreshAll();
    }}
    cmpSendBtn.addEventListener('click', runCompare);
    bindEnterSubmit(document.getElementById('cmp-input'), runCompare);

    // TTS Studio
    let selVoice = 'mina';
    document.querySelectorAll('.v-card').forEach(btn => {{
      btn.addEventListener('click', () => {{
        selVoice = btn.dataset.voice;
        document.querySelectorAll('.v-card').forEach(b => b.classList.toggle('active', b === btn));
      }});
    }});
    document.getElementById('tts-send').addEventListener('click', async () => {{
      const input = document.getElementById('tts-input').value.trim();
      if (!input) return;
      const speed = parseFloat(document.getElementById('tts-speed').value) || 1.0;
      const meta = document.getElementById('tts-meta');
      const audio = document.getElementById('tts-audio');
      const dl = document.getElementById('tts-dl');
      meta.textContent = '무료 NC 바르코 MP3 생성 중...';
      try {{
        const r = await fetch('/v1/audio/speech', {{ method: 'POST', headers: hdrs(), body: JSON.stringify({{ model: 'tts-1', input, voice: selVoice, speed }}) }});
        if (!r.ok) {{ meta.textContent = '오류 HTTP ' + r.status; return; }}
        const blob = await r.blob();
        const url = URL.createObjectURL(blob);
        audio.src = url; audio.style.display = 'block'; audio.play().catch(() => {{}});
        dl.href = url; dl.style.display = 'inline-flex';
        meta.textContent = `✓ 완료 (${{(blob.size/1024).toFixed(1)}} KB · voice=${{selVoice}} · ₩0)`;
      }} catch (e) {{ meta.textContent = '오류: ' + e; }}
    }});

    // Connect & Auth
    document.getElementById('auth-save').addEventListener('click', async () => {{
      const provider = document.getElementById('auth-prov').value;
      const raw = document.getElementById('auth-raw').value.trim();
      const msg = document.getElementById('auth-msg');
      if (!raw) {{ msg.textContent = 'cURL 또는 쿠키를 입력하세요.'; return; }}
      const r = await fetch('/v1/auth/import-curl', {{ method: 'POST', headers: hdrs(), body: JSON.stringify({{ provider, raw }}) }});
      const d = await r.json();
      msg.textContent = r.ok ? `✓ ${{provider}} 쿠키 저장 완료!` : ('오류: ' + (d.error?.message || r.status));
      refreshAll();
    }});
    document.getElementById('auth-sync').addEventListener('click', async () => {{
      const msg = document.getElementById('auth-msg');
      const r = await fetch('/v1/auth/sync', {{ method: 'POST', headers: hdrs(), body: '{{}}' }});
      const d = await r.json();
      msg.textContent = r.ok ? ('✓ 동기화 완료: ' + JSON.stringify(d.synced || [])) : ('오류: ' + (d.error?.message || r.status));
      refreshAll();
    }});
    document.getElementById('copy-sdk').addEventListener('click', function() {{ copyText(connectSnippets[activeConnectTab], this); }});
  </script>
</body>
</html>
"""
