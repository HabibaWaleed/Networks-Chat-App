"""Member 2: everything that reads or writes the database."""
import hashlib
import os
import secrets
import sqlite3

# Open the database file (it is created if it doesn't exist).
conn = sqlite3.connect(os.environ.get("CHAT_DB", "chat.db"), check_same_thread=False)
conn.row_factory = sqlite3.Row  # lets us write row["username"]

conn.executescript("""
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    username TEXT UNIQUE,
    salt BLOB,
    password_hash BLOB
);
CREATE TABLE IF NOT EXISTS tokens (
    token TEXT PRIMARY KEY,
    user_id INTEGER
);
CREATE TABLE IF NOT EXISTS groups (
    id INTEGER PRIMARY KEY,
    name TEXT
);
CREATE TABLE IF NOT EXISTS group_members (
    group_id INTEGER,
    user_id INTEGER,
    UNIQUE (group_id, user_id)
);
CREATE TABLE IF NOT EXISTS messages (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    id TEXT UNIQUE,
    sender INTEGER,
    chat TEXT,
    ts INTEGER,
    body TEXT,
    status TEXT DEFAULT 'sent'
);
""")


# ---------- Users ----------

def hash_password(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 100_000)


def register_user(username, password):
    """Create a user and return the new user_id."""
    if not username or not password:
        raise ValueError("Username and password are required")
    salt = os.urandom(16)  # 16 random bytes
    try:
        with conn:  # "with conn" saves (commits) the change
            cursor = conn.execute(
                "INSERT INTO users (username, salt, password_hash) VALUES (?, ?, ?)",
                (username, salt, hash_password(password, salt)),
            )
    except sqlite3.IntegrityError:  # UNIQUE rule broken
        raise ValueError("Username already taken")
    return cursor.lastrowid


def login(username, password):
    """Check the password and return a new token."""
    user = conn.execute(
        "SELECT * FROM users WHERE username = ?", (username,)
    ).fetchone()
    if user is None:                                   # no user with that name
        raise ValueError("No account with that username. Create one below.")
    if hash_password(password, user["salt"]) != user["password_hash"]:
        raise ValueError("Wrong username or password.")
    token = secrets.token_hex(16)  # random text that is hard to guess
    with conn:
        conn.execute("INSERT INTO tokens VALUES (?, ?)", (token, user["id"]))
    return token


def get_user_from_token(token):
    """Return the user_id that owns the token, or None."""
    row = conn.execute(
        "SELECT user_id FROM tokens WHERE token = ?", (token,)
    ).fetchone()
    return row["user_id"] if row else None


def list_users():
    rows = conn.execute("SELECT id, username FROM users").fetchall()
    return [dict(row) for row in rows]


# ---------- Messages ----------

def save_message(msg):
    """Store a message. Return its seq, or None if this id is already stored."""
    old = conn.execute("SELECT seq FROM messages WHERE id = ?", (msg["id"],)).fetchone()
    if old:
        return None
    with conn:
        cursor = conn.execute(
            "INSERT INTO messages (id, sender, chat, ts, body) VALUES (?, ?, ?, ?, ?)",
            (msg["id"], msg["from"], msg["chat"], msg["ts"], msg["body"]),
        )
    msg["seq"] = cursor.lastrowid  # fill in seq for whoever sends the message on
    return cursor.lastrowid


def get_missed(user_id, last_seq):
    """Return the messages this user can see that are newer than last_seq."""
    # The chats addressed to this user: their own inbox plus their groups.
    my_chats = {f"user:{user_id}"}
    for group in list_groups_for(user_id):
        my_chats.add(f"group:{group['id']}")

    rows = conn.execute(
        "SELECT * FROM messages WHERE seq > ? ORDER BY seq", (last_seq,)
    ).fetchall()

    result = []
    for row in rows:
        if row["sender"] == user_id or row["chat"] in my_chats:
            result.append({
                "id": row["id"],
                "type": "msg",
                "from": row["sender"],
                "chat": row["chat"],
                "ts": row["ts"],
                "body": row["body"],
                "seq": row["seq"],
                "status": row["status"],
            })
    return result


def set_status(msg_id, status):
    """status is "delivered" or "read". A read message stays read."""
    if status not in ("delivered", "read"):
        raise ValueError("Status must be delivered or read")
    with conn:
        conn.execute(
            "UPDATE messages SET status = ? WHERE id = ? AND status != 'read'",
            (status, msg_id),
        )


# ---------- Groups ----------

def add_member(group_id, user_id):
    with conn:  # OR IGNORE: adding the same person twice does nothing
        conn.execute(
            "INSERT OR IGNORE INTO group_members VALUES (?, ?)", (group_id, user_id)
        )


def create_group(name, member_ids):
    """Create a group, add the members and return the group_id."""
    if not name:
        raise ValueError("Group name is required")
    with conn:
        group_id = conn.execute(
            "INSERT INTO groups (name) VALUES (?)", (name,)
        ).lastrowid
    for user_id in member_ids:
        add_member(group_id, user_id)
    return group_id


def get_group_members(group_id):
    rows = conn.execute(
        "SELECT user_id FROM group_members WHERE group_id = ?", (group_id,)
    ).fetchall()
    return [row["user_id"] for row in rows]


def list_groups_for(user_id):
    rows = conn.execute(
        "SELECT groups.id, groups.name FROM groups "
        "JOIN group_members ON groups.id = group_members.group_id "
        "WHERE group_members.user_id = ?",
        (user_id,),
    ).fetchall()
    return [dict(row) for row in rows]

def get_seq_by_id(msg_id):
    row = conn.execute("SELECT seq FROM messages WHERE id = ?", (msg_id,)).fetchone()
    return row["seq"] if row else None