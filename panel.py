import asyncio
from datetime import datetime, time
from html import escape
import sqlite3

from aiohttp import web


def install(db):
    db.execute("CREATE TABLE IF NOT EXISTS attempts(account INTEGER,gid INTEGER,day TEXT,status TEXT,PRIMARY KEY(account,gid,day))")
    db.execute("""CREATE TABLE IF NOT EXISTS tasks(
        account INTEGER, gid INTEGER, message TEXT, reply INTEGER,
        due TEXT, enabled INTEGER DEFAULT 0, PRIMARY KEY(account,gid))""")


def handler_for(db, account, groups, zone, default, path):
    def tasks():
        return {r[0]: r[1:] for r in db.execute(
            "SELECT gid,message,reply,due,enabled FROM tasks WHERE account=? ORDER BY due", (account,))}

    async def handle(request):
        if request.method == "POST":
            if request.headers.get("Origin") != request.get("expected_origin", "http://" + request.host):
                raise web.HTTPForbidden()
            data = await request.post()
            try:
                gid = int(data["gid"])
                action = data["action"]
                if gid not in groups and action != "delete":
                    raise ValueError
                with db:
                    if action == "save":
                        msg = data["message"].strip()
                        reply = int(data["reply"]) if data.get("reply") else None
                        due = datetime.strptime(data["due"], "%H:%M").strftime("%H:%M")
                        if not 1 <= len(msg) <= 4096 or (reply is not None and not 0 < reply < 2**31):
                            raise ValueError
                        db.execute("INSERT OR REPLACE INTO tasks VALUES(?,?,?,?,?,0)",
                                   (account, gid, msg, reply, due))
                    elif action == "delete":
                        db.execute("DELETE FROM tasks WHERE account=? AND gid=?", (account,gid))
                    elif action in ("on", "off"):
                        db.execute("UPDATE tasks SET enabled=? WHERE account=? AND gid=?",
                                   (action == "on", account, gid))
                    else:
                        raise ValueError
            except (KeyError, ValueError, OverflowError):
                raise web.HTTPBadRequest(text="请检查群 ID、时间、消息内容及回复 ID。仅支持已加入的群，加入新群后请重启。")
            raise web.HTTPSeeOther(path)

        rows = tasks()
        edit = request.query.get("edit","")
        msg, reply, due, _ = rows.get(int(edit) if edit.lstrip('-').isdigit() and edit.count('-') <= 1 and len(edit)<22 else None,
                                       ("", None, default.strftime("%H:%M"), 0))
        options = "".join(f'<option value="{g}">{escape(d.name or "")}</option>' for g,d in groups.items())
        today = datetime.now(zone).date().isoformat()
        states = dict(db.execute("SELECT gid,status FROM attempts WHERE account=? AND day=?", (account,today)))
        cards = ""
        for gid,(body,target,clock,active) in rows.items():
            name = escape(groups[gid].name or "") if gid in groups else "群不可用"
            status = states.get(gid, "等待发送" if active else "已暂停")
            cards += f"""<article><b>{name}</b> <small>{gid}</small><strong>{clock}</strong>
            <p>{'回复 #' + str(target) + ' · ' if target else ''}{escape(body)}</p>
            <form method=post><input type=hidden name=gid value="{gid}">
            <span>{'● 已启用' if active else '○ 已暂停'} · {escape(status) if gid in states or active else '今日未发送'}</span>
            <a href="?edit={gid}">编辑</a>
            <button name=action value="{'off' if active else 'on'}">{'暂停' if active else '启用'}</button>
            <button class=red name=action value=delete>删除</button></form></article>"""
        html = f"""<!doctype html><html lang=zh-CN><meta charset=utf-8>
        <meta name=viewport content="width=device-width,initial-scale=1"><title>Telegram 群签到</title>
        <style>
        *{{box-sizing:border-box}}body{{margin:auto;max-width:1080px;padding:5vw 20px;background:#f1f5fa;color:#162e48;font:15px/1.6 system-ui}}
        header,form:not(.editor){{display:flex;align-items:center;gap:14px;flex-wrap:wrap}}
        header{{border-bottom:1px solid #d6e1ec;padding-bottom:16px;color:#0875bb}}
        main{{display:grid;grid-template-columns: minmax(300px, 37%) 1fr;gap:28px}}
        section{{min-width:0}}article,.editor{{background:white;border:1px solid #dae5ef;border-radius:18px;padding:22px;margin-bottom:14px}}
        input,textarea,button{{font:inherit;border-radius:9px;padding:9px 12px;border:1px solid #cddce9}}
        input,textarea{{display:block;width:100%;margin:6px 0 16px}}textarea{{resize:vertical}}
        button{{background:#0576c4;color:white;border:none;cursor:pointer}}button:hover{{opacity:.8}}
        .red{{color:#b63838;background:#fff2f2}}small,span{{color:#536d85}}span{{margin-right:auto}}
        a,strong{{color:#0875bb;text-decoration:none}}strong{{float:right}}p{{white-space:pre-wrap;overflow-wrap:anywhere;background:#edf6ff;padding:14px;border-radius:10px}}
        @media(max-width:740px){{main{{display:block}}}}
        </style><header><b>Telegram / 群签到</b><span>账号 {account}</span>{today} · {zone} <a href="{path}">刷新状态</a></header>
        <main><section><h2>{'编辑' if edit else '添加'}签到任务</h2>
        <form class=editor method=post>
        <label>群 ID<input required name=gid list=groups placeholder="选择群或输入负数 ID" value="{escape(edit)}" {'readonly' if edit else ''}></label>
        <datalist id=groups>{options}</datalist>
        <label>群内发送内容<textarea required maxlength=4096 name=message rows=3 placeholder="例如 签到 或 /checkin">{escape(msg)}</textarea></label>
        <label>回复消息 ID（可选）<input type=number min=1 name=reply placeholder="留空直接发到群里" value="{reply or ''}"></label>
        <label>每日时间<input required type=time name=due value="{due}"></label>
        <button name=action value=save>保存并暂停</button> <a href="{path}">清空</a><br><br>
        <small>每群一个任务，同一群 ID 会覆盖旧配置。核对后再启用，已过时间会补发。每天每群最多尝试一次。</small></form></section>
        <section><h2>我的任务 · {len(rows)}</h2>{cards or '<article>还没有任务。保存后可在这里核对群名和消息。</article>'}</section></main></html>"""
        return web.Response(text=html, content_type="text/html", headers={
            "Cache-Control":"no-store", "Referrer-Policy":"same-origin",
            "Content-Security-Policy":"default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'"})

    return handle


def app_for(db, account, groups, zone, default, path):
    handle = handler_for(db, account, groups, zone, default, path)
    app = web.Application(client_max_size=65536)
    app.router.add_get(path, handle)
    app.router.add_post(path, handle)
    return app


async def schedule(client, account, groups, zone, db, tick):
    while True:
        for gid, dialog in groups.items():
            row = db.execute("SELECT message,reply,due FROM tasks WHERE account=? AND gid=? AND enabled=1",
                             (account,gid)).fetchone()
            if row:
                msg, reply, clock = row
                await tick(client, db, account, {gid:(dialog.entity,msg,reply)},
                           datetime.now(zone), time.fromisoformat(clock))
        await asyncio.sleep(15)
