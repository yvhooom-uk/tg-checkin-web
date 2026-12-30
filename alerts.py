"""Optional notifications for the web scheduler. Never log Bot API URLs."""
import asyncio
from datetime import datetime, timedelta
from html import escape
import re
import tomllib
from zoneinfo import ZoneInfo

from aiohttp import ClientSession, ClientTimeout, web

from telethon import events
from panel import cooldown


async def deliver(token, chat, text):
    try:
        async with ClientSession(timeout=ClientTimeout(total=10)) as session:
            async with session.post(f"https://api.telegram.org/bot{token}/sendMessage",
                    json={"chat_id": chat, "text": text, "disable_web_page_preview": True},
                    allow_redirects=False) as response:
                data = await response.json()
                if data.get("ok") is True:
                    return "", 0
                if response.status == 429:
                    return "Bot 被限流，请稍后再试", int(data.get("parameters", {}).get("retry_after", 60))
                return "发送失败，请检查 Token、Chat ID 和机器人的发言权限", 60
    except Exception:
        return "无法连接 Telegram Bot API，请检查网络和配置", 60


class Alerts:
    def __init__(self, db, root):
        self.db = db
        self.listeners = {}
        self.problem = ""
        config = root / "config.toml"
        cfg = tomllib.loads(config.read_text("utf8")) if config.exists() else {}
        self.zone = ZoneInfo(cfg.get("timezone","Asia/Shanghai"))
        with db:
            db.execute("""CREATE TABLE IF NOT EXISTS bot_settings(
                id INTEGER PRIMARY KEY, token TEXT NOT NULL, chat TEXT NOT NULL, enabled INTEGER NOT NULL)""")
            if "receipts" not in {r[1] for r in db.execute("PRAGMA table_info(bot_settings)")}:
                db.execute("ALTER TABLE bot_settings ADD COLUMN receipts INTEGER NOT NULL DEFAULT 0")
            db.execute("""CREATE TABLE IF NOT EXISTS bot_events(
                event TEXT PRIMARY KEY, account INTEGER, tid INTEGER, day TEXT, due TEXT,
                reason TEXT, delivered INTEGER DEFAULT 0)""")
            db.execute("CREATE TABLE IF NOT EXISTS bot_watch(tid INTEGER PRIMARY KEY, since INTEGER)")
            db.execute("""CREATE TRIGGER IF NOT EXISTS bot_watch_enabled AFTER UPDATE OF enabled ON tasks
                BEGIN DELETE FROM bot_watch WHERE tid=NEW.task_id; END""")
            db.execute("""CREATE TRIGGER IF NOT EXISTS bot_watch_deleted AFTER DELETE ON tasks
                BEGIN DELETE FROM bot_watch WHERE tid=OLD.task_id; END""")
            # Capture final outcomes in the scheduler's transaction, including near midnight.
            db.execute("""CREATE TRIGGER IF NOT EXISTS bot_failure AFTER UPDATE OF status ON attempts
                WHEN NEW.task_id>0 AND NEW.status NOT IN ('pending','已发送')
                AND EXISTS(SELECT 1 FROM bot_settings WHERE enabled=1)
                BEGIN
                  INSERT OR IGNORE INTO bot_events(event,account,tid,day,due,reason)
                  SELECT i.token,NEW.account,NEW.task_id,NEW.day,i.due,NEW.status
                  FROM attempt_info i WHERE i.account=NEW.account AND i.gid=NEW.gid
                  AND i.day=NEW.day AND i.task_id=NEW.task_id;
                END""")

    def settings(self):
        return self.db.execute("SELECT token,chat,enabled FROM bot_settings WHERE id=1").fetchone() or ("","",0)

    def receipts_enabled(self):
        row = self.db.execute("SELECT receipts FROM bot_settings WHERE id=1").fetchone()
        return bool(row and row[0])

    def stop_receipts(self, client=None):
        for remove, owner in list(self.listeners.items()):
            if client is None or client is owner:
                remove()

    def wrap_tick(self, tick):
        """Keep the original scheduler callback contract, including local Bot hooks."""
        async def run(client, db, account, jobs, now, due, task_id=0):
            if len(jobs) == 1 and now.time() >= due and self.receipts_enabled():
                gid, (entity, text, *_) = next(iter(jobs.items()))
                client = ReceiptClient(client, self, account, gid, task_id, now, due, entity, text)
            return await tick(client, db, account, jobs, now, due, task_id=task_id)
        return run

    async def send_checkin(self, client, account, gid, tid, now, due, entity, msg, **kwargs):
        """Listen before sending: a very fast bot may reply before send_message returns."""
        if not self.receipts_enabled():
            return await client.send_message(entity, msg, **kwargs)
        loop = asyncio.get_running_loop()
        target = loop.create_future()
        timer = None

        def remove():
            if self.listeners.pop(remove, None) is None:
                return
            if timer:
                timer.cancel()
            if not target.done():
                target.set_result(None)
            client.remove_event_handler(receive)

        async def receive(event):
            m = event.message
            if (event.chat_id != gid or not m.reply_to_msg_id or not m.raw_text
                    or getattr(m, "noforwards", False)
                    or getattr(event.chat, "noforwards", False)
                    or getattr(m.reply_to, "reply_to_peer_id", None)):
                return
            if await asyncio.shield(target) != m.reply_to_msg_id or remove not in self.listeners:
                return
            try:
                sender = m.sender or await asyncio.wait_for(m.get_sender(), 5)
                if not getattr(sender, "bot", False) or remove not in self.listeners:
                    return
                body = m.raw_text.strip()
                if not body:
                    return
                title = (getattr(event.chat, "title", None) or "群聊")[:80]
                name = (getattr(sender, "username", None) or sender.first_name or "Bot")[:64]
                excerpt = body[:1500] + ("…" if len(body)>1500 else "")
                key = f"receipt:{account}:{gid}:{m.reply_to_msg_id}"
                with self.db:
                    self.db.execute("""INSERT OR IGNORE INTO bot_events(event,account,tid,day,due,reason)
                        VALUES(?,?,?,?,?,?)""", (key,account,tid,now.date().isoformat(),due.strftime("%H:%M"),
                            f"群组：{title}\n机器人：{name}\n\n{excerpt}"))
                remove()
            except Exception as exc:
                print("读取签到回执失败", type(exc).__name__, flush=True)

        client.add_event_handler(receive, events.NewMessage(incoming=True))
        self.listeners[remove] = client
        try:
            sent = await client.send_message(entity, msg, **kwargs)
            if not target.done() and getattr(sent, "id", None):
                target.set_result(sent.id)
                timer = loop.call_later(90, remove)
            return sent
        finally:
            if timer is None:
                remove()

    async def configure(self, data):
        token, chat, enabled = self.settings()
        action = data.get("bot")
        if action == "clear":
            self.stop_receipts()
            with self.db:
                self.db.execute("DELETE FROM bot_settings")
                self.db.execute("DELETE FROM bot_events")
                self.db.execute("DELETE FROM bot_watch")
            self.problem = ""
            return "已关闭并清除配置。"
        if action not in ("test","save"):
            raise web.HTTPBadRequest()
        token = data.get("token","").strip() or token
        chat = data.get("chat","").strip()
        if not re.fullmatch(r"[0-9]{5,16}:[A-Za-z0-9_-]{25,100}", token):
            return "请填写 BotFather 提供的完整 Bot Token。"
        if not re.fullmatch(r"-?[1-9][0-9]{0,18}", chat):
            return "请输入数字 Chat ID，群组 ID 请保留负号。"
        if action == "test":
            error, _ = await deliver(token, chat, "群签到 · 测试提醒\n机器人连接正常。")
            return error or "测试消息已发送。测试不会保存配置，如有更改请重新填写并保存。"
        on = int(data.get("enabled") == "yes")
        receipts = int(data.get("receipts") == "yes")
        changed = (token, chat) != self.settings()[:2]
        if changed or not receipts:
            self.stop_receipts()
        with self.db:
            if changed or not on:
                self.db.execute("DELETE FROM bot_events WHERE delivered=0 AND event NOT LIKE 'receipt:%'")
                self.db.execute("DELETE FROM bot_watch")
            if changed or not receipts:
                self.db.execute("DELETE FROM bot_events WHERE event LIKE 'receipt:%'")
            self.db.execute("""INSERT OR REPLACE INTO bot_settings(id,token,chat,enabled,receipts)
                VALUES(1,?,?,?,?)""", (token,chat,on,receipts))
        self.problem = ""
        return "配置已保存。" + ("失败提醒已开启。" if on else "") + ("签到回执已开启。" if receipts else "")

    def form(self, message):
        token, chat, enabled = self.settings()
        receipts = self.receipts_enabled()
        return f"""<h1>通知设置</h1>
        <p>失败提醒{'已开' if enabled else '已关'} · 签到回执{'已开' if receipts else '已关'}</p>
        <p role=status>{escape(message or self.problem)}</p>
        <small>在 Telegram 找 @BotFather，发送 /newbot 创建机器人。先向自己的机器人发 /start，再填接收消息的 Chat ID。</small>
        <form method=post><input type=hidden name=account_action value=alerts>
        <label>Bot Token<input type=password name=token autocomplete=new-password
          placeholder="{'已保存，留空沿用' if token else '粘贴 BotFather 提供的 Token'}"></label>
        <label>接收者 Chat ID<input name=chat value="{escape(chat)}" placeholder="个人或群组的数字 ID"></label>
        <small>发给自己可用账号页的 Telegram ID。发到群里请先把机器人加入群组并允许发言。</small>
        <label class=row style="margin:16px 0"><input type=checkbox name=enabled value=yes
          style="width:20px;height:20px;min-height:0;margin:0" {'checked' if enabled or not token else ''}>开启失败和超时提醒</label>
        <small>发送异常或到点 5 分钟仍未执行时通知。包含账号备注或昵称、任务编号、时间和原因，不含签到正文。</small>
        <label class=row style="margin:16px 0"><input type=checkbox name=receipts value=yes
          style="width:20px;height:20px;min-height:0;margin:0" {'checked' if receipts else ''}>推送群机器人的签到回执</label>
        <small>所有账号共用。推送签到后 90 秒内群机器人直接回复的首条文字，包含群名和奖励信息。仅使用可信接收者。</small>
        <button class=primary name=bot value=save>保存配置</button>
        <button name=bot value=test>发送测试消息</button>
        {'<button class=red name=bot value=clear>关闭并清除配置</button>' if token else ''}
        </form>"""

    def overdue(self, now):
        # Also catch tasks with no running Telegram client. Look back across midnight.
        with self.db:
            self.db.execute("DELETE FROM bot_events WHERE day<?", ((now.date()-timedelta(days=7)).isoformat(),))
            self.db.execute("""INSERT OR IGNORE INTO bot_watch
                SELECT task_id, ? FROM tasks WHERE enabled=1""", (int(now.timestamp()),))
            for day in [now.date(), now.date()-timedelta(days=1)]:
                if day != now.date() and now.hour != 0:
                    continue
                rows = self.db.execute("""SELECT t.account,t.task_id,t.due,a.status,i.at,w.since
                    FROM tasks t JOIN bot_watch w ON t.task_id=w.tid LEFT JOIN attempts a ON a.account=t.account AND a.gid=t.gid
                    AND a.task_id=t.task_id AND a.day=?
                    LEFT JOIN attempt_info i ON i.account=a.account AND i.gid=a.gid
                    AND i.task_id=a.task_id AND i.day=a.day
                    WHERE t.enabled=1 AND (a.status IS NULL OR a.status='pending')""", (day.isoformat(),))
                for uid, tid, due, status, started, since in rows:
                    scheduled = datetime.fromisoformat(f"{day}T{started or due}").replace(tzinfo=self.zone)
                    if day != now.date() and since > scheduled.timestamp():
                        continue
                    if now.timestamp() - max(scheduled.timestamp(),since) < 300:
                        continue
                    if day != now.date() and scheduled.hour != 23:
                        continue
                    reason = "发送超过 5 分钟仍未确认，请先核对群消息" if status else "到点 5 分钟仍未执行，请检查账号连接和群列表"
                    if cooldown(self.db, uid):
                        reason = "Telegram 限流，等待自动恢复"
                    self.db.execute("""INSERT OR IGNORE INTO bot_events(event,account,tid,day,due,reason)
                        VALUES(?,?,?,?,?,?)""",(f"late:{day}:{tid}:{due}",uid,tid,day.isoformat(),due,reason))

    async def dispatch(self):
        config = self.settings()
        token, chat, enabled = config
        if not enabled and not self.receipts_enabled():
            return 15
        if enabled:
            self.overdue(datetime.now(self.zone))
        else:
            with self.db:
                self.db.execute("DELETE FROM bot_events WHERE day<?",
                    ((datetime.now(self.zone).date()-timedelta(days=7)).isoformat(),))
        row = self.db.execute("""SELECT e.event,e.tid,e.day,e.due,e.reason,COALESCE(n.note,p.label,'未命名')
            FROM bot_events e LEFT JOIN profiles p ON p.uid=e.account
            LEFT JOIN account_notes n ON n.uid=e.account WHERE e.delivered=0 ORDER BY e.rowid LIMIT 1""").fetchone()
        if not row:
            return 10
        key, tid, day, due, reason, label = row
        receipt = key.startswith("receipt:")
        title = "签到回执" if receipt else "任务异常"
        details = reason if receipt else "原因：" + reason
        text = f"群签到 · {title}\n账号：{label[:60]}\n任务：#{tid} · {day} {due} ({self.zone})\n{details}"
        error, wait = await deliver(token, chat, text)
        if config != self.settings():
            return 2
        self.problem = error
        if error:
            print("Bot 提醒发送失败，稍后重试", flush=True)
            return max(60,wait)
        with self.db:
            if receipt:
                self.db.execute("DELETE FROM bot_events WHERE event=?", (key,))
            else:
                self.db.execute("UPDATE bot_events SET delivered=1 WHERE event=?", (key,))
        return 2

    async def run(self):
        while True:
            try:
                delay = await self.dispatch()
            except Exception as exc:
                print("Bot 提醒异常", type(exc).__name__, flush=True)
                delay = 60
            await asyncio.sleep(delay)


class ReceiptClient:
    """Per-task adapter. Other calls, including separate Bot sends, pass through."""
    def __init__(self, client, alerts, account, gid, tid, now, due, entity, text):
        self._client = client
        self._alerts = alerts
        self._context = (account, gid, tid, now, due)
        self._entity = entity
        self._text = text

    def __getattr__(self, name):
        return getattr(self._client, name)

    async def send_message(self, entity, message="", *args, **kwargs):
        if not args and entity is self._entity and message == self._text:
            return await self._alerts.send_checkin(self._client, *self._context, entity, message, **kwargs)
        return await self._client.send_message(entity, message, *args, **kwargs)
