import asyncio
import sqlite3
from datetime import datetime, time
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch
from urllib.request import urlopen
from checkin import login, tick


class Tests(IsolatedAsyncioTestCase):
    async def test_page(self):
        client = AsyncMock()
        qr = client.qr_login.return_value
        qr.url = "tg://login?token=test"
        with patch("builtins.print") as output:
            async def scan():
                url = output.call_args.args[0].split()[-1]
                def fetch():
                    with urlopen(url, timeout=3) as response:
                        return response.read()
                self.assertIn(b"data:image/png;base64,", await asyncio.to_thread(fetch))
            qr.wait.side_effect = scan
            await login(client)

    async def test_schedule(self):
        db = sqlite3.connect(":memory:")
        db.execute("CREATE TABLE attempts(account,gid,day,status,PRIMARY KEY(account,gid,day))")
        client = AsyncMock()
        with patch("checkin.asyncio.sleep", new_callable=AsyncMock):
            for day, hour, count in [(1,8,0),(1,9,1),(1,20,1),(2,10,2)]:
                await tick(client, db, 1, {-2: ("group","签到")}, datetime(2026,1,day,hour), time(9))
                self.assertEqual(client.send_message.await_count, count)
        db.close()

    async def test_panel(self):
        from aiohttp.test_utils import TestClient, TestServer
        from types import SimpleNamespace
        from datetime import timezone
        from panel import app_for, install
        db = sqlite3.connect(":memory:")
        install(db)
        app = app_for(db, 1, {-2: SimpleNamespace(name="测试群")}, timezone.utc, time(9), "/test")
        async with TestClient(TestServer(app)) as browser:
            headers = {"Origin":str(browser.make_url("/").origin())}
            data = dict(action="save", gid="-2", message="签到", reply="42", due="12:30")
            self.assertEqual((await browser.post("/test", data=data)).status,403)
            for action, expected in [("save",0),("on",1),("off",0),("delete",None)]:
                data["action"] = action
                response = await browser.post("/test",data=data,headers=headers)
                self.assertEqual(response.status,200)
                if expected is not None:
                    self.assertIn("回复 #42",await response.text())
                self.assertEqual(db.execute("SELECT enabled FROM tasks").fetchone(),
                                 None if expected is None else (expected,))
        client = AsyncMock()
        with patch("checkin.asyncio.sleep", new_callable=AsyncMock):
            for day,chat in [(1,-3),(2,-2)]:
                client.get_messages.return_value = SimpleNamespace(chat_id=chat)
                await tick(client,db,1,{-2:("group","签到",42)},datetime(2026,1,day,13),time(12))
        client.send_message.assert_awaited_once_with("group","签到",parse_mode=None,link_preview=False,reply_to=42)
        db.close()

    async def test_portal(self):
        from aiohttp import web
        from aiohttp.test_utils import TestClient, TestServer
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from types import SimpleNamespace
        from telethon import errors
        from portal import Portal
        with TemporaryDirectory() as folder, patch("portal.TelegramClient") as factory:
            root = Path(folder)
            client = AsyncMock()
            factory.return_value = client
            client.is_user_authorized.side_effect = [False, True]
            client.qr_login.return_value.url = "tg://login?token=test"
            client.qr_login.return_value.wait.side_effect = errors.SessionPasswordNeededError(None)
            client.get_me.return_value = SimpleNamespace(id=42)
            async def dialogs():
                yield SimpleNamespace(id=-1,name="测试",is_group=True,entity="group")
            client.iter_dialogs = dialogs
            for first in (True,False):
                portal = Portal()
                app = web.Application()
                app.router.add_get(portal.path,portal.handle)
                app.router.add_post(portal.path,portal.handle)
                async with TestClient(TestServer(app)) as browser:
                    task = asyncio.create_task(portal.run(root,root,AsyncMock()))
                    await asyncio.sleep(0)
                    if first:
                        for fields in [dict(api_id="123",api_hash="a"*32),dict(password="test")]:
                            fields["token"] = portal.answer[0]
                            res = await browser.post(portal.path,data=fields,headers={"Origin":str(browser.make_url("/").origin())})
                            self.assertEqual(res.status,200)
                    res = await browser.get(portal.path)
                    self.assertIn("我的任务",await res.text())
                    task.cancel()
                    with self.assertRaises(asyncio.CancelledError):
                        await task
            client.sign_in.assert_awaited_once_with(password="test")
            self.assertNotIn(b"test", (root/"history.db").read_bytes())

    async def test_admin(self):
        from aiohttp import web, BasicAuth
        from aiohttp.test_utils import TestClient, TestServer
        from portal import Portal, protect
        app = web.Application(middlewares=[protect("secret", "checkin.example.com")])
        portal = Portal()
        app.router.add_get("/", portal.handle)
        app.router.add_post("/", portal.handle)
        async with TestClient(TestServer(app)) as browser:
            headers = {"Host":"127.0.0.1:8765"}
            self.assertEqual((await browser.get("/")).status,403)
            self.assertEqual((await browser.get("/",headers=headers)).status,401)
            headers["Authorization"] = BasicAuth("admin","secret").encode()
            self.assertEqual((await browser.get("/",headers=headers)).status,200)
            headers["Host"] = "checkin.example.com"
            self.assertEqual((await browser.get("/",headers=headers)).status,403)
            headers["X-Forwarded-Proto"] = "https"
            self.assertEqual((await browser.get("/",headers=headers)).status,200)
            headers["Origin"] = "https://example.com"
            self.assertEqual((await browser.post("/",headers=headers)).status,403)
            headers["Origin"] = "https://checkin.example.com"
            self.assertEqual((await browser.post("/",headers=headers,allow_redirects=False)).status,303)
