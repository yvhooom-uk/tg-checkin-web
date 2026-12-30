"""Self-contained styles and controls for the web dashboard."""

BRAND = """<div class="brand"><svg aria-hidden="true" viewBox="0 0 36 36" fill="none">
<path d="M4 16 31 5l-8 26-7-10-12-5Z" fill="#b6ffff" stroke="#c6ffff" stroke-linejoin="round" stroke-width="2"/>
<path d="M16 21 31 5 11 19l1 8 4-6Z" fill="#2287c6"/></svg>Telegram <em>/</em> 群签到</div>"""

def account_button(url, label, icon):
    return f"""<a class="account-button" href="{url}"><svg aria-hidden="true" viewBox="0 0 24 24">
    <path d="{icon}"/></svg>{label}</a>"""


PASSWORD_BUTTON = account_button("/password", "修改后台密码",
    "M7 10V7a5 5 0 0 1 10 0v3 M6 10h12a2 2 0 0 1 2 2v7a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2v-7a2 2 0 0 1 2-2Z M12 14v3")
PUSH_BUTTON = account_button("?alerts", "通知设置",
    "M5 10a7 7 0 0 1 14 0c0 5 2 5 2 7H3c0-2 2-2 2-7Z M10 20a2.5 2.5 0 0 0 4 0")
SORT_BUTTON = account_button("?sort", "账号排序", "M7 20V4L3 8 M7 4l4 4 M17 4v16l4-4 M17 20l-4-4")


STYLE = """
:root{color-scheme:dark;--hi:#78ecff;--muted:#aabad4;--edge:#b5dfff29;--bg:#070d1f;--accent:#63edcd}
*{box-sizing:border-box}
html{background:var(--bg)}
body{margin:0 auto;padding:32px 24px 72px;max-width:1140px;color:#edf5ff;
 font:15px/1.6 system-ui,-apple-system,"PingFang SC",sans-serif;overflow-wrap:anywhere}
body:before,body:after{content:"";position:fixed;inset:0;pointer-events:none;z-index:-1}
body:before{background:radial-gradient(ellipse 65% 65% at 6% 7%,#025e797a,transparent 85%),
 radial-gradient(ellipse 56% 70% at 95% 42%,#5733a36b,transparent 85%),
 radial-gradient(ellipse 55% 54% at 35% 105%,#16479766,transparent),#070d1f}
body:after{background-image:linear-gradient(#a0eeff09 1px,transparent 1px),linear-gradient(90deg,#a0eeff09 1px,transparent 1px);
 background-size:48px 48px;mask-image:linear-gradient(black,transparent 92%)}
.brand,.row,header,footer,.actions,.tools,nav{display:flex;align-items:center;gap:12px}
.brand{font-size:16px;font-weight:650;letter-spacing:.3px}
.brand em{color:#718fb2;font-style:normal}.brand svg{width:36px;height:36px;border-radius:12px;padding:3px;
 background:linear-gradient(145deg,#0aacc47a,#3056ba66);border:1px solid #9df6ff50;box-shadow:0 0 24px #17d9fb26}
h1,h2,p{margin:0}h1{font-size:clamp(25px,4vw,34px);line-height:1.3}h2{font-size:19px;margin:22px 0 14px}
h2:before{content:"";display:inline-block;width:4px;height:16px;margin-right:10px;border-radius:6px;
 background:var(--hi);box-shadow:0 0 14px #53ecff66;vertical-align:-1px}
a,summary{color:var(--hi);text-decoration:none;cursor:pointer}
small,.hint{font-size:13px;color:var(--muted)}small{display:block}
header,footer,nav{justify-content:space-between;flex-wrap:wrap}
nav{margin:12px 0 20px}nav a,.actions a,summary{display:inline-flex;align-items:center;min-height:44px}
article,.editor,.login,dialog,.empty{border-radius:22px;border:1px solid var(--edge);
 background:linear-gradient(125deg,#203653b5,#111a34bd);box-shadow:inset 0 1px #fff1,0 14px 36px #01071430;
 padding:22px;backdrop-filter:blur(22px) saturate(135%);-webkit-backdrop-filter:blur(22px) saturate(135%)}
@supports not ((backdrop-filter:blur(1px)) or (-webkit-backdrop-filter:blur(1px))){
 article,.editor,.login,dialog,.empty{background:#13233e}}
input,textarea,button,.choices a{font:inherit;border:1px solid var(--edge);border-radius:12px;min-height:46px;padding:10px 14px}
input,textarea{display:block;width:100%;background:#050e22a3;margin:7px 0 16px;color:#f4faff;font-size:16px;resize:vertical}
input::placeholder,textarea::placeholder{color:#8499b6;font-size:14px}
button,summary,a{touch-action:manipulation;transition:background-color .15s,border-color .15s,filter .15s}
button{background:#93baff14;cursor:pointer;color:#deecff;font-weight:550}
button:disabled{opacity:.5;cursor:not-allowed}
button.primary,.login button,button[value=save],button[value=on],button[value=add],button[value=note]{
 background:linear-gradient(115deg,#62e9fa,#76b9ff);color:#071a34;border-color:#abfaff66;
 font-weight:700;box-shadow:0 5px 20px #42bfed1a}
button.red{color:#ffadb9;background:#fb658313;border-color:#ff92a52b}
:focus-visible{outline:2px solid var(--hi);outline-offset:3px}
input:focus,textarea:focus{outline:none;border-color:var(--hi);box-shadow:0 0 0 3px #78ecff16}
@media(hover:hover){button:hover,summary:hover,a:hover{filter:brightness(1.2);border-color:#7fdef077}}
button:active,summary:active{filter:brightness(.82)}
[hidden]{display:none!important}
.login{max-width:448px;margin:6vh auto}.login h1{margin:16px 0;font-size:25px}.login img{width:100%;border-radius:16px}
.login p{color:#c3d2ec;margin-bottom:18px}.login button{width:100%;margin:6px 0 12px}
.home{max-width:900px;margin:12px auto}.home header{margin:24px 0 4px}
.home h1{font-size:24px}.home button{font-size:14px;min-height:44px;padding:8px 12px}
#count{font:500 14px system-ui;color:var(--hi);vertical-align:middle}
#accountTools,#accountTools div,.query{display:flex;align-items:center}
#accountTools{gap:10px;margin:18px 0 12px}
.query{position:relative;flex:1;min-width:0}
#accountTools svg{width:19px;height:19px;stroke:currentColor;stroke-width:1.8;fill:none;stroke-linecap:round}
.query svg{position:absolute;left:12px;pointer-events:none;color:var(--muted)}
#query{margin:0;padding:8px 6px 8px 38px;height:46px;min-width:0}
#accountTools div{background:#05112a80;border:1px solid var(--edge);border-radius:12px}
#accountTools button{display:grid;place-items:center;width:44px;background:transparent;border-color:transparent;color:var(--muted)}
#accountTools [aria-pressed=true]{color:var(--hi);background:#57e7ff21;border-color:#78ecff55}
#noMatches{text-align:center;color:var(--muted);padding:24px 0}
#accounts{display:grid;gap:9px;margin-top:12px;align-items:start}
#accounts.grid{grid-template-columns:repeat(auto-fill,minmax(min(100%,210px),1fr));gap:12px}
#accounts .card{border-radius:15px;padding:0;position:relative;min-width:0}
.card a{display:flex;align-items:center;color:inherit;padding:11px 122px 11px 15px;gap:24px}
.card:hover{border-color:#8cebff5e}
.card .row{flex:1;min-width:0;gap:10px}.card .id{flex:1;min-width:0}
.card strong,.card small{display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.card strong{font-size:16px}.card small{font-size:12px}
.card i{display:grid;place-items:center;width:36px;height:36px;border-radius:12px;
 background:linear-gradient(145deg,#107e987a,#2161c661);border:1px solid #7aeaff47;color:#a5f6ff;font:600 17px system-ui}
.card:nth-child(even) i{background:linear-gradient(145deg,#7850cc91,#434da475);color:#e1ccff;border-color:#aba8ff77}
.online,.waiting{display:inline-flex;align-items:center;gap:6px;font-size:12px;
 padding:3px 8px;color:var(--accent);background:#27e4b616;border-radius:20px}
.online:before,.waiting:before{content:"";height:6px;width:6px;background:currentColor;border-radius:50%;box-shadow:0 0 9px currentColor}
.waiting{color:#ffc889;background:#efae5018}
.card footer{font-size:13px;gap:24px}.card b{color:var(--hi)}
.card summary{position:absolute;right:8px;top:11px;padding:0 8px;font-size:13px;color:#bfcee6}
.card form{padding:12px 15px;border-top:1px solid var(--edge);font-size:13px}
.grid .card a{display:block;padding:12px 14px 0}

@media(max-width:720px){
 .card a{display:block;padding:10px 12px 0}
 .card footer{margin-top:2px;padding-right:90px;min-height:46px;gap:4px}
 .card summary{top:57px;right:4px}
 .card footer small{font-size:11px}
}
#accounts.grid footer{margin:6px 0 0;border-bottom:1px solid var(--edge);padding:0;min-height:38px;gap:4px}
.grid .card summary{position:static;width:100%;justify-content:center}
.grid .row{display:grid;grid-template-columns:36px minmax(0,1fr);gap:6px}
.grid .id{grid-row:2;grid-column:1/-1}
.grid .online,.grid .waiting{justify-self:end;padding:3px 6px;font-size:11px}
@media(max-width:620px){
 #accounts.grid{grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}
 .grid .card a{padding:10px 9px 0}
 #accounts.grid footer{display:block;padding:4px 0 7px;margin:0}
 .grid .card form{padding:8px}
}
@media(max-width:360px){#query::placeholder{font-size:12px}.card footer{font-size:12px}}
.dashboard header{margin:0 0 20px}.dashboard header small{margin-right:auto}
.dashboard main{display:grid;grid-template-columns:minmax(340px,39%) 1fr;gap:24px}
section{min-width:0}.tools,.actions{flex-wrap:wrap;gap:10px}.tools input{flex:1 1 270px;min-width:0;margin:0}
.categories{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin-top:14px;align-items:start}
.choices button,.choices a,.category summary{display:flex;align-items:center;width:100%;text-align:left;overflow-wrap:anywhere;
 gap:12px;min-height:56px;margin:8px 0;background:#609ee813;color:#d9efff}
.category summary{border-radius:13px;border:1px solid var(--edge);padding:12px 16px;margin:0;font-weight:600}
summary::-webkit-details-marker{display:none}
.category summary span{margin-right:auto;border-radius:9px;background:#4adfff16;color:var(--hi);padding:1px 9px}
summary:after{content:"";width:8px;height:8px;border:solid currentColor;border-width:0 2px 2px 0;
 transform:translateY(-2px) rotate(45deg);margin:0 4px 0 10px}
details[open]>summary:after{transform:translateY(2px) rotate(225deg)}
.category[open] summary{border-color:#58e1f477;background:#00d6fa10}.category small{padding:12px}
#chosen{color:var(--accent)}#hits{margin:8px 0 16px}#find{width:100%;color:var(--hi)}
.dashboard p{white-space:pre-wrap;background:#03112a61;padding:14px;border-radius:12px;margin:14px 0}
.task{margin-bottom:16px}.task .row{justify-content:space-between}.task b{font-size:18px}
.task strong,#timeDisplay{font:600 24px ui-monospace,monospace;letter-spacing:1px;color:var(--hi)}
.task .state{display:flex;align-items:center;gap:10px;margin:12px 0}.state span{flex-shrink:0}
.task .actions{padding-top:12px;border-top:1px solid var(--edge)}
.task .actions a:nth-of-type(2){margin-right:auto}
.editor .actions{margin:18px 0 12px}.editor button[value=save]{flex:1}
@media(max-width:820px){.dashboard main{display:block}.categories{grid-template-columns:1fr}.tools button{flex:auto}
 body{padding:18px 14px 52px}.home{margin-top:12px}article,.editor,.login{padding:17px}
 .task .actions{gap:8px}.task .actions button{padding:9px 11px}.dashboard header{gap:8px}
 .dashboard header small{order:3;width:100%}.task strong{font-size:22px}}
.login p a{text-decoration:underline;text-underline-offset:4px}
:is(a.account-button,nav a,.dashboard header a,.actions a,.login>a,.task summary,.card summary,.card footer b){display:inline-flex;align-items:center;justify-content:center;gap:7px;min-height:44px;
 padding:8px 13px;border:1px solid #76dcff70;border-radius:12px;background:#4bc4ff15;
 box-shadow:inset 0 1px #fff1;color:#a0efff;font-size:14px;font-weight:600;white-space:nowrap}
.account-button svg{width:17px;height:17px;fill:none;stroke:currentColor;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round}
@media(hover:hover){:is(a.account-button,nav a,.dashboard header a,.actions a,.login>a,.task summary,.card summary,.card a):hover{background:#4bc4ff29;border-color:var(--hi)}}
a:active{filter:brightness(.8)}
.task summary{margin-top:10px}
.task summary:after,.card summary:after{margin-left:2px}
.login>a{width:100%}
.card footer b,.card details summary{font-size:13px;padding:6px 9px;gap:5px}
.card a{padding-right:124px}
.card summary{right:12px}
.grid .card summary{margin:6px 10px 10px;width:calc(100% - 20px)}
#accounts.grid footer{padding:4px 0 0;border:0;flex-wrap:wrap}
#accounts.grid footer b{width:100%}
@media(max-width:720px){
 .card a{padding:10px 10px 9px}
 .card footer{padding-right:102px;margin-top:8px}
 .card footer b,.card details summary{padding:5px 7px;font-size:12px}
 .card summary{top:63px;right:10px}
 .task .actions{display:grid;grid-template-columns:1fr 1.45fr 1fr 1fr;gap:6px}
 .task .actions a:nth-of-type(2){margin:0}
 .task .actions :is(a,button){margin:0;font-size:14px;min-height:44px;padding:6px 1px}
 .prefs nav .brand{font-size:13px;gap:5px}
 .prefs nav .brand svg{height:29px;width:29px}
}
@media(max-width:370px){
 .task .actions{grid-template-columns:1fr 1fr}
 .card:not(.grid .card) footer{display:grid;grid-template-columns:1fr 1fr;padding-right:0}
 .card:not(.grid .card) footer small{grid-column:1/-1}
 .card:not(.grid .card) summary{top:84px;width:calc(50% - 12px)}
 .dashboard header .brand{gap:5px;font-size:13px}
}
@media(max-width:620px){
 .home .actions{width:100%;display:grid;grid-auto-flow:column;grid-auto-columns:1fr;gap:7px}
 .home .actions button{width:100%;padding:8px 2px;white-space:nowrap}
 .home .account-button{padding:8px 6px;gap:4px}
 .home>.row{gap:6px}.home .brand{gap:6px;font-size:14px}
 .home header{margin-bottom:10px}
}
@media(max-width:360px){.home .account-button svg{display:none}.home .brand svg{width:28px;height:28px}}
@media(prefers-reduced-motion:reduce){*{transition:none}}
"""

CLOCK_STYLE = """
#timeOpen{display:flex;align-items:center;width:100%;gap:12px;padding:13px 16px;margin-top:7px;background:#06132b80}
#timeOpen svg{width:23px;color:var(--hi)}#timeOpen small{margin-left:auto}
dialog{width:min(390px,94vw);color:inherit;background:linear-gradient(145deg,#1a3952ed,#151831f5);
 max-height:94dvh;box-shadow:0 26px 90px #03091db3,inset 0 1px #c3fdff29}
dialog::backdrop{background:#0308179e;-webkit-backdrop-filter:blur(7px);backdrop-filter:blur(7px)}
dialog h2{margin:0}dialog .dial{display:grid;grid-template-columns:1fr 24px 1fr;align-items:center;text-align:center;
 margin:20px auto 14px;max-width:274px}
.dial button,.dial input{width:100%;min-width:0}.dial button{color:#98eafc;background:#4bc4ff12;border-color:#76dcff59;
 display:grid;place-items:center;padding:0;margin:4px 0}
.dial button:after{content:"";width:12px;height:12px;border:solid currentColor;border-width:0 2px 2px 0;transform:rotate(45deg)}
.dial button:first-child:after{transform:rotate(225deg)}
.dial button:is(:hover,:active){background:#93cfff14}
.dial input{padding:12px 0;margin:0;text-align:center;color:#b0f6ff;
 background:#03132ba1;font:600 46px/1.2 ui-monospace,monospace;border-radius:16px;letter-spacing:2px}
.dial b{color:var(--hi);font-size:32px}.presets{display:grid;grid-template-columns:repeat(3,1fr);gap:8px;margin:8px 0 20px}
.presets button{font-variant-numeric:tabular-nums;padding:8px 0}.presets button[aria-pressed=true]{color:var(--hi);background:#39def51a;border-color:#68ddef88}
dialog footer button{flex:1}body:has(dialog[open]){overflow:hidden}
"""


def clock_dialog(zone):
    def dial(field, label):
        return f"""<div>
        <button type=button aria-label="增加{label}" data-step="1"></button>
        <input id="{field}" aria-label="{label}" inputmode=numeric autocomplete=off required
          maxlength=2 pattern="[0-9]{{1,2}}" placeholder="00">
        <button type=button aria-label="减少{label}" data-step="-1"></button></div>"""
    presets = ''.join(f'<button type=button>{v}</button>' for v in
                      ('00:00','08:00','09:00','12:00','18:00','22:00'))
    return f"""<dialog id="clock" aria-labelledby="clockTitle"><form method=dialog>
        <h2 id=clockTitle>每日签到时间</h2><small>24 小时制 · {zone}</small>
        <div class=dial>{dial('hours','小时')}<b>:</b>{dial('minutes','分钟')}</div>
        <small>常用时间</small><div class=presets>{presets}</div>
        <footer><button type=button id=cancelTime>取消</button>
        <button type=submit class=primary>确定</button></footer></form></dialog>"""


CLOCK_JS = """
const clock = el('clock'), openClock = el('timeOpen'), due = el('due');
if (typeof clock.showModal === 'function') {
  const h = el('hours'), m = el('minutes'), presets = clock.querySelectorAll('.presets button');
  const pad = n => String(n).padStart(2, '0');
  const value = () => pad(h.value) + ':' + pad(m.value);
  const highlight = () => presets.forEach(b => b.setAttribute('aria-pressed',
    Boolean(h.value && m.value && b.textContent === value())));
  function setTime(t) {
    [h.value, m.value] = t.split(':');
    h.setCustomValidity('');
    m.setCustomValidity('');
    highlight();
  }
  due.type = 'hidden';
  openClock.hidden = false;
  openClock.onclick = () => {
    setTime(due.value);
    clock.showModal();
  };
  for (const field of [h,m]) {
    const max = field === h ? 23 : 59;
    function validate() {
      field.setCustomValidity(Number(field.value) > max ? '请输入 0 到 ' + max + ' 的数字' : '');
      highlight();
    }
    function step(n) {
      const limit = max + 1;
      field.value = pad(((Number(field.value)||0) + n + limit) % limit);
      validate();
    }
    field.oninput = validate;
    field.onfocus = () => field.select();
    field.onblur = () => { if (field.value) field.value = pad(field.value); };
    field.onkeydown = e => {
      if (['ArrowUp','ArrowDown'].includes(e.key)) {
        e.preventDefault();
        step(e.key === 'ArrowUp' ? 1 : -1);
      }
    };
    for (const b of field.parentElement.querySelectorAll('button')) b.onclick = () => step(Number(b.dataset.step));
  }
  presets.forEach(b => b.onclick = () => setTime(b.textContent));
  el('cancelTime').onclick = () => clock.close();
  clock.querySelector('form').onsubmit = e => {
    e.preventDefault();
    due.value = value();
    el('timeDisplay').textContent = due.value;
    clock.close();
  };
}
"""

ACCOUNT_TOOLS = """
<div id="accountTools" hidden>
<label class="query"><svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="10" cy="10" r="7"/><path d="m15 15 6 6"/></svg>
<input type="search" id="query" placeholder="搜索昵称、备注或 ID" aria-label="搜索昵称、备注或 ID"></label>
<div role="group" aria-label="账号视图">
<button data-mode="list" aria-label="列表视图" title="列表视图" aria-pressed="true">
<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 5h1m4 0h13M3 12h1m4 0h13M3 19h1m4 0h13"/></svg></button>
<button data-mode="grid" aria-label="网格视图" title="网格视图" aria-pressed="false">
<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="3" width="7" height="7" rx="1.5"/>
<rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/>
<rect x="14" y="14" width="7" height="7" rx="1.5"/></svg></button>
</div></div>
<p role="status" id="noMatches" hidden>没有匹配的账号，请换个关键词。</p>
"""

ACCOUNT_JS = """
const accounts = document.querySelector('#accounts');
const query = document.querySelector('#query');
const buttons = document.querySelectorAll('[data-mode]');
function selectMode(mode) {
  accounts.classList.toggle('grid', mode === 'grid');
  buttons.forEach(b => b.setAttribute('aria-pressed', String(mode === b.dataset.mode)));
}
buttons.forEach(b => b.onclick = () => {
  selectMode(b.dataset.mode);
  try { localStorage.setItem('accountView', b.dataset.mode); } catch {}
});
try { if (localStorage.getItem('accountView') === 'grid') selectMode('grid'); } catch {}
const normalize = text => text.normalize('NFKC').toLowerCase().trim();
const entries = [...accounts.querySelectorAll('.card')].map(card =>
  [card, normalize(card.querySelector('.id').textContent)]);
function filterAccounts() {
  const term = normalize(query.value);
  let count = 0;
  for (const [card, name] of entries) {
    card.hidden = !name.includes(term);
    if (!card.hidden) count++;
  }
  document.querySelector('#noMatches').hidden = count !== 0;
  document.querySelector('#count').textContent = term ? count + ' / ' + entries.length : entries.length;
}
if (entries.length) {
  document.querySelector('#accountTools').hidden = false;
  query.oninput = filterAccounts;
  window.addEventListener('pageshow', filterAccounts);
  filterAccounts();
}
"""
