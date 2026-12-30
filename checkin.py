import argparse
import asyncio
import base64
import getpass
import io
import os
from pathlib import Path
import secrets
import sqlite3
import tomllib
from datetime import datetime
from zoneinfo import ZoneInfo

import qrcode
from telethon import TelegramClient, errors

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "private"


async def login(client):
    path = "/" + secrets.token_urlsafe(24)
    page = b""

    async def show(reader, writer):
        try:
            req = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 5)
            ok = req.startswith(f"GET {path} HTTP/".encode())
            status = "200 OK" if ok else "404 Not Found"
            body = page if ok else b""
            writer.write((f"HTTP/1.1 {status}\r\nContent-Type: text/html; charset=utf-8\r\n"
                          "Cache-Control: no-store\r\nReferrer-Policy: no-referrer\r\n"
                          "Content-Security-Policy: default-src 'none'; img-src data:; frame-ancestors 'none'\r\n"
                          "Connection: close\r\n\r\n").encode() + body)
            await writer.drain()
        except (TimeoutError, asyncio.IncompleteReadError, asyncio.LimitOverrunError, OSError):
            pass
        finally:
            writer.close()

    qr = await client.qr_login()
    async with await asyncio.start_server(show, "127.0.0.1", 0) as server:
        port = server.sockets[0].getsockname()[1]
        print(f"仅在本机打开 http://127.0.0.1:{port}{path}", flush=True)
        while True:
            buf = io.BytesIO()
            qrcode.make(qr.url).save(buf, format="PNG")
            png = base64.b64encode(buf.getvalue()).decode()
            page = f"""<!doctype html><meta charset=utf-8><meta http-equiv=refresh content=4>
            <title>Telegram 登录</title><center><h2>使用手机 Telegram 扫码</h2>
            <p>设置 → 设备 → 连接桌面设备</p><img width=340 src="data:image/png;base64,{png}">
            <p>二维码自动更新，请勿分享。扫码后回到终端查看结果并关闭本页。</p></center>""".encode()
            try:
                await qr.wait()
                return
            except TimeoutError:
                await qr.recreate()
            except errors.SessionPasswordNeededError:
                break
    await client.sign_in(password=getpass.getpass("Telegram 两步验证密码："))


async def tick(client, db, account, jobs, now, due, task_id=0):
    if now.time() < due:
        return
    for gid, job in jobs.items():
        entity, msg, *target = job
        key = (account, gid, now.date().isoformat())
        reply = target[0] if target else None
        with db:
            if not db.execute("INSERT OR IGNORE INTO attempts VALUES (?,?,?, 'pending',?)",
                              (*key,task_id)).rowcount:
                continue
            db.execute("INSERT OR REPLACE INTO attempt_info VALUES(?,?,?,?,?,?,?,hex(randomblob(16)),?)",
                       (*key, now.strftime("%H:%M:%S"), msg, reply, due.strftime("%H:%M"),task_id))
        try:
            if reply:
                original = await asyncio.wait_for(client.get_messages(entity, ids=reply), 60)
                if not original or original.chat_id != gid:
                    raise ValueError("找不到指定群消息")
            sent = await asyncio.wait_for(client.send_message(
                entity, msg, parse_mode=None, link_preview=False, reply_to=reply), 90)
            result = "已发送"
            if reply and getattr(sent, "reply_to_msg_id", None) != reply:
                result = "消息已发出，未确认引用目标，请检查群内消息"
        except errors.FloodWaitError as exc:
            if task_id > 0:
                # Telegram explicitly rejected this request. Only release this slot
                # together with a durable cooldown. Uncertain sends stay recorded.
                from panel import defer_account
                with db:
                    defer_account(db, account, exc.seconds)
                    for table in ("attempts", "attempt_info"):
                        db.execute(f"DELETE FROM {table} WHERE account=? AND gid=? AND day=? AND task_id=?",
                                   (*key, task_id))
                print(f"任务 #{task_id} 触发限流，至少等待 {exc.seconds} 秒。", flush=True)
            else:
                print(f"触发限流，停止运行，至少等待 {exc.seconds} 秒。", flush=True)
            raise
        except Exception as exc:
            result = "未确认：" + type(exc).__name__
        with db:
            db.execute("UPDATE attempts SET status=? WHERE account=? AND gid=? AND day=? AND task_id=?", (result, *key,task_id))
        print(now.date(), gid, task_id, result, flush=True)
        await asyncio.sleep(2)


async def main(mode):
    os.umask(0o077)
    DATA.mkdir(mode=0o700, exist_ok=True)
    if mode == "web":
        from portal import launch
        return await launch(ROOT, DATA, tick)
    cfg = tomllib.loads((ROOT / "config.toml").read_text("utf8"))
    if not cfg["api_id"] or not cfg["api_hash"]:
        raise SystemExit("请填写 config.toml 中的 api_id 和 api_hash")
    client = TelegramClient(str(DATA / "telegram"), cfg["api_id"], cfg["api_hash"],
                            flood_sleep_threshold=0)
    await client.connect()
    try:
        if not await client.is_user_authorized():
            if mode != "login":
                raise SystemExit("请先运行 python checkin.py login")
            await login(client)
        account = (await client.get_me()).id
        print("当前账号 ID", account)
        groups = {d.id: d async for d in client.iter_dialogs() if d.is_group}
        if mode == "login":
            for gid, dialog in groups.items():
                print(gid, repr(dialog.name))
            return
        zone = ZoneInfo(cfg["timezone"])
        due = datetime.strptime(cfg["time"], "%H:%M").time()
        jobs = []
        slots = {}
        for item in cfg["groups"]:
            gid, msg = item["id"], item["message"]
            if gid not in groups or not isinstance(msg, str) or not msg.strip():
                raise SystemExit(f"群不存在或消息无效：{gid}")
            clock = datetime.strptime(item["time"], "%H:%M").time() if "time" in item else due
            slot = slots.get(gid, 0)
            slots[gid] = slot - 1
            jobs.append((slot, clock, {gid:(groups[gid].entity, msg)}))
            print(zone, clock, gid, repr(groups[gid].name), repr(msg))
        if mode == "preview":
            print("仅预览，未发送。")
            return
        db = sqlite3.connect(DATA / "history.db")
        from panel import install
        install(db)
        print("定时任务运行中，按 Ctrl+C 退出。", flush=True)
        while True:
            for slot, clock, job in jobs:
                await tick(client, db, account, job, datetime.now(zone), clock, task_id=slot)
            await asyncio.sleep(20)
    finally:
        await client.disconnect()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["login", "preview", "run", "web"], nargs="?", default="preview")
    try:
        asyncio.run(main(parser.parse_args().mode))
    except KeyboardInterrupt:
        pass
