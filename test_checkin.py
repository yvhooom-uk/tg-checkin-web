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

    async def test_lookup(self):
        from types import SimpleNamespace
        from panel import read_link, group_kind
        client = AsyncMock()
        gid = -1001234567890
        groups = {gid: SimpleNamespace(is_group=True,is_channel=True,entity="group",name="示例")}
        msg = SimpleNamespace(id=42,chat_id=gid,raw_text="群消息")
        client.get_messages.return_value = msg
        link = "https://t.me/c/1234567890/42"
        self.assertIn("群消息",await read_link(client,groups,link))
        self.assertEqual(group_kind(groups[gid]),"超级群")
        self.assertEqual(group_kind(SimpleNamespace(is_channel=False)),"普通群")
        msg.chat_id = -1
        self.assertNotIn("群消息",await read_link(client,groups,link))
        self.assertIn("请粘贴",await read_link(client,groups,"https://example.com"))
        client.send_message.assert_not_called()

    async def test_sender_search(self):
        from types import SimpleNamespace as Entry
        from panel import find_messages
        dialog = Entry(id=-12,entity="group")
        client = AsyncMock()
        async def history(entity,limit):
            self.assertEqual((entity,limit),("group",1000))
            for i in range(limit):
                sender = Entry(first_name="测试",username=f"User{i}")
                yield Entry(sender=sender,chat_id=-12,action=None,id=1001-i,raw_text="签到")
        client.iter_messages = history
        by_name = await find_messages(client,dialog,"测试")
        self.assertEqual(len(by_name["items"]),1000)
        by_handle = await find_messages(client,dialog,"@user999")
        self.assertEqual([m["id"] for m in by_handle["items"]],[2])
        self.assertEqual((await find_messages(client,dialog,"abc"))["items"],[])
        client.send_message.assert_not_called()

    async def test_changed_reply_same_day(self):
        from datetime import timezone
        from types import SimpleNamespace
        from aiohttp.test_utils import TestClient, TestServer
        from panel import app_for, install, task_stamp
        db = sqlite3.connect(":memory:")
        install(db)
        now = datetime.now(timezone.utc)
        day = now.date().isoformat()
        db.execute("INSERT INTO attempts VALUES(1,-2,?,'已发送')",(day,))
        db.execute("INSERT INTO tasks VALUES(1,-2,'test',42,'00:00',1)")
        client = AsyncMock()
        client.get_messages.return_value = SimpleNamespace(chat_id=-2)
        client.send_message.return_value = SimpleNamespace(reply_to_msg_id=42)
        app = app_for(db, 1, {-2:SimpleNamespace(name="测试")}, timezone.utc,time(9),"/test")
        async with TestClient(TestServer(app)) as browser:
            headers = {"Origin":str(browser.make_url("/").origin())}
            data = dict(action="again", gid="-2",day=day,record="legacy",
                        stamp=task_stamp(("test",42,"00:00",1)))
            page = await (await browser.get("/test")).text()
            self.assertIn("旧记录",page)
            self.assertIn("今天再发一次",page)
            with patch("checkin.asyncio.sleep",new_callable=AsyncMock):
                async def run():
                    await tick(client,db,1,{-2:("group","test",42)},now,time(0))
                await run()
                client.send_message.assert_not_called()
                self.assertEqual((await browser.post("/test",headers=headers,data=data)).status,200)
                await run()
                await run()
                client.send_message.assert_awaited_once_with("group","test",parse_mode=None,link_preview=False,reply_to=42)
                self.assertEqual((await browser.post("/test",headers=headers,data=data)).status,409)
                self.assertEqual(db.execute("SELECT COUNT(*) FROM previous_attempts").fetchone()[0],1)
        db.close()

    async def test_same_day_reconfigure(self):
        from datetime import timezone
        from types import SimpleNamespace
        from aiohttp.test_utils import TestClient, TestServer
        from panel import app_for, install
        import tempfile
        client = AsyncMock()
        client.get_messages.return_value = SimpleNamespace(chat_id=-2)
        client.send_message.return_value = SimpleNamespace(reply_to_msg_id=42)
        with tempfile.TemporaryDirectory() as folder:
            path = folder + "/db"
            db = sqlite3.connect(path)
            install(db)
            app = app_for(db, 1, {-2:SimpleNamespace(name="测试")}, timezone.utc,time(9),"/test")
            async with TestClient(TestServer(app)) as browser:
                headers = {"Origin":str(browser.make_url("/").origin())}
                async def post(action, due="00:12", msg="test", reply="42"):
                    data = dict(action=action,gid="-2",message=msg,reply=reply,due=due)
                    response = await browser.post("/test",headers=headers,data=data)
                    self.assertEqual(response.status,200)
                    return await response.text()
                async def run(minute, expected):
                    body,reply,due = db.execute("SELECT message,reply,due FROM tasks WHERE enabled=1").fetchone()
                    now = datetime.now(timezone.utc).replace(hour=0,minute=minute,second=29)
                    with patch("checkin.asyncio.sleep",new_callable=AsyncMock):
                        await tick(client,db,1,{-2:("group",body,reply)},now,time.fromisoformat(due))
                    self.assertEqual(client.send_message.await_count,expected)
                await post("save","00:10")
                await post("on")
                await run(10,1)
                await post("save")
                self.assertNotIn("下次明天",await post("on"))
                await run(11,1)
                await run(12,2)
                await post("off")
                await post("on")
                await run(13,2)
                await post("save",msg="edited")
                await post("on")
                await run(13,3)
                await post("save",msg="edited",reply="")
                await post("on")
                await run(13,4)
                await post("save")
                self.assertIn("下次明天",await post("on"))
                await run(13,4)
            db.close()
            db = sqlite3.connect(path)
            install(db)
            await run(14,4)
            db.close()
