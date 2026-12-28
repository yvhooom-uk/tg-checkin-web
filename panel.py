import secrets
import re
from telethon import errors
import asyncio
from datetime import datetime, time
from html import escape
import sqlite3

from aiohttp import web


def install(db):
    """Migrate legacy group-level records and tasks together or roll back both."""
    with db:
        db.execute("BEGIN IMMEDIATE")
        def legacy(table):
            columns = {row[1] for row in db.execute(f"PRAGMA table_info({table})")}
            return bool(columns) and "task_id" not in columns

        old_tasks = legacy("tasks")
        if old_tasks:
            db.execute("ALTER TABLE tasks RENAME TO old_tasks")
        db.execute("""CREATE TABLE IF NOT EXISTS tasks(
            task_id INTEGER PRIMARY KEY AUTOINCREMENT, account INTEGER, gid INTEGER,
            message TEXT, reply INTEGER, due TEXT, enabled INTEGER DEFAULT 0)""")
        if old_tasks:
            db.execute("""INSERT INTO tasks(account,gid,message,reply,due,enabled)
                          SELECT account,gid,message,reply,due,enabled FROM old_tasks""")
            db.execute("DROP TABLE old_tasks")
        db.execute("CREATE INDEX IF NOT EXISTS task_owner ON tasks(account,gid)")
        for table, fields in (
            ("attempts", "status TEXT"),
            ("attempt_info", "at TEXT,body TEXT,reply INTEGER,due TEXT,token TEXT"),
            ("previous_attempts", "status TEXT,at TEXT,body TEXT,reply INTEGER,due TEXT"),
        ):
            old = legacy(table)
            if old:
                db.execute(f"ALTER TABLE {table} RENAME TO old_{table}")
            pk = "" if table == "previous_attempts" else ", PRIMARY KEY(account,gid,day,task_id)"
            db.execute(f"""CREATE TABLE IF NOT EXISTS {table}(
                account INTEGER,gid INTEGER,day TEXT,{fields},task_id INTEGER NOT NULL DEFAULT 0{pk})""")
            if old:
                db.execute(f"""INSERT INTO {table}
                    SELECT h.*,COALESCE(t.task_id,0) FROM old_{table} h
                    LEFT JOIN tasks t ON h.account=t.account AND h.gid=t.gid""")
                db.execute(f"DROP TABLE old_{table}")


def select_daily_attempt(db, key, config):
    """On explicit enable, associate today's slot with this exact configuration."""
    current = db.execute("""SELECT a.status,i.at,i.body,i.reply,i.due
        FROM attempts a LEFT JOIN attempt_info i USING(account,gid,day,task_id)
        WHERE a.account=? AND a.gid=? AND a.day=? AND a.task_id=?""", key).fetchone()
    if current:
        if current[2:] == config:
            return
        if current[0] == "pending":
            raise web.HTTPConflict(text="上次发送仍在处理或已中断，请先核对群内消息和日志。")
        db.execute("INSERT INTO previous_attempts VALUES(?,?,?,?,?,?,?,?,?)", (*key[:3], *current, key[3]))
        db.execute("DELETE FROM attempts WHERE account=? AND gid=? AND day=? AND task_id=?", key)
        db.execute("DELETE FROM attempt_info WHERE account=? AND gid=? AND day=? AND task_id=?", key)

    # Switching A -> B -> A must not send A twice, even after a restart.
    prior = db.execute("""SELECT status,at FROM previous_attempts
        WHERE account=? AND gid=? AND day=? AND task_id=? AND body=? AND reply IS ? AND due=?
        ORDER BY rowid DESC LIMIT 1""", (*key,*config)).fetchone()
    if prior:
        db.execute("INSERT INTO attempts VALUES(?,?,?,?,?)", (*key[:3],prior[0],key[3]))
        db.execute("INSERT OR REPLACE INTO attempt_info VALUES(?,?,?,?,?,?,?,hex(randomblob(16)),?)",
                   (*key[:3],prior[1],*config,key[3]))


def task_stamp(task):
    import hashlib
    return hashlib.sha256(repr(task).encode()).hexdigest()


def group_kind(dialog):
    return "超级群" if getattr(dialog, "is_channel", False) else "普通群"


async def read_link(client, groups, link):
    match = re.fullmatch(r"https://t\.me/c/([1-9]\d{0,12})/(?:[1-9]\d*/)?([1-9]\d{0,9})(?:\?single)?", link.strip())
    if not match:
        return "请粘贴 https://t.me/c/群编号/消息编号 格式的链接。"
    raw, mid = map(int, match.groups())
    gid = -(10**12 + raw)
    if mid >= 2**31:
        return "消息编号超出范围。"
    dialog = groups.get(gid)
    if dialog is None:
        async for item in client.iter_dialogs():
            if item.id == gid and item.is_channel:
                dialog = item
                break
    if not dialog:
        return "当前账号的会话列表中没有该群或频道，请核对账号及成员权限。"
    message = await client.get_messages(dialog.entity, ids=mid)
    if not message or message.chat_id != gid or message.id != mid:
        return "消息不存在、已删除或当前账号无权查看。"
    kind = group_kind(dialog) if dialog.is_group else "频道"
    body = message.raw_text or "（没有文字或媒体说明）"
    return f"{kind} · {dialog.name} · {gid} · 消息 #{mid}\n{body}"


async def find_messages(client, dialog, query):
    term = query.strip().casefold().lstrip("@")
    if not term or len(term) > 100:
        return {"error": "请输入昵称或 @用户名。"}
    items = []
    async for msg in client.iter_messages(dialog.entity, limit=1000):
        sender = msg.sender
        if not sender or msg.chat_id != dialog.id or msg.action:
            continue
        name = " ".join(filter(None, (getattr(sender, "first_name", None),
                                       getattr(sender, "last_name", None))))
        name = name or getattr(sender, "title", "") or ""
        user = getattr(sender, "username", "") or ""
        if term not in name.casefold() and term not in user.casefold():
            continue
        label = name + (" @" + user if user else "")
        items.append({"id": msg.id, "sender": label, "text": (msg.raw_text or "（媒体消息）")[:100]})
    return {"items": items}


PICKER = """
const el = id => document.getElementById(id);
const gid = el('gid'), reply = el('reply'), hits = el('hits');
function choice(box, label, select) {
  const button = document.createElement('button');
  button.type = 'button';
  button.textContent = label;
  button.onclick = select;
  box.append(button);
}
function resetSearch() {
  reply.value = '';
  hits.replaceChildren();
  el('chosen').textContent = '';
}
gid.oninput = resetSearch;
function selectGroup(value, name) {
  if (gid.value !== value) resetSearch();
  gid.value = value;
  el('chosen').textContent = name;
  el('matches').replaceChildren();
  el('groupSearch').value = '';
  el('editor').scrollIntoView({block:'start'});
}
for (const row of document.querySelectorAll('[data-group]')) {
  row.onclick = () => selectGroup(row.dataset.group, row.textContent);
}
if (el('groupSearch')) el('groupSearch').oninput = function() {
  const box = el('matches'), q = this.value.trim().toLowerCase().replace(/^@/, '');
  box.replaceChildren();
  if (!q) return;
  for (const opt of el('groups').options) {
    const label = opt.textContent + ' · ' + opt.value;
    if (label.toLowerCase().includes(q)) {
      choice(box, label, () => selectGroup(opt.value, opt.textContent));
    }
  }
  if (!box.children.length) box.textContent = '未找到已加入的群，请刷新群列表。';
};
el('find').onclick = async function() {
  const group = gid.value, term = el('nickname').value.trim();
  if (!group || !term) {
    hits.textContent = '请先选择群，再输入发言人的昵称或 @用户名。';
    return;
  }
  this.disabled = true;
  hits.textContent = '正在查询…';
  try {
    const r = await fetch(location.pathname, {method:'POST', body:new URLSearchParams({
      action:'find', gid:group, nickname:term
    })});
    const data = await r.json();
    if (gid.value !== group) return;
    if (data.error || !data.items.length) {
      hits.textContent = data.error || '最近 1000 条消息中未找到匹配的发言。';
      return;
    }
    function showPage(start) {
      const count = data.items.length;
      hits.textContent = '共 ' + count + ' 条 · 第 ' + (start/15 + 1) + '/' + Math.ceil(count/15) + ' 页';
      for (const m of data.items.slice(start, start + 15)) {
        choice(hits, m.sender + ' · #' + m.id + ' · ' + m.text, () => {
          if (gid.value !== group) return;
          reply.value = m.id;
          hits.textContent = '已选 #' + m.id + ' · ' + m.sender + ' · ' + m.text;
        });
      }
      if (start > 0) choice(hits, '上一页', () => showPage(start - 15));
      if (start + 15 < count) choice(hits, '下一页', () => showPage(start + 15));
      if (start) hits.scrollIntoView({block:'start'});
    }
    showPage(0);
  } catch {
    hits.textContent = '读取失败，请检查登录状态后再试。';
  } finally { this.disabled = false; }
};
for (const field of [el('groupSearch'), el('nickname')]) {
  if (field) field.onkeydown = event => {
    if (event.key === 'Enter' && !event.isComposing) {
      event.preventDefault();
      if (field.id === 'nickname') el('find').click();
    }
  };
}
reply.oninput = () => hits.replaceChildren();
"""


def handler_for(db, account, groups, zone, default, path, client=None):
    def tasks():
        return {r[0]: r[1:] for r in db.execute(
            "SELECT task_id,gid,message,reply,due,enabled FROM tasks WHERE account=? ORDER BY due,task_id", (account,))}

    async def handle(request):
        result = ""
        if request.method == "POST":
            if request.headers.get("Origin") != request.get("expected_origin", "http://" + request.host):
                raise web.HTTPForbidden()
            data = await request.post()
            if data.get("action") == "find":
                try:
                    dialog = groups.get(int(data.get("gid", "")))
                    if not dialog or client is None:
                        found = {"error": "请先选择已加入的群。"}
                    else:
                        found = await find_messages(client, dialog, data.get("nickname", ""))
                except errors.FloodWaitError as exc:
                    found = {"error": f"请等待 {exc.seconds} 秒后再试。"}
                except (ValueError, OSError, errors.RPCError):
                    found = {"error": "无法读取该群消息，请检查群 ID 和权限。"}
                return web.json_response(found, headers={"Cache-Control":"no-store"})
            if client is not None and data.get("action") in ("lookup", "refresh"):
                try:
                    if data["action"] == "refresh":
                        fresh = {d.id:d async for d in client.iter_dialogs() if d.is_group}
                        groups.clear()
                        groups.update(fresh)
                        result = f"已刷新，共 {len(groups)} 个群。"
                    else:
                        result = await read_link(client, groups, data.get("link", ""))
                except errors.FloodWaitError as exc:
                    result = f"请等待 {exc.seconds} 秒后重试。"
                except (errors.RPCError, OSError, ValueError, ConnectionError):
                    result = "读取失败，请检查网络、账号和访问权限。"
            else:
                try:
                    gid = int(data["gid"])
                    action = data["action"]
                    if gid not in groups and action != "delete":
                        raise ValueError
                    tid = int(data["task_id"]) if data.get("task_id") else None
                    current = tasks().get(tid)
                    if (tid is not None or action != "save") and (not current or current[0] != gid):
                        raise web.HTTPConflict(text="未找到对应任务，请刷新页面。")
                    with db:
                        if action == "save":
                            msg = data["message"].strip()
                            reply = int(data["reply"]) if data.get("reply") else None
                            due = datetime.strptime(data["due"], "%H:%M").strftime("%H:%M")
                            if not 1 <= len(msg) <= 4096 or (reply is not None and not 0 < reply < 2**31):
                                raise ValueError
                            if tid is None:
                                db.execute("""INSERT INTO tasks(account,gid,message,reply,due)
                                              VALUES(?,?,?,?,?)""", (account,gid,msg,reply,due))
                            else:
                                db.execute("""UPDATE tasks SET message=?,reply=?,due=?,enabled=0
                                              WHERE account=? AND gid=? AND task_id=?""",
                                           (msg,reply,due,account,gid,tid))
                        elif action == "again":
                            key = (account, gid, datetime.now(zone).date().isoformat(), tid)
                            if (not current or not current[4] or data.get("day") != key[2]
                                    or task_stamp(current) != data.get("stamp")):
                                raise web.HTTPConflict(text="任务或日期已改变，请刷新后确认。")
                            archived = db.execute("""INSERT INTO previous_attempts
                                SELECT a.account,a.gid,a.day,a.status,i.at,i.body,i.reply,i.due,a.task_id
                                FROM attempts a LEFT JOIN attempt_info i USING(account,gid,day,task_id)
                                WHERE a.account=? AND a.gid=? AND a.day=? AND a.task_id=? AND a.status != 'pending'
                                AND COALESCE(i.token,'legacy')=?""", (*key, data.get("record")))
                            if not archived.rowcount:
                                raise web.HTTPConflict(text="记录已更新或正在发送，请刷新后查看。")
                            db.execute("DELETE FROM attempts WHERE account=? AND gid=? AND day=? AND task_id=?", key)
                        elif action == "delete":
                            db.execute("DELETE FROM tasks WHERE account=? AND gid=? AND task_id=?", (account,gid,tid))
                        elif action in ("on", "off"):
                            changed = db.execute("""UPDATE tasks SET enabled=?
                                WHERE account=? AND gid=? AND task_id=? AND enabled!=?""",
                                (action == "on", account, gid, tid, action == "on"))
                            if action == "on" and changed.rowcount:
                                key = (account, gid, datetime.now(zone).date().isoformat(), tid)
                                select_daily_attempt(db, key, current[1:4])
                        else:
                            raise ValueError
                except (KeyError, ValueError, OverflowError):
                    raise web.HTTPBadRequest(text="请检查群 ID、时间、消息内容及回复 ID。仅支持已加入的群，加入新群后请刷新群列表。")
                raise web.HTTPSeeOther(path)

        rows = tasks()
        edit = request.query.get("edit","")
        if edit:
            if not re.fullmatch(r"[0-9]{1,19}", edit) or int(edit) not in rows:
                raise web.HTTPNotFound(text="任务不存在，请返回任务列表。")
            group, msg, reply, due, _ = rows[int(edit)]
            selected = str(group)
        else:
            selected = request.query.get("group", "")
            msg, reply, due = "", None, default.strftime("%H:%M")
        nonce = secrets.token_urlsafe(20)
        options = ""
        for g, d in groups.items():
            user = getattr(getattr(d, "entity", None), "username", None)
            title = (d.name or "") + (" @" + user if user else "")
            options += f'<option value="{g}">{group_kind(d)} · {escape(title)}</option>'
        options_ids = {str(g) for g in groups}
        listing = ""
        for kind in ("普通群", "超级群"):
            items = []
            for g, dialog in groups.items():
                if group_kind(dialog) != kind:
                    continue
                label = f"{escape(dialog.name or '')} · {g}"
                if edit:
                    items.append(f'<a href="?group={g}#editor">{label}</a>')
                else:
                    items.append(f'<button type=button data-group="{g}">{label}</button>')
            listing += f'<details class="choices category"><summary>{kind}<span>{len(items)}</span></summary>{"".join(items) or "<small>暂无已加入的群</small>"}</details>'
        now = datetime.now(zone)
        today = now.date().isoformat()
        states = {r[0]:r[1:] for r in db.execute("""SELECT a.task_id,a.status,COALESCE(i.token,'legacy'),i.at,i.body,i.reply,i.due
            FROM attempts a LEFT JOIN attempt_info i USING(account,gid,day,task_id)
            WHERE a.account=? AND a.day=?""", (account,today))}
        cards = ""
        for tid,(gid,body,target,clock,active) in rows.items():
            name = escape(groups[gid].name or "") if gid in groups else "群不可用"
            status = "已暂停，启用后开始调度"
            if active:
                status = f"今天 {clock} 等待发送" if clock > now.strftime("%H:%M") else "已到时间，等待下一轮检查"
            again = ""
            if tid in states:
                previous, record, at, old_body, old_reply, old_due = states[tid]
                previous = "处理中或上次发送中断" if previous == "pending" else previous
                if at and (old_body, old_reply, old_due) == (body,target,clock):
                    status = f"今日 {at} · {previous}"
                else:
                    status = f"今日旧记录 {at or '（配置未知）'} · {previous}"
                    if active:
                        status += " · 新配置尚未排入今天，请暂停后重新启用"
                    else:
                        status += " · 启用后按新配置检查今天的发送记录"
                if active and at and (old_body, old_reply, old_due) == (body,target,clock):
                    status += f" · 下次明天 {clock}"
                if active and gid in groups and states[tid][0] != "pending":
                    again = f"""<details><summary>今天再发一次</summary>
                    <p>确认后，今天按 {clock} 再尝试一次。若已过点，将在下一轮检查时发送。</p>
                    <form method=post><input type=hidden name=gid value="{gid}"><input type=hidden name=task_id value="{tid}">
                    <input type=hidden name=day value="{today}">
                    <input type=hidden name=stamp value="{task_stamp(rows[tid])}">
                    <input type=hidden name=record value="{record}">
                    <button name=action value=again>确认今天再发一次</button></form></details>"""
            cards += f"""<article><b>{name}</b> <small>{gid} · 任务 #{tid}</small><strong>{clock}</strong>
            <p>{'回复 #' + str(target) + ' · ' if target else ''}{escape(body)}</p>
            <form method=post><input type=hidden name=gid value="{gid}"><input type=hidden name=task_id value="{tid}">
            <span>{'● 已启用' if active else '○ 已暂停'} · {escape(status)}</span>
            <a href="?edit={tid}#editor">编辑</a> <a href="?group={gid}#editor">同群新增</a>
            <button name=action value="{'off' if active else 'on'}">{'暂停' if active else '启用'}</button>
            <button class=red name=action value=delete>删除</button></form>{again}</article>"""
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
        summary{{cursor:pointer;padding:10px 0;color:#0875bb}}.choices button,.choices a{{display:block;text-align:left;width:100%;margin:6px 0;background:#edf6ff;color:#164574;overflow-wrap:anywhere}}
        .category{{margin-top:12px}}
        .category summary,.category button,.category a{{display:flex;align-items:center;gap:12px;
        width:100%;min-height:56px;border:1px solid #bcd7ee;border-radius:13px;padding:12px 16px;
        background:#f3f8ff;color:#145788;font-size:16px;touch-action:manipulation;list-style:none}}
        .category summary::-webkit-details-marker{{display:none}}
        .category summary{{font-weight:600;user-select:none}}
        .category summary span{{border-radius:16px;background:#dfefff;color:#125787;
        padding:2px 9px;font-size:14px;text-align:center}}
        .category summary::after{{content:"";width:9px;height:9px;border:solid currentColor;
        border-width:0 2px 2px 0;transform:translateY(-2px) rotate(45deg);margin-right:4px}}
        .category[open] summary{{background:#e0efff;border-color:#6eafe5}}
        .category[open] summary::after{{transform:translateY(2px) rotate(225deg)}}
        .category button,.category a{{background:white;border-color:#d4e3ef;margin:8px 0}}
        .category small{{display:block;padding:12px 16px}}
        .category :is(summary,button,a):active{{background:#c9e6ff}}
        .category :is(summary,button,a):focus-visible{{outline:3px solid #1774be;outline-offset:2px}}
        @media(hover:hover){{.category :is(summary,button,a):hover{{border-color:#2586cd;opacity:1}}}}
        @media(max-width:740px){{main{{display:block}}}}
        </style><!--accounts--><header><b>Telegram / 群签到</b><span>账号 {account}</span>{today} · {zone} <a href="{path}">刷新状态</a></header>
        <article><form method=post>
        <input name=link type=url aria-label="消息链接" placeholder="https://t.me/c/群编号/消息编号">
        <button name=action value=lookup>读取消息</button>
        <button name=action value=refresh formnovalidate>刷新群列表</button>
        </form>{'<p>'+escape(result)+'</p>' if result else ''}{listing}</article>
        <main><section id=editor><h2>{'编辑任务 #' + edit if edit else '添加签到任务'}</h2>
        <form class=editor method=post><input type=hidden name=task_id value="{edit}">
        {"" if edit else '<label>搜索群名或 @群用户名<input type=search id=groupSearch placeholder="输入部分群名，点击结果填入 ID"></label><div class=choices id=matches></div>'}
        <small id=chosen>{escape(groups[int(selected)].name or "") if selected in options_ids else ""}</small>
        <label>群 ID<input id=gid required name=gid list=groups placeholder="选择群或输入负数 ID" value="{escape(selected)}" {'readonly' if edit else ''}></label>
        <datalist id=groups>{options}</datalist>
        <label>群内发送内容<textarea required maxlength=4096 name=message rows=3 placeholder="例如 签到 或 /checkin">{escape(msg)}</textarea></label>
        <label for=nickname>按发言人昵称查找消息</label><br>
        <small>查找所选群最近 1000 条消息，每页 15 条。请核对同名用户。</small>
        <input id=nickname placeholder="昵称或 @用户名" aria-label="发言人昵称">
        <button type=button id=find>查找发言</button>
        <div class=choices id=hits aria-live=polite></div>
        <label>回复消息 ID（可选）<br><small>直接签到请留空。回复固定消息时填链接末尾数字，不填用户 ID。</small>
        <input id=reply type=number min=1 max=2147483647 name=reply placeholder="留空直接发到群里" value="{reply or ''}"></label>
        <label>每日时间<input required type=time name=due value="{due}"></label>
        <button name=action value=save>{'保存修改并暂停' if edit else '新增并暂停'}</button> <a href="{path}">清空</a><br><br>
        <small>同一群可添加多条任务，分别启用。每条任务独立发送，即使内容相同也会分别发送。过点启用会补发。</small></form></section>
        <section><h2>我的任务 · {len(rows)}</h2>{cards or '<article>还没有任务。保存后可在这里核对群名和消息。</article>'}</section></main><script nonce="{nonce}">{PICKER}</script></html>"""
        return web.Response(text=html, content_type="text/html", headers={
            "Cache-Control":"no-store", "Referrer-Policy":"same-origin",
            "Content-Security-Policy":f"script-src 'nonce-{nonce}'; connect-src 'self'; default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'"})

    return handle


def app_for(db, account, groups, zone, default, path):
    handle = handler_for(db, account, groups, zone, default, path)
    app = web.Application(client_max_size=65536)
    app.router.add_get(path, handle)
    app.router.add_post(path, handle)
    return app


async def run_due(client, account, groups, zone, db, tick):
    ids = db.execute("""SELECT task_id FROM tasks WHERE account=? AND enabled=1
                        ORDER BY due,task_id""", (account,)).fetchall()
    for (tid,) in ids:
        # Recheck after awaiting previous sends: an operator may have paused a task.
        row = db.execute("""SELECT gid,message,reply,due FROM tasks
                            WHERE account=? AND task_id=? AND enabled=1""",
                         (account,tid)).fetchone()
        if row and row[0] in groups:
            gid, msg, reply, clock = row
            await tick(client, db, account, {gid:(groups[gid].entity,msg,reply)},
                       datetime.now(zone), time.fromisoformat(clock), task_id=tid)


async def schedule(client, account, groups, zone, db, tick):
    while True:
        await run_due(client, account, groups, zone, db, tick)
        await asyncio.sleep(15)
