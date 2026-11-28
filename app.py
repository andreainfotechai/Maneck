import os
from functools import wraps
from datetime import date

import mysql.connector
import requests

from flask import (
    Flask, render_template, request,
    redirect, url_for, session, flash
)

app = Flask(__name__)

app.secret_key = os.environ.get("SECRET_KEY", "change-this-secret")

# ---------- DATABASE SETTINGS ----------
DB = {
    "host": "localhost",
    "user": "root",
    "password": "root",
    "database": "hotel_db"
}

# ---------- FAST2SMS SETTINGS ----------
FAST2SMS_API_KEY = os.environ.get("FAST2SMS_API_KEY", "S9ueDbOdxVVJoZzig5Wx9ju6Yoxcp9aPvUPLf5KAxYEgI8VBNyRn6Iz0drK5")
WA_MESSAGE_ID = "43415"
WA_PHONE_NUMBER_ID = "1432391569954657"
WA_URL = "https://www.fast2sms.com/dev/whatsapp"
WA_COUNTRY_CODE = "91"

# Owner receives a copy of every booking message
OWNER_PHONE = os.environ.get("OWNER_PHONE", "9442348741")

# ---------- HOTEL SETTINGS ----------
ROOM_TYPES = ["Single", "Double", "Executive", "Dormitary"]

BRANCH = [
    "Maneck Tourist Home",
    "Hotel Maneck Residency",
    "Hotel Rathna"
]


# ---------- DATABASE CONNECTION ----------
def get_db():
    return mysql.connector.connect(**DB)


# ---------- LOGIN REQUIRED ----------
def login_required(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        if "user" not in session:
            return redirect(url_for("login"))
        return f(*args, **kwargs)
    return wrapper


# ---------- WHATSAPP FUNCTIONS ----------
def _fmt_date(d):
    if hasattr(d, "strftime"):
        return d.strftime("%d-%m-%Y")
    return str(d)


def _clean(v):
    return str(v).replace("|", "/").strip() or "-"


def _send_to_number(b, phone):
    """Send the booking template to ONE phone number."""

    if not FAST2SMS_API_KEY:
        return False, "Fast2SMS API key is missing", "API key not configured"

    if not WA_PHONE_NUMBER_ID.isdigit():
        return False, "Invalid WhatsApp Phone Number ID", "Phone Number ID must be numeric"

    variables = "|".join(_clean(v) for v in [
        b["recno"],
        _fmt_date(b["bookdate"]),
        b["guestname"],
        b["phoneno"],
        b["roomno"],
        b["roomtype"],
        "%.2f" % float(b["advanceamount"]),
        b["branch"]
    ])

    number = WA_COUNTRY_CODE + str(phone).strip()

    try:
        response = requests.get(
            WA_URL,
            params={
                "authorization": FAST2SMS_API_KEY,
                "message_id": WA_MESSAGE_ID,
                "phone_number_id": WA_PHONE_NUMBER_ID,
                "numbers": number,
                "variables_values": variables
            },
            headers={
                "authorization": FAST2SMS_API_KEY
            },
            timeout=20
        )

        raw = "HTTP %s | %s" % (response.status_code, response.text)

        try:
            data = response.json()
        except ValueError:
            return False, "Invalid Fast2SMS response", raw

        ok = (
            response.ok and
            (
                data.get("return") is True or
                data.get("status") is True
            )
        )

        msg = data.get("message", "")

        if isinstance(msg, list):
            msg = "; ".join(str(x) for x in msg)

        return ok, str(msg) or ("OK" if ok else "Failed"), raw

    except requests.RequestException as e:
        return False, str(e), "WhatsApp API Error: %s" % e


def send_whatsapp(b):
    """Send to guest AND owner.
    Returns (ok, msg, raw). ok is True only if both were sent."""

    guest_ok, guest_msg, guest_raw = _send_to_number(b, b["phoneno"])
    owner_ok, owner_msg, owner_raw = _send_to_number(b, OWNER_PHONE)

    ok = guest_ok and owner_ok

    problems = []
    if not guest_ok:
        problems.append("Guest: %s" % guest_msg)
    if not owner_ok:
        problems.append("Owner: %s" % owner_msg)

    msg = "; ".join(problems) if problems else "OK"

    raw = "GUEST -> %s || OWNER -> %s" % (guest_raw, owner_raw)

    return ok, msg, raw


# ---------- SAVE WHATSAPP STATUS ----------
def save_wa_result(recno, ok, raw):

    db = get_db()

    try:
        cur = db.cursor()

        cur.execute(
            """
            UPDATE advance_booking
            SET wa_status=%s, wa_response=%s
            WHERE recno=%s
            """,
            (
                "Sent" if ok else "Failed",
                raw[:2000],
                recno
            )
        )

        db.commit()

    finally:
        db.close()


# ---------- LOGIN ----------
@app.route("/", methods=["GET", "POST"])
@app.route("/login", methods=["GET", "POST"])
def login():

    if "user" in session:
        return redirect(url_for("dashboard"))

    if request.method == "POST":

        u = request.form["username"].strip()
        p = request.form["password"].strip()

        db = get_db()

        try:
            cur = db.cursor()

            cur.execute(
                """
                SELECT id
                FROM users
                WHERE username=%s AND password=%s
                """,
                (u, p)
            )

            row = cur.fetchone()

        finally:
            db.close()

        if row:
            session.clear()
            session["user"] = u
            return redirect(url_for("dashboard"))

        flash("Invalid username or password", "error")

    return render_template("login.html")


# ---------- LOGOUT ----------
@app.route("/logout")
def logout():

    session.clear()

    return redirect(url_for("login"))


# ==================================================
# DASHBOARD PAGE
# ==================================================
@app.route("/dashboard")
@login_required
def dashboard():

    db = get_db()

    try:
        cur = db.cursor(dictionary=True)

        cur.execute("""
            SELECT COUNT(*) AS total
            FROM advance_booking
        """)

        total_bookings = cur.fetchone()["total"]

        cur.execute("""
            SELECT COALESCE(SUM(advanceamount), 0) AS total
            FROM advance_booking
        """)

        total_advance = cur.fetchone()["total"]

        cur.execute("""
            SELECT COUNT(*) AS total
            FROM advance_booking
            WHERE bookdate = CURDATE()
        """)

        today_bookings = cur.fetchone()["total"]

        cur.execute("""
            SELECT COUNT(*) AS total
            FROM advance_booking
            WHERE wa_status IS NULL
               OR wa_status = 'Pending'
               OR wa_status = 'Failed'
        """)

        pending_whatsapp = cur.fetchone()["total"]

    finally:
        db.close()

    return render_template(
        "dashboard.html",
        total_bookings=total_bookings,
        total_advance=total_advance,
        today_bookings=today_bookings,
        pending_whatsapp=pending_whatsapp
    )


# ==================================================
# BOOKING PAGE
# ==================================================
@app.route("/booking")
@login_required
def booking():

    db = get_db()

    try:
        cur = db.cursor(dictionary=True)

        cur.execute("""
            SELECT COALESCE(MAX(recno), 0) + 1 AS nxt
            FROM advance_booking
        """)

        next_rec = cur.fetchone()["nxt"]

        cur.execute("""
            SELECT *
            FROM advance_booking
            ORDER BY recno DESC
            LIMIT 100
        """)

        bookings = cur.fetchall()

    finally:
        db.close()

    return render_template(
        "booking.html",
        bookings=bookings,
        next_rec=next_rec,
        today=date.today().isoformat(),
        room_types=ROOM_TYPES,
        branch=BRANCH
    )


# ==================================================
# SAVE NEW BOOKING
# ==================================================
@app.route("/booking/save", methods=["POST"])
@login_required
def save_booking():

    f = request.form

    phone = f.get("phoneno", "").strip()
    roomno = f.get("roomno", "").strip()
    guestname = f.get("guestname", "").strip()
    place = f.get("place", "").strip()
    roomtype = f.get("roomtype", "").strip()
    branch = f.get("branch", "").strip()
    bookdate = f.get("bookdate", "").strip()

    if not (phone.isdigit() and len(phone) == 10):
        flash("Phone number must be 10 digits", "error")
        return redirect(url_for("booking"))

    if roomtype not in ROOM_TYPES:
        flash("Select a valid room type", "error")
        return redirect(url_for("booking"))

    if branch not in BRANCH:
        flash("Please select a valid branch", "error")
        return redirect(url_for("booking"))

    if not guestname or not roomno or not bookdate:
        flash("Please enter all required booking details", "error")
        return redirect(url_for("booking"))

    try:
        valid_date = date.fromisoformat(bookdate)
    except ValueError:
        flash("Invalid booking date", "error")
        return redirect(url_for("booking"))

    try:
        amount = float(f.get("advanceamount") or 0)

        if amount < 0:
            raise ValueError()

    except ValueError:
        flash("Advance amount must be a valid positive number", "error")
        return redirect(url_for("booking"))

    db = get_db()

    try:
        cur = db.cursor(dictionary=True)

        # Duplicate room check
        if roomtype != "Dormitary":

            cur.execute(
                """
                SELECT recno
                FROM advance_booking
                WHERE roomno=%s AND bookdate=%s
                """,
                (roomno, valid_date)
            )

            existing = cur.fetchone()

            if existing:
                flash(
                    "Room %s is already booked on that date" % roomno,
                    "error"
                )
                return redirect(url_for("booking"))

        cur.execute(
            """
            INSERT INTO advance_booking
            (
                bookdate,
                guestname,
                place,
                phoneno,
                roomno,
                roomtype,
                advanceamount,
                branch
            )
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
            """,
            (
                valid_date,
                guestname,
                place,
                phone,
                roomno,
                roomtype,
                amount,
                branch
            )
        )

        db.commit()

        recno = cur.lastrowid

        cur.execute("""
            SELECT *
            FROM advance_booking
            WHERE recno=%s
        """, (recno,))

        booking_data = cur.fetchone()

    finally:
        db.close()

    # Send WhatsApp to guest and owner
    try:
        ok, msg, raw = send_whatsapp(booking_data)

    except Exception as e:
        ok = False
        msg = str(e)
        raw = "WhatsApp processing error: %s" % e

    try:
        save_wa_result(recno, ok, raw)

    except mysql.connector.Error as e:
        flash(
            "Booking #%d saved, but WhatsApp status update failed: %s"
            % (recno, e),
            "error"
        )
        return redirect(url_for("booking"))

    if ok:
        flash(
            "Booking #%d saved successfully. WhatsApp sent to guest and owner."
            % recno,
            "success"
        )
    else:
        flash(
            "Booking #%d saved. WhatsApp FAILED: %s. Please use Resend."
            % (recno, msg),
            "error"
        )

    return redirect(url_for("booking"))


# ==================================================
# RESEND WHATSAPP
# ==================================================
@app.route("/booking/resend/<int:recno>", methods=["POST"])
@login_required
def resend(recno):

    db = get_db()

    try:
        cur = db.cursor(dictionary=True)

        cur.execute("""
            SELECT *
            FROM advance_booking
            WHERE recno=%s
        """, (recno,))

        booking_data = cur.fetchone()

    finally:
        db.close()

    if not booking_data:
        flash("Booking not found", "error")
        return redirect(url_for("booking"))

    try:
        ok, msg, raw = send_whatsapp(booking_data)

        save_wa_result(recno, ok, raw)

        if ok:
            flash(
                "WhatsApp sent to guest and owner for booking #%d"
                % recno,
                "success"
            )
        else:
            flash(
                "WhatsApp failed for booking #%d: %s"
                % (recno, msg),
                "error"
            )

    except Exception as e:
        flash("WhatsApp resend error: %s" % e, "error")

    return redirect(url_for("booking"))


# ==================================================
# REPORTS PAGE
# ==================================================
@app.route("/reports")
@login_required
def reports():

    from_date = request.args.get("from_date", "").strip()
    to_date = request.args.get("to_date", "").strip()
    selected_branch = request.args.get("branch", "").strip()

    query = """
        SELECT *
        FROM advance_booking
        WHERE 1=1
    """

    params = []

    if from_date:
        try:
            date.fromisoformat(from_date)
            query += " AND bookdate >= %s"
            params.append(from_date)
        except ValueError:
            flash("Invalid From Date", "error")
            return redirect(url_for("reports"))

    if to_date:
        try:
            date.fromisoformat(to_date)
            query += " AND bookdate <= %s"
            params.append(to_date)
        except ValueError:
            flash("Invalid To Date", "error")
            return redirect(url_for("reports"))

    if from_date and to_date and from_date > to_date:
        flash("From Date cannot be after To Date", "error")
        return redirect(url_for("reports"))

    if selected_branch:
        if selected_branch not in BRANCH:
            flash("Invalid branch selected", "error")
            return redirect(url_for("reports"))

        query += " AND branch = %s"
        params.append(selected_branch)

    query += " ORDER BY bookdate DESC, recno DESC"

    db = get_db()

    try:
        cur = db.cursor(dictionary=True)

        cur.execute(query, tuple(params))
        bookings = cur.fetchall()

    finally:
        db.close()

    # Totals now follow the same filters as the list
    total_bookings = len(bookings)
    total_advance = sum(float(b["advanceamount"] or 0) for b in bookings)

    return render_template(
        "reports.html",
        bookings=bookings,
        branches=BRANCH,
        total_bookings=total_bookings,
        total_advance=total_advance
    )


# ---------- RUN APPLICATION ----------
if __name__ == "__main__":

    app.run(
        host="192.168.1.202",port=5002,debug=False)
