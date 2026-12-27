import http.client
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

# Announcement history. This table is added automatically to existing databases.
db.execute("""CREATE TABLE IF NOT EXISTS announcements(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    text TEXT NOT NULL,
    created_at TEXT NOT NULL,
    total INTEGER NOT NULL DEFAULT 0,
    sent INTEGER NOT NULL DEFAULT 0,
    failed INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'sending'
)""")
db.commit()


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
admin_state = {}  # temporary conversation state for the admin
admin_drafts = {}  # unsent announcement drafts, keyed by admin user id


def show_admin_panel(chat_id, message_id=None):
    text = "🔐 پنل مدیریت بازوی آزمایشگاه\n\nیکی از بخش‌های زیر را انتخاب کنید:"
    keyboard = {"inline_keyboard": [
        [{"text": "👥 مدیریت کاربران", "callback_data": "u:home"}],
        [{"text": "📢 مدیریت اطلاعیه‌ها", "callback_data": "a:news"}],
        [{"text": "🕘 تاریخچه اطلاعیه‌ها", "callback_data": "a:history"}],
        [{"text": "📁 مدیریت منوها و فایل‌ها", "callback_data": "a:menu"}]
    ]}
    if message_id:
        try:
            call("editMessageText", {
                "chat_id": chat_id,
                "message_id": message_id,
                "text": text,
                "reply_markup": keyboard
            })
            return
        except Exception as e:
            print("edit admin panel failed:", e)
    send(chat_id, text, keyboard)


def show_announcement_menu(chat_id):
    count = db.execute(
        "SELECT COUNT(*) FROM users WHERE status='approved'"
    ).fetchone()[0]
    text = "📢 مدیریت اطلاعیه‌ها\n\n"
    text += "تعداد کاربران تأییدشده: {}\n\n".format(count)
    text += "برای ثبت اطلاعیه جدید، دکمه زیر را بزنید."
    keyboard = {"inline_keyboard": [
        [{"text": "✏️ ثبت اطلاعیه جدید", "callback_data": "a:new"}],
        [{"text": "🕘 تاریخچه اطلاعیه‌ها", "callback_data": "a:history"}],
        [{"text": "⬅️ بازگشت به پنل", "callback_data": "a:panel"}]
    ]}
    send(chat_id, text, keyboard)


def show_announcement_history(chat_id):
    rows = db.execute(
        "SELECT id, created_at, total, sent, failed, status "
        "FROM announcements ORDER BY id DESC LIMIT 10"
    ).fetchall()
    if not rows:
        text = "🕘 هنوز اطلاعیه‌ای ثبت نشده است."
    else:
        parts = ["🕘 آخرین اطلاعیه‌ها (حداکثر ۱۰ مورد):"]
        for row in rows:
            aid, created_at, total, sent_count, failed, status = row
            if status == "sent":
                state = "کامل"
            elif status == "partial":
                state = "ناقص"
            else:
                state = "ناموفق/ناتمام"
            parts.append(
                "\n#{0} | {1}\nموفق: {2} | ناموفق: {3} | کل: {4} | وضعیت: {5}".format(
                    aid, created_at, sent_count, failed, total, state)
            )
        text = "\n".join(parts)
    send(chat_id, text, {"inline_keyboard": [[
        {"text": "⬅️ بازگشت به اطلاعیه‌ها", "callback_data": "a:news"},
        {"text": "🏠 پنل مدیریت", "callback_data": "a:panel"}
    ]]})


def begin_announcement(chat_id, admin_id):
    admin_state[admin_id] = "announcement_draft"
    admin_drafts.pop(admin_id, None)
    send(chat_id,
         "متن اطلاعیه را در یک پیام ارسال کنید.\n\n"
         "برای انصراف، /cancel را بفرستید.\n"
         "حداکثر طول متن ۳۵۰۰ نویسه است.")


def preview_announcement(chat_id, admin_id, text):
    count = db.execute(
        "SELECT COUNT(*) FROM users WHERE status='approved'"
    ).fetchone()[0]
    admin_drafts[admin_id] = text
    keyboard = {"inline_keyboard": [
        [{"text": "✅ تأیید و ارسال برای همه اعضا", "callback_data": "a:send"}],
        [{"text": "✏️ ویرایش متن", "callback_data": "a:edit"},
         {"text": "❌ لغو", "callback_data": "a:cancel"}]
    ]}
    send(chat_id,
         "👁 پیش‌نمایش اطلاعیه\n\n📢 اطلاعیه\n\n" + text +
         "\n\nگیرندگان: {} کاربر تأییدشده\n\n".format(count) +
         "در صورت تأیید، ارسال آغاز می‌شود.", keyboard)


def broadcast_from_bot(chat_id, admin_id):
    text = admin_drafts.pop(admin_id, None)
    if not text:
        send(chat_id, "اطلاعیه‌ای برای ارسال وجود ندارد یا قبلاً ارسال/لغو شده است.")
        return

    users = [row[0] for row in db.execute(
        "SELECT id FROM users WHERE status='approved' ORDER BY id"
    ).fetchall()]
    if not users:
        send(chat_id, "هیچ کاربر تأییدشده‌ای برای دریافت اطلاعیه وجود ندارد.")
        return

    created_at = time.strftime("%Y-%m-%d %H:%M:%S")
    cur = db.execute(
        "INSERT INTO announcements(text, created_at, total, status) "
        "VALUES(?,?,?,'sending')",
        (text, created_at, len(users))
    )
    announcement_id = cur.lastrowid
    db.commit()

    send(chat_id,
         "⏳ ارسال اطلاعیه شماره #{} آغاز شد.\nتعداد گیرندگان: {}".format(
             announcement_id, len(users)))

    sent_count = 0
    failed_count = 0
    for uid in users:
        try:
            send(uid, "📢 اطلاعیه\n\n" + text)
            sent_count += 1
        except Exception as e:
            failed_count += 1
            print("announcement send failed:", uid, e)
        # Conservative pacing to reduce the chance of API rate limiting.
        time.sleep(0.1)

    if failed_count == 0:
        status = "sent"
    elif sent_count == 0:
        status = "failed"
    else:
        status = "partial"

    db.execute(
        "UPDATE announcements SET sent=?, failed=?, status=? WHERE id=?",
        (sent_count, failed_count, status, announcement_id)
    )
    db.commit()

    send(chat_id,
         "✅ عملیات ارسال اطلاعیه تمام شد.\n\n"
         "شماره اطلاعیه: #{}\n"
         "ارسال موفق: {}\n"
         "ارسال ناموفق: {}\n"
         "تعداد کل: {}".format(
             announcement_id, sent_count, failed_count, len(users)),
         {"inline_keyboard": [
             [{"text": "🕘 تاریخچه اطلاعیه‌ها", "callback_data": "a:history"}],
             [{"text": "🏠 پنل مدیریت", "callback_data": "a:panel"}]
         ]})



USER_STATUS_LABELS = {
    "name": "در حال ثبت نام",
    "phone": "در انتظار شماره تماس",
    "pending": "در انتظار تأیید",
    "approved": "تأییدشده",
    "rejected": "ردشده",
    "blocked": "مسدودشده"
}


def show_user_management(chat_id):
    counts = dict(db.execute("SELECT status, COUNT(*) FROM users GROUP BY status").fetchall())
    total = sum(counts.values())
    text = "👥 مدیریت کاربران\n\n"
    text += "کل کاربران: {}\n".format(total)
    text += "در انتظار تأیید: {}\n".format(counts.get("pending", 0))
    text += "تأییدشده: {}\n".format(counts.get("approved", 0))
    text += "ردشده: {}\n".format(counts.get("rejected", 0))
    text += "مسدودشده: {}".format(counts.get("blocked", 0))
    keyboard = {"inline_keyboard": [
        [{"text": "⏳ درخواست‌های در انتظار", "callback_data": "u:list:pending:0"}],
        [{"text": "✅ کاربران تأییدشده", "callback_data": "u:list:approved:0"}],
        [{"text": "🚫 کاربران مسدودشده", "callback_data": "u:list:blocked:0"}],
        [{"text": "❌ درخواست‌های ردشده", "callback_data": "u:list:rejected:0"}],
        [{"text": "📋 همه کاربران", "callback_data": "u:list:all:0"}],
        [{"text": "🔎 جستجوی کاربر", "callback_data": "u:search"}],
        [{"text": "⬅️ بازگشت به پنل", "callback_data": "a:panel"}]
    ]}
    send(chat_id, text, keyboard)


def show_user_list(chat_id, status, page=0, message_id=None):
    page = max(0, int(page))
    page_size = 8
    if status == "all":
        total = db.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        rows = db.execute(
            "SELECT id, name, phone, status FROM users ORDER BY id DESC LIMIT ? OFFSET ?",
            (page_size, page * page_size)).fetchall()
    else:
        total = db.execute("SELECT COUNT(*) FROM users WHERE status=?", (status,)).fetchone()[0]
        rows = db.execute(
            "SELECT id, name, phone, status FROM users WHERE status=? ORDER BY id DESC LIMIT ? OFFSET ?",
            (status, page_size, page * page_size)).fetchall()
    title = "همه کاربران" if status == "all" else USER_STATUS_LABELS.get(status, status)
    lines = ["👥 {} | تعداد: {}".format(title, total)]
    buttons = []
    for uid, name, phone, user_status in rows:
        label = name or "بدون نام"
        label = label[:22]
        buttons.append([{"text": "{} | {} | {}".format(label, uid, USER_STATUS_LABELS.get(user_status, user_status)),
                         "callback_data": "u:view:{}".format(uid)}])
    if not rows:
        lines.append("\nکاربری در این بخش وجود ندارد.")
    if page > 0:
        buttons.append([{"text": "⬅️ صفحه قبل", "callback_data": "u:list:{}:{}".format(status, page - 1)}])
    if (page + 1) * page_size < total:
        buttons.append([{"text": "صفحه بعد ➡️", "callback_data": "u:list:{}:{}".format(status, page + 1)}])
    buttons.append([{"text": "⬅️ مدیریت کاربران", "callback_data": "u:home"}])
    data = {"chat_id": chat_id, "text": "\n".join(lines), "reply_markup": {"inline_keyboard": buttons}}
    if message_id:
        try:
            call("editMessageText", dict(data, message_id=message_id))
            return
        except Exception as e:
            print("edit user list failed:", e)
    call("sendMessage", data)


def show_user_detail(chat_id, uid, message_id=None):
    row = db.execute("SELECT id, name, phone, status FROM users WHERE id=?", (uid,)).fetchone()
    if not row:
        send(chat_id, "کاربر موردنظر پیدا نشد.", {"inline_keyboard": [[
            {"text": "⬅️ مدیریت کاربران", "callback_data": "u:home"}]]})
        return
    uid, name, phone, status = row
    downloads = db.execute("SELECT COUNT(*) FROM downloads WHERE user=?", (uid,)).fetchone()[0]
    text = ("👤 جزئیات کاربر\n\n"
            "نام: {0}\nشماره تماس: {1}\nشناسه بله: {2}\n"
            "وضعیت: {3}\nتعداد فایل‌های دریافت‌شده: {4}").format(
                name or "ثبت نشده", phone or "ثبت نشده", uid,
                USER_STATUS_LABELS.get(status, status), downloads)
    buttons = []
    if status in ("pending", "rejected", "name", "phone"):
        buttons.append([{"text": "✅ تأیید عضویت", "callback_data": "u:status:approved:{}".format(uid)}])
    if status == "approved":
        buttons.append([{"text": "🚫 مسدود کردن کاربر", "callback_data": "u:status:blocked:{}".format(uid)}])
    elif status == "blocked":
        buttons.append([{"text": "🔓 رفع مسدودی و فعال‌سازی", "callback_data": "u:status:approved:{}".format(uid)}])
    if status != "rejected":
        buttons.append([{"text": "❌ رد درخواست عضویت", "callback_data": "u:status:rejected:{}".format(uid)}])
    buttons.append([{"text": "⬅️ بازگشت به فهرست", "callback_data": "u:list:all:0"}])
    buttons.append([{"text": "🏠 مدیریت کاربران", "callback_data": "u:home"}])
    data = {"chat_id": chat_id, "text": text, "reply_markup": {"inline_keyboard": buttons}}
    if message_id:
        try:
            call("editMessageText", dict(data, message_id=message_id))
            return
        except Exception as e:
            print("edit user detail failed:", e)
    call("sendMessage", data)


def search_users(chat_id, term):
    term = term.strip()
    if len(term) < 2:
        send(chat_id, "برای جستجو حداقل دو نویسه وارد کنید.")
        return
    like = "%" + term + "%"
    rows = db.execute(
        "SELECT id, name, phone, status FROM users "
        "WHERE CAST(id AS TEXT) LIKE ? OR name LIKE ? OR phone LIKE ? "
        "ORDER BY id DESC LIMIT 10", (like, like, like)).fetchall()
    if not rows:
        send(chat_id, "کاربری با این مشخصات پیدا نشد.", {"inline_keyboard": [[
            {"text": "🔎 جستجوی دوباره", "callback_data": "u:search"},
            {"text": "⬅️ مدیریت کاربران", "callback_data": "u:home"}]]})
        return
    buttons = []
    for uid, name, phone, status in rows:
        buttons.append([{"text": "{} | {} | {}".format(name or "بدون نام", uid,
                         USER_STATUS_LABELS.get(status, status)),
                         "callback_data": "u:view:{}".format(uid)}])
    buttons.append([{"text": "🔎 جستجوی دوباره", "callback_data": "u:search"}])
    buttons.append([{"text": "⬅️ مدیریت کاربران", "callback_data": "u:home"}])
    send(chat_id, "🔍 نتایج جستجو (حداکثر ۱۰ مورد):", {"inline_keyboard": buttons})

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
    if ADMIN and str(chat_id) == ADMIN:
        rows.append([{"text": "📢 مدیریت اطلاعیه‌ها", "callback_data": "a:news"},
                     {"text": "⚙️ پنل مدیریت", "callback_data": "a:panel"}])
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




# Persistent HTTPS connection
API_HOST = "tapi.bale.ai"
API_PATH = "/bot" + read("token.txt") + "/"
_https_conn = None


def call(method, data):
    global _https_conn

    start_time = time.time()

    if _https_conn is None:
        _https_conn = http.client.HTTPSConnection(
            API_HOST,
            timeout=40
        )

    try:
        body = json.dumps(data).encode("utf-8")

        _https_conn.request(
            "POST",
            API_PATH + method,
            body=body,
            headers={
                "Content-Type": "application/json",
                "Connection": "keep-alive"
            }
        )

        response = _https_conn.getresponse()
        response_body = response.read().decode("utf-8")

    except Exception as e:
        # Discard broken connection.
        # The next API call will establish a new connection.
        try:
            if _https_conn:
                _https_conn.close()
        except Exception:
            pass

        _https_conn = None

        elapsed = time.time() - start_time

        print(
            "[API CONNECTION ERROR] {} | {:.3f} sec | {}".format(
                method, elapsed, str(e)
            ),
            flush=True
        )

        raise

    elapsed = time.time() - start_time

    print(
        "[API] {} | {:.3f} sec".format(method, elapsed),
        flush=True
    )

    if response.status >= 400:
        print(
            "[API HTTP ERROR] {} | HTTP {} | {}".format(
                method, response.status, response_body
            ),
            flush=True
        )

        raise RuntimeError(
            "{}: HTTP {} {}".format(
                method, response.status, response_body
            )
        )

    try:
        result = json.loads(response_body)
    except Exception as e:
        raise RuntimeError(
            "{}: Invalid JSON response: {}".format(method, str(e))
        )

    if result.get("ok") is False:
        raise RuntimeError(
            "{}: {}".format(
                method,
                result.get("description", "API error")
            )
        )

    return result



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
        state = admin_state.get(uid)
        if state == "user_search":
            admin_state.pop(uid, None)
            if text == "/cancel":
                show_user_management(chat)
            else:
                search_users(chat, text)
            return
        if state == "announcement_draft":
            if text == "/cancel":
                admin_state.pop(uid, None)
                admin_drafts.pop(uid, None)
                send(chat, "ثبت اطلاعیه لغو شد.", {"inline_keyboard": [[
                    {"text": "🏠 پنل مدیریت", "callback_data": "a:panel"}]]})
                return
            if not text:
                send(chat, "متن اطلاعیه خالی است. متن را ارسال کنید یا /cancel بفرستید.")
                return
            if len(text) > 3500:
                send(chat, "متن بیش از ۳۵۰۰ نویسه است. لطفاً کوتاه‌تر ارسال کنید.")
                return
            admin_state.pop(uid, None)
            preview_announcement(chat, uid, text)
            return

        if text in ("/start", "/admin", "پنل مدیریت", "بازگشت به پنل"):
            show_admin_panel(chat)
            return
        if text == "اطلاعیه":
            show_announcement_menu(chat)
            return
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
    elif status == "blocked":
        send(chat, "دسترسی شما به بازو غیرفعال شده است. برای پیگیری با مدیر آزمایشگاه تماس بگیرید.")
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

    # All announcement and admin-panel actions are restricted to the configured admin.
    if action == "u":
        if not is_admin:
            return
        chat = query["message"]["chat"]["id"]
        message_id = query["message"].get("message_id")
        parts = target.split(":")
        if parts[0] == "home":
            show_user_management(chat)
        elif parts[0] == "list" and len(parts) == 3:
            show_user_list(chat, parts[1], int(parts[2]), message_id)
        elif parts[0] == "view" and len(parts) == 2:
            show_user_detail(chat, int(parts[1]), message_id)
        elif parts[0] == "search":
            admin_state[sender] = "user_search"
            send(chat, "نام، شماره تماس یا شناسه بله کاربر را ارسال کنید.\nبرای انصراف /cancel را بفرستید.")
        elif parts[0] == "status" and len(parts) == 3:
            new_status = parts[1]
            uid = int(parts[2])
            if new_status not in ("approved", "rejected", "blocked"):
                return
            user = get_user(uid)
            if not user:
                send(chat, "کاربر موردنظر پیدا نشد.")
                return
            name, phone, old_status = user
            save_user(uid, name, phone, new_status)
            if new_status == "approved":
                send(uid, "عضویت شما تأیید/فعال شد. خوش آمدید.")
                show_menu(uid, 0)
            elif new_status == "blocked":
                send(uid, "دسترسی شما به بازوی آزمایشگاه غیرفعال شده است.")
            else:
                send(uid, "درخواست عضویت شما تأیید نشد.")
            send(chat, "وضعیت کاربر {} به «{}» تغییر کرد.".format(
                uid, USER_STATUS_LABELS.get(new_status, new_status)))
            show_user_detail(chat, uid)
        return

    if action == "a":
        if not is_admin:
            return
        chat = query["message"]["chat"]["id"]
        message_id = query["message"].get("message_id")
        if target == "panel":
            show_admin_panel(chat, message_id)
        elif target == "menu":
            show_menu(chat, admin_at)
        elif target == "news":
            show_announcement_menu(chat)
        elif target == "new":
            begin_announcement(chat, sender)
        elif target == "edit":
            begin_announcement(chat, sender)
        elif target == "cancel":
            admin_state.pop(sender, None)
            admin_drafts.pop(sender, None)
            send(chat, "اطلاعیه لغو شد.", {"inline_keyboard": [[
                {"text": "🏠 پنل مدیریت", "callback_data": "a:panel"}]]})
        elif target == "send":
            broadcast_from_bot(chat, sender)
        elif target == "history":
            show_announcement_history(chat)
        return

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

print("Connecting to Bale API...")

try:
    call("getMe", {})
    print("Bale connection established.")
except Exception as e:
    print("Initial connection failed:", e)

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
