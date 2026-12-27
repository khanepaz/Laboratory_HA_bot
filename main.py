import json, pathlib, socket, sqlite3, sys, time, urllib.error, urllib.request

folder = pathlib.Path(__file__).parent


def read(name):
    path = folder / name
    return path.read_text(encoding="utf-8-sig").strip() if path.exists() else ""


API = "https://tapi.bale.ai/bot" + read("token.txt") + "/"
ADMIN = read("admin.txt")

db = sqlite3.connect(str(folder / "data.db"))
db.execute("""CREATE TABLE IF NOT EXISTS users(
    id INTEGER PRIMARY KEY, name TEXT, phone TEXT, status TEXT)""")
db.execute("""CREATE TABLE IF NOT EXISTS nodes(
    id INTEGER PRIMARY KEY AUTOINCREMENT, parent INTEGER, title TEXT)""")
db.execute("""CREATE TABLE IF NOT EXISTS files(
    id INTEGER PRIMARY KEY AUTOINCREMENT, node INTEGER, file_id TEXT, name TEXT)""")


db.execute("CREATE TABLE IF NOT EXISTS downloads(file INTEGER, user INTEGER, UNIQUE(file, user))")
db.execute("CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT)")


def set_meta(key, value):
    db.execute("INSERT OR REPLACE INTO meta VALUES(?,?)", (key, str(value)))
    db.commit()


def norm(text):
    return text.replace("ي", "ی").replace("ك", "ک").replace("\u200c", " ").lower()


def search(chat_id, text):
    """Show files whose name contains the text. False if nothing matches."""
    if len(text) < 2 or text.startswith("/"):
        return False
    found = [(i, n) for i, n in db.execute("SELECT id, name FROM files ORDER BY name")
             if norm(text) in norm(n)][:20]
    if not found:
        return False
    rows = [[{"text": "📄 " + n, "callback_data": "f:{}".format(i)}] for i, n in found]
    rows.append([{"text": "🏠 خانه", "callback_data": "m:0"}])
    send(chat_id, "🔍 نتیجهٔ جستجو:", {"inline_keyboard": rows})
    return True


def add_node(parent, title):
    return db.execute("INSERT INTO nodes(parent, title) VALUES(?,?)",
                      (parent, title)).lastrowid


if not db.execute("SELECT 1 FROM nodes").fetchone():
    mech = add_node(0, "⚙️ خواص مکانیکی")
    for t in ("📚 استانداردها", "🔧 کار با تجهیزات", "📋 دستورالعمل‌ها"):
        add_node(mech, t)
    chem = add_node(0, "🧪 شیمی")
    for t in ("💧 محلول‌های خطوط", "🟡 کروماته‌ها", "🧼 چربی‌گیرها", "🛢 روغن‌ها"):
        add_node(chem, t)
db.commit()

admin_at = 0  # the menu the admin is currently in


def show_menu(chat_id, node, message_id=None):
    row = db.execute("SELECT parent, title FROM nodes WHERE id=?", (node,)).fetchone()
    if not row:
        node, row = 0, (0, "🔬 آزمایشگاه هفت الماس")
    parent, title = row
    buttons = [{"text": t, "callback_data": "m:{}".format(i)} for i, t in db.execute(
        "SELECT id, title FROM nodes WHERE parent=? ORDER BY id", (node,))]
    rows, short = [], []
    for b in buttons:  # long names get a full row, short ones share a row
        if len(b["text"]) > 14:
            if short:
                rows.append(short)
                short = []
            rows.append([b])
        else:
            short.append(b)
            if len(short) == 2:
                rows.append(short)
                short = []
    if short:
        rows.append(short)
    rows += [[{"text": "📄 " + n, "callback_data": "f:{}".format(i)}] for i, n in db.execute(
        "SELECT id, name FROM files WHERE node=? ORDER BY name", (node,))]
    if node:
        rows.append([{"text": "⬅️ بازگشت", "callback_data": "m:{}".format(parent)},
                     {"text": "🏠 خانه", "callback_data": "m:0"}])
    data = {"chat_id": chat_id, "text": title, "reply_markup": {"inline_keyboard": rows}}
    if message_id:
        try:
            call("editMessageText", dict(data, message_id=message_id))
            return
        except Exception as e:
            print("editMessageText failed:", e)
    call("sendMessage", data)


def admin_message(chat, msg, text):
    global admin_at
    doc = msg.get("document")
    if doc:
        name = doc.get("file_name") or "فایل"
        db.execute("INSERT INTO files(node, file_id, name) VALUES(?,?,?)",
                   (admin_at, doc["file_id"], name))
    elif text.startswith("+") and text[1:].strip():
        add_node(admin_at, text[1:].strip())
    elif text.startswith("=") and text[1:].strip() and admin_at:
        db.execute("UPDATE nodes SET title=? WHERE id=?", (text[1:].strip(), admin_at))
    elif text == "-" and admin_at:
        used = db.execute("SELECT 1 FROM nodes WHERE parent=? UNION SELECT 1 FROM files WHERE node=?",
                          (admin_at, admin_at)).fetchone()
        if used:
            send(chat, "اول فایل‌ها و زیرمنوهای این بخش را حذف کنید.")
            return
        parent = db.execute("SELECT parent FROM nodes WHERE id=?", (admin_at,)).fetchone()
        db.execute("DELETE FROM nodes WHERE id=?", (admin_at,))
        admin_at = parent[0] if parent else 0
    elif text.startswith("-") and text[1:].strip():
        db.execute("DELETE FROM files WHERE node=? AND name=?", (admin_at, text[1:].strip()))
    elif search(chat, text):
        return
    db.commit()
    show_menu(chat, admin_at)


def call(method, data):
    req = urllib.request.Request(
        API + method,
        data=json.dumps(data).encode("utf-8"),
        headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=40) as r:
            response = r.read().decode("utf-8")
            return json.loads(response)
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")
        raise RuntimeError("{}: {} {}".format(method, e.code, detail)) from None


def send(chat_id, text, keyboard=None):
    data = {"chat_id": chat_id, "text": text}
    if keyboard:
        data["reply_markup"] = keyboard
    call("sendMessage", data)


def get_user(uid):
    return db.execute(
        "SELECT name, phone, status FROM users WHERE id=?", (uid,)).fetchone()


def save_user(uid, name, phone, status):
    db.execute("INSERT OR REPLACE INTO users VALUES(?,?,?,?)",
               (uid, name, phone, status))
    db.commit()


def ask_phone(chat_id):
    send(chat_id, "حالا دکمهٔ زیر را بزنید.",
         {"keyboard": [[{"text": "📱 ارسال شمارهٔ من", "request_contact": True}]],
          "resize_keyboard": True, "one_time_keyboard": True})


def on_message(msg):
    if msg["chat"].get("type", "private") != "private":
        return
    chat = msg["chat"]["id"]
    uid = msg["from"]["id"]
    text = msg.get("text", "").strip()

    if text == "/id":
        send(chat, "کد شناسهٔ شما: " + str(uid))
        return
    if not ADMIN:
        send(chat, "بازو هنوز مدیر ندارد.")
        return

    if str(uid) == ADMIN:
        admin_message(chat, msg, text)
        return

    user = get_user(uid)
    if user is None:
        save_user(uid, "", "", "name")
        send(chat, "سلام 🌷 برای درخواست عضویت، نام و نام خانوادگی خود را بنویسید.")
        return

    name, phone, status = user
    if status == "name":
        if len(text) < 3 or text.startswith("/"):
            send(chat, "لطفاً نام و نام خانوادگی خود را بنویسید.")
            return
        save_user(uid, text[:60], "", "phone")
        ask_phone(chat)
    elif status == "phone":
        contact = msg.get("contact")
        if not contact or contact.get("user_id") != uid:
            ask_phone(chat)
            return
        phone = contact["phone_number"]
        send(int(ADMIN),
             "🔔 درخواست عضویت\nنام: {}\nموبایل: {}\nکد شناسه: {}".format(name, phone, uid),
             {"inline_keyboard": [[
                 {"text": "✅ تأیید", "callback_data": "ok:{}".format(uid)},
                 {"text": "❌ رد", "callback_data": "no:{}".format(uid)}]]})
        save_user(uid, name, phone, "pending")
        send(chat, "درخواست شما ثبت شد. منتظر تأیید باشید.",
             {"remove_keyboard": True})
    elif status == "pending":
        send(chat, "درخواست شما در انتظار تأیید است.")
    elif status == "approved":
        if not search(chat, text):
            show_menu(chat, 0)
    else:
        send(chat, "درخواست شما تأیید نشده است.")


def on_button(query):
    try:
        call("answerCallbackQuery", {"callback_query_id": query["id"]})
    except Exception as e:
        print("answerCallbackQuery failed:", e)
    global admin_at
    sender = query["from"]["id"]
    is_admin = str(sender) == ADMIN
    action, _, target = query.get("data", "").partition(":")
    if action in ("m", "f"):
        user = get_user(sender)
        if not is_admin and (not user or user[2] != "approved"):
            return
        chat = query["message"]["chat"]["id"]
        if action == "m":
            if is_admin:
                admin_at = int(target)
            show_menu(chat, int(target), query["message"]["message_id"])
        else:
            row = db.execute("SELECT file_id FROM files WHERE id=?", (int(target),)).fetchone()
            if row:
                call("sendDocument", {"chat_id": chat, "document": row[0]})
                db.execute("INSERT OR IGNORE INTO downloads VALUES(?,?)", (int(target), sender))
                db.commit()
        return
    if not is_admin:
        return
    if action not in ("ok", "no"):
        return
    uid = int(target)
    user = get_user(uid)
    if not user:
        return
    name, phone, _ = user
    status = "approved" if action == "ok" else "rejected"
    save_user(uid, name, phone, status)
    send(int(ADMIN), "{}: ".format(name) + ("تأیید شد ✅" if action == "ok" else "رد شد ❌"))
    send(uid, "خوش آمدید 🌷 عضویت شما تأیید شد." if action == "ok"
         else "درخواست عضویت شما تأیید نشد.")
    if action == "ok":
        show_menu(uid, 0)


lock = socket.socket()
try:
    lock.bind(("127.0.0.1", 47653))  # only one copy of the bot can run
except OSError:
    sys.exit("The bot is already running.")

set_meta("stop", "0")
offset = 0
print("Bot is running...")
while True:
    set_meta("beat", time.time())
    if db.execute("SELECT value FROM meta WHERE key='stop'").fetchone()[0] == "1":
        try:
            call("getUpdates", {"offset": offset, "timeout": 0})
        except Exception as e:
            print("Error:", e)
        set_meta("beat", 0)
        break
    try:
        updates = call("getUpdates", {"offset": offset, "timeout": 20})["result"]
        set_meta("error", "")
        for u in updates:
            offset = u["update_id"] + 1
            try:
                if "message" in u:
                    on_message(u["message"])
                elif "callback_query" in u:
                    on_button(u["callback_query"])
            except Exception as e:
                print("Error in message:", e)
    except Exception as e:
        print("Error:", e, flush=True)
        set_meta("error", str(e)[:200])
        time.sleep(5)
