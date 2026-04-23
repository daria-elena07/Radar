from flask import Flask, request, redirect, session
import sqlite3
from datetime import datetime
from werkzeug.security import generate_password_hash, check_password_hash
import smtplib
from email.mime.text import MIMEText

app = Flask(__name__)
app.secret_key = "secret123"

def db():
    return sqlite3.connect("radar.db")

# ------------------ EMAIL ------------------
def send_email(to_email, plate, message):
    sender = "your_email@gmail.com"
    password = "your_app_password"

    msg = MIMEText(f"{message}\nPlate: {plate}")
    msg["Subject"] = "RadarViteza"
    msg["From"] = sender
    msg["To"] = to_email

    try:
        server = smtplib.SMTP("smtp.gmail.com", 587)
        server.starttls()
        server.login(sender, password)
        server.send_message(msg)
        server.quit()
        print("Email sent!")
    except Exception as e:
        print("Email failed:", e)

# ------------------ INIT DB ------------------
def init():
    conn = db()
    c = conn.cursor()

    c.execute("""CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        email TEXT UNIQUE,
        password TEXT
    )""")

    c.execute("""CREATE TABLE IF NOT EXISTS registry (
        plate TEXT PRIMARY KEY,
        owner TEXT,
        email TEXT,
        phone TEXT,
        email_sent INTEGER DEFAULT 0
    )""")

    c.execute("""CREATE TABLE IF NOT EXISTS violations (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        plate TEXT,
        speed INTEGER,
        limit_speed INTEGER,
        time TEXT
    )""")

    # fake cars
    c.execute("INSERT OR IGNORE INTO registry VALUES ('IS-01-ABC', 'Daria', 'daria@mail.com', '0712345678', 0)")
    c.execute("INSERT OR IGNORE INTO registry VALUES ('B-123-AAA', 'Ion Popescu', 'ion@mail.com', '0722222222', 0)")
    c.execute("INSERT OR IGNORE INTO registry VALUES ('CJ-99-XYZ', 'Maria Ionescu', 'maria@mail.com', '0733333333', 0)")
    c.execute("INSERT OR IGNORE INTO registry VALUES ('TM-10-BCD', 'Alex Georgescu', 'alex@mail.com', '0744444444', 0)")
    c.execute("INSERT OR IGNORE INTO registry VALUES ('IS17IDE', 'Ignea Daria', 'minjianapark@gmail.com', '0773932825', 0)")

    conn.commit()
    conn.close()

init()

# ------------------ REGISTER ------------------
@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        conn = db()
        c = conn.cursor()
        try:
            c.execute("INSERT INTO users (email, password) VALUES (?, ?)",
                      (request.form["email"],
                       generate_password_hash(request.form["password"])))
            conn.commit()
        except:
            return "User exists"
        conn.close()
        return redirect("/login")

    return """
    <h2>Register</h2>
    <form method="post">
        Email: <input name="email"><br>
        Password: <input type="password" name="password"><br>
        <button>Register</button>
    </form>
    """

# ------------------ LOGIN ------------------
@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        conn = db()
        c = conn.cursor()
        c.execute("SELECT * FROM users WHERE email=?", (request.form["email"],))
        user = c.fetchone()
        conn.close()

        if user and check_password_hash(user[2], request.form["password"]):
            session["user"] = request.form["email"]
            return redirect("/")
        else:
            return "Invalid login"

    return """
    <h2>Login</h2>
    <form method="post">
        Email: <input name="email"><br>
        Password: <input type="password" name="password"><br>
        <button>Login</button>
    </form>
    <a href="/register">Register</a>
    """

# ------------------ LOGOUT ------------------
@app.route("/logout")
def logout():
    session.pop("user", None)
    return redirect("/login")

# ------------------ HOME ------------------
@app.route("/")
def home():
    if "user" not in session:
        return redirect("/login")

    conn = db()
    c = conn.cursor()

    c.execute("""
    SELECT r.plate, r.owner, r.email_sent,
           v.speed, v.limit_speed, v.time
    FROM registry r
    LEFT JOIN violations v ON r.plate = v.plate
    ORDER BY r.plate
    """)

    rows = c.fetchall()

    grouped = {}

    for r in rows:
        plate, owner, email_sent, speed, limit, time = r

        if plate not in grouped:
            grouped[plate] = {
                "owner": owner,
                "email_sent": email_sent,
                "violations": []
            }

        if speed:
            grouped[plate]["violations"].append((speed, limit, time))

    html = f"""
    <html>
    <head><title>RadarViteza</title></head>
    <body>

    <h1>🚗 RadarViteza</h1>
    Logged in as: {session["user"]} | <a href="/logout">Logout</a>

    <h2>Add / Update Owner</h2>
    <form method="post" action="/add">
        Plate: <input name="plate"><br>
        Owner: <input name="owner"><br>
        Email: <input name="email"><br>
        Phone: <input name="phone"><br>
        <button>Save</button>
    </form>

    <h2>Cars</h2>
    """

    for plate, data in grouped.items():
        owner = data["owner"] if data["owner"] else "UNKNOWN"
        violations = data["violations"]
        count = len(violations)
        sent = data["email_sent"]

        if sent == 1:
            button = "✔ Email Sent"
        else:
            button = f"<a href='/send_email/{plate}'>📧 Send</a>"

        html += f"""
        <details>
            <summary>
                <b>{plate}</b> | Owner: {owner} | Violations: {count} | {button}
            </summary>
            <ul>
        """

        if count == 0:
            html += "<li>✅ No violations</li>"
        else:
            for v in violations:
                html += f"<li>{v[0]} km/h (limit {v[1]}) at {v[2]}</li>"

        html += "</ul></details><br>"

    html += "</body></html>"

    conn.close()
    return html

# ------------------ ADD OWNER ------------------
@app.route("/add", methods=["POST"])
def add():
    if "user" not in session:
        return redirect("/login")

    conn = db()
    c = conn.cursor()

    c.execute("INSERT OR REPLACE INTO registry VALUES (?, ?, ?, ?, 0)",
              (request.form["plate"],
               request.form["owner"],
               request.form["email"],
               request.form["phone"]))

    conn.commit()
    conn.close()

    return redirect("/")

# ------------------ SEND EMAIL ------------------
@app.route("/send_email/<plate>")
def send_once(plate):
    conn = db()
    c = conn.cursor()

    c.execute("SELECT email, email_sent FROM registry WHERE plate=?", (plate,))
    row = c.fetchone()

    if not row:
        conn.close()
        return "No car"

    email, sent = row

    if sent == 1:
        conn.close()
        return "Already sent"

    c.execute("SELECT COUNT(*) FROM violations WHERE plate=?", (plate,))
    count = c.fetchone()[0]

    message = "AMENDA!" if count > 0 else "TOTUL BINE!"

    if email and email != "-":
        send_email(email, plate, message)
        c.execute("UPDATE registry SET email_sent=1 WHERE plate=?", (plate,))
        conn.commit()

    conn.close()
    return redirect("/")

# ------------------ EVENT ------------------
@app.route("/event", methods=["POST"])
def event():
    data = request.json

    plate = data["plate"]
    speed = int(data["speed"])
    limit = int(data["limit"])
    time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    conn = db()
    c = conn.cursor()

    c.execute("INSERT INTO violations (plate, speed, limit_speed, time) VALUES (?, ?, ?, ?)",
              (plate, speed, limit, time))

    # add unknown car if not exists
    c.execute("SELECT * FROM registry WHERE plate=?", (plate,))
    if not c.fetchone():
        c.execute("INSERT INTO registry VALUES (?, ?, ?, ?, 0)",
                  (plate, "UNKNOWN", "-", "-", 0))

    conn.commit()
    conn.close()

    return {"status": "ok"}

# ------------------ RUN ------------------
if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)