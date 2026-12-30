from theme import account_button, PASSWORD_BUTTON, PUSH_BUTTON, SORT_BUTTON, ACCOUNT_JS, ACCOUNT_TOOLS, BRAND, STYLE
from html import escape
import os
import tempfile
from contextlib import suppress
import asyncio
import base64
import io
import re
import secrets
import sqlite3
import tomllib
import webbrowser
from datetime import time
from zoneinfo import ZoneInfo

import qrcode
from aiohttp import web
from telethon import TelegramClient, errors
from alerts import Alerts
from panel import cooldown, defer_account, handler_for, install, schedule

TRANSIENT = (OSError, errors.ServerError, errors.TimedOutError)


class Portal:
    def __init__(self):
        self.path = "/" + secrets.token_urlsafe(24)
        self.slot, self.uid, self.manager = 1, None, None
        self.panel = None
        self.recovering = False
        self.retry_delay = 15
        self.answer = None
        self.page("正在初始化…")

    def page(self, content, interactive=False):
        refresh = '' if interactive else '<meta http-equiv=refresh content=3>'
        self.html = f"""<!doctype html><html lang=zh-CN><meta charset=utf-8>{refresh}
        <meta name=viewport content="width=device-width,initial-scale=1">
        <title>Telegram 群签到</title><style>{STYLE}</style><main class=login>{BRAND}<!--accounts-->{content}</main></html>"""

    async def prompt(self, content):
        token = secrets.token_hex(16)
        self.answer = (token, asyncio.get_running_loop().create_future())
        self.page(f'<form method=post><input type=hidden name=token value="{token}">{content}</form>', True)
        return await self.answer[1]

    async def handle(self, request):
        if request.method == "POST" and request.headers.get("Origin") != request.get("expected_origin", "http://" + request.host):
            raise web.HTTPForbidden()
        if self.panel:
            return await self.panel(request)
        if request.method == "POST":
            data = await request.post()
            if self.answer and self.answer[0] == data.get("token"):
                self.answer[1].set_result(data)
                self.answer = None
                self.page("<h1>正在连接 Telegram…</h1>")
            raise web.HTTPSeeOther(self.path)
        return web.Response(text=self.html, content_type="text/html", headers={
            "Cache-Control":"no-store", "Referrer-Policy":"same-origin",
            "Content-Security-Policy":"default-src 'none'; img-src data:; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'"})

    async def configure(self):
        warning = ""
        while True:
            data = await self.prompt(f"""<h1>连接你的账号</h1>{warning}
            <p>在 <a href="https://my.telegram.org/apps" rel="noreferrer">Telegram 官方网站 ↗</a> 获取应用信息。</p>
            <label>API ID<input name=api_id inputmode=numeric required></label>
            <label>API Hash<input type=password name=api_hash autocomplete=off required></label>
            <button>继续登录</button><small>成功登录后保存在运行程序的设备上。请使用目标账号扫码。</small>""")
            aid = data.get("api_id","").strip()
            key = data.get("api_hash","").strip()
            if re.fullmatch("[0-9]{1,10}", aid) and 0 < int(aid) < 2**31 and re.fullmatch("[a-fA-F0-9]{32}", key):
                return int(aid), key
            warning = "<p>请填写数字 ID 和 32 位十六进制 Hash。</p>"

    async def scan(self, client):
        qr = await client.qr_login()
        while True:
            buf = io.BytesIO()
            qrcode.make(qr.url).save(buf, format="PNG")
            png = base64.b64encode(buf.getvalue()).decode()
            self.page(f"""<h1>扫码登录</h1><p>打开手机 Telegram → 设置 → 设备 → 连接桌面设备</p>
            <img alt="登录二维码" src="data:image/png;base64,{png}"><small>二维码自动更新，扫码后请留在本页。</small>""")
            try:
                await qr.wait()
                return
            except TimeoutError:
                await qr.recreate()
            except errors.SessionPasswordNeededError:
                break
        warning = ""
        while True:
            data = await self.prompt(f"""<h1>两步验证</h1>{warning}
            <label>Telegram 两步验证密码<input required type=password name=password autocomplete=off></label>
            <button>登录</button><small>程序不会保存两步验证密码。</small>""")
            try:
                await client.sign_in(password=data["password"])
                return
            except errors.PasswordHashInvalidError:
                warning = "<p>密码错误，请重试。</p>"
            finally:
                del data

    async def run(self, root, directory, tick):
        config = root / "config.toml"
        cfg = tomllib.loads(config.read_text("utf8")) if config.exists() else {}
        aid, key = cfg.get("api_id"), cfg.get("api_hash")
        if self.slot != 1:
            aid = key = None
        saved = sqlite3.connect(directory / "history.db")
        saved.execute("CREATE TABLE IF NOT EXISTS credentials(id INTEGER PRIMARY KEY, aid INTEGER, hash TEXT)")
        aid, key = saved.execute("SELECT aid,hash FROM credentials WHERE id=?", (self.slot,)).fetchone() or (aid,key)
        saved.close()
        while True:
            if not aid or not key:
                aid, key = await self.configure()
            filename = "telegram" if self.slot == 1 else f"telegram_{self.slot}"
            client = TelegramClient(str(directory / filename), aid, key, flood_sleep_threshold=0)
            try:
                await asyncio.wait_for(client.connect(), 60)
                # For saved accounts distinguish a network error from a revoked login.
                me = await asyncio.wait_for(client.get_me(), 60) if self.uid else None
                scanned = me is None if self.uid else not await client.is_user_authorized()
                if scanned:
                    await self.scan(client)
                self.page("<h1>登录成功，正在读取群组…</h1>")
                me = me or await asyncio.wait_for(client.get_me(), 60)
                account = me.id
                if self.manager and not self.manager.register(self, me, aid, key):
                    if scanned:
                        await client.log_out()
                    else:
                        await client.disconnect()
                    await self.prompt("<h1>账号已添加或与原账号不符</h1><p>请切换到已有账号，或用正确的账号重新扫码。</p><button>重新尝试</button>")
                    continue
                async with asyncio.timeout(180):
                    groups = {d.id:d async for d in client.iter_dialogs() if d.is_group}
                break
            except Exception as exc:
                await client.disconnect()
                if isinstance(exc, errors.FloodWaitError) or (self.uid and isinstance(exc, TRANSIENT)):
                    raise
                choice = await self.prompt(f"""<h1>连接失败</h1><p>{type(exc).__name__} · 请检查网络和应用信息。</p>
                <button name=action value=retry>重试</button><button name=action value=reset>重新填写</button>""")
                if choice.get("action") == "reset":
                    aid = key = None
            except asyncio.CancelledError:
                await client.disconnect()
                raise
        db = sqlite3.connect(directory / "history.db")
        try:
            install(db)
            if not self.manager and (aid,key) != (cfg.get("api_id"),cfg.get("api_hash")):
                # Keep existing CLI configuration intact.
                db.execute("CREATE TABLE IF NOT EXISTS credentials(id INTEGER PRIMARY KEY, aid INTEGER, hash TEXT)")
                db.execute("INSERT OR REPLACE INTO credentials VALUES (1,?,?)", (aid,key))
                db.commit()
            zone = ZoneInfo(cfg.get("timezone","Asia/Shanghai"))
            default = time.fromisoformat(cfg.get("time","09:00"))
            self.panel = handler_for(db, account, groups, zone, default, self.path, client)
            self.retry_delay = 15
            print(f"账号槽位 {self.slot} 调度已启动，已读取 {len(groups)} 个群", flush=True)
            if self.manager:
                tick = self.manager.alerts.wrap_tick(tick)
            await schedule(client, account, groups, zone, db, tick)
        finally:
            if self.manager:
                self.manager.alerts.stop_receipts(client)
            self.panel = None
            db.close()
            await client.disconnect()


class Accounts:
    """Route requests to fixed profiles. Only a verified Telegram ID may run its tasks."""
    def __init__(self, root, directory, tick, path):
        self.root, self.directory, self.tick, self.path = root, directory, tick, path
        self.db = sqlite3.connect(directory / "history.db")
        install(self.db)
        with self.db:
            self.db.execute("""CREATE TABLE IF NOT EXISTS profiles(
                slot INTEGER PRIMARY KEY AUTOINCREMENT, uid INTEGER UNIQUE, label TEXT)""")
            self.db.execute("INSERT OR IGNORE INTO profiles(slot) VALUES(1)")
            self.db.execute("""CREATE TABLE IF NOT EXISTS account_notes(
                uid INTEGER PRIMARY KEY, note TEXT NOT NULL)""")
            self.db.execute("CREATE TABLE IF NOT EXISTS account_order(slot INTEGER PRIMARY KEY, position INTEGER)")
        self.alerts = Alerts(self.db, root)
        self.monitor = None
        self.profiles = {}
        self.workers = {}

    def start(self):
        self.monitor = asyncio.create_task(self.alerts.run())
        for slot, uid, label in self.db.execute("SELECT slot,uid,label FROM profiles ORDER BY slot"):
            self.spawn(slot, uid, label)

    def spawn(self, slot, uid=None, label=None):
        portal = Portal()
        portal.slot, portal.uid, portal.label = slot, uid, label
        portal.manager = self
        portal.path = self.path.rstrip("/") + f"/accounts/{slot}"
        self.profiles[slot] = portal
        self.workers[slot] = asyncio.create_task(self.supervise(portal))
        return portal

    async def supervise(self, portal):
        while True:
            remaining = cooldown(self.db, portal.uid)
            if remaining:
                portal.page("<h1>Telegram 限流</h1><p>等待 Telegram 解除限流后自动恢复，无需手动重连。</p>")
                print(f"账号槽位 {portal.slot} 限流，{remaining} 秒后自动恢复", flush=True)
                await asyncio.sleep(remaining)
                continue
            portal.recovering = False
            try:
                portal.page("<h1>正在连接 Telegram…</h1>")
                await portal.run(self.root, self.directory, self.tick)
            except Exception as exc:
                if portal.uid and isinstance(exc, errors.FloodWaitError):
                    with self.db:
                        defer_account(self.db, portal.uid, exc.seconds)
                    continue
                if portal.uid and isinstance(exc, TRANSIENT):
                    delay = portal.retry_delay
                    portal.recovering = True
                    portal.page(f"<h1>连接暂时中断</h1><p>正在自动重连，本次重试间隔 {delay} 秒。</p>")
                    print(f"账号槽位 {portal.slot} {type(exc).__name__}，{delay} 秒后自动重连", flush=True)
                    await asyncio.sleep(delay)
                    portal.retry_delay = min(300, delay * 2)
                    continue
                reason = f"限流，请等待 {exc.seconds} 秒" if isinstance(exc, errors.FloodWaitError) else type(exc).__name__
                print(f"账号槽位 {portal.slot} 已暂停：{reason}", flush=True)
                await portal.prompt(f"<h1>此账号已暂停</h1><p>{reason}</p><button>重新连接</button>")

    def register(self, portal, me, aid, key):
        uid = me.id
        if portal.uid is not None and portal.uid != uid:
            return False
        if any(p is not portal and p.uid == uid for p in self.profiles.values()):
            return False
        label = getattr(me, "first_name", None) or getattr(me, "username", None) or "账号"
        with self.db:
            self.db.execute("UPDATE profiles SET uid=?,label=? WHERE slot=?", (uid,label,portal.slot))
            self.db.execute("INSERT OR REPLACE INTO credentials VALUES(?,?,?)", (portal.slot,aid,key))
        portal.uid, portal.label = uid, label
        return True

    def note(self, uid):
        row = self.db.execute("SELECT note FROM account_notes WHERE uid=?", (uid,)).fetchone()
        return row[0] if row else ""

    def ordered(self):
        positions = dict(self.db.execute("SELECT slot,position FROM account_order"))
        return sorted(self.profiles.values(), key=lambda p: (positions.get(p.slot, 1 << 60), p.slot))

    def preferences(self, content):
        return web.Response(content_type="text/html", text=f"""<!doctype html><html lang=zh-CN>
        <meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
        <title>账号设置 · 群签到</title><style>{STYLE}
        .prefs{{max-width:600px;margin:16px auto}}.prefs h1{{font-size:22px;margin:18px 0 10px}}
        .prefs p,.prefs small{{margin:8px 0 14px}}.prefs button{{margin:4px 0}}
        .rank{{display:flex;align-items:center;gap:6px;border-top:1px solid var(--edge);padding:9px 0}}
        .rank div{{min-width:0;flex:1}}.rank small{{margin:0}}.rank button{{min-width:44px;padding:6px}}
        </style><main class=prefs><nav><a href="{self.path}">← 返回账号列表</a>{BRAND}</nav>
        <article>{content}</article></main></html>""", headers={
        "Cache-Control":"no-store","Referrer-Policy":"same-origin",
        "Content-Security-Policy":"default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'"})

    def sort_page(self):
        profiles = self.ordered()
        items = []
        for i, p in enumerate(profiles):
            name = self.note(p.uid) or p.label or "新账号"
            items.append(f"""<form method=post class=rank id="slot-{p.slot}">
            <input type=hidden name=account_action value=move><input type=hidden name=slot value="{p.slot}">
            <div><b>{i+1}. {escape(name)}</b><small>{'ID ' + str(p.uid) if p.uid else '待登录'}</small></div>
            <button name=move value=top {'disabled' if not i else ''}>置顶</button>
            <button name=move value=up aria-label="上移" {'disabled' if not i else ''}>↑</button>
            <button name=move value=down aria-label="下移" {'disabled' if i==len(profiles)-1 else ''}>↓</button></form>""")
        return self.preferences(f"""<h1>账号排序</h1><small>点击后自动保存，列表与网格共用顺序。不会改变任务执行时间。</small>
            {''.join(items)}<nav><a href="{self.path}">完成排序 →</a></nav>""")

    def move(self, data):
        slots = [p.slot for p in self.ordered()]
        selected = next((slot for slot in slots if str(slot)==data.get("slot")), None)
        if selected is None:
            raise web.HTTPConflict(text="账号已变更，请刷新页面。")
        i = slots.index(selected)
        target = {"top":0, "up":max(0, i-1), "down":min(len(slots)-1,i+1)}.get(data.get("move"))
        if target is None:
            raise web.HTTPBadRequest()
        slots.insert(target, slots.pop(i))
        with self.db:
            self.db.execute("DELETE FROM account_order")
            self.db.executemany("INSERT INTO account_order(position,slot) VALUES(?,?)", enumerate(slots))
        raise web.HTTPSeeOther(f"{self.path}?sort#slot-{selected}")

    def home(self, server=False):
        settings = PASSWORD_BUTTON if server else ""
        counts = {uid:(total, active) for uid,total,active in self.db.execute(
            "SELECT account,COUNT(*),SUM(enabled) FROM tasks GROUP BY account")}
        nonce = secrets.token_urlsafe(20)
        cards = []
        loading = False
        for p in self.ordered():
            waiting = cooldown(self.db, p.uid)
            busy = p.panel is None and p.answer is None
            loading |= busy and not (p.recovering or waiting)
            if not p.uid and p.answer and p.slot == 1 and len(self.profiles) == 1:
                continue
            total, active = counts.get(p.uid, (0,0))
            note = self.note(p.uid)
            label = note or p.label or "新账号"
            status = "运行中" if p.panel else ("连接中" if busy else "待登录或重连")
            if waiting:
                status = "限流等待中"
            elif p.recovering:
                status = "自动重连中"
            info = f"ID {p.uid}" if p.uid else "继续完成登录"
            editor = ""
            if p.uid:
                editor = f"""<details><summary>{'编辑备注' if note else '设置备注'}</summary>
                    <form method=post action="{p.path}">
                    <label>仅在本后台显示，留空保存可清除
                    <input name=note maxlength=40 value="{escape(note)}" placeholder="例如：日常号"></label>
                    <button name=account_action value=note>保存备注</button></form></details>"""
                if note:
                    info = f"{escape(p.label)} · {info}"
            cards.append(f"""<article class="card"><a href="{p.path}">
                <div class="row"><i>{escape(label[:1])}</i>
                <div class="id"><strong title="{escape(label)}">{escape(label)}</strong> <small title="{info}">{info}</small></div>
                <span class="{'online' if p.panel else 'waiting'}">{status}</span></div>
                <footer><small>已启用 {active} / {total} 个任务</small>
                <b>{'管理任务' if p.panel else '查看登录'} →</b></footer></a>{editor}</article>""")
        pending = any(not p.uid for p in self.profiles.values())
        button = "继续添加" if pending and cards else "＋ 添加账号"
        empty = '<p class="empty">添加第一个 Telegram 账号，扫码后即可创建签到任务。</p>'
        refresh = '<meta http-equiv=refresh content=5>' if loading else ''
        html = f"""<!doctype html><html lang=zh-CN><meta charset=utf-8>{refresh}
        <meta name=viewport content="width=device-width,initial-scale=1">
        <title>选择账号 · Telegram 群签到</title><style>{STYLE}</style><main class=home><div class=row style="justify-content:space-between;flex-wrap:wrap">{BRAND}{settings}</div><header><h1>选择账号 <span id=count>{len(cards)}</span></h1>
        <div class=actions>{PUSH_BUTTON}
        {SORT_BUTTON if len(cards)>1 else ''}
        <form method=post><button name=account_action value=add>{button}</button></form></div></header>
        <p class=hint>切换账号不影响其他账号的签到任务。</p>
        {ACCOUNT_TOOLS}<section id=accounts>{''.join(cards) or empty}</section></main>
        <script nonce="{nonce}">{ACCOUNT_JS}</script></html>"""
        return web.Response(text=html, content_type="text/html", headers={
            "Cache-Control":"no-store", "Referrer-Policy":"same-origin",
            "Content-Security-Policy":f"script-src 'nonce-{nonce}'; default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'"})

    def navigation(self, selected):
        cancel = ""
        if not selected.uid and selected.slot != 1:
            cancel = '<form method=post><button name=account_action value=cancel>取消添加</button></form>'
        return f"""<nav>
            {account_button(self.path, "切换账号", "M20 12H4m7-7-7 7 7 7")}<b>{escape(self.note(selected.uid) or selected.label or '')}</b>{cancel}</nav>"""

    async def handle(self, request):
        if request.method == "POST":
            if request.headers.get("Origin") != request.get("expected_origin", "http://" + request.host):
                raise web.HTTPForbidden()
            action = (await request.post()).get("account_action")
        else:
            action = None
        if request.path == self.path:
            if action == "move":
                self.move(await request.post())
            if action == "alerts":
                message = await self.alerts.configure(await request.post())
                return self.preferences(self.alerts.form(message))
            if request.method == "GET":
                if "sort" in request.query:
                    return self.sort_page()
                if "alerts" in request.query:
                    return self.preferences(self.alerts.form(""))
            if action == "add":
                pending = next((p for p in self.profiles.values() if not p.uid), None)
                if pending is None:
                    with self.db:
                        slot = self.db.execute("INSERT INTO profiles DEFAULT VALUES").lastrowid
                    pending = self.spawn(slot)
                raise web.HTTPSeeOther(pending.path)
            if request.method == "POST":
                raise web.HTTPConflict(text="页面已更新，请返回首页重新选择账号。")
            return self.home(self.path == "/")
        portal = self.profiles.get(int(request.match_info["slot"]))
        if not portal or request.path != portal.path:
            raise web.HTTPNotFound()
        if action == "note" and portal.uid:
            note = (await request.post()).get("note", "")
            if not isinstance(note,str) or len(note) > 40:
                raise web.HTTPBadRequest(text="备注最多 40 个字符。")
            with self.db:
                if note.strip():
                    self.db.execute("INSERT OR REPLACE INTO account_notes VALUES(?,?)",
                                    (portal.uid, note.strip()))
                else:
                    self.db.execute("DELETE FROM account_notes WHERE uid=?", (portal.uid,))
            raise web.HTTPSeeOther(self.path)
        if action == "cancel" and portal.slot != 1 and portal.uid is None:
            worker = self.workers[portal.slot]
            worker.cancel()
            await asyncio.gather(worker, return_exceptions=True)
            with self.db:
                self.db.execute("DELETE FROM profiles WHERE slot=? AND uid IS NULL", (portal.slot,))
            self.profiles.pop(portal.slot, None)
            self.workers.pop(portal.slot, None)
            raise web.HTTPSeeOther(self.path)
        response = await portal.handle(request)
        if response.content_type == "text/html":
            response.text = response.text.replace("<!--accounts-->", self.navigation(portal), 1)
        return response

    def routes(self, app):
        for route in (self.path, self.path.rstrip("/") + "/accounts/{slot:[0-9]+}"):
            app.router.add_get(route, self.handle)
            app.router.add_post(route, self.handle)

    async def close(self):
        self.alerts.stop_receipts()
        if self.monitor:
            self.monitor.cancel()
            await asyncio.gather(self.monitor, return_exceptions=True)
        for worker in self.workers.values():
            worker.cancel()
        await asyncio.gather(*self.workers.values(), return_exceptions=True)
        self.db.close()


def password_page(message="", done=False):
    content = '<a href="/">用新密码重新登录 →</a>' if done else """
        <form method="post" action="/password">
        <label>当前后台密码<input name="current" type="password" autocomplete="current-password" required></label>
        <label>新密码<input name="new" type="password" autocomplete="new-password" minlength="16" maxlength="128" required></label>
        <label>确认新密码<input name="confirm" type="password" autocomplete="new-password" minlength="16" maxlength="128" required></label>
        <button>保存并重新登录</button></form><a href="/">取消，返回账号列表</a>"""
    return web.Response(content_type="text/html", text=f"""<!doctype html><html lang="zh-CN">
        <meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
        <title>修改后台密码</title><style>{STYLE}</style><main class="login">{BRAND}
        <h1>修改后台密码</h1><p>管理员 admin · 仅影响本后台，所有设备需要重新登录。</p>
        <p>请使用 16–128 位英文、数字或符号，不含空格。请勿复用 Telegram 密码。</p>
        <p role="status">{escape(message)}</p>{content}</main></html>""",
        headers={"Cache-Control":"no-store", "Referrer-Policy":"same-origin",
                 "Content-Security-Policy":"default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'"})


def password_handler(secret):
    async def change(request):
        if request.method != "POST":
            return password_page()
        if request.headers.get("Origin") != request.get("expected_origin", "http://" + request.host):
            raise web.HTTPForbidden()
        data = await request.post()
        current, new, confirm = (data.get(k, "") for k in ("current", "new", "confirm"))
        if not all(isinstance(s, str) for s in (current, new, confirm)):
            raise web.HTTPBadRequest()
        if not secrets.compare_digest(current.encode(), secret.read_text().strip().encode()):
            return password_page("当前后台密码不正确。")
        if not re.fullmatch(r"[!-~]{16,128}", new):
            return password_page("新密码长度或格式不符合要求。")
        if new != confirm:
            return password_page("两次输入的新密码不一致。")
        if current == new:
            return password_page("新密码不能与当前密码相同。")
        # Replace atomically so a failed write never truncates the working password.
        tmp = None
        try:
            with tempfile.NamedTemporaryFile(mode="w", dir=secret.parent, delete=False) as f:
                tmp = f.name
                f.write(new + "\n")
            os.replace(tmp, secret)
        except OSError:
            if tmp:
                with suppress(OSError):
                    os.unlink(tmp)
            return password_page("保存失败，请检查数据卷权限和剩余空间。原密码仍有效。")
        return password_page("密码已更新。请点击下方链接，使用新密码登录。", True)
    return change


def protect(password, domain="", secret=None):
    @web.middleware
    async def auth(request, handler):
        if domain and request.host == domain and request.headers.get("X-Forwarded-Proto") == "https":
            request["expected_origin"] = "https://" + domain
        elif request.host != "127.0.0.1:8765":
            raise web.HTTPForbidden()
        current = secret.read_text().strip() if secret else password
        if secret and len(current) < 16:
            raise web.HTTPServiceUnavailable()
        expected = "Basic " + base64.b64encode(("admin:" + current).encode()).decode()
        if not secrets.compare_digest(request.headers.get("Authorization", "").encode(), expected.encode()):
            raise web.HTTPUnauthorized(headers={"WWW-Authenticate": 'Basic realm="Checkin"'})
        return await handler(request)
    return auth


async def launch(root, directory, tick):
    portal = Portal()
    server = os.getenv("CHECKIN_SERVER") == "1"
    middleware = []
    if server:
        secret = directory / "admin.txt"
        if not secret.exists():
            with secret.open("x") as f:
                f.write(secrets.token_urlsafe(24) + chr(10))
        password = secret.read_text().strip()
        secret.chmod(0o600)
        if len(password) < 16:
            raise RuntimeError("管理员密码长度不足")
        middleware.append(protect(password, os.getenv("TG_DOMAIN", ""), secret))
        portal.path = "/"
    app = web.Application(client_max_size=65536, middlewares=middleware)
    if server:
        change = password_handler(secret)
        app.router.add_get("/password", change)
        app.router.add_post("/password", change)
    accounts = Accounts(root, directory, tick, portal.path)
    accounts.routes(app)
    runner = web.AppRunner(app)
    await runner.setup()
    try:
        await web.TCPSite(runner, "127.0.0.1", 8765 if server else 0).start()
        url = f"http://127.0.0.1:{runner.addresses[0][1]}{portal.path}"
        print("管理页面", url, flush=True)
        accounts.start()
        if not server:
            asyncio.create_task(asyncio.to_thread(webbrowser.open, url))
        await asyncio.Event().wait()
    finally:
        await runner.cleanup()
        await accounts.close()
