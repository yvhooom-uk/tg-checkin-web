import os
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
from panel import handler_for, install, schedule


class Portal:
    def __init__(self):
        self.path = "/" + secrets.token_urlsafe(24)
        self.panel = None
        self.answer = None
        self.page("正在初始化…")

    def page(self, content, interactive=False):
        refresh = '' if interactive else '<meta http-equiv=refresh content=3>'
        self.html = f"""<!doctype html><html lang=zh-CN><meta charset=utf-8>{refresh}
        <meta name=viewport content="width=device-width,initial-scale=1">
        <title>Telegram 群签到</title><style>
        *{{box-sizing:border-box}}body{{background:#eff5fc;color:#183650;font:16px/1.6 system-ui;margin:0}}
        main{{width:min(92%,450px);margin:9vh auto;padding:32px;background:white;border-radius:22px;box-shadow:0 15px 60px #174f8720}}
        b,a{{color:#067ac6}}h1{{font-size:24px}}p,small{{color:#516b81}}img{{width:100%}}
        input,button{{width:100%;padding:12px;border:1px solid #c8d7e3;border-radius:10px;font:inherit;margin:6px 0 16px}}
        button{{background:#067ac6;color:white;cursor:pointer}}
        </style><main><b>Telegram / 群签到</b>{content}</main></html>"""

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
            <p>在 <a href="https://my.telegram.org/apps" target="_blank" rel="noreferrer">Telegram 官方网站 ↗</a> 获取应用信息。</p>
            <label>API ID<input name=api_id inputmode=numeric required></label>
            <label>API Hash<input type=password name=api_hash autocomplete=off required></label>
            <button>继续登录</button><small>成功登录后保存在本机。请勿分享本页网址。</small>""")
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
        saved = sqlite3.connect(directory / "history.db")
        saved.execute("CREATE TABLE IF NOT EXISTS credentials(id INTEGER PRIMARY KEY, aid INTEGER, hash TEXT)")
        aid, key = saved.execute("SELECT aid,hash FROM credentials WHERE id=1").fetchone() or (aid,key)
        saved.close()
        while True:
            if not aid or not key:
                aid, key = await self.configure()
            client = TelegramClient(str(directory / "telegram"), aid, key, flood_sleep_threshold=0)
            try:
                await client.connect()
                if not await client.is_user_authorized():
                    await self.scan(client)
                self.page("<h1>登录成功，正在读取群组…</h1>")
                account = (await client.get_me()).id
                groups = {d.id:d async for d in client.iter_dialogs() if d.is_group}
                break
            except Exception as exc:
                await client.disconnect()
                if isinstance(exc, errors.FloodWaitError):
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
            if (aid,key) != (cfg.get("api_id"),cfg.get("api_hash")):
                # Keep existing CLI configuration intact.
                db.execute("CREATE TABLE IF NOT EXISTS credentials(id INTEGER PRIMARY KEY, aid INTEGER, hash TEXT)")
                db.execute("INSERT OR REPLACE INTO credentials VALUES (1,?,?)", (aid,key))
                db.commit()
            zone = ZoneInfo(cfg.get("timezone","Asia/Shanghai"))
            default = time.fromisoformat(cfg.get("time","09:00"))
            self.panel = handler_for(db, account, groups, zone, default, self.path, client)
            await schedule(client, account, groups, zone, db, tick)
        finally:
            self.panel = None
            db.close()
            await client.disconnect()


def protect(password, domain=""):
    expected = "Basic " + base64.b64encode(("admin:" + password).encode()).decode()

    @web.middleware
    async def auth(request, handler):
        if domain and request.host == domain and request.headers.get("X-Forwarded-Proto") == "https":
            request["expected_origin"] = "https://" + domain
        elif request.host != "127.0.0.1:8765":
            raise web.HTTPForbidden()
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
        if len(password) < 24:
            raise RuntimeError("管理员密码长度不足")
        middleware.append(protect(password, os.getenv("TG_DOMAIN", "")))
        portal.path = "/"
    app = web.Application(client_max_size=65536, middlewares=middleware)
    app.router.add_get(portal.path, portal.handle)
    app.router.add_post(portal.path, portal.handle)
    runner = web.AppRunner(app)
    await runner.setup()
    try:
        await web.TCPSite(runner, "127.0.0.1", 8765 if server else 0).start()
        url = f"http://127.0.0.1:{runner.addresses[0][1]}{portal.path}"
        print("管理页面", url, flush=True)
        if not server:
            asyncio.create_task(asyncio.to_thread(webbrowser.open, url))
        while True:
            try:
                await portal.run(root, directory, tick)
            except Exception as exc:
                reason = f"限流，请等待 {exc.seconds} 秒" if isinstance(exc, errors.FloodWaitError) else type(exc).__name__
                await portal.prompt(f"<h1>服务已暂停</h1><p>{reason}</p><button>重新连接</button>")
    finally:
        await runner.cleanup()
