import asyncio
import sqlite3
from datetime import datetime, time
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock, patch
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
        from panel import install
        install(db)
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
                if action != "save": data["task_id"] = "1"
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
            client.is_connected = Mock(return_value=True)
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

    async def test_password_change(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from aiohttp import web, BasicAuth
        from aiohttp.test_utils import TestClient, TestServer
        from portal import protect, password_handler
        with TemporaryDirectory() as folder:
            secret = Path(folder) / "admin.txt"
            old, new = "x" * 32, "y!3:" * 4
            secret.write_text(old + "\n")
            app = web.Application(middlewares=[protect(old, secret=secret)])
            change = password_handler(secret)
            app.router.add_get("/password", change)
            app.router.add_post("/password", change)
            headers = {"Host":"127.0.0.1:8765", "Authorization":BasicAuth("admin",old).encode()}
            async with TestClient(TestServer(app)) as browser:
                async def submit(**changes):
                    data = dict(current=old, new=new, confirm=new)
                    data.update(changes)
                    return await browser.post("/password", data=data, headers=headers)
                self.assertEqual((await submit()).status, 403)
                headers["Origin"] = "http://" + headers["Host"]
                for bad in [dict(current="wrong"), dict(confirm=old), dict(new="short", confirm="short"),
                            dict(new=old, confirm=old)]:
                    self.assertNotIn("密码已更新", await (await submit(**bad)).text())
                    self.assertEqual(secret.read_text().strip(), old)
                with patch("portal.os.replace", side_effect=OSError()):
                    self.assertIn("保存失败", await (await submit()).text())
                    self.assertEqual(secret.read_text().strip(), old)
                response = await submit()
                body = await response.text()
                self.assertIn("密码已更新", body)
                self.assertNotIn(new, body)
                self.assertEqual(secret.stat().st_mode & 0o777, 0o600)
                self.assertEqual(secret.read_text().strip(), new)
                self.assertEqual((await browser.get("/password",headers=headers)).status,401)
                headers["Authorization"] = BasicAuth("admin",new).encode()
                self.assertEqual((await browser.get("/password",headers=headers)).status,200)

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
        db.execute("INSERT INTO attempts VALUES(1,-2,?,'已发送',1)",(day,))
        db.execute("INSERT INTO tasks VALUES(1,1,-2,'test',42,'00:00',1)")
        client = AsyncMock()
        client.get_messages.return_value = SimpleNamespace(chat_id=-2)
        client.send_message.return_value = SimpleNamespace(reply_to_msg_id=42)
        app = app_for(db, 1, {-2:SimpleNamespace(name="测试")}, timezone.utc,time(9),"/test")
        async with TestClient(TestServer(app)) as browser:
            headers = {"Origin":str(browser.make_url("/").origin())}
            data = dict(action="again", task_id="1", gid="-2",day=day,record="legacy",
                        stamp=task_stamp((-2,"test",42,"00:00",1)))
            page = await (await browser.get("/test")).text()
            self.assertIn("旧记录",page)
            self.assertIn("今天再发一次",page)
            with patch("checkin.asyncio.sleep",new_callable=AsyncMock):
                async def run():
                    await tick(client,db,1,{-2:("group","test",42)},now,time(0),task_id=1)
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
                    if db.execute("SELECT 1 FROM tasks").fetchone(): data["task_id"]="1"
                    response = await browser.post("/test",headers=headers,data=data)
                    self.assertEqual(response.status,200)
                    return await response.text()
                async def run(minute, expected):
                    body,reply,due = db.execute("SELECT message,reply,due FROM tasks WHERE enabled=1").fetchone()
                    now = datetime.now(timezone.utc).replace(hour=0,minute=minute,second=29)
                    with patch("checkin.asyncio.sleep",new_callable=AsyncMock):
                        await tick(client,db,1,{-2:("group",body,reply)},now,time.fromisoformat(due),task_id=1)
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

    async def test_same_group_tasks(self):
        from aiohttp.test_utils import TestClient, TestServer
        from types import SimpleNamespace
        from datetime import timezone
        from panel import app_for, install, run_due, task_stamp
        db = sqlite3.connect(":memory:")
        install(db)
        client = AsyncMock()
        client.is_connected = Mock(return_value=True)
        groups = {-2:SimpleNamespace(name="测试群",entity="group")}
        client.get_messages.return_value = SimpleNamespace(chat_id=-2)
        client.send_message.return_value = SimpleNamespace(reply_to_msg_id=42)
        async def run():
            with patch("checkin.asyncio.sleep",new_callable=AsyncMock):
                await run_due(client,1,groups,timezone.utc,db,tick)
        async with TestClient(TestServer(app_for(db,1,groups,timezone.utc,time(9),"/"))) as browser:
            async def post(action,tid="",**fields):
                response = await browser.post("/",headers={"Origin":str(browser.make_url("/").origin())},
                    data=dict(gid="-2",task_id=str(tid),action=action,**fields))
                self.assertEqual(response.status,200)
                return await response.text()
            await post("save",message="morning",due="00:00")
            await post("on",1)
            page = await post("save",message="evening",due="00:00",reply="42")
            self.assertIn("同群新增",page)
            self.assertIn("任务 #2",page)
            await post("on",2)
            await run()
            await run()
            self.assertEqual([(c.args[1],c.kwargs["reply_to"]) for c in client.send_message.await_args_list],
                             [("morning",None),("evening",42)])
            day,token = db.execute("SELECT day,token FROM attempt_info WHERE task_id=2").fetchone()
            await post("again",2,day=day,record=token,stamp=task_stamp((-2,"evening",42,"00:00",1)))
            await run()
            self.assertEqual(client.send_message.await_count,3)
            self.assertEqual(client.send_message.await_args.args[1],"evening")
            await post("save",1,message="changed",due="09:30")
            self.assertEqual(db.execute("SELECT message,enabled FROM tasks ORDER BY task_id").fetchall(),
                             [("changed",0),("evening",1)])
            await post("delete",1)
            await run()
            self.assertEqual(client.send_message.await_count,3)
            self.assertEqual(db.execute("SELECT task_id FROM tasks").fetchall(),[(2,)])
        db.close()

    async def test_upgrade_keeps_daily_record(self):
        from panel import install
        db = sqlite3.connect(":memory:")
        db.executescript("""
        CREATE TABLE tasks(account,gid,message,reply,due,enabled,PRIMARY KEY(account,gid));
        INSERT INTO tasks VALUES(1,-2,'hello',NULL,'00:00',1),(2,-2,'other',NULL,'09:00',0);
        CREATE TABLE attempts(account,gid,day,status,PRIMARY KEY(account,gid,day));
        INSERT INTO attempts VALUES(1,-2,'2026-01-01','已发送');
        CREATE TABLE attempt_info(account,gid,day,at,body,reply,due,token,PRIMARY KEY(account,gid,day));
        INSERT INTO attempt_info VALUES(1,-2,'2026-01-01','00:00:10','hello',NULL,'00:00','abc');
        """)
        install(db)
        install(db)
        self.assertEqual(db.execute("SELECT COUNT(*) FROM tasks").fetchone()[0],2)
        tid = db.execute("SELECT task_id FROM tasks WHERE account=1 AND enabled=1").fetchone()[0]
        self.assertEqual(db.execute("SELECT task_id FROM attempt_info").fetchone()[0],tid)
        client = AsyncMock()
        with patch("checkin.asyncio.sleep",new_callable=AsyncMock):
            await tick(client,db,1,{-2:("group","hello")},datetime(2026,1,1,12),time(0),task_id=tid)
        client.send_message.assert_not_called()
        db.close()

    async def test_account_home(self):
        from aiohttp import web
        from aiohttp.test_utils import TestClient, TestServer
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from types import SimpleNamespace as Entry
        from portal import Accounts
        with TemporaryDirectory() as folder, patch("portal.TelegramClient") as factory:
            root = Path(folder)
            db = sqlite3.connect(root / "history.db")
            db.execute("CREATE TABLE credentials(id INTEGER PRIMARY KEY, aid INTEGER, hash TEXT)")
            db.execute("INSERT INTO credentials VALUES (1,123,?)",("a"*32,))
            db.commit()
            db.close()
            def setup(path,aid,key,**kwargs):
                c = AsyncMock()
                c.is_connected = Mock(return_value=True)
                c.is_user_authorized.return_value = True
                c.get_me.return_value = Entry(id=aid,first_name=f"昵称{aid}")
                async def dialogs():
                    yield Entry(id=-2,entity="group",name="group",is_group=True)
                c.iter_dialogs = dialogs
                return c
            factory.side_effect = setup
            for first in (True,False):
                hub = Accounts(root,root,AsyncMock(),"/")
                app = web.Application()
                hub.routes(app)
                hub.start()
                try:
                    async with TestClient(TestServer(app)) as browser:
                        origin = {"Origin":str(browser.make_url("/").origin())}
                        async def post(path,**fields):
                            return await browser.post(path,headers=origin,data=fields)
                        home = await (await browser.get("/")).text()
                        self.assertIn("选择账号",home)
                        self.assertNotIn("我的任务",home)
                        self.assertIn("昵称123",home)
                        if first:
                            await post("/",account_action="add")
                            await post("/accounts/2",token=hub.profiles[2].answer[0],
                                       api_id="456",api_hash="b"*32)
                            await post("/accounts/2",account_action="note",note='工作<号>')
                            await post("/accounts/1",action="save",gid="-2",message="only-one",due="00:01")
                            await post("/accounts/2",action="save",gid="-2",message="only-two",due="00:01")
                            denied=await post("/accounts/2",action="on",gid="-2",task_id="1")
                            self.assertEqual(denied.status,409)
                            for slot in (1,2):
                                await post(f"/accounts/{slot}",action="on",gid="-2",task_id=str(slot))
                        a = await (await browser.get("/accounts/1")).text()
                        b = await (await browser.get("/accounts/2")).text()
                        self.assertIn("only-one",a)
                        self.assertNotIn("only-two",a)
                        self.assertIn("only-two",b)
                        self.assertNotIn("only-one",b)
                        self.assertIn("工作&lt;号&gt;",b)
                        self.assertNotIn("工作",a)
                        self.assertFalse(hub.register(hub.profiles[2],Entry(id=123),123,"x"))
                        self.assertEqual((await (await browser.get("/")).text()).count("已启用 1 / 1"),2)
                        self.assertTrue(all(not w.done() for w in hub.workers.values()))
                        if not first:
                            await post("/accounts/2",account_action="note",note="")
                            self.assertNotIn("工作",await (await browser.get("/")).text())
                            await post("/",account_action="add")
                            await post("/accounts/3",account_action="cancel")
                            self.assertEqual(len(hub.profiles),2)
                finally:
                    await hub.close()
            self.assertEqual([c.args[1] for c in factory.call_args_list],[123,456,123,456])
            self.assertEqual(len(set(c.args[0] for c in factory.call_args_list)),2)

    async def test_account_cooldown_isolated_and_persistent(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from types import SimpleNamespace
        from telethon import errors
        from portal import Accounts
        from panel import cooldown

        with TemporaryDirectory() as folder, patch("portal.TelegramClient") as factory:
            root = Path(folder)
            hub = Accounts(root, root, tick, "/")
            with hub.db:
                hub.db.execute("CREATE TABLE credentials(id INTEGER PRIMARY KEY, aid INTEGER, hash TEXT)")
                hub.db.execute("UPDATE profiles SET uid=101 WHERE slot=1")
                hub.db.execute("INSERT INTO profiles(slot,uid) VALUES(2,202)")
                for slot, uid in [(1,101),(2,202)]:
                    hub.db.execute("INSERT INTO credentials VALUES(?,?,?)",(slot,uid,"a"*32))
                    hub.db.execute("""INSERT INTO tasks(account,gid,message,due,enabled)
                                       VALUES(?,-2,?,'00:00',1)""",(uid,str(uid)))
            clients = {}
            for uid in [101,202]:
                client = AsyncMock()
                client.is_connected = Mock(return_value=True)
                client.get_me.return_value = SimpleNamespace(id=uid)
                async def dialogs():
                    yield SimpleNamespace(id=-2,entity="group",is_group=True)
                client.iter_dialogs = dialogs
                clients[uid] = client
            factory.side_effect = lambda path, aid, key, **kw: clients[aid]
            clients[101].send_message.side_effect = [errors.FloodWaitError(None, capture=60), None]

            async def launch_until(ready):
                hub.start()
                try:
                    async with asyncio.timeout(3):
                        while not ready():
                            await asyncio.sleep(0.01)
                finally:
                    await hub.close()

            await launch_until(lambda: cooldown(hub.db,101) and clients[202].send_message.await_count)
            hub = Accounts(root, root, tick, "/")
            self.assertGreater(cooldown(hub.db,101),0)
            self.assertEqual(cooldown(hub.db,202),0)
            self.assertEqual(hub.db.execute("SELECT account,status FROM attempts").fetchall(),[(202,"已发送")])
            await launch_until(lambda: hub.profiles[2].panel)
            self.assertEqual(clients[101].send_message.await_count,1)
            hub = Accounts(root, root, tick, "/")
            with hub.db:
                hub.db.execute("UPDATE cooldowns SET retry_at=0")
            await launch_until(lambda: clients[101].send_message.await_count==2 and hub.profiles[2].panel)
            self.assertEqual(clients[202].send_message.await_count,1)
            self.assertEqual(clients[101].send_message.await_args.args, ("group","101"))

    async def test_reconnect_saved_profile(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from portal import Accounts, Portal
        with TemporaryDirectory() as folder:
            hub = Accounts(Path(folder),Path(folder),tick,"/")
            profile = Portal()
            profile.uid = 42
            profile.run = AsyncMock(side_effect=[ConnectionError(), asyncio.CancelledError()])
            try:
                with patch("portal.asyncio.sleep",new_callable=AsyncMock) as wait:
                    with self.assertRaises(asyncio.CancelledError):
                        await hub.supervise(profile)
                    wait.assert_awaited_once_with(15)
                    self.assertEqual(profile.run.await_count,2)
            finally:
                await hub.close()

    async def test_uncertain_send_does_not_repeat_or_block_next(self):
        from panel import install, run_due
        from types import SimpleNamespace
        from datetime import timezone
        db = sqlite3.connect(":memory:")
        install(db)
        with db:
            for message in ["first","second"]:
                db.execute("INSERT INTO tasks(account,gid,message,due,enabled) VALUES(1,-2,?,'00:00',1)",(message,))
        client = AsyncMock()
        client.is_connected = Mock(return_value=True)
        client.send_message.side_effect = [TimeoutError(),None]
        with patch("checkin.asyncio.sleep",new_callable=AsyncMock):
            for _ in range(2):
                await run_due(client,1,{-2:SimpleNamespace(entity="group")},timezone.utc,db,tick)
        self.assertEqual(client.send_message.await_count,2)
        self.assertEqual(db.execute("SELECT status FROM attempts ORDER BY task_id").fetchall(),
                         [("未确认：TimeoutError",),("已发送",)])
        db.close()

    async def test_sort_and_alert_settings(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from aiohttp import web
        from aiohttp.test_utils import TestClient, TestServer
        from portal import Accounts, Portal
        with TemporaryDirectory() as folder:
            root = Path(folder)
            hub = Accounts(root, root, tick, "/")
            def profiles():
                for slot in (1,2,3):
                    p = Portal()
                    p.slot, p.uid, p.label = slot, slot, "账号"+str(slot)
                    p.path = f"/accounts/{slot}"
                    hub.profiles[slot] = p
            profiles()
            app = web.Application()
            hub.routes(app)
            async with TestClient(TestServer(app)) as browser:
                origin = {"Origin":str(browser.make_url("/").origin())}
                self.assertIn("置顶",await (await browser.get("/?sort")).text())
                for move in ["up","top","down"]:
                    data = dict(account_action="move",slot="3",move=move)
                    self.assertEqual((await browser.post("/",data=data)).status,403)
                    response = await browser.post("/",headers=origin,data=data)
                    self.assertEqual(response.status,200)
                self.assertEqual([p.slot for p in hub.ordered()],[1,3,2])
                token = "123456:" + "x"*35
                data = dict(account_action="alerts",bot="save",token=token,chat="-123",enabled="yes")
                response = await browser.post("/?alerts",headers=origin,data=data)
                self.assertNotIn(token,await response.text())
                self.assertNotIn(token,await (await browser.get("/?alerts")).text())
                with patch("alerts.deliver",return_value=("",0)) as send:
                    data.update(bot="test",token="")
                    await browser.post("/?alerts",headers=origin,data=data)
                    self.assertEqual(send.await_args.args[:2],(token,"-123"))
            await hub.close()
            hub = Accounts(root, root, tick, "/")
            profiles()
            self.assertEqual([p.slot for p in hub.ordered()],[1,3,2])
            self.assertEqual(hub.alerts.settings(),(token,"-123",1))
            await hub.close()

    async def test_failure_notifications(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from datetime import timedelta
        from portal import Accounts
        with TemporaryDirectory() as folder, patch("alerts.deliver",return_value=("",0)) as send:
            root = Path(folder)
            hub = Accounts(root,root,tick,"/")
            alerts, db = hub.alerts, hub.db
            self.assertFalse(alerts.settings()[2])
            await alerts.configure(dict(token="123456:"+"x"*35, chat="123",enabled="yes",bot="save"))
            now = datetime.now(alerts.zone)
            with db:
                db.execute("UPDATE profiles SET uid=1,label='测试' WHERE slot=1")
                for message in ("private text","ok","not run"):
                    db.execute("INSERT INTO tasks(account,gid,message,due,enabled) VALUES(1,-2,?,'00:00',1)",(message,))
            client = AsyncMock()
            client.send_message.side_effect = [TimeoutError(),None]
            with patch("checkin.asyncio.sleep",new_callable=AsyncMock):
                for tid in (1,2):
                    await tick(client,db,1,{-2:("group","private text")},now,time(0),task_id=tid)
            send.return_value = ("network error",30)
            self.assertGreaterEqual(await alerts.dispatch(),60)
            send.return_value = ("",0)
            await alerts.dispatch()
            await alerts.dispatch()
            self.assertEqual(send.await_count,2)
            text = send.await_args.args[-1]
            self.assertIn("TimeoutError",text)
            self.assertIn("测试",text)
            self.assertNotIn("private text",text)
            later = now.replace(hour=12,minute=0,second=0)
            db.execute("UPDATE bot_watch SET since=?", (int(later.timestamp())-301,))
            alerts.overdue(later)
            alerts.overdue(later+timedelta(minutes=1))
            self.assertEqual(db.execute("SELECT tid FROM bot_events WHERE delivered=0").fetchall(),[(3,)])
            await alerts.configure(dict(bot="clear"))
            await alerts.dispatch()
            self.assertEqual(send.await_count,2)
            self.assertFalse(alerts.settings()[0])
            await hub.close()

    async def test_receipt_routing(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from types import SimpleNamespace as Obj
        from portal import Accounts
        with TemporaryDirectory() as folder, patch("alerts.deliver",return_value=("",0)) as send:
            hub = Accounts(Path(folder),Path(folder),tick,"/")
            a, db = hub.alerts, hub.db
            data = dict(token="123456:"+"x"*35,chat="123",bot="save",receipts="yes")
            await a.configure(data)
            self.assertFalse(a.settings()[2])
            self.assertTrue(a.receipts_enabled())
            self.assertIn("签到回执已开启",await a.configure(data))
            now = datetime.now(a.zone)
            def event(reply=42, gid=-2, bot=True, body="签到成功，获得 8 积分"):
                return Obj(chat_id=gid,chat=Obj(title="测试群"),message=Obj(
                    reply_to_msg_id=reply,reply_to=None,raw_text=body,
                    sender=Obj(bot=bot,username="testbot")))
            c1,c2 = Mock(),Mock()
            c1.send_message = AsyncMock(return_value=Obj(id=42))
            c2.send_message = AsyncMock(return_value=Obj(id=42))
            with patch("checkin.asyncio.sleep",new_callable=AsyncMock):
                for uid, client in enumerate([c1,c2],1):
                    await a.wrap_tick(tick)(client,db,uid,{-2:("group","private command")},now,time(0),task_id=uid)
            receive = c2.add_event_handler.call_args.args[0]
            for other in [event(gid=-4),event(reply=41),event(bot=False),event(body="")]:
                await receive(other)
            await a.dispatch()
            send.assert_not_awaited()
            await receive(event())
            await receive(event())
            self.assertEqual(db.execute("SELECT account,tid FROM bot_events").fetchall(),[(2,2)])
            await a.dispatch()
            await a.dispatch()
            send.assert_awaited_once()
            text = send.await_args.args[-1]
            for value in ("签到回执","测试群","获得 8 积分","#2"):
                self.assertIn(value,text)
            self.assertNotIn("private command",text)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM bot_events").fetchone()[0],0)
            await a.configure(dict(data,receipts="",enabled="yes"))
            self.assertFalse(a.listeners)
            c1.remove_event_handler.assert_called_once()
            await hub.close()

    async def test_receipt_before_send_returns_and_send_error(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from types import SimpleNamespace as Obj
        from portal import Accounts
        with TemporaryDirectory() as folder:
            hub = Accounts(Path(folder),Path(folder),tick,"/")
            a = hub.alerts
            await a.configure(dict(token="123456:"+"x"*35,chat="123",bot="save",receipts="yes"))
            client = Mock()
            future = asyncio.get_running_loop().create_future()
            async def fast_bot(*args):
                message = Obj(raw_text="积分 +5",reply_to_msg_id=35,reply_to=None,
                              sender=Obj(bot=True,username="rewardbot"))
                fn = client.add_event_handler.call_args.args[0]
                future.set_result(asyncio.create_task(fn(Obj(chat_id=-1,chat=None,message=message))))
                await asyncio.sleep(0)
                return Obj(id=35)
            client.send_message = fast_bot
            args = (client,1,-1,5,datetime.now(a.zone),time(9),"group","签到")
            await a.send_checkin(*args)
            await future.result()
            self.assertFalse(a.listeners)
            self.assertIn("积分 +5",hub.db.execute("SELECT reason FROM bot_events").fetchone()[0])
            client.send_message = AsyncMock(side_effect=TimeoutError())
            with self.assertRaises(TimeoutError):
                await a.send_checkin(*args)
            self.assertFalse(a.listeners)
            await hub.close()

    async def test_custom_bot_hook_survives_receipt_adapter(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from types import SimpleNamespace
        from portal import Accounts
        with TemporaryDirectory() as folder:
            hub = Accounts(Path(folder),Path(folder),tick,"/")
            client = Mock()
            client.send_message = AsyncMock(return_value=SimpleNamespace(id=42))
            async def custom(client_arg,db,account,jobs,now,due,task_id=0):
                await client_arg.send_message("local-bot", "notify")
                return await tick(client_arg,db,account,jobs,now,due,task_id=task_id)
            try:
                run = hub.alerts.wrap_tick(custom)
                for tid in (1,2):
                    if tid==2:
                        await hub.alerts.configure(dict(token="123456:"+"x"*35,chat="123",bot="save",receipts="yes"))
                    with patch("checkin.asyncio.sleep",new_callable=AsyncMock):
                        await run(client,hub.db,1,{-2:("group","签到")},datetime.now(),time(0),task_id=tid)
                    self.assertEqual(client.add_event_handler.call_count,tid-1)
                self.assertEqual([c.args[0] for c in client.send_message.await_args_list],["local-bot","group"]*2)
            finally:
                await hub.close()

    async def test_notification_upgrade_keeps_old_settings(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from portal import Accounts
        with TemporaryDirectory() as folder:
            root = Path(folder)
            token = "123456:" + "x"*35
            db = sqlite3.connect(root / "history.db")
            with db:
                db.execute("""CREATE TABLE bot_settings(id INTEGER PRIMARY KEY,
                    token TEXT NOT NULL, chat TEXT NOT NULL, enabled INTEGER NOT NULL)""")
                db.execute("INSERT INTO bot_settings VALUES(1,?,?,1)", (token, "-123"))
            db.close()
            for previous in (False, True):
                hub = Accounts(root, root, tick, "/")
                try:
                    alerts = hub.alerts
                    self.assertEqual(alerts.settings(), (token, "-123", 1))
                    self.assertEqual(alerts.receipts_enabled(), previous)
                    self.assertNotIn(token, alerts.form(""))
                    await alerts.configure(dict(bot="save",chat="-123",enabled="yes",receipts="yes"))
                finally:
                    await hub.close()
