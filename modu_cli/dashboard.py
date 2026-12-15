"""Zero-dependency embedded dark-glass local Web Dashboard for ModooRouter (:8790)."""

from __future__ import annotations

from . import __version__


def render_dashboard_html(api_key_required: bool = False) -> str:
    auth_hint = (
        "이 서버는 API 키 인증이 활성화되어 있습니다. 우측 상단에 API 키를 입력해 주세요."
        if api_key_required
        else "로컬 전용 무인증 모드 (OpenAI SDK에서 api_key='modu' 등 아무 값이나 사용 가능)"
    )
    return f"""<!doctype html>
<html lang="ko">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>ModooRouter Dashboard — 모두라우터 v{__version__}</title>
  <style>
    :root {{
      --bg: #060911; --surface: rgba(255,255,255,0.036); --surface-2: rgba(255,255,255,0.06);
      --border: rgba(255,255,255,0.1); --text: #f3f6fc; --dim: #9aa7bd; --muted: #68758d;
      --mono: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
      --sans: "Pretendard", -apple-system, BlinkMacSystemFont, "Apple SD Gothic Neo", "Segoe UI", sans-serif;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0; font-family: var(--sans); background: var(--bg); color: var(--text);
      line-height: 1.6; word-break: keep-all;
      background-image:
        radial-gradient(50rem 30rem at 12% -5%, rgba(59,130,246,0.18), transparent 60%),
        radial-gradient(45rem 28rem at 88% 0%, rgba(255,91,119,0.15), transparent 60%);
      min-height: 100vh;
    }}
    .wrap {{ width: min(1140px, calc(100% - 36px)); margin: 0 auto; padding: 22px 0 60px; }}
    .top {{
      display: flex; align-items: center; justify-content: space-between; gap: 16px; flex-wrap: wrap;
      padding: 14px 20px; border-radius: 18px; background: rgba(12,17,30,0.86);
      border: 1px solid var(--border); backdrop-filter: blur(16px); margin-bottom: 20px;
    }}
    .brand {{ display: flex; align-items: center; gap: 12px; font-weight: 800; font-size: 1.08rem; }}
    .mark {{
      width: 36px; height: 36px; border-radius: 10px; display: grid; place-items: center;
      background: linear-gradient(135deg, #3b82f6, #a855f7 55%, #ff5b77);
      font-family: var(--mono); font-size: 0.9rem; color: #fff;
    }}
    .badge {{
      display: inline-flex; align-items: center; gap: 6px; padding: 4px 10px; border-radius: 999px;
      font-size: 0.78rem; font-weight: 700; background: rgba(52,211,153,0.14); color: #6ee7b7;
      border: 1px solid rgba(52,211,153,0.3);
    }}
    .dot {{ width: 7px; height: 7px; border-radius: 50%; background: #34d399; box-shadow: 0 0 10px #34d399; }}
    .top-right {{ display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }}
    .key-in {{
      height: 36px; padding: 0 12px; border-radius: 10px; border: 1px solid var(--border);
      background: rgba(5,8,15,0.85); color: var(--text); font-family: var(--mono); font-size: 0.82rem; width: 210px;
    }}
    .btn {{
      height: 36px; padding: 0 14px; border-radius: 10px; border: 1px solid var(--border);
      background: var(--surface-2); color: var(--text); font-weight: 650; font-size: 0.84rem; cursor: pointer;
    }}
    .btn:hover {{ border-color: rgba(255,255,255,0.28); }}
    .btn.primary {{
      background: linear-gradient(135deg, #3b82f6, #7c3aed); border-color: rgba(255,255,255,0.2); color: #fff;
    }}
    .grid-3 {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 14px; margin-bottom: 20px; }}
    .card {{
      padding: 18px 20px; border-radius: 16px; background: var(--surface); border: 1px solid var(--border);
    }}
    .p-head {{ display: flex; align-items: center; justify-content: space-between; margin-bottom: 10px; }}
    .p-name {{ font-weight: 800; font-size: 1rem; }}
    .pill {{
      padding: 2px 9px; border-radius: 999px; font-size: 0.74rem; font-weight: 700;
      background: rgba(96,165,250,0.16); color: #93c5fd;
    }}
    .pill.ok {{ background: rgba(52,211,153,0.16); color: #6ee7b7; }}
    .pill.warn {{ background: rgba(250,204,21,0.16); color: #fde047; }}
    .metrics {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; margin-top: 10px; }}
    .m-box {{
      padding: 8px 10px; border-radius: 10px; background: rgba(5,8,16,0.7); border: 1px solid rgba(255,255,255,0.06);
    }}
    .m-box span {{ display: block; font-size: 0.7rem; color: var(--muted); }}
    .m-box strong {{ font-family: var(--mono); font-size: 0.92rem; }}
    .panel {{
      border-radius: 20px; background: rgba(11,15,26,0.88); border: 1px solid var(--border); overflow: hidden;
    }}
    .tabs {{
      display: flex; gap: 6px; padding: 12px 16px; border-bottom: 1px solid var(--border);
      background: rgba(255,255,255,0.025); flex-wrap: wrap;
    }}
    .tab {{
      padding: 8px 14px; border-radius: 10px; border: 1px solid transparent; background: transparent;
      color: var(--dim); font-weight: 700; font-size: 0.86rem; cursor: pointer;
    }}
    .tab.active {{ background: rgba(99,102,241,0.22); border-color: rgba(129,140,248,0.45); color: #fff; }}
    .pane {{ display: none; padding: 22px; }}
    .pane.active {{ display: block; }}
    .row {{ display: flex; gap: 10px; flex-wrap: wrap; margin-bottom: 12px; align-items: center; }}
    select, textarea, input[type="text"] {{
      border-radius: 12px; border: 1px solid var(--border); background: rgba(5,8,16,0.85);
      color: var(--text); font-family: var(--sans); font-size: 0.9rem; padding: 10px 12px;
    }}
    textarea {{ width: 100%; min-height: 92px; resize: vertical; }}
    .out {{
      margin-top: 14px; padding: 16px 18px; border-radius: 14px; background: rgba(4,6,12,0.9);
      border: 1px solid rgba(255,255,255,0.08); white-space: pre-wrap; font-size: 0.92rem; min-height: 90px;
    }}
    .meta {{ margin-top: 8px; font-family: var(--mono); font-size: 0.78rem; color: var(--dim); }}
    .cmp-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 12px; margin-top: 14px; }}
    .cmp-card {{
      padding: 16px; border-radius: 14px; background: rgba(4,6,12,0.9); border: 1px solid rgba(255,255,255,0.08);
    }}
    .cmp-card h4 {{ margin: 0 0 8px; font-size: 0.92rem; color: #93c5fd; }}
    .cmp-card pre {{ margin: 0; white-space: pre-wrap; font-family: var(--sans); font-size: 0.88rem; color: #dce7fa; }}
    pre.code {{
      margin: 8px 0 0; padding: 14px; border-radius: 12px; background: rgba(4,6,12,0.92);
      border: 1px solid rgba(255,255,255,0.08); font-family: var(--mono); font-size: 0.8rem; overflow-x: auto;
    }}
    .hint {{ font-size: 0.82rem; color: var(--dim); margin-bottom: 14px; }}
    @media (max-width: 820px) {{ .grid-3 {{ grid-template-columns: 1fr; }} }}
  </style>
</head>
<body>
  <div class="wrap">
    <div class="top">
      <div class="brand">
        <span class="mark">&gt;_</span>
        <div>
          <div>ModooRouter <span style="font-weight:500;color:var(--dim);font-size:0.86rem;">모두라우터 v{__version__}</span></div>
          <div style="font-size:0.76rem;color:var(--muted);font-family:var(--mono);" id="ep-url"></div>
        </div>
      </div>
      <div class="top-right">
        <span class="badge"><span class="dot"></span>Gateway Online</span>
        <input class="key-in" id="api-key" type="password" placeholder="API Key (선택 / sk-modu-...)" />
        <button class="btn" id="refresh-btn" type="button">새로고침</button>
      </div>
    </div>

    <div class="hint">{auth_hint}</div>

    <div class="grid-3" id="provider-cards">
      <div class="card"><div class="p-head"><span class="p-name">SKT 에이닷올</span><span class="pill" id="st-adot">확인 중</span></div><div class="metrics" id="mt-adot"></div></div>
      <div class="card"><div class="p-head"><span class="p-name">다음 이음큐브</span><span class="pill" id="st-eeum">확인 중</span></div><div class="metrics" id="mt-eeum"></div></div>
      <div class="card"><div class="p-head"><span class="p-name">카카오 톡톡박사</span><span class="pill" id="st-toktok">확인 중</span></div><div class="metrics" id="mt-toktok"></div></div>
    </div>

    <div class="panel">
      <div class="tabs">
        <button class="tab active" type="button" data-tab="chat">채팅 플레이그라운드</button>
        <button class="tab" type="button" data-tab="compare">3사 병렬 비교</button>
        <button class="tab" type="button" data-tab="tts">무료 한국어 TTS</button>
        <button class="tab" type="button" data-tab="connect">연결 · 쿠키 인증</button>
      </div>

      <div class="pane active" data-pane="chat">
        <div class="row">
          <select id="chat-model">
            <option value="modu/auto">modu/auto (자동 폴백)</option>
            <option value="modu/auto:fast">modu/auto:fast (저지연)</option>
            <option value="modu/auto:deep">modu/auto:deep (깊은 조사)</option>
            <option value="modu/auto:race">modu/auto:race (병렬 최속)</option>
            <option value="skt/adot-all">skt/adot-all (SKT 에이닷올)</option>
            <option value="daum/eeumcube">daum/eeumcube (다음 이음큐브)</option>
            <option value="daum/eeumcube:quality">daum/eeumcube:quality (깊은 조사)</option>
            <option value="kakao/toktok">kakao/toktok (카카오 톡톡박사)</option>
          </select>
          <button class="btn primary" id="chat-send" type="button">질문 전송</button>
        </div>
        <textarea id="chat-input" placeholder="질문을 입력하세요... (예: 한국 모두의 AI 3사 특징을 3줄로 요약해줘)"></textarea>
        <div class="out" id="chat-out">여기에 응답이 표시됩니다.</div>
        <div class="meta" id="chat-meta"></div>
      </div>

      <div class="pane" data-pane="compare">
        <div class="row">
          <button class="btn primary" id="cmp-send" type="button">동시 비교 실행</button>
        </div>
        <textarea id="cmp-input" placeholder="3사에 동시에 물어볼 질문을 입력하세요..."></textarea>
        <div class="cmp-grid" id="cmp-out"></div>
      </div>

      <div class="pane" data-pane="tts">
        <div class="row">
          <select id="tts-voice">
            <option value="mina">mina — 미나 (여성, 부드러운)</option>
            <option value="marceline">marceline — 마르셀린 (여성, 차분한)</option>
            <option value="leila">leila — 레일라 (여성, 중년)</option>
            <option value="lucas">lucas — 루카스 (남성, 청년)</option>
            <option value="mathias">mathias — 마티아스 (남성, 중년)</option>
          </select>
          <input type="text" id="tts-speed" value="1.0" style="width:84px" aria-label="속도" />
          <button class="btn primary" id="tts-send" type="button">무료 MP3 생성</button>
        </div>
        <textarea id="tts-input" placeholder="음성으로 합성할 한국어 문장을 입력하세요...">안녕하세요, 모두라우터 무료 한국어 음성 합성 스튜디오입니다.</textarea>
        <div style="margin-top:14px;">
          <audio id="tts-audio" controls style="width:100%;display:none;"></audio>
          <div class="meta" id="tts-meta"></div>
        </div>
      </div>

      <div class="pane" data-pane="connect">
        <div class="row">
          <select id="auth-prov">
            <option value="adot">SKT 에이닷올 (adot)</option>
            <option value="eeum">다음 이음큐브 (eeum)</option>
            <option value="toktok">카카오 톡톡박사 (toktok)</option>
          </select>
          <button class="btn primary" id="auth-save" type="button">cURL / 쿠키 저장</button>
          <button class="btn" id="auth-sync" type="button">단독 CLI 쿠키 동기화</button>
        </div>
        <textarea id="auth-raw" placeholder="브라우저 개발자도구 Network 탭에서 Copy as cURL 한 내용을 그대로 붙여넣으세요..."></textarea>
        <div class="meta" id="auth-msg"></div>

        <h4 style="margin:22px 0 6px;">OpenAI Python SDK 연결 스니펫</h4>
        <pre class="code" id="sdk-snippet"></pre>
      </div>
    </div>
  </div>

  <script>
    const origin = window.location.origin;
    document.getElementById('ep-url').textContent = origin + '/v1';
    document.getElementById('sdk-snippet').textContent =
`from openai import OpenAI

client = OpenAI(base_url="${{origin}}/v1", api_key="modu")
resp = client.chat.completions.create(
    model="modu/auto",
    extra_body={{"models": ["daum/eeumcube:quality", "skt/adot-all"]}},
    messages=[{{"role": "user", "content": "안녕하세요!"}}],
)
print(resp.choices[0].message.content)`;

    function hdrs() {{
      const h = {{ 'Content-Type': 'application/json' }};
      const k = document.getElementById('api-key').value.trim();
      if (k) h['Authorization'] = 'Bearer ' + k;
      return h;
    }}

    document.querySelectorAll('.tab').forEach(btn => {{
      btn.addEventListener('click', () => {{
        const k = btn.dataset.tab;
        document.querySelectorAll('.tab').forEach(b => b.classList.toggle('active', b === btn));
        document.querySelectorAll('.pane').forEach(p => p.classList.toggle('active', p.dataset.pane === k));
      }});
    }});

    async function loadHealth() {{
      try {{
        const r = await fetch('/v1/health');
        const d = await r.json();
        const provs = d.providers || {{}};
        for (const p of ['adot', 'eeum', 'toktok']) {{
          const s = provs[p] || {{}};
          const pill = document.getElementById('st-' + p);
          if (s.cooldown_remaining_sec > 0) {{
            pill.textContent = '쿨다운 ' + s.cooldown_remaining_sec + 's';
            pill.className = 'pill warn';
          }} else {{
            pill.textContent = '준비됨';
            pill.className = 'pill ok';
          }}
          document.getElementById('mt-' + p).innerHTML =
            `<div class="m-box"><span>요청</span><strong>${{s.requests || 0}}</strong></div>` +
            `<div class="m-box"><span>성공</span><strong>${{s.successes || 0}}</strong></div>` +
            `<div class="m-box"><span>평균지연</span><strong>${{s.avg_latency_ms || 0}}ms</strong></div>`;
        }}
      }} catch (e) {{}}
    }}
    loadHealth();
    setInterval(loadHealth, 5000);
    document.getElementById('refresh-btn').addEventListener('click', loadHealth);

    document.getElementById('chat-send').addEventListener('click', async () => {{
      const prompt = document.getElementById('chat-input').value.trim();
      if (!prompt) return;
      const model = document.getElementById('chat-model').value;
      const out = document.getElementById('chat-out');
      const meta = document.getElementById('chat-meta');
      out.textContent = '응답 생성 중...';
      meta.textContent = '';
      try {{
        const r = await fetch('/v1/chat/completions', {{
          method: 'POST', headers: hdrs(),
          body: JSON.stringify({{ model, messages: [{{ role: 'user', content: prompt }}] }}),
        }});
        const d = await r.json();
        if (!r.ok) {{ out.textContent = '오류: ' + (d.error?.message || r.status); return; }}
        out.textContent = d.choices?.[0]?.message?.content || '';
        meta.textContent = `provider=${{r.headers.get('X-Modu-Provider') || d.provider}} · latency=${{r.headers.get('X-Modu-Latency-Ms') || '-'}}ms · fallback=${{r.headers.get('X-Modu-Fallback-Used') || 'false'}}`;
        loadHealth();
      }} catch (e) {{ out.textContent = '네트워크 오류: ' + e; }}
    }});

    document.getElementById('cmp-send').addEventListener('click', async () => {{
      const prompt = document.getElementById('cmp-input').value.trim();
      if (!prompt) return;
      const box = document.getElementById('cmp-out');
      box.innerHTML = '<div class="meta">병렬 비교 요청 중...</div>';
      try {{
        const r = await fetch('/v1/compare', {{
          method: 'POST', headers: hdrs(), body: JSON.stringify({{ prompt }}),
        }});
        const d = await r.json();
        box.innerHTML = (d.results || []).map(it =>
          `<div class="cmp-card"><h4>${{it.provider.toUpperCase()}} (${{(it.latency_ms/1000).toFixed(1)}}s)</h4><pre>${{(it.text || it.error || '').replace(/</g,'&lt;')}}</pre></div>`
        ).join('');
        loadHealth();
      }} catch (e) {{ box.innerHTML = '<div class="meta">오류: ' + e + '</div>'; }}
    }});

    document.getElementById('tts-send').addEventListener('click', async () => {{
      const input = document.getElementById('tts-input').value.trim();
      if (!input) return;
      const voice = document.getElementById('tts-voice').value;
      const speed = parseFloat(document.getElementById('tts-speed').value) || 1.0;
      const meta = document.getElementById('tts-meta');
      const audio = document.getElementById('tts-audio');
      meta.textContent = '한국어 MP3 생성 중...';
      try {{
        const r = await fetch('/v1/audio/speech', {{
          method: 'POST', headers: hdrs(), body: JSON.stringify({{ model: 'tts-1', input, voice, speed }}),
        }});
        if (!r.ok) {{ meta.textContent = '오류 HTTP ' + r.status; return; }}
        const blob = await r.blob();
        audio.src = URL.createObjectURL(blob);
        audio.style.display = 'block';
        audio.play().catch(() => {{}});
        meta.textContent = `생성 완료 (${{(blob.size / 1024).toFixed(1)}} KB · voice=${{voice}})`;
      }} catch (e) {{ meta.textContent = '오류: ' + e; }}
    }});

    document.getElementById('auth-save').addEventListener('click', async () => {{
      const provider = document.getElementById('auth-prov').value;
      const raw = document.getElementById('auth-raw').value.trim();
      const msg = document.getElementById('auth-msg');
      if (!raw) {{ msg.textContent = 'cURL 또는 쿠키 문자열을 입력하세요.'; return; }}
      const r = await fetch('/v1/auth/import-curl', {{
        method: 'POST', headers: hdrs(), body: JSON.stringify({{ provider, raw }}),
      }});
      const d = await r.json();
      msg.textContent = r.ok ? `✓ ${{provider}} 쿠키 저장 완료!` : ('오류: ' + (d.error?.message || r.status));
      loadHealth();
    }});

    document.getElementById('auth-sync').addEventListener('click', async () => {{
      const msg = document.getElementById('auth-msg');
      const r = await fetch('/v1/auth/sync', {{ method: 'POST', headers: hdrs(), body: '{{}}' }});
      const d = await r.json();
      msg.textContent = r.ok ? ('✓ 동기화 완료: ' + JSON.stringify(d.synced || [])) : ('오류: ' + (d.error?.message || r.status));
      loadHealth();
    }});
  </script>
</body>
</html>
"""
