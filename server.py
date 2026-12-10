"""SK IT Centre Attendance System

Beginner-friendly Python web server using http.server and XAMPP MySQL.
No web framework and no JavaScript are used.
"""

from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import parse_qs, urlparse
from http.cookies import SimpleCookie
from datetime import datetime, date, time, timedelta
from zoneinfo import ZoneInfo
from pathlib import Path
import hashlib
import secrets
import mysql.connector
import csv
import io
import html

# -------------------- BASIC SETTINGS --------------------

BASE = Path(__file__).parent
HOST = "localhost"
PORT = 8000
TZ = ZoneInfo("Asia/Dhaka")
DEADLINE = time(19, 0)       # 7:00 PM
ABSENT_TIME = time(3, 0)     # 3:00 AM next day
SESSIONS = {}                # Keeps logged-in sessions while server is running

# XAMPP database settings. Change these if your MySQL settings are different.
DB_HOST = "127.0.0.1"
DB_PORT = 3306
DB_USER = "root"
DB_PASSWORD = ""
DB_NAME = "attendance_system"


# -------------------- DATABASE FUNCTIONS --------------------

def connect_database():
    """Connect Python to the attendance_system database."""
    return mysql.connector.connect(
        host=DB_HOST,
        port=DB_PORT,
        user=DB_USER,
        password=DB_PASSWORD,
        database=DB_NAME
    )


def run_query(sql, values=(), get_one=False, get_all=False):
    """Run a SELECT query and return its result."""
    connection = connect_database()
    cursor = connection.cursor(dictionary=True)
    cursor.execute(sql, values)

    if get_one:
        result = cursor.fetchone()
    elif get_all:
        result = cursor.fetchall()
    else:
        result = None

    cursor.close()
    connection.close()
    return result


def run_change(sql, values=()):
    """Run INSERT, UPDATE or DELETE and save the change."""
    connection = connect_database()
    cursor = connection.cursor()
    cursor.execute(sql, values)
    connection.commit()
    new_id = cursor.lastrowid
    cursor.close()
    connection.close()
    return new_id


def password_hash(password, salt=None):
    """Create a secure password hash using Python's built-in hashlib."""
    if salt is None:
        salt = secrets.token_hex(16)
    hashed = hashlib.pbkdf2_hmac(
        "sha256", password.encode(), salt.encode(), 120000
    ).hex()
    return salt + "$" + hashed


def password_matches(password, saved_hash):
    """Check a typed password against the saved password hash."""
    try:
        salt, old_hash = saved_hash.split("$", 1)
        new_hash = hashlib.pbkdf2_hmac(
            "sha256", password.encode(), salt.encode(), 120000
        ).hex()
        return secrets.compare_digest(new_hash, old_hash)
    except (ValueError, AttributeError):
        return False


def create_first_accounts():
    """Create demo accounts only when the employees table is empty."""
    employees = run_query("SELECT employee_id FROM employees LIMIT 1", get_one=True)
    if employees:
        return

    demo_accounts = [
        ("admin", "System Admin", password_hash("admin123"), "admin", 1),
        ("101", "Rahim Uddin", password_hash("user123"), "user", 1),
        ("102", "Nusrat Jahan", password_hash("user123"), "user", 1),
        ("103", "Imran Hossain", password_hash("user123"), "user", 1)
    ]

    connection = connect_database()
    cursor = connection.cursor()
    cursor.executemany(
        "INSERT INTO employees (employee_id, employee_name, password_hash, role, active) "
        "VALUES (%s, %s, %s, %s, %s)", demo_accounts
    )
    connection.commit()
    cursor.close()
    connection.close()
    print("Demo accounts created in the employees table.")


def employee_by_id(employee_id):
    return run_query(
        "SELECT employee_id, employee_name, password_hash, role, active "
        "FROM employees WHERE employee_id = %s AND active = 1",
        (employee_id,), get_one=True
    )


def all_employees():
    return run_query(
        "SELECT employee_id, employee_name, password_hash, role, active "
        "FROM employees ORDER BY role, employee_name", get_all=True
    )


def notify(employee_id, message):
    run_change(
        "INSERT INTO notifications (employee_id, message, created_at, is_read) "
        "VALUES (%s, %s, %s, 0)",
        (employee_id, message, datetime.now(TZ).replace(tzinfo=None))
    )


# -------------------- ATTENDANCE FUNCTIONS --------------------

def working_day(day):
    """Monday to Friday are working days."""
    return day.weekday() < 5


def shift_for_time(moment):
    """Between midnight and 2:59 AM belongs to the previous workday."""
    if moment.timetz().replace(tzinfo=None) < ABSENT_TIME:
        return moment.date() - timedelta(days=1)
    return moment.date()


def attendance_record(employee_id, day):
    return run_query(
        "SELECT attendance_id, employee_id, attendance_date, checkin_time, status "
        "FROM attendance WHERE employee_id = %s AND attendance_date = %s",
        (employee_id, day), get_one=True
    )


def record_checkin(employee_id, moment=None):
    """Record one check-in per employee per workday."""
    if moment is None:
        moment = datetime.now(TZ)

    shift_day = shift_for_time(moment)

    if not working_day(shift_day):
        return False, "This date is not a working day."

    # The previous workday closes at 3:00 AM the following day.
    if moment.date() == shift_day + timedelta(days=1) and moment.time() >= ABSENT_TIME:
        return False, "The attendance window has closed at 3:00 AM."

    if attendance_record(employee_id, shift_day):
        return False, "A check-in is already recorded for this date."

    status = "Present" if moment.date() == shift_day and moment.time() <= DEADLINE else "Late"

    try:
        run_change(
            "INSERT INTO attendance (employee_id, attendance_date, checkin_time, status) "
            "VALUES (%s, %s, %s, %s)",
            (employee_id, shift_day, moment.replace(tzinfo=None), status)
        )
    except mysql.connector.IntegrityError:
        return False, "A check-in is already recorded for this date."

    notify(
        employee_id,
        "Your attendance for " + shift_day.strftime("%d %b %Y") + " is marked " + status + "."
    )
    return True, "Check-in saved as " + status + "."


def leave_for(employee_id, day):
    return run_query(
        "SELECT leave_id, employee_id, start_date, end_date, reason, status "
        "FROM leave_requests WHERE employee_id = %s AND status = 'Approved' "
        "AND start_date <= %s AND end_date >= %s LIMIT 1",
        (employee_id, day, day), get_one=True
    )


def status_for(employee_id, day, now=None):
    """Find the calendar status for one employee on one date."""
    if not working_day(day):
        return "Weekend", ""

    approved_leave = leave_for(employee_id, day)
    if approved_leave:
        return "On Leave", ""

    record = attendance_record(employee_id, day)
    if record:
        checkin = record["checkin_time"].strftime("%Y-%m-%d %H:%M:%S")
        return record["status"], checkin

    if now is None:
        now = datetime.now(TZ)

    close_at = datetime.combine(day + timedelta(days=1), ABSENT_TIME, TZ)
    if now >= close_at:
        return "Absent", ""
    if day > now.date():
        return "Upcoming", ""
    return "Not marked", ""


def month_days(year, month):
    first = date(year, month, 1)
    if month == 12:
        next_month = date(year + 1, 1, 1)
    else:
        next_month = date(year, month + 1, 1)
    return first, (next_month - first).days


def counts_for_month(employee_id, year, month):
    counts = {"Present": 0, "Late": 0, "Absent": 0, "On Leave": 0}
    first, total = month_days(year, month)
    now = datetime.now(TZ)
    for number in range(1, total + 1):
        day = date(year, month, number)
        status, _ = status_for(employee_id, day, now)
        if status in counts:
            counts[status] += 1
    return counts


# -------------------- HTML PAGE FUNCTIONS --------------------

def e(value):
    return html.escape(str(value))


def page(title, body, user=None, message=""):
    if user:
        if user["role"] == "admin":
            links = [
                ("Dashboard", "/dashboard"), ("All Attendance", "/attendance"),
                ("Employees", "/employees"),
                ("Leave Requests", "/leave-admin"), ("Monthly Reports", "/reports"),
                ("Notifications", "/notifications"), ("Change Password", "/password")
            ]
        else:
            links = [
                ("Dashboard", "/dashboard"), ("Monthly Report", "/reports"), ("Apply for Leave", "/leave"),
                ("Notifications", "/notifications"), ("Password Help", "/password")
            ]
        nav = "<div class='menu'><h2>SK IT Centre</h2>"
        for label, url in links:
            nav += "<a href='" + url + "'>" + label + "</a>"
        nav += "<a href='/logout'>Log out</a></div>"
        top = "<div class='top'>Logged in: <b>" + e(user["employee_name"]) + "</b> (" + e(user["role"]) + ")</div>"
        content = "<div class='layout'>" + nav + "<div class='main'>" + top
    else:
        content = "<div class='login-wrap'><div class='login-box'>"

    if message:
        content += "<p class='message'>" + e(message) + "</p>"
    content += body + "</div></div>"

    return (
        "<!DOCTYPE html><html lang='en'><head><meta charset='UTF-8'>"
        "<meta name='viewport' content='width=device-width, initial-scale=1'>"
        "<title>" + e(title) + " - SK IT Centre</title>"
        "<link rel='stylesheet' href='/style.css'></head><body>" + content + "</body></html>"
    )


def badge(status):
    safe = e(status).lower().replace(" ", "-")
    return "<span class='badge " + safe + "'>" + e(status) + "</span>"


def calendar_html(employee, year, month, selected=None, admin_view=False):
    first, total = month_days(year, month)
    start = first.weekday()
    out = "<h2>Attendance Calendar</h2>"
    out += "<form method='get' action='/dashboard' class='form-row'>"

    if admin_view:
        out += "<label>Employee <select name='employee_id'>"
        for emp in all_employees():
            if emp["role"] == "user":
                chosen = " selected" if emp["employee_id"] == employee.get("view_employee") else ""
                out += "<option value='" + e(emp["employee_id"]) + "'" + chosen + ">" + e(emp["employee_name"]) + "</option>"
        out += "</select></label>"

    out += "<label>Month <input type='month' name='month' value='" + f"{year:04d}-{month:02d}" + "'></label><button>Show</button></form>"
    out += "<div class='legend'>" + " ".join(
        badge(x) for x in ["Present", "Late", "Absent", "On Leave", "Weekend"]
    ) + "</div>"
    out += "<table class='calendar'><tr>"
    out += "".join("<th>" + day_name + "</th>" for day_name in ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"])
    out += "</tr><tr>"

    cell = 0
    for _ in range(start):
        out += "<td class='empty'></td>"
        cell += 1

    for number in range(1, total + 1):
        day = date(year, month, number)
        status, checkin = status_for(employee["employee_id"], day)
        css_class = status.lower().replace(" ", "-")
        url = "/dashboard?date=" + day.isoformat() + "&month=" + f"{year:04d}-{month:02d}"
        if admin_view:
            url += "&employee_id=" + employee["employee_id"]
        selected_class = " selected" if selected == day else ""
        out += (
            "<td><a class='day " + css_class + selected_class + "' href='" + url + "'>"
            "<b>" + str(number) + "</b><small>" + e(status) + "</small></a></td>"
        )
        cell += 1
        if cell % 7 == 0 and number != total:
            out += "</tr><tr>"

    while cell % 7:
        out += "<td class='empty'></td>"
        cell += 1
    out += "</tr></table>"

    if selected:
        status, checkin = status_for(employee["employee_id"], selected)
        out += "<div class='panel'><h3>" + selected.strftime("%A, %d %B %Y") + "</h3>"
        out += "<p>Status: " + badge(status) + "</p>"
        out += "<p>Check-in: <b>" + (e(checkin) if checkin else "No check-in recorded") + "</b></p></div>"

    return out


# -------------------- WEB SERVER --------------------

class AttendanceHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        print("%s - %s" % (self.address_string(), format % args))

    def current_user(self):
        cookie = SimpleCookie(self.headers.get("Cookie", ""))
        if "session" in cookie:
            employee_id = SESSIONS.get(cookie["session"].value)
            if employee_id:
                return employee_by_id(employee_id)
        return None

    def send_html(self, text, status=200):
        raw = text.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def redirect(self, path, headers=None):
        self.send_response(303)
        self.send_header("Location", path)
        if headers:
            for key, value in headers:
                self.send_header(key, value)
        self.end_headers()

    def read_form(self):
        length = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(length).decode("utf-8")
        return {key: values[0] for key, values in parse_qs(raw).items()}

    def database_error(self, error):
        print("Database error:", error)
        body = "<h2>Database connection problem</h2>"
        body += "<p>Python could not read or save information in MySQL.</p>"
        body += "<p>Check that MySQL is running in XAMPP and that the database settings in server.py are correct.</p>"
        self.send_html(page("Database Error", body), 500)

    def do_GET(self):
        try:
            self.show_page()
        except mysql.connector.Error as error:
            self.database_error(error)
        except Exception as error:
            print("Application error:", error)
            self.send_error(500, "An application error occurred. Check the VS Code terminal.")

    def show_page(self):
        parsed = urlparse(self.path)
        path = parsed.path
        query = parse_qs(parsed.query)
        user = self.current_user()

        if path == "/style.css":
            raw = (BASE / "style.css").read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/css; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return

        if path in ["/", "/index.html"]:
            if user:
                self.redirect("/dashboard")
                return
            body = "<h1>SK IT Centre</h1><p>Employee Attendance System</p><h2>Login</h2>"
            body += "<form method='post' action='/login'><label>Employee ID</label>"
            body += "<input name='employee_id' required><label>Password</label>"
            body += "<input type='password' name='password' required><button>Login</button></form>"
            self.send_html(page("Login", body))
            return

        if path == "/logout":
            cookie = SimpleCookie(self.headers.get("Cookie", ""))
            if "session" in cookie:
                SESSIONS.pop(cookie["session"].value, None)
            self.redirect("/", [("Set-Cookie", "session=; Max-Age=0; HttpOnly; SameSite=Lax; Path=/")])
            return

        if not user:
            self.redirect("/")
            return

        if path == "/dashboard":
            today = shift_for_time(datetime.now(TZ))
            month_text = query.get("month", [today.strftime("%Y-%m")])[0]
            try:
                year, month = map(int, month_text.split("-"))
                date(year, month, 1)
            except (ValueError, TypeError):
                year, month = today.year, today.month

            if query.get("message") == ["checked-in"]:
                body_message = "Your check-in has been recorded."
            elif query.get("message") == ["checkin-unavailable"]:
                body_message = "Check-in could not be recorded. It may already exist or the attendance window may be closed."
            else:
                body_message = ""

            if user["role"] == "admin":
                employees = [emp for emp in all_employees() if emp["role"] == "user"]
                present = late = absent = 0
                for emp in employees:
                    status, _ = status_for(emp["employee_id"], today)
                    present += status == "Present"
                    late += status == "Late"
                    absent += status == "Absent"

                body = "<h2>Hello " + e(user["employee_name"]) + "</h2>"
                body += "<div class='cards'>"
                for label, value in [("Employees", len(employees)), ("Present", present), ("Late", late), ("Absent", absent)]:
                    body += "<div class='card'>" + label + "<b>" + str(value) + "</b></div>"
                body += "</div><h3>Employee attendance calendar</h3>"

                selected_id = query.get("employee_id", [""])[0]
                if not selected_id and employees:
                    selected_id = employees[0]["employee_id"]
                target = employee_by_id(selected_id) if selected_id else None
                if target and target["role"] == "user":
                    target = dict(target)
                    target["view_employee"] = selected_id
                    try:
                        selected = date.fromisoformat(query.get("date", [""])[0]) if query.get("date") else None
                    except ValueError:
                        selected = None
                    if selected and (selected.year != year or selected.month != month):
                        selected = None
                    body += "<p>Calendar for: <b>" + e(target["employee_name"]) + "</b></p>"
                    body += calendar_html(target, year, month, selected, admin_view=True)
                else:
                    body += "<p>No employees have been added yet.</p>"
            else:
                status, checkin = status_for(user["employee_id"], today)
                counts = counts_for_month(user["employee_id"], year, month)
                now = datetime.now(TZ)
                close_at = datetime.combine(today + timedelta(days=1), ABSENT_TIME, TZ)
                can_checkin = (
                    working_day(today)
                    and not attendance_record(user["employee_id"], today)
                    and not leave_for(user["employee_id"], today)
                    and now < close_at
                    and status not in ["Absent", "Weekend", "On Leave"]
                )

                body = "<h2>Hello " + e(user["employee_name"]) + "</h2>"
                body += "<div class='panel'><h3>Today's attendance</h3>"
                body += "<p>Attendance date: <b>" + today.strftime("%d %B %Y") + "</b></p>"
                body += "<p>Check-in: <b>" + (e(checkin) if checkin else "Not recorded") + "</b></p>"
                body += "<p>Status: " + badge(status) + "</p>"
                if can_checkin:
                    body += "<form method='post' action='/checkin'><button>Check In</button></form>"
                elif checkin:
                    body += "<p class='note'>Your check-in has already been recorded.</p>"
                elif status == "Absent":
                    body += "<p class='note'>The check-in window closed at 3:00 AM.</p>"
                elif status == "On Leave":
                    body += "<p class='note'>Your leave has been approved for this date.</p>"
                else:
                    body += "<p class='note'>Check-in is unavailable today.</p>"
                body += "</div><h3>This month's progress</h3><div class='cards'>"
                for label, value in counts.items():
                    body += "<div class='card'>" + label + "<b>" + str(value) + "</b></div>"
                body += "</div><h3>My attendance calendar</h3>"
                try:
                    selected = date.fromisoformat(query.get("date", [""])[0]) if query.get("date") else None
                except ValueError:
                    selected = None
                if selected and (selected.year != year or selected.month != month):
                    selected = None
                body += calendar_html(user, year, month, selected)

            self.send_html(page("Dashboard", body, user, body_message))
            return

        if path == "/calendar":
            target = user
            if user["role"] == "admin":
                selected_id = query.get("employee_id", [""])[0]
                if not selected_id:
                    employees = [emp for emp in all_employees() if emp["role"] == "user"]
                    if not employees:
                        self.send_html(page("Calendar", "<h2>No employees have been added yet.</h2>", user))
                        return
                    selected_id = employees[0]["employee_id"]
                target = employee_by_id(selected_id)
                if not target or target["role"] != "user":
                    self.send_error(404, "Employee not found")
                    return
                target = dict(target)
                target["view_employee"] = target["employee_id"]

            month_text = query.get("month", [shift_for_time(datetime.now(TZ)).strftime("%Y-%m")])[0]
            try:
                year, month = map(int, month_text.split("-"))
                date(year, month, 1)
            except (ValueError, TypeError):
                year, month = datetime.now(TZ).year, datetime.now(TZ).month
            try:
                selected = date.fromisoformat(query.get("date", [""])[0]) if query.get("date") else None
            except ValueError:
                selected = None
            if selected and (selected.year != year or selected.month != month):
                selected = None
            body = "<p>Calendar for: <b>" + e(target["employee_name"]) + "</b></p>"
            body += calendar_html(target, year, month, selected, admin_view=True)
            self.send_html(page("Attendance Calendar", body, user))
            return

        if path == "/attendance":
            if user["role"] != "admin":
                self.send_error(403)
                return
            today = shift_for_time(datetime.now(TZ))
            body = "<h2>All Attendance</h2><h3>Current attendance date: " + today.strftime("%d %B %Y") + "</h3>"
            body += "<table><tr><th>Employee</th><th>ID</th><th>Check-in</th><th>Status</th></tr>"
            employees = [emp for emp in all_employees() if emp["role"] == "user"]
            for emp in employees:
                status, checkin = status_for(emp["employee_id"], today)
                body += "<tr><td>" + e(emp["employee_name"]) + "</td><td>" + e(emp["employee_id"]) + "</td>"
                body += "<td>" + (e(checkin) if checkin else "-") + "</td><td>" + badge(status) + "</td></tr>"
            body += "</table><h3>Previous check-in records</h3>"
            records = run_query(
                "SELECT a.attendance_date, a.employee_id, e.employee_name, a.checkin_time, a.status "
                "FROM attendance a JOIN employees e ON a.employee_id = e.employee_id "
                "ORDER BY a.attendance_date DESC, a.employee_id", get_all=True
            )
            body += "<table><tr><th>Date</th><th>Employee</th><th>ID</th><th>Check-in</th><th>Status</th></tr>"
            for item in records:
                body += "<tr><td>" + e(item["attendance_date"]) + "</td><td>" + e(item["employee_name"]) + "</td>"
                body += "<td>" + e(item["employee_id"]) + "</td><td>" + e(item["checkin_time"]) + "</td><td>" + badge(item["status"]) + "</td></tr>"
            body += "</table>"
            self.send_html(page("All Attendance", body, user))
            return

        if path == "/employees":
            if user["role"] != "admin":
                self.send_error(403)
                return
            body = "<h2>Employees</h2><table><tr><th>ID</th><th>Name</th><th>Role</th><th>Status</th></tr>"
            for emp in all_employees():
                body += "<tr><td>" + e(emp["employee_id"]) + "</td><td>" + e(emp["employee_name"]) + "</td>"
                body += "<td>" + e(emp["role"]) + "</td><td>" + ("Active" if emp["active"] else "Inactive") + "</td></tr>"
            body += "</table><p class='note'>Employee records are stored in the MySQL employees table.</p>"
            self.send_html(page("Employees", body, user))
            return

        if path == "/leave":
            if user["role"] != "user":
                self.send_error(403)
                return
            body = "<h2>My Leave Requests</h2><form method='post' action='/leave'>"
            body += "<label>Start date</label><input type='date' name='start' required>"
            body += "<label>End date</label><input type='date' name='end' required>"
            body += "<label>Reason</label><textarea name='reason' required></textarea><button>Submit leave request</button></form>"
            body += "<h3>My requests</h3><table><tr><th>Dates</th><th>Reason</th><th>Status</th></tr>"
            leaves = run_query(
                "SELECT start_date, end_date, reason, status FROM leave_requests "
                "WHERE employee_id = %s ORDER BY created_at DESC",
                (user["employee_id"],), get_all=True
            )
            for item in leaves:
                body += "<tr><td>" + e(item["start_date"]) + " to " + e(item["end_date"]) + "</td>"
                body += "<td>" + e(item["reason"]) + "</td><td>" + badge(item["status"]) + "</td></tr>"
            body += "</table>"
            self.send_html(page("Leave", body, user))
            return

        if path == "/leave-admin":
            if user["role"] != "admin":
                self.send_error(403)
                return
            leaves = run_query(
                "SELECT l.leave_id, l.employee_id, e.employee_name, l.start_date, l.end_date, l.reason, l.status "
                "FROM leave_requests l JOIN employees e ON l.employee_id = e.employee_id "
                "ORDER BY l.created_at DESC", get_all=True
            )
            body = "<h2>Leave Requests</h2><table><tr><th>Employee</th><th>Dates</th><th>Reason</th><th>Status</th><th>Action</th></tr>"
            for item in leaves:
                body += "<tr><td>" + e(item["employee_name"]) + "</td><td>" + e(item["start_date"]) + " to " + e(item["end_date"]) + "</td>"
                body += "<td>" + e(item["reason"]) + "</td><td>" + badge(item["status"]) + "</td><td>"
                if item["status"] == "Pending":
                    body += "<form method='post' action='/leave-action'><input type='hidden' name='leave_id' value='" + str(item["leave_id"]) + "'>"
                    body += "<button name='action' value='Approved'>Approve</button> "
                    body += "<button class='grey' name='action' value='Rejected'>Reject</button></form>"
                body += "</td></tr>"
            body += "</table>"
            self.send_html(page("Leave Requests", body, user))
            return

        if path == "/reports":
            month_text = query.get("month", [shift_for_time(datetime.now(TZ)).strftime("%Y-%m")])[0]
            try:
                year, month = map(int, month_text.split("-"))
                date(year, month, 1)
            except (ValueError, TypeError):
                year, month = datetime.now(TZ).year, datetime.now(TZ).month
            employees = [emp for emp in all_employees() if emp["role"] == "user"]
            if user["role"] == "user":
                employees = [user]
            body = "<h2>Monthly Report</h2><form method='get' action='/reports'>"
            body += "<label>Month</label><input type='month' name='month' value='" + f"{year:04d}-{month:02d}" + "'><button>View</button></form>"
            body += "<p><a class='button' href='/export?month=" + f"{year:04d}-{month:02d}" + "'>Download CSV for Excel</a></p>"
            body += "<table><tr><th>Employee</th><th>Present</th><th>Late</th><th>Absent</th><th>On Leave</th></tr>"
            for emp in employees:
                counts = counts_for_month(emp["employee_id"], year, month)
                body += "<tr><td>" + e(emp["employee_name"]) + "</td>"
                body += "".join("<td>" + str(counts[label]) + "</td>" for label in ["Present", "Late", "Absent", "On Leave"])
                body += "</tr>"
            body += "</table>"
            self.send_html(page("Monthly Report", body, user))
            return

        if path == "/export":
            month_text = query.get("month", [shift_for_time(datetime.now(TZ)).strftime("%Y-%m")])[0]
            try:
                year, month = map(int, month_text.split("-"))
                date(year, month, 1)
            except (ValueError, TypeError):
                year, month = datetime.now(TZ).year, datetime.now(TZ).month
            employees = [emp for emp in all_employees() if emp["role"] == "user"]
            if user["role"] == "user":
                employees = [user]
            output = io.StringIO()
            writer = csv.writer(output)
            writer.writerow(["Employee ID", "Employee Name", "Month", "Present", "Late", "Absent", "On Leave"])
            for emp in employees:
                counts = counts_for_month(emp["employee_id"], year, month)
                writer.writerow([
                    emp["employee_id"], emp["employee_name"], f"{year:04d}-{month:02d}",
                    counts["Present"], counts["Late"], counts["Absent"], counts["On Leave"]
                ])
            raw = output.getvalue().encode("utf-8-sig")
            self.send_response(200)
            self.send_header("Content-Type", "text/csv; charset=utf-8")
            self.send_header("Content-Disposition", f"attachment; filename=attendance-{year}-{month:02d}.csv")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return

        if path == "/notifications":
            if user["role"] == "admin":
                notifications = run_query(
                    "SELECT n.notification_id, n.employee_id, e.employee_name, n.message, n.created_at, n.is_read "
                    "FROM notifications n LEFT JOIN employees e ON n.employee_id = e.employee_id "
                    "ORDER BY n.created_at DESC", get_all=True
                )
            else:
                notifications = run_query(
                    "SELECT notification_id, employee_id, message, created_at, is_read "
                    "FROM notifications WHERE employee_id = %s ORDER BY created_at DESC",
                    (user["employee_id"],), get_all=True
                )
            body = "<h2>Notifications</h2><table><tr><th>Date</th><th>Employee</th><th>Message</th></tr>"
            for item in notifications:
                employee_name = item.get("employee_name", user["employee_name"])
                body += "<tr><td>" + e(item["created_at"]) + "</td><td>" + e(employee_name) + "</td>"
                body += "<td>" + e(item["message"]) + "</td></tr>"
            body += "</table>"
            self.send_html(page("Notifications", body, user))
            return

        if path == "/password":
            body = "<h2>Password Management</h2>"
            if user["role"] == "user":
                body += "<div class='panel'><p>Employees cannot change their own password.</p>"
                body += "<b>Please contact your administrator to change your password.</b></div>"
            else:
                body += "<form method='post' action='/password'><label>Account to update</label>"
                body += "<select name='employee_id'>"
                for emp in all_employees():
                    body += "<option value='" + e(emp["employee_id"]) + "'>" + e(emp["employee_name"]) + " (" + e(emp["employee_id"]) + ")</option>"
                body += "</select><label>New password</label><input type='password' name='new_password' required minlength='6'>"
                body += "<button>Change password</button></form>"
            self.send_html(page("Password", body, user))
            return

        self.send_error(404)

    def do_POST(self):
        try:
            self.handle_post()
        except mysql.connector.Error as error:
            self.database_error(error)
        except Exception as error:
            print("Application error:", error)
            self.send_error(500, "An application error occurred. Check the VS Code terminal.")

    def handle_post(self):
        path = urlparse(self.path).path
        form = self.read_form()
        user = self.current_user()

        if path == "/login":
            employee = employee_by_id(form.get("employee_id", "").strip())
            if employee and password_matches(form.get("password", ""), employee["password_hash"]):
                session_id = secrets.token_urlsafe(24)
                SESSIONS[session_id] = employee["employee_id"]
                self.redirect(
                    "/dashboard",
                    [("Set-Cookie", "session=" + session_id + "; HttpOnly; SameSite=Lax; Path=/")]
                )
                return
            body = "<h1>SK IT Centre</h1><h2>Login</h2>"
            body += "<form method='post' action='/login'><label>Employee ID</label><input name='employee_id' required>"
            body += "<label>Password</label><input type='password' name='password' required><button>Login</button></form>"
            self.send_html(page("Login", body, message="Incorrect employee ID or password."), 401)
            return

        if not user:
            self.redirect("/")
            return

        if path == "/checkin" and user["role"] == "user":
            ok, message = record_checkin(user["employee_id"])
            self.redirect("/dashboard?message=" + ("checked-in" if ok else "checkin-unavailable"))
            return

        if path == "/leave" and user["role"] == "user":
            try:
                start = date.fromisoformat(form["start"])
                end = date.fromisoformat(form["end"])
                reason = form["reason"].strip()[:500]
                if end < start or not reason:
                    raise ValueError()
                run_change(
                    "INSERT INTO leave_requests (employee_id, start_date, end_date, reason, status) "
                    "VALUES (%s, %s, %s, %s, 'Pending')",
                    (user["employee_id"], start, end, reason)
                )
                notify(
                    "admin",
                    user["employee_name"] + " submitted a leave request from " + start.isoformat() + " to " + end.isoformat() + "."
                )
                self.redirect("/leave")
                return
            except (ValueError, KeyError):
                self.send_error(400, "Please enter valid leave dates and a reason.")
                return

        if path == "/leave-action" and user["role"] == "admin":
            try:
                leave_id = int(form.get("leave_id", "0"))
            except ValueError:
                leave_id = 0
            action = form.get("action", "")
            if action in ["Approved", "Rejected"]:
                leave = run_query(
                    "SELECT leave_id, employee_id, status FROM leave_requests WHERE leave_id = %s",
                    (leave_id,), get_one=True
                )
                if leave and leave["status"] == "Pending":
                    run_change(
                        "UPDATE leave_requests SET status = %s WHERE leave_id = %s",
                        (action, leave_id)
                    )
                    notify(leave["employee_id"], "Your leave request was " + action.lower() + ".")
            self.redirect("/leave-admin")
            return

        if path == "/password" and user["role"] == "admin":
            employee = employee_by_id(form.get("employee_id", ""))
            new_password = form.get("new_password", "")
            if employee and len(new_password) >= 6:
                run_change(
                    "UPDATE employees SET password_hash = %s WHERE employee_id = %s",
                    (password_hash(new_password), employee["employee_id"])
                )
                notify(
                    employee["employee_id"],
                    "Your password was changed by the administrator. Contact the administrator if you did not request this change."
                )
            self.redirect("/password")
            return

        self.send_error(403)


# -------------------- START THE APPLICATION --------------------

if __name__ == "__main__":
    print("Connecting to the attendance_system database...")
    try:
        connection = connect_database()
        connection.close()
        create_first_accounts()
        print("Database connected successfully!")
    except mysql.connector.Error as error:
        print("Could not connect to MySQL:", error)
        print("Check XAMPP MySQL and the database settings at the top of server.py.")
        raise SystemExit(1)

    print("Attendance system running at http://localhost:" + str(PORT))
    print("Demo admin: admin / admin123 | employee: 101 / user123")
    HTTPServer((HOST, PORT), AttendanceHandler).serve_forever()
