import os
import sqlite3
import secrets
import string
from datetime import datetime, timedelta
from functools import wraps
from flask import Flask, render_template, request, redirect, url_for, session, flash
from werkzeug.security import generate_password_hash, check_password_hash

APP_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(APP_DIR, "wifi_billing.db")

app = Flask(__name__)
app.secret_key = os.environ.get("FLASK_SECRET_KEY", "change-this-secret-before-public-use")

def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    with db() as con:
        con.executescript("""
        CREATE TABLE IF NOT EXISTS admins (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS packages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            price REAL NOT NULL,
            duration_hours INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS customers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            phone TEXT,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS vouchers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            code TEXT UNIQUE NOT NULL,
            customer_id INTEGER,
            package_id INTEGER NOT NULL,
            status TEXT NOT NULL DEFAULT 'Unused',
            created_at TEXT NOT NULL,
            expires_at TEXT,
            FOREIGN KEY(customer_id) REFERENCES customers(id),
            FOREIGN KEY(package_id) REFERENCES packages(id)
        );
        CREATE TABLE IF NOT EXISTS payments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            customer_id INTEGER,
            amount REAL NOT NULL,
            method TEXT NOT NULL,
            reference TEXT,
            status TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY(customer_id) REFERENCES customers(id)
        );
        """)
        admin = con.execute("SELECT id FROM admins WHERE username='admin'").fetchone()
        if not admin:
            con.execute(
                "INSERT INTO admins(username,password_hash) VALUES(?,?)",
                ("admin", generate_password_hash("ChangeMe123!"))
            )
        count = con.execute("SELECT COUNT(*) AS n FROM packages").fetchone()["n"]
        if count == 0:
            con.executemany(
                "INSERT INTO packages(name,price,duration_hours) VALUES(?,?,?)",
                [
                    ("1 Hour", 10, 1),
                    ("3 Hours", 20, 3),
                    ("24 Hours", 50, 24),
                    ("7 Days", 200, 168),
                    ("30 Days", 500, 720),
                ],
            )

def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if "admin_id" not in session:
            return redirect(url_for("login"))
        return fn(*args, **kwargs)
    return wrapper

def make_code(length=8):
    alphabet = string.ascii_uppercase + string.digits
    return ''.join(secrets.choice(alphabet) for _ in range(length))

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        with db() as con:
            admin = con.execute("SELECT * FROM admins WHERE username=?", (username,)).fetchone()
        if admin and check_password_hash(admin["password_hash"], password):
            session.clear()
            session["admin_id"] = admin["id"]
            session["username"] = admin["username"]
            return redirect(url_for("dashboard"))
        flash("Incorrect username or password.", "error")
    return render_template("login.html")

@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))

@app.route("/")
@login_required
def dashboard():
    with db() as con:
        stats = {
            "customers": con.execute("SELECT COUNT(*) FROM customers").fetchone()[0],
            "vouchers": con.execute("SELECT COUNT(*) FROM vouchers").fetchone()[0],
            "unused": con.execute("SELECT COUNT(*) FROM vouchers WHERE status='Unused'").fetchone()[0],
            "revenue": con.execute("SELECT COALESCE(SUM(amount),0) FROM payments WHERE status='Confirmed'").fetchone()[0],
        }
        recent = con.execute("""
            SELECT p.*, c.name AS customer_name
            FROM payments p LEFT JOIN customers c ON c.id=p.customer_id
            ORDER BY p.id DESC LIMIT 8
        """).fetchall()
    return render_template("index.html", stats=stats, recent=recent)

@app.route("/customers", methods=["GET", "POST"])
@login_required
def customers():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        phone = request.form.get("phone", "").strip()
        if not name:
            flash("Customer name is required.", "error")
        else:
            with db() as con:
                con.execute(
                    "INSERT INTO customers(name,phone,created_at) VALUES(?,?,?)",
                    (name, phone, datetime.now().strftime("%Y-%m-%d %H:%M"))
                )
            flash("Customer added.", "success")
        return redirect(url_for("customers"))
    with db() as con:
        rows = con.execute("SELECT * FROM customers ORDER BY id DESC").fetchall()
    return render_template("customers.html", customers=rows)

@app.route("/packages", methods=["GET", "POST"])
@login_required
def packages():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        try:
            price = float(request.form.get("price", ""))
            hours = int(request.form.get("hours", ""))
            if not name or price < 0 or hours < 1:
                raise ValueError()
        except ValueError:
            flash("Enter a package name, non-negative price and duration of at least one hour.", "error")
            return redirect(url_for("packages"))
        with db() as con:
            con.execute("INSERT INTO packages(name,price,duration_hours) VALUES(?,?,?)", (name, price, hours))
        flash("Package created.", "success")
        return redirect(url_for("packages"))
    with db() as con:
        rows = con.execute("SELECT * FROM packages ORDER BY price").fetchall()
    return render_template("packages.html", packages=rows)

@app.route("/vouchers", methods=["GET", "POST"])
@login_required
def vouchers():
    if request.method == "POST":
        try:
            customer_id = int(request.form["customer_id"])
            package_id = int(request.form["package_id"])
        except (KeyError, ValueError):
            flash("Select a customer and package.", "error")
            return redirect(url_for("vouchers"))
        with db() as con:
            customer = con.execute("SELECT id FROM customers WHERE id=?", (customer_id,)).fetchone()
            package = con.execute("SELECT * FROM packages WHERE id=?", (package_id,)).fetchone()
            if not customer or not package:
                flash("Invalid customer or package.", "error")
                return redirect(url_for("vouchers"))
            code = make_code()
            while con.execute("SELECT id FROM vouchers WHERE code=?", (code,)).fetchone():
                code = make_code()
            con.execute(
                "INSERT INTO vouchers(code,customer_id,package_id,status,created_at) VALUES(?,?,?,?,?)",
                (code, customer_id, package_id, "Unused", datetime.now().strftime("%Y-%m-%d %H:%M"))
            )
        flash(f"Voucher created: {code}. It is not an automatic hotspot login.", "success")
        return redirect(url_for("vouchers"))
    with db() as con:
        customers_list = con.execute("SELECT * FROM customers ORDER BY name").fetchall()
        packages_list = con.execute("SELECT * FROM packages ORDER BY price").fetchall()
        rows = con.execute("""
            SELECT v.*, c.name AS customer_name, p.name AS package_name, p.duration_hours
            FROM vouchers v
            LEFT JOIN customers c ON c.id=v.customer_id
            JOIN packages p ON p.id=v.package_id
            ORDER BY v.id DESC
        """).fetchall()
    return render_template("vouchers.html", vouchers=rows, customers=customers_list, packages=packages_list)

@app.route("/vouchers/<int:voucher_id>/activate", methods=["POST"])
@login_required
def activate_voucher(voucher_id):
    with db() as con:
        v = con.execute("""
            SELECT v.*, p.duration_hours FROM vouchers v
            JOIN packages p ON p.id=v.package_id WHERE v.id=?
        """, (voucher_id,)).fetchone()
        if not v:
            flash("Voucher not found.", "error")
        elif v["status"] != "Unused":
            flash("Only unused vouchers can be activated.", "error")
        else:
            now = datetime.now()
            expiry = now + timedelta(hours=v["duration_hours"])
            con.execute(
                "UPDATE vouchers SET status='Active', created_at=?, expires_at=? WHERE id=?",
                (now.strftime("%Y-%m-%d %H:%M"), expiry.strftime("%Y-%m-%d %H:%M"), voucher_id)
            )
            flash("Voucher marked active. Remember to allow this device on your phone hotspot.", "success")
    return redirect(url_for("vouchers"))

@app.route("/payments", methods=["GET", "POST"])
@login_required
def payments():
    if request.method == "POST":
        try:
            customer_id = int(request.form["customer_id"])
            amount = float(request.form["amount"])
            if amount < 0:
                raise ValueError()
        except (KeyError, ValueError):
            flash("Enter a valid customer and amount.", "error")
            return redirect(url_for("payments"))
        method = request.form.get("method", "M-Pesa")
        reference = request.form.get("reference", "").strip()
        status = request.form.get("status", "Pending")
        if status not in ("Pending", "Confirmed", "Rejected"):
            status = "Pending"
        with db() as con:
            exists = con.execute("SELECT id FROM customers WHERE id=?", (customer_id,)).fetchone()
            if not exists:
                flash("Customer not found.", "error")
            else:
                con.execute("""
                    INSERT INTO payments(customer_id,amount,method,reference,status,created_at)
                    VALUES(?,?,?,?,?,?)
                """, (customer_id, amount, method, reference, status, datetime.now().strftime("%Y-%m-%d %H:%M")))
                flash("Payment record saved. Only mark it confirmed after verifying the payment.", "success")
        return redirect(url_for("payments"))
    with db() as con:
        customers_list = con.execute("SELECT * FROM customers ORDER BY name").fetchall()
        rows = con.execute("""
            SELECT p.*, c.name AS customer_name FROM payments p
            LEFT JOIN customers c ON c.id=p.customer_id ORDER BY p.id DESC
        """).fetchall()
    return render_template("payments.html", payments=rows, customers=customers_list)

if __name__ == "__main__":
    init_db()
    # Accessible to devices on the same local network; use only on a trusted network.
    app.run(host="0.0.0.0", port=5000, debug=False)
