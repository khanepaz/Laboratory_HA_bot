
# -*- coding: utf-8 -*-

import os
import sys
import json
import time
import uuid
import shutil
import sqlite3
import subprocess
import urllib.request
import urllib.error
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog


# ---------------------------------------------------------
# Paths and configuration
# ---------------------------------------------------------

FOLDER = os.path.dirname(os.path.abspath(__file__))

DB_PATH = os.path.join(FOLDER, "data.db")
BOT_PATH = os.path.join(FOLDER, "main.py")
TOKEN_PATH = os.path.join(FOLDER, "token.txt")
ADMIN_PATH = os.path.join(FOLDER, "admin.txt")
LOG_PATH = os.path.join(FOLDER, "bot.log")


def read_file(path):
    if not os.path.isfile(path):
        return ""

    try:
        f = open(path, "r", encoding="utf-8-sig")
        value = f.read().strip()
        f.close()
        return value
    except Exception:
        return ""


TOKEN = read_file(TOKEN_PATH)
ADMIN = read_file(ADMIN_PATH)

API = "https://tapi.bale.ai/bot" + TOKEN + "/"


# ---------------------------------------------------------
# Database
# ---------------------------------------------------------

if not os.path.isfile(DB_PATH):
    raise Exception("فایل data.db پیدا نشد.")

db = sqlite3.connect(
    DB_PATH,
    timeout=10,
    isolation_level=None
)

db.execute(
    "CREATE TABLE IF NOT EXISTS downloads "
    "(file INTEGER, user INTEGER, UNIQUE(file, user))"
)

db.execute(
    "CREATE TABLE IF NOT EXISTS meta "
    "(key TEXT PRIMARY KEY, value TEXT)"
)


def reopen_database():
    global db

    try:
        db.close()
    except Exception:
        pass

    db = sqlite3.connect(
        DB_PATH,
        timeout=10,
        isolation_level=None
    )


def norm(value):
    return (
        value.replace("ي", "ی")
        .replace("ك", "ک")
        .replace("\u200c", " ")
        .lower()
    )


def get_meta(key):
    row = db.execute(
        "SELECT value FROM meta WHERE key=?",
        (key,)
    ).fetchone()

    return row[0] if row else ""


def bot_running():
    try:
        beat = float(get_meta("beat") or 0)
        return time.time() - beat < 90
    except Exception:
        return False


# ---------------------------------------------------------
# Bale API
# ---------------------------------------------------------

def request(method, body, content_type):
    if not TOKEN:
        raise Exception("توکن ربات در token.txt موجود نیست.")

    req = urllib.request.Request(
        API + method,
        data=body,
        headers={
            "Content-Type": content_type
        }
    )

    response = urllib.request.urlopen(req, timeout=120)

    try:
        raw = response.read().decode("utf-8")
    finally:
        response.close()

    result = json.loads(raw)

    if not result.get("ok", False):
        raise Exception(result.get("description", "خطای نامشخص Bale"))

    return result


def message(chat_id, text, keyboard=None):
    data = {
        "chat_id": chat_id,
        "text": text
    }

    if keyboard:
        data["reply_markup"] = keyboard

    return request(
        "sendMessage",
        json.dumps(data).encode("utf-8"),
        "application/json"
    )


def upload(path):
    """
    Upload a file to admin chat and return Bale file_id.
    """

    if not ADMIN:
        raise Exception("admin.txt خالی است.")

    boundary = uuid.uuid4().hex
    filename = os.path.basename(path).replace('"', "")

    parts = []

    parts.append(
        "--" + boundary + "\r\n"
        'Content-Disposition: form-data; name="chat_id"\r\n'
        "\r\n" +
        str(ADMIN) + "\r\n"
    )

    parts.append(
        "--" + boundary + "\r\n"
        'Content-Disposition: form-data; name="document"; filename="' +
        filename + '"\r\n'
        "Content-Type: application/octet-stream\r\n"
        "\r\n"
    )

    body = "".join(parts).encode("utf-8")

    f = open(path, "rb")
    try:
        body += f.read()
    finally:
        f.close()

    body += (
        "\r\n--" + boundary + "--\r\n"
    ).encode("utf-8")

    result = request(
        "sendDocument",
        body,
        "multipart/form-data; boundary=" + boundary
    )

    sent = result["result"]

    try:
        request(
            "deleteMessage",
            json.dumps({
                "chat_id": int(ADMIN),
                "message_id": sent["message_id"]
            }).encode("utf-8"),
            "application/json"
        )
    except Exception as e:
        print("deleteMessage failed:", e)

    return sent["document"]["file_id"]


# ---------------------------------------------------------
# Main application
# ---------------------------------------------------------

class Manager:

    def __init__(self, root):

        self.root = root

        self.root.title("مدیریت بازوی آزمایشگاه")
        self.root.geometry("1100x700")
        self.root.minsize(850, 550)

        self.selected_node = 0
        self.file_map = {}
        self.user_map = {}

        self.build_style()
        self.build_ui()

        self.load_tree()
        self.load_users()

        self.refresh_status()

    # -----------------------------------------------------
    # Style
    # -----------------------------------------------------

    def build_style(self):

        style = ttk.Style()

        try:
            style.theme_use("clam")
        except Exception:
            pass

        self.root.configure(bg="#1e1f26")

        style.configure(
            ".",
            font=("Tahoma", 9)
        )

        style.configure(
            "TFrame",
            background="#1e1f26"
        )

        style.configure(
            "TLabel",
            background="#1e1f26",
            foreground="#e8e8ee"
        )

        style.configure(
            "TButton",
            background="#353849",
            foreground="#ffffff",
            padding=7
        )

        style.map(
            "TButton",
            background=[
                ("active", "#3d6fd9")
            ]
        )

        style.configure(
            "TNotebook",
            background="#1e1f26",
            borderwidth=0
        )

        style.configure(
            "TNotebook.Tab",
            background="#282a36",
            foreground="#ffffff",
            padding=(15, 9)
        )

        style.map(
            "TNotebook.Tab",
            background=[
                ("selected", "#3d6fd9")
            ]
        )

        style.configure(
            "Treeview",
            background="#282a36",
            foreground="#eeeeee",
            fieldbackground="#282a36",
            rowheight=27
        )

        style.configure(
            "Treeview.Heading",
            background="#323545",
            foreground="#ffffff",
            padding=7
        )

        style.map(
            "Treeview",
            background=[
                ("selected", "#3d6fd9")
            ],
            foreground=[
                ("selected", "#ffffff")
            ]
        )



    def safe_tk_text(self, value):

        if value is None:
            return ""

        result = []

        for char in str(value):
            if ord(char) <= 0xFFFF:
                result.append(char)

        return "".join(result)

    # -----------------------------------------------------
    # UI
    # -----------------------------------------------------

    def build_ui(self):

        main = ttk.Frame(self.root, padding=10)
        main.pack(fill="both", expand=True)

        # Top bar

        top = ttk.Frame(main)
        top.pack(fill="x", pady=(0, 10))

        self.status_label = ttk.Label(
            top,
            text="در حال بررسی وضعیت..."
        )

        self.status_label.pack(
            side="right",
            padx=5
        )

        ttk.Button(
            top,
            text="روشن کردن بازو",
            command=self.start_bot
        ).pack(side="left", padx=3)

        ttk.Button(
            top,
            text="خاموش کردن بازو",
            command=self.stop_bot
        ).pack(side="left", padx=3)

        ttk.Button(
            top,
            text="پشتیبان‌گیری",
            command=self.backup
        ).pack(side="left", padx=3)

        ttk.Button(
            top,
            text="بازیابی",
            command=self.restore
        ).pack(side="left", padx=3)

        # Tabs

        self.tabs = ttk.Notebook(main)
        self.tabs.pack(fill="both", expand=True)

        self.build_files_tab()
        self.build_users_tab()
        self.build_news_tab()

    # -----------------------------------------------------
    # Files tab
    # -----------------------------------------------------

    def build_files_tab(self):

        page = ttk.Frame(self.tabs, padding=8)

        self.tabs.add(page, text="منوها و فایل‌ها")

        page.columnconfigure(0, weight=1)
        page.columnconfigure(1, weight=2)
        page.rowconfigure(0, weight=1)

        # Menu section

        left = ttk.Frame(page)
        left.grid(
            row=0,
            column=0,
            sticky="nsew",
            padx=5
        )

        ttk.Label(
            left,
            text="ساختار منوها"
        ).pack(anchor="e", pady=5)

        self.tree = ttk.Treeview(
            left,
            show="tree"
        )

        self.tree.pack(
            fill="both",
            expand=True
        )

        self.tree.bind(
            "<<TreeviewSelect>>",
            self.on_node_select
        )

        menu_buttons = ttk.Frame(left)
        menu_buttons.pack(fill="x", pady=5)

        ttk.Button(
            menu_buttons,
            text="بخش اصلی جدید",
            command=lambda: self.add_node(0)
        ).pack(fill="x", pady=2)

        ttk.Button(
            menu_buttons,
            text="زیرمنوی جدید",
            command=self.add_subnode
        ).pack(fill="x", pady=2)

        ttk.Button(
            menu_buttons,
            text="تغییر نام",
            command=self.rename_node
        ).pack(fill="x", pady=2)

        ttk.Button(
            menu_buttons,
            text="حذف منو",
            command=self.delete_node
        ).pack(fill="x", pady=2)

        # Files section

        right = ttk.Frame(page)
        right.grid(
            row=0,
            column=1,
            sticky="nsew",
            padx=5
        )

        ttk.Label(
            right,
            text="فایل‌ها"
        ).pack(anchor="e", pady=5)

        search_frame = ttk.Frame(right)
        search_frame.pack(fill="x", pady=5)

        self.search_var = tk.StringVar()

        self.search_entry = ttk.Entry(
            search_frame,
            textvariable=self.search_var,
            justify="right"
        )

        self.search_entry.pack(
            fill="x",
            expand=True
        )

        self.search_entry.insert(
            0,
            ""
        )

        self.search_entry.bind(
            "<KeyRelease>",
            lambda event: self.load_files()
        )

        self.files_tree = ttk.Treeview(
            right,
            columns=("name", "node"),
            show="headings",
            selectmode="browse"
        )

        self.files_tree.heading(
            "name",
            text="نام فایل"
        )

        self.files_tree.heading(
            "node",
            text="بخش"
        )

        self.files_tree.column(
            "name",
            width=300,
            anchor="e"
        )

        self.files_tree.column(
            "node",
            width=150,
            anchor="e"
        )

        self.files_tree.pack(
            fill="both",
            expand=True
        )

        file_buttons = ttk.Frame(right)
        file_buttons.pack(fill="x", pady=5)

        ttk.Button(
            file_buttons,
            text="افزودن فایل",
            command=self.add_files
        ).pack(side="right", padx=3)

        ttk.Button(
            file_buttons,
            text="به‌روزرسانی فایل",
            command=self.replace_file
        ).pack(side="right", padx=3)

        ttk.Button(
            file_buttons,
            text="حذف فایل",
            command=self.delete_file
        ).pack(side="right", padx=3)

        ttk.Button(
            file_buttons,
            text="تازه‌سازی",
            command=self.load_files
        ).pack(side="left", padx=3)

    # -----------------------------------------------------
    # Users tab
    # -----------------------------------------------------

    def build_users_tab(self):

        page = ttk.Frame(self.tabs, padding=8)

        self.tabs.add(page, text="کاربران")

        self.users_tree = ttk.Treeview(
            page,
            columns=("name", "phone", "id", "status"),
            show="headings",
            selectmode="browse"
        )

        columns = [
            ("name", "نام", 180),
            ("phone", "موبایل", 130),
            ("id", "شناسه", 150),
            ("status", "وضعیت", 150)
        ]

        for key, title, width in columns:

            self.users_tree.heading(
                key,
                text=title
            )

            self.users_tree.column(
                key,
                width=width,
                anchor="center"
            )

        self.users_tree.pack(
            fill="both",
            expand=True
        )

        buttons = ttk.Frame(page)
        buttons.pack(fill="x", pady=8)

        ttk.Button(
            buttons,
            text="تأیید عضویت",
            command=lambda: self.set_status("approved")
        ).pack(side="right", padx=3)

        ttk.Button(
            buttons,
            text="مسدود کردن",
            command=lambda: self.set_status("rejected")
        ).pack(side="right", padx=3)

        ttk.Button(
            buttons,
            text="حذف کاربر",
            command=self.delete_user
        ).pack(side="right", padx=3)

        ttk.Button(
            buttons,
            text="تازه‌سازی",
            command=self.load_users
        ).pack(side="left", padx=3)

    # -----------------------------------------------------
    # Announcement tab
    # -----------------------------------------------------

    def build_news_tab(self):

        page = ttk.Frame(self.tabs, padding=10)

        self.tabs.add(page, text="اطلاعیه")

        ttk.Label(
            page,
            text="متن اطلاعیه"
        ).pack(anchor="e", pady=5)

        self.news_text = tk.Text(
            page,
            height=15,
            wrap="word",
            font=("Tahoma", 10),
            bg="#282a36",
            fg="#eeeeee",
            insertbackground="white",
            relief="flat"
        )

        self.news_text.pack(
            fill="both",
            expand=True,
            pady=5
        )

        ttk.Button(
            page,
            text="ارسال اطلاعیه به همه اعضا",
            command=self.broadcast
        ).pack(anchor="e", pady=8)

    # -----------------------------------------------------
    # Status
    # -----------------------------------------------------

    def refresh_status(self):

        if not bot_running():

            text = "بازو خاموش است"

            color = "#ff5555"

        elif get_meta("error"):

            text = "بازو روشن است ولی خطا دارد"

            color = "#f0ad4e"

        else:

            text = "بازو روشن است"

            color = "#55cc77"

        self.status_label.configure(
            text=text,
            foreground=color
        )

        self.root.after(
            3000,
            self.refresh_status
        )

    # -----------------------------------------------------
    # Bot control
    # -----------------------------------------------------

    def start_bot(self):

        if bot_running():

            messagebox.showinfo(
                "وضعیت",
                "ربات در حال اجرا است."
            )

            return

        if not os.path.isfile(BOT_PATH):

            messagebox.showerror(
                "خطا",
                "فایل bot.py پیدا نشد."
            )

            return

        if not TOKEN:

            messagebox.showerror(
                "خطا",
                "توکن ربات در token.txt موجود نیست."
            )

            return

        try:

            db.execute(
                "INSERT OR REPLACE INTO meta VALUES('stop', '0')"
            )

            log = open(
                LOG_PATH,
                "a",
                encoding="utf-8"
            )

            try:

                subprocess.Popen(
                    [
                        sys.executable,
                        "-u",
                        BOT_PATH
                    ],
                    cwd=FOLDER,
                    stdout=log,
                    stderr=log,
                    env=dict(
                        os.environ,
                        PYTHONIOENCODING="utf-8"
                    ),
                    creationflags=getattr(
                        subprocess,
                        "CREATE_NO_WINDOW",
                        0
                    )
                )

            finally:

                log.close()

            self.status_label.configure(
                text="در حال روشن شدن..."
            )

        except Exception as e:

            messagebox.showerror(
                "خطا",
                str(e)
            )

    def stop_bot(self):

        if not bot_running():

            messagebox.showinfo(
                "وضعیت",
                "ربات در حال حاضر خاموش است."
            )

            return

        db.execute(
            "INSERT OR REPLACE INTO meta VALUES('stop', '1')"
        )

        self.status_label.configure(
            text="درخواست خاموش شدن ارسال شد..."
        )

        messagebox.showinfo(
            "خاموش کردن",
            "درخواست خاموش شدن به ربات ارسال شد."
        )

    # -----------------------------------------------------
    # Backup and restore
    # -----------------------------------------------------

    def backup(self):

        if bot_running():

            messagebox.showwarning(
                "توجه",
                "برای تهیه پشتیبان مطمئن، ابتدا ربات را خاموش کنید."
            )

            return

        filename = time.strftime(
            "backup-%Y%m%d-%H%M.db"
        )

        path = filedialog.asksaveasfilename(
            title="ذخیره پشتیبان",
            initialfile=filename,
            defaultextension=".db",
            filetypes=[
                ("SQLite Database", "*.db"),
                ("All files", "*.*")
            ]
        )

        if not path:
            return

        try:

            db.commit()

            shutil.copy2(
                DB_PATH,
                path
            )

            messagebox.showinfo(
                "پشتیبان",
                "پشتیبان با موفقیت ذخیره شد."
            )

        except Exception as e:

            messagebox.showerror(
                "خطا",
                str(e)
            )

    def restore(self):

        if bot_running():

            messagebox.showwarning(
                "توجه",
                "ابتدا ربات را خاموش کنید."
            )

            return

        path = filedialog.askopenfilename(
            title="انتخاب فایل پشتیبان",
            filetypes=[
                ("SQLite Database", "*.db"),
                ("All files", "*.*")
            ]
        )

        if not path:
            return

        if os.path.abspath(path) == os.path.abspath(DB_PATH):

            messagebox.showwarning(
                "خطا",
                "فایل دیتابیس فعلی را نمی‌توان به‌عنوان پشتیبان انتخاب کرد."
            )

            return

        if not messagebox.askyesno(
            "تأیید بازیابی",
            "تمام اطلاعات فعلی با اطلاعات پشتیبان جایگزین شود؟"
        ):

            return

        try:

            source = sqlite3.connect(path)

            try:

                tables = [
                    row[0] for row in source.execute(
                        "SELECT name FROM sqlite_master "
                        "WHERE type='table'"
                    ).fetchall()
                ]

                required = [
                    "users",
                    "nodes",
                    "files"
                ]

                for table in required:

                    if table not in tables:

                        raise Exception(
                            "جدول ضروری پیدا نشد: " + table
                        )

                source.execute(
                    "SELECT id FROM users LIMIT 1"
                )

                source.execute(
                    "SELECT id FROM nodes LIMIT 1"
                )

                source.execute(
                    "SELECT id FROM files LIMIT 1"
                )

            finally:

                source.close()

            db.commit()
            db.close()

            # Keep a copy of the current database before restoring.
            current_backup = DB_PATH + ".before_restore"

            shutil.copy2(
                DB_PATH,
                current_backup
            )

            try:

                shutil.copy2(
                    path,
                    DB_PATH
                )

            except Exception:

                shutil.copy2(
                    current_backup,
                    DB_PATH
                )

                raise

            reopen_database()

            messagebox.showinfo(
                "بازیابی",
                "بازیابی اطلاعات با موفقیت انجام شد."
            )

            self.load_tree()
            self.load_users()

        except Exception as e:

            try:
                reopen_database()
            except Exception:
                pass

            messagebox.showerror(
                "خطا در بازیابی",
                str(e)
            )

    # -----------------------------------------------------
    # Menu tree
    # -----------------------------------------------------

    def load_tree(self):

        for item in self.tree.get_children(""):
            self.tree.delete(item)

        self.selected_node = 0

        def fill(parent_id, parent_item):

            rows = db.execute(
                """
                SELECT id, title
                FROM nodes
                WHERE parent = ?
                ORDER BY id
                """,
                (parent_id,)
            ).fetchall()

            for node_id, title in rows:

                item_id = self.tree.insert(
                    parent_item,
                    "end",
                    text=self.safe_tk_text(title),
                    open=False,
                    tags=(str(node_id),)
                )

                fill(node_id, item_id)

        fill(0, "")

        self.load_files()

    def on_node_select(self, event=None):

        selected = self.tree.selection()

        if not selected:

            self.selected_node = 0

        else:

            tags = self.tree.item(
                selected[0],
                "tags"
            )

            self.selected_node = int(tags[0]) if tags else 0

        self.load_files()

    def add_node(self, parent_id):

        title = simpledialog.askstring(
            "منوی جدید",
            "نام منو:",
            parent=self.root
        )

        if not title or not title.strip():
            return

        title = title.strip()

        try:

            db.execute(
                "INSERT INTO nodes(parent, title) VALUES(?, ?)",
                (parent_id, title)
            )

            self.load_tree()

        except Exception as e:

            messagebox.showerror(
                "خطا",
                str(e)
            )

    def add_subnode(self):

        if not self.selected_node:

            messagebox.showwarning(
                "توجه",
                "ابتدا یک منوی اصلی را انتخاب کنید."
            )

            return

        self.add_node(
            self.selected_node
        )

    def rename_node(self):

        selected = self.tree.selection()

        if not selected:
            return

        node_id = self.selected_node

        if not node_id:
            return

        old_name = self.tree.item(
            selected[0],
            "text"
        )

        title = simpledialog.askstring(
            "تغییر نام",
            "نام جدید:",
            initialvalue=old_name,
            parent=self.root
        )

        if not title or not title.strip():
            return

        db.execute(
            "UPDATE nodes SET title=? WHERE id=?",
            (title.strip(), node_id)
        )

        self.load_tree()

    def delete_node(self):

        selected = self.tree.selection()

        if not selected:
            return

        node_id = self.selected_node

        if not node_id:
            return

        children = db.execute(
            "SELECT 1 FROM nodes WHERE parent=? LIMIT 1",
            (node_id,)
        ).fetchone()

        files = db.execute(
            "SELECT 1 FROM files WHERE node=? LIMIT 1",
            (node_id,)
        ).fetchone()

        if children or files:

            messagebox.showwarning(
                "توجه",
                "ابتدا فایل‌ها و زیرمنوهای این بخش را حذف کنید."
            )

            return

        if not messagebox.askyesno(
            "تأیید",
            "این منو حذف شود؟"
        ):

            return

        db.execute(
            "DELETE FROM nodes WHERE id=?",
            (node_id,)
        )

        self.load_tree()

    # -----------------------------------------------------
    # Files
    # -----------------------------------------------------

    def load_files(self):

        self.files_tree.delete(
            *self.files_tree.get_children()
        )

        self.file_map = {}

        word = norm(
            self.search_var.get().strip()
        )

        rows = db.execute(
            "SELECT id, node, name FROM files ORDER BY name"
        ).fetchall()

        for file_id, node_id, name in rows:

            if word:

                if word not in norm(name):
                    continue

            else:

                if node_id != self.selected_node:
                    continue

            node_row = db.execute(
                "SELECT title FROM nodes WHERE id=?",
                (node_id,)
            ).fetchone()

            node_name = node_row[0] if node_row else "خانه"

            item_id = "file_" + str(file_id)

            self.files_tree.insert(
                "",
                "end",
                iid=item_id,
                values=(
                    self.safe_tk_text(name),
                    self.safe_tk_text(node_name)
                )
            )

            self.file_map[item_id] = file_id

    def selected_file_id(self):

        selected = self.files_tree.selection()

        if not selected:
            return None

        return self.file_map.get(
            selected[0]
        )

    def add_files(self):

        if not self.selected_node:

            messagebox.showwarning(
                "توجه",
                "ابتدا یک منو را انتخاب کنید."
            )

            return

        if not ADMIN:

            messagebox.showwarning(
                "توجه",
                "فایل admin.txt موجود نیست یا خالی است."
            )

            return

        paths = filedialog.askopenfilenames(
            title="انتخاب فایل‌ها"
        )

        if not paths:
            return

        errors = []
        success = 0

        self.root.config(cursor="watch")
        self.root.update()

        for path in paths:

            try:

                file_id = upload(path)

                db.execute(
                    "INSERT INTO files(node, file_id, name) "
                    "VALUES(?, ?, ?)",
                    (
                        self.selected_node,
                        file_id,
                        os.path.basename(path)
                    )
                )

                success += 1

            except Exception as e:

                errors.append(
                    os.path.basename(path) + ": " + str(e)
                )

        self.root.config(cursor="")

        self.load_files()

        if errors:

            messagebox.showwarning(
                "نتیجه افزودن فایل",
                "تعداد موفق: " + str(success) +
                "\n\nخطاها:\n" + "\n".join(errors)
            )

        else:

            messagebox.showinfo(
                "افزودن فایل",
                str(success) + " فایل با موفقیت اضافه شد."
            )

    def replace_file(self):

        file_row = self.selected_file_id()

        if not file_row:

            messagebox.showwarning(
                "توجه",
                "ابتدا فایل را انتخاب کنید."
            )

            return

        path = filedialog.askopenfilename(
            title="انتخاب نسخه جدید فایل"
        )

        if not path:
            return

        self.root.config(cursor="watch")
        self.root.update()

        try:

            new_file_id = upload(path)

            db.execute(
                "UPDATE files SET file_id=?, name=? WHERE id=?",
                (
                    new_file_id,
                    os.path.basename(path),
                    file_row
                )
            )

        except Exception as e:

            self.root.config(cursor="")

            messagebox.showerror(
                "خطا",
                str(e)
            )

            return

        self.root.config(cursor="")

        self.load_files()

        users = [
            row[0] for row in db.execute(
                "SELECT d.user FROM downloads d "
                "JOIN users u ON u.id=d.user "
                "WHERE d.file=? AND u.status='approved'",
                (file_row,)
            ).fetchall()
        ]

        if users and messagebox.askyesno(
            "اطلاع‌رسانی",
            "فایل به‌روزرسانی شد.\n"
            "به " + str(len(users)) +
            " نفری که قبلاً فایل را دریافت کرده‌اند اطلاع داده شود؟"
        ):

            self.send_many(
                users,
                "فایلی که قبلاً دریافت کرده بودید به‌روز شد:\n" +
                os.path.basename(path) +
                "\n\nلطفاً نسخه قبلی را کنار بگذارید.",
                {
                    "inline_keyboard": [[
                        {
                            "text": "دریافت نسخه جدید",
                            "callback_data": "f:" + str(file_row)
                        }
                    ]]
                }
            )

    def delete_file(self):

        file_row = self.selected_file_id()

        if not file_row:
            return

        if not messagebox.askyesno(
            "تأیید حذف",
            "این فایل از منو حذف شود؟"
        ):
            return

        db.execute(
            "DELETE FROM files WHERE id=?",
            (file_row,)
        )

        self.load_files()

    # -----------------------------------------------------
    # Users
    # -----------------------------------------------------

    def load_users(self):

        self.users_tree.delete(
            *self.users_tree.get_children()
        )

        self.user_map = {}

        labels = {
            "approved": "عضو",
            "pending": "منتظر تأیید",
            "rejected": "مسدود"
        }

        rows = db.execute(
            "SELECT name, phone, id, status FROM users ORDER BY id"
        ).fetchall()

        for name, phone, uid, status in rows:

            item_id = "user_" + str(uid)

            self.users_tree.insert(
                "",
                "end",
                iid=item_id,
                values=(
                    self.safe_tk_text(name),
                    self.safe_tk_text(phone),
                    self.safe_tk_text(uid),
                    self.safe_tk_text(
                        labels.get(status, "ناتمام")
                    )
                )
            )

            self.user_map[item_id] = uid

    def selected_user_id(self):

        selected = self.users_tree.selection()

        if not selected:
            return None

        return self.user_map.get(
            selected[0]
        )

    def set_status(self, status):

        uid = self.selected_user_id()

        if not uid:
            return

        db.execute(
            "UPDATE users SET status=? WHERE id=?",
            (status, uid)
        )

        if status == "approved":

            try:

                message(
                    uid,
                    "عضویت شما تأیید شد. یک پیام بفرستید."
                )

            except Exception as e:

                messagebox.showwarning(
                    "خطا در ارسال پیام",
                    str(e)
                )

        self.load_users()

    def delete_user(self):

        uid = self.selected_user_id()

        if not uid:
            return

        row = db.execute(
            "SELECT name FROM users WHERE id=?",
            (uid,)
        ).fetchone()

        name = row[0] if row else ""

        if not messagebox.askyesno(
            "حذف کاربر",
            "کاربر «" + str(name) + "» حذف شود؟"
        ):
            return

        db.execute(
            "DELETE FROM users WHERE id=?",
            (uid,)
        )

        self.load_users()

    # -----------------------------------------------------
    # Broadcast
    # -----------------------------------------------------

    def send_many(self, users, text, keyboard=None):

        sent = 0
        failed = 0

        self.root.config(cursor="watch")
        self.root.update()

        for uid in users:

            try:

                message(
                    uid,
                    text,
                    keyboard
                )

                sent += 1

            except Exception as e:

                failed += 1

                print(
                    "send failed:",
                    uid,
                    e
                )

        self.root.config(cursor="")

        messagebox.showinfo(
            "نتیجه ارسال",
            "ارسال موفق: " + str(sent) +
            "\nارسال ناموفق: " + str(failed) +
            "\nتعداد کل: " + str(len(users))
        )

    def broadcast(self):

        text = self.news_text.get(
            "1.0",
            "end"
        ).strip()

        if not text:

            messagebox.showwarning(
                "توجه",
                "متن اطلاعیه خالی است."
            )

            return

        users = [
            row[0] for row in db.execute(
                "SELECT id FROM users WHERE status='approved'"
            ).fetchall()
        ]

        if not users:

            messagebox.showinfo(
                "اطلاعیه",
                "هیچ عضو تأییدشده‌ای وجود ندارد."
            )

            return

        if not messagebox.askyesno(
            "تأیید ارسال",
            "اطلاعیه برای " + str(len(users)) +
            " عضو ارسال شود؟"
        ):
            return

        self.send_many(
            users,
            "اطلاعیه\n\n" + text
        )

        self.news_text.delete(
            "1.0",
            "end"
        )


# ---------------------------------------------------------
# Start application
# ---------------------------------------------------------

def check_database():

    if not os.path.isfile(DB_PATH):
        return False

    required = [
        "users",
        "nodes",
        "files"
    ]

    tables = [
        row[0] for row in db.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
    ]

    for table in required:

        if table not in tables:
            return False

    return True


if __name__ == "__main__":

    if not check_database():

        root = tk.Tk()
        root.withdraw()

        messagebox.showerror(
            "خطا",
            "ساختار دیتابیس کامل نیست.\n"
            "ابتدا bot.py را اجرا کنید تا جدول‌های اصلی ساخته شوند."
        )

        root.destroy()
        sys.exit(1)

    root = tk.Tk()

    app = Manager(root)

    root.mainloop()
