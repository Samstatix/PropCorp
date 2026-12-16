"""Simple attendance website using Python, HTML, CSS and MySQL."""

# IMPORTS
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
from http.cookies import SimpleCookie
from datetime import datetime, date, time, timedelta
from zoneinfo import ZoneInfo
from pathlib import Path
import hashlib, secrets, html, csv, io
import mysql.connector

# SETTINGS
BASE = Path(__file__).parent
TEMPLATES = BASE / "templates"
HOST = "0.0.0.0"       # Lets office computers connect
PORT = 8000
TIME_ZONE = ZoneInfo("Asia/Dhaka")
DEADLINE = time(19, 0)  # 7 PM
ABSENT_TIME = time(3, 0)  # 3 AM next day
DB_HOST, DB_PORT = "127.0.0.1", 3306
DB_USER, DB_PASSWORD, DB_NAME = "root", "", "attendance_system"
SESSIONS = {}  # Logged-in users; cleared when Python restarts


# DATABASE

def connect_database():
    return mysql.connector.connect(
        host=DB_HOST, port=DB_PORT, user=DB_USER,
        password=DB_PASSWORD, database=DB_NAME
    )


def get_data(sql, values=(), one=False):
    connection = connect_database()
    cursor = connection.cursor(dictionary=True)
    try:
        cursor.execute(sql, values)
        return cursor.fetchone() if one else cursor.fetchall()
    finally:
        cursor.close()
        connection.close()


def save_data(sql, values=()):
    connection = connect_database()
    cursor = connection.cursor()
    try:
        cursor.execute(sql, values)
        connection.commit()
        return cursor.lastrowid
    finally:
        cursor.close()
        connection.close()


# LOGIN AND EMPLOYEES

def make_password_hash(password):
    salt = secrets.token_hex(16)
    hashed = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 120000).hex()
    return salt + "$" + hashed


def check_password(password, saved_hash):
    try:
        salt, old_hash = saved_hash.split("$", 1)
        new_hash = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 120000).hex()
        return secrets.compare_digest(new_hash, old_hash)
    except (ValueError, AttributeError):
        return False


def get_employee(employee_id):
    return get_data(
        "SELECT employee_id, employee_name, password_hash, role, active FROM employees "
        "WHERE employee_id = %s AND active = 1", (employee_id,), one=True
    )


def get_employees():
    return get_data("SELECT employee_id, employee_name, role, active FROM employees ORDER BY employee_name")


def create_demo_accounts():
    if get_data("SELECT employee_id FROM employees LIMIT 1", one=True):
        return
    accounts = [
        ("admin", "System Admin", make_password_hash("admin123"), "admin", 1),
        ("101", "Rahim Uddin", make_password_hash("user123"), "user", 1),
        ("102", "Nusrat Jahan", make_password_hash("user123"), "user", 1),
        ("103", "Imran Hossain", make_password_hash("user123"), "user", 1)
    ]
    for account in accounts:
        save_data(
            "INSERT INTO employees (employee_id, employee_name, password_hash, role, active) "
            "VALUES (%s, %s, %s, %s, %s)", account
        )
    print("Example accounts created.")


def notify(employee_id, message):
    save_data(
        "INSERT INTO notifications (employee_id, message, created_at, is_read) VALUES (%s, %s, %s, 0)",
        (employee_id, message, datetime.now(TIME_ZONE).replace(tzinfo=None))
    )


def notify_admins(message):
    for admin in get_data("SELECT employee_id FROM employees WHERE role='admin' AND active=1"):
        notify(admin["employee_id"], message)


# ATTENDANCE RULES

def is_working_day(day):
    return day.weekday() < 5  # Monday=0 to Friday=4


def attendance_date(now):
    if now.time() < ABSENT_TIME:
        return now.date() - timedelta(days=1)
    return now.date()


def get_checkin(employee_id, day):
    return get_data(
        "SELECT attendance_id, checkin_time, status FROM attendance "
        "WHERE employee_id=%s AND attendance_date=%s",
        (employee_id, day), one=True
    )


def has_approved_leave(employee_id, day):
    return get_data(
        "SELECT leave_id FROM leave_requests WHERE employee_id=%s AND status='Approved' "
        "AND start_date<=%s AND end_date>=%s",
        (employee_id, day, day), one=True
    )


def record_checkin(employee_id):
    now = datetime.now(TIME_ZONE)
    day = attendance_date(now)
    if not is_working_day(day):
        return False, "Today is not a working day."
    if has_approved_leave(employee_id, day):
        return False, "You have approved leave for this date."
    if get_checkin(employee_id, day):
        return False, "You have already checked in today."

    status = "Present" if now.date() == day and now.time() <= DEADLINE else "Late"
    try:
        save_data(
            "INSERT INTO attendance (employee_id, attendance_date, checkin_time, status) "
            "VALUES (%s, %s, %s, %s)",
            (employee_id, day, now.replace(tzinfo=None), status)
        )
    except mysql.connector.IntegrityError:
        return False, "You have already checked in today."

    notify(employee_id, "Your check-in was recorded as " + status + ".")
    return True, "Check-in saved as " + status + "."


def get_status(employee_id, day, now=None):
    if not is_working_day(day):
        return "Weekend", ""
    if has_approved_leave(employee_id, day):
        return "On Leave", ""
    record = get_checkin(employee_id, day)
    if record:
        return record["status"], record["checkin_time"].strftime("%d %b %Y, %I:%M %p")

    if now is None:
        now = datetime.now(TIME_ZONE)
    closes = datetime.combine(day + timedelta(days=1), ABSENT_TIME, TIME_ZONE)
    if now >= closes:
        return "Absent", ""
    if day > attendance_date(now):
        return "Upcoming", ""
    return "Not marked", ""


def month_length(year, month):
    first = date(year, month, 1)
    next_month = date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)
    return first, (next_month - first).days


def monthly_counts(employee_id, year, month):
    counts = {"Present": 0, "Late": 0, "Absent": 0, "On Leave": 0}
    first, total = month_length(year, month)
    now = datetime.now(TIME_ZONE)
    for number in range(1, total + 1):
        status, checkin_time = get_status(employee_id, date(year, month, number), now)
        if status in counts:
            counts[status] += 1
    return counts


# HTML HELPERS

def safe(value):
    return html.escape(str(value))


def badge(status):
    css = status.lower().replace(" ", "-")
    return "<span class='badge " + css + "'>" + safe(status) + "</span>"


def template(name, values=None):
    text = (TEMPLATES / name).read_text(encoding="utf-8")
    if values:
        for key, value in values.items():
            text = text.replace("{{" + key + "}}", str(value))
    return text


def make_table(headers, rows):
    result = "<table><tr>"
    for heading in headers:
        result += "<th>" + heading + "</th>"
    result += "</tr>"
    for row in rows:
        result += "<tr>"
        for cell in row:
            result += "<td>" + str(cell) + "</td>"
        result += "</tr>"
    return result + "</table>"


def make_page(title, body, user=None, message=""):
    if not user:
        return template("login.html", {"message": "<p class='message'>" + safe(message) + "</p>" if message else ""})

    if user["role"] == "admin":
        links = [("Dashboard", "/dashboard"), ("All Attendance", "/attendance"),
                 ("Employees", "/employees"), ("Leave Requests", "/leave-admin"),
                 ("Monthly Reports", "/reports"), ("Notifications", "/notifications"),
                 ("Change Password", "/password")]
    else:
        links = [("Dashboard", "/dashboard"), ("Monthly Report", "/reports"),
                 ("Apply for Leave", "/leave"), ("Notifications", "/notifications"),
                 ("Password Help", "/password")]

    menu = "<div class='menu'><h2>SK IT Centre</h2>"
    for label, link in links:
        menu += "<a href='" + link + "'>" + label + "</a>"
    menu += "<a href='/logout'>Log out</a></div>"
    message_html = "<p class='message'>" + safe(message) + "</p>" if message else ""
    return template("layout.html", {
        "title": safe(title), "menu": menu, "employee_name": safe(user["employee_name"]),
        "message": message_html, "body": body
    })


def make_calendar(employee_id, year, month, selected=None, admin=False):
    first, total = month_length(year, month)
    result = "<h3>Attendance Calendar</h3><form method='get' action='/dashboard'>"

    if admin:
        result += "<label>Employee <select name='employee_id'>"
        for employee in get_employees():
            if employee["role"] == "user":
                chosen = " selected" if employee["employee_id"] == employee_id else ""
                result += "<option value='" + safe(employee["employee_id"]) + "'" + chosen + ">" + safe(employee["employee_name"]) + "</option>"
        result += "</select></label>"

    result += "<label>Month <input type='month' name='month' value='" + f"{year:04d}-{month:02d}" + "'></label><button>Show</button></form>"
    result += "<div class='legend'>"
    for status in ["Present", "Late", "Absent", "On Leave", "Weekend"]:
        result += badge(status)
    result += "</div><table class='calendar'><tr>"
    for day_name in ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]:
        result += "<th>" + day_name + "</th>"
    result += "</tr><tr>"

    cell = 0
    for blank in range(first.weekday()):
        result += "<td class='empty'></td>"
        cell += 1
    for number in range(1, total + 1):
        day = date(year, month, number)
        status, checkin_time = get_status(employee_id, day)
        css = status.lower().replace(" ", "-")
        link = f"/dashboard?month={year:04d}-{month:02d}&date={day.isoformat()}"
        if admin:
            link += "&employee_id=" + safe(employee_id)
        selected_css = " selected" if selected == day else ""
        result += "<td><a class='day " + css + selected_css + "' href='" + link + "'><b>" + str(number) + "</b><small>" + safe(status) + "</small></a></td>"
        cell += 1
        if cell % 7 == 0 and number != total:
            result += "</tr><tr>"
    while cell % 7:
        result += "<td class='empty'></td>"
        cell += 1
    result += "</tr></table>"

    if selected:
        status, checkin_time = get_status(employee_id, selected)
        result += "<div class='panel'><h3>" + selected.strftime("%A, %d %B %Y") + "</h3>"
        result += "<p>Status: " + badge(status) + "</p><p>Check-in: <b>" + safe(checkin_time or "No check-in recorded") + "</b></p></div>"
    return result


def get_month(value):
    try:
        year, month = map(int, value.split("-"))
        date(year, month, 1)
        return year, month
    except (ValueError, TypeError):
        today = attendance_date(datetime.now(TIME_ZONE))
        return today.year, today.month


# WEBSITE REQUESTS
class AttendanceHandler(BaseHTTPRequestHandler):
    def current_user(self):
        cookie = SimpleCookie(self.headers.get("Cookie", ""))
        if "session" in cookie:
            employee_id = SESSIONS.get(cookie["session"].value)
            if employee_id:
                return get_employee(employee_id)
        return None

    def send_page(self, title, body, user=None, message="", status=200):
        content = make_page(title, body, user, message).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def redirect(self, path, headers=None):
        self.send_response(303)
        self.send_header("Location", path)
        for name, value in headers or []:
            self.send_header(name, value)
        self.end_headers()

    def read_form(self):
        length = int(self.headers.get("Content-Length", 0))
        fields = parse_qs(self.rfile.read(length).decode("utf-8"))
        return {key: value[0] for key, value in fields.items()}

    def database_error(self, error):
        print("Database error:", error)
        self.send_page("Database Error", "<h2>Check XAMPP MySQL and server.py database settings.</h2>", status=500)

    def do_GET(self):
        try:
            self.show_page()
        except mysql.connector.Error as error:
            self.database_error(error)
        except Exception as error:
            print("Website error:", error)
            self.send_error(500, "Check the Python terminal for details.")

    def show_page(self):
        parsed = urlparse(self.path)
        path, query = parsed.path, parse_qs(parsed.query)
        user = self.current_user()

        if path == "/style.css":
            content = (BASE / "style.css").read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/css; charset=utf-8")
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)
            return

        if path in ["/", "/login"]:
            if user:
                self.redirect("/dashboard")
            else:
                self.send_page("Login", "")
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
            self.show_dashboard(user, query)
        elif path == "/attendance" and user["role"] == "admin":
            self.show_attendance(user)
        elif path == "/employees" and user["role"] == "admin":
            rows = [[safe(e["employee_id"]), safe(e["employee_name"]), safe(e["role"]), "Active" if e["active"] else "Inactive"] for e in get_employees()]
            body = "<h2>Employees</h2>" + make_table(["ID", "Name", "Role", "Account"], rows)
            self.send_page("Employees", body, user)
        elif path == "/leave" and user["role"] == "user":
            leaves = get_data("SELECT start_date, end_date, reason, status FROM leave_requests WHERE employee_id=%s ORDER BY created_at DESC", (user["employee_id"],))
            rows = [[safe(x["start_date"]) + " to " + safe(x["end_date"]), safe(x["reason"]), badge(x["status"])] for x in leaves]
            body = template("leave.html", {"leave_rows": make_table(["Dates", "Reason", "Status"], rows)})
            self.send_page("My Leave Requests", body, user)
        elif path == "/leave-admin" and user["role"] == "admin":
            self.show_leave_requests(user)
        elif path == "/reports":
            self.show_reports(user, query)
        elif path == "/export":
            self.export_report(user, query)
        elif path == "/notifications":
            self.show_notifications(user)
        elif path == "/password":
            if user["role"] == "user":
                extra = "<div class='panel'><p>Employees cannot change their own password.</p><b>Please contact your administrator.</b></div>"
            else:
                options = "".join("<option value='" + safe(e["employee_id"]) + "'>" + safe(e["employee_name"]) + " (" + safe(e["employee_id"]) + ")</option>" for e in get_employees())
                extra = template("password_form.html", {"employee_options": options})
            self.send_page("Password Management", template("password.html", {"password_content": extra}), user)
        else:
            self.send_error(403 if path in ["/attendance", "/employees", "/leave", "/leave-admin"] else 404)

    def show_dashboard(self, user, query):
        today = attendance_date(datetime.now(TIME_ZONE))
        year, month = get_month(query.get("month", [today.strftime("%Y-%m")])[0])
        selected = None
        if query.get("date"):
            try:
                selected = date.fromisoformat(query["date"][0])
                if (selected.year, selected.month) != (year, month):
                    selected = None
            except ValueError:
                selected = None

        message = ""
        if query.get("message") == ["checkin-ok"]:
            message = "Your check-in has been saved."
        elif query.get("message") == ["checkin-failed"]:
            message = "Check-in was not saved. Please check the attendance rules."

        if user["role"] == "admin":
            employees = [e for e in get_employees() if e["role"] == "user"]
            counts = {"Employees": len(employees), "Present": 0, "Late": 0, "Absent": 0}
            for employee in employees:
                status, checkin_time = get_status(employee["employee_id"], today)
                if status in counts:
                    counts[status] += 1
            cards = "".join("<div class='card'>" + label + "<b>" + str(value) + "</b></div>" for label, value in counts.items())
            selected_id = query.get("employee_id", [employees[0]["employee_id"] if employees else ""])[0]
            target = next((e for e in employees if e["employee_id"] == selected_id), None)
            calendar = make_calendar(selected_id, year, month, selected, True) if target else "<p>No employees have been added yet.</p>"
            body = template("dashboard_admin.html", {"name": safe(user["employee_name"]), "cards": cards, "calendar": calendar})
        else:
            status, checkin_time = get_status(user["employee_id"], today)
            counts = monthly_counts(user["employee_id"], year, month)
            now = datetime.now(TIME_ZONE)
            close_time = datetime.combine(today + timedelta(days=1), ABSENT_TIME, TIME_ZONE)
            can_checkin = (is_working_day(today) and not get_checkin(user["employee_id"], today)
                           and not has_approved_leave(user["employee_id"], today)
                           and now < close_time and status not in ["Absent", "Weekend", "On Leave"])
            button = "<form method='post' action='/checkin'><button>Check In</button></form>" if can_checkin else ""
            if status == "Absent":
                button = "<p class='note'>The check-in window closed at 3 AM.</p>"
            elif status == "On Leave":
                button = "<p class='note'>Your leave is approved for this date.</p>"
            elif checkin_time:
                button = "<p class='note'>Your check-in is already recorded.</p>"
            cards = "".join("<div class='card'>" + label + "<b>" + str(value) + "</b></div>" for label, value in counts.items())
            body = template("dashboard_user.html", {
                "name": safe(user["employee_name"]), "attendance_date": today.strftime("%d %B %Y"),
                "checkin_time": safe(checkin_time or "Not recorded"), "status": badge(status),
                "checkin_button": button, "monthly_cards": cards,
                "calendar": make_calendar(user["employee_id"], year, month, selected)
            })
        self.send_page("Dashboard", body, user, message)

    def show_attendance(self, user):
        today = attendance_date(datetime.now(TIME_ZONE))
        today_rows = []
        for employee in get_employees():
            if employee["role"] == "user":
                status, checkin_time = get_status(employee["employee_id"], today)
                today_rows.append([safe(employee["employee_name"]), safe(employee["employee_id"]), safe(checkin_time or "-"), badge(status)])
        records = get_data("SELECT a.attendance_date, a.employee_id, e.employee_name, a.checkin_time, a.status FROM attendance a JOIN employees e ON a.employee_id=e.employee_id ORDER BY a.attendance_date DESC")
        history_rows = [[safe(r["attendance_date"]), safe(r["employee_name"]), safe(r["employee_id"]), safe(r["checkin_time"]), badge(r["status"])] for r in records]
        body = template("attendance.html", {
            "today": today.strftime("%d %B %Y"),
            "today_rows": make_table(["Employee", "ID", "Check-in", "Status"], today_rows),
            "history_rows": make_table(["Date", "Employee", "ID", "Check-in", "Status"], history_rows)
        })
        self.send_page("All Attendance", body, user)

    def show_leave_requests(self, user):
        leaves = get_data("SELECT l.leave_id, e.employee_name, l.start_date, l.end_date, l.reason, l.status FROM leave_requests l JOIN employees e ON l.employee_id=e.employee_id ORDER BY l.created_at DESC")
        rows = []
        for leave in leaves:
            action = ""
            if leave["status"] == "Pending":
                action = ("<form method='post' action='/leave-action'><input type='hidden' name='leave_id' value='"
                          + str(leave["leave_id"]) + "'><button name='action' value='Approved'>Approve</button> "
                          "<button class='grey' name='action' value='Rejected'>Reject</button></form>")
            rows.append([safe(leave["employee_name"]), safe(leave["start_date"]) + " to " + safe(leave["end_date"]), safe(leave["reason"]), badge(leave["status"]), action])
        body = "<h2>Leave Requests</h2>" + make_table(["Employee", "Dates", "Reason", "Status", "Action"], rows)
        self.send_page("Leave Requests", body, user)

    def show_reports(self, user, query):
        today = attendance_date(datetime.now(TIME_ZONE))
        year, month = get_month(query.get("month", [today.strftime("%Y-%m")])[0])
        employees = [e for e in get_employees() if e["role"] == "user"]
        if user["role"] == "user":
            employees = [user]
        rows = []
        for employee in employees:
            counts = monthly_counts(employee["employee_id"], year, month)
            rows.append([safe(employee["employee_name"])] + [str(counts[x]) for x in ["Present", "Late", "Absent", "On Leave"]])
        body = template("reports.html", {
            "month": f"{year:04d}-{month:02d}",
            "download_link": f"/export?month={year:04d}-{month:02d}",
            "report_rows": make_table(["Employee", "Present", "Late", "Absent", "On Leave"], rows)
        })
        self.send_page("Monthly Report", body, user)

    def export_report(self, user, query):
        today = attendance_date(datetime.now(TIME_ZONE))
        year, month = get_month(query.get("month", [today.strftime("%Y-%m")])[0])
        employees = [e for e in get_employees() if e["role"] == "user"]
        if user["role"] == "user":
            employees = [user]
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(["Employee ID", "Employee Name", "Month", "Present", "Late", "Absent", "On Leave"])
        for employee in employees:
            counts = monthly_counts(employee["employee_id"], year, month)
            writer.writerow([employee["employee_id"], employee["employee_name"], f"{year:04d}-{month:02d}", counts["Present"], counts["Late"], counts["Absent"], counts["On Leave"]])
        report = output.getvalue().encode("utf-8-sig")
        self.send_response(200)
        self.send_header("Content-Type", "text/csv; charset=utf-8")
        self.send_header("Content-Disposition", f"attachment; filename=attendance-{year}-{month:02d}.csv")
        self.send_header("Content-Length", str(len(report)))
        self.end_headers()
        self.wfile.write(report)

    def show_notifications(self, user):
        if user["role"] == "admin":
            items = get_data("SELECT n.created_at, n.message, e.employee_name FROM notifications n JOIN employees e ON n.employee_id=e.employee_id ORDER BY n.created_at DESC")
        else:
            items = get_data("SELECT created_at, message FROM notifications WHERE employee_id=%s ORDER BY created_at DESC", (user["employee_id"],))
        rows = [[safe(item["created_at"]), safe(item.get("employee_name", user["employee_name"])), safe(item["message"])] for item in items]
        body = template("notifications.html", {"notification_rows": make_table(["Date", "Employee", "Message"], rows)})
        self.send_page("Notifications", body, user)

    def do_POST(self):
        try:
            self.handle_form()
        except mysql.connector.Error as error:
            self.database_error(error)
        except Exception as error:
            print("Website error:", error)
            self.send_error(500, "Check the Python terminal for details.")

    def handle_form(self):
        path = urlparse(self.path).path
        form = self.read_form()
        user = self.current_user()

        if path == "/login":
            employee = get_employee(form.get("employee_id", "").strip())
            if employee and check_password(form.get("password", ""), employee["password_hash"]):
                session_id = secrets.token_urlsafe(24)
                SESSIONS[session_id] = employee["employee_id"]
                self.redirect("/dashboard", [("Set-Cookie", "session=" + session_id + "; HttpOnly; SameSite=Lax; Path=/")])
            else:
                self.send_page("Login", "", message="Incorrect employee ID or password.", status=401)
            return

        if not user:
            self.redirect("/")
            return

        if path == "/checkin" and user["role"] == "user":
            success, message = record_checkin(user["employee_id"])
            self.redirect("/dashboard?message=" + ("checkin-ok" if success else "checkin-failed"))

        elif path == "/leave" and user["role"] == "user":
            try:
                start = date.fromisoformat(form.get("start", ""))
                end = date.fromisoformat(form.get("end", ""))
                reason = form.get("reason", "").strip()[:500]
                if end < start or not reason:
                    raise ValueError
            except ValueError:
                self.send_error(400, "Enter valid dates and a reason.")
                return
            save_data("INSERT INTO leave_requests (employee_id, start_date, end_date, reason, status) VALUES (%s, %s, %s, %s, 'Pending')", (user["employee_id"], start, end, reason))
            notify_admins(user["employee_name"] + " requested leave from " + start.isoformat() + " to " + end.isoformat())
            self.redirect("/leave")

        elif path == "/leave-action" and user["role"] == "admin":
            try:
                leave_id = int(form.get("leave_id", "0"))
            except ValueError:
                leave_id = 0
            action = form.get("action", "")
            leave = get_data("SELECT employee_id, status FROM leave_requests WHERE leave_id=%s", (leave_id,), one=True)
            if action in ["Approved", "Rejected"] and leave and leave["status"] == "Pending":
                save_data("UPDATE leave_requests SET status=%s WHERE leave_id=%s", (action, leave_id))
                notify(leave["employee_id"], "Your leave request was " + action.lower() + ".")
            self.redirect("/leave-admin")

        elif path == "/password" and user["role"] == "admin":
            employee_id = form.get("employee_id", "")
            new_password = form.get("new_password", "")
            if get_employee(employee_id) and len(new_password) >= 6:
                save_data("UPDATE employees SET password_hash=%s WHERE employee_id=%s", (make_password_hash(new_password), employee_id))
                notify(employee_id, "Your password was changed by the administrator.")
            self.redirect("/password")
        else:
            self.send_error(403, "You do not have permission to do this.")


# START THE WEBSITE
if __name__ == "__main__":
    print("Connecting to attendance_system...")
    try:
        connection = connect_database()
        connection.close()
        create_demo_accounts()
        print("Database connected successfully!")
    except mysql.connector.Error as error:
        print("Could not connect to MySQL:", error)
        print("Check XAMPP and the database settings at the top of server.py.")
        raise SystemExit(1)

    print("Website: http://localhost:" + str(PORT))
    print("Other computers: http://ADMIN-PC-IP:" + str(PORT))
    print("Demo admin: admin / admin123 | employee: 101 / user123")
    ThreadingHTTPServer((HOST, PORT), AttendanceHandler).serve_forever()
