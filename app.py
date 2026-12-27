from pathlib import Path
import math
import sqlite3
from datetime import date
from flask import (
    Flask, render_template, request, redirect,
    url_for, flash, abort, session
)

from werkzeug.security import (
    generate_password_hash,
    check_password_hash
)
import secrets
from werkzeug.utils import secure_filename
BASE_DIR = Path(__file__).resolve().parent
DATABASE_PATH = BASE_DIR / "school.db"

app = Flask(__name__)
app.config["SECRET_KEY"] = (
    "replace-this-with-a-long-random-secret-before-deployment"
)
from datetime import datetime

@app.context_processor
def inject_current_year():
    return {
        "now": datetime.now
    }

def get_db_connection():
    connection = sqlite3.connect(DATABASE_PATH)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def initialize_database():
    with get_db_connection() as connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS students (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                admission_no TEXT NOT NULL UNIQUE,
                roll_no TEXT NOT NULL,
                full_name TEXT NOT NULL,
                father_name TEXT NOT NULL,
                gender TEXT NOT NULL,
                date_of_birth TEXT,
                class_name TEXT NOT NULL,
                section TEXT,
                phone TEXT,
                address TEXT,
                admission_date TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)
                # Login accounts — existing school data remains unchanged.
        connection.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # Create the first administrator only if no account exists.
        user_count = connection.execute(
            "SELECT COUNT(*) FROM users"
        ).fetchone()[0]

        if user_count == 0:
            connection.execute("""
                INSERT INTO users (username, password_hash)
                VALUES (?, ?)
            """, (
                "admin",
                generate_password_hash("School@123")
            ))
        # Safely add student status without deleting existing data.
        student_columns = {
            row["name"]
            for row in connection.execute(
                "PRAGMA table_info(students)"
            ).fetchall()
        }

        if "status" not in student_columns:
            connection.execute("""
                ALTER TABLE students
                ADD COLUMN status TEXT NOT NULL DEFAULT 'Active'
            """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_students_name
            ON students(full_name)
        """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_students_class_section
            ON students(class_name, section)
        """)

        connection.execute("""
            CREATE TABLE IF NOT EXISTS attendance (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                student_id INTEGER NOT NULL,
                attendance_date TEXT NOT NULL,
                status TEXT NOT NULL
                    CHECK(status IN ('Present', 'Absent', 'Leave')),
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(student_id, attendance_date),
                FOREIGN KEY(student_id)
                    REFERENCES students(id) ON DELETE CASCADE
            )
        """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_attendance_date
            ON attendance(attendance_date)
        """)
        
        connection.execute("""
            CREATE TABLE IF NOT EXISTS fee_records (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                student_id INTEGER NOT NULL,
                fee_month TEXT NOT NULL,
                amount_due REAL NOT NULL CHECK(amount_due > 0),
                due_date TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(student_id, fee_month),
                FOREIGN KEY(student_id)
                    REFERENCES students(id) ON DELETE CASCADE
            )
        """)

        connection.execute("""
            CREATE TABLE IF NOT EXISTS fee_payments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                fee_record_id INTEGER NOT NULL,
                amount_paid REAL NOT NULL CHECK(amount_paid > 0),
                payment_date TEXT NOT NULL,
                receipt_no TEXT UNIQUE,
                notes TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(fee_record_id)
                    REFERENCES fee_records(id) ON DELETE CASCADE
            )
        """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_fee_month
            ON fee_records(fee_month)
        """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_fee_payment_record
            ON fee_payments(fee_record_id)
        """)

        # Separate fee settings for each class.
        connection.execute("""
            CREATE TABLE IF NOT EXISTS class_fees (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                class_name TEXT NOT NULL UNIQUE,
                monthly_amount REAL NOT NULL CHECK(monthly_amount > 0),
                annual_amount REAL NOT NULL DEFAULT 0
                    CHECK(annual_amount >= 0),
                admission_amount REAL NOT NULL DEFAULT 0
                    CHECK(admission_amount >= 0),
                paper_amount REAL NOT NULL DEFAULT 0
                    CHECK(paper_amount >= 0),
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # Safely add new fee columns to an existing database.
        class_fee_columns = {
            row["name"]
            for row in connection.execute(
                "PRAGMA table_info(class_fees)"
            )
        }

        if "annual_amount" not in class_fee_columns:
            connection.execute("""
                ALTER TABLE class_fees
                ADD COLUMN annual_amount REAL NOT NULL DEFAULT 0
            """)
            connection.execute("""
                UPDATE class_fees
                SET annual_amount = monthly_amount * 12
                WHERE annual_amount = 0
            """)

        if "admission_amount" not in class_fee_columns:
            connection.execute("""
                ALTER TABLE class_fees
                ADD COLUMN admission_amount REAL NOT NULL DEFAULT 0
            """)

        if "paper_amount" not in class_fee_columns:
            connection.execute("""
                ALTER TABLE class_fees
                ADD COLUMN paper_amount REAL NOT NULL DEFAULT 0
            """)
        
        # ==========================================
        # TEACHERS TABLE
        # ==========================================

        connection.execute("""
            CREATE TABLE IF NOT EXISTS teachers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                teacher_id TEXT UNIQUE NOT NULL,
                full_name TEXT NOT NULL,
                father_name TEXT,
                gender TEXT,
                phone TEXT,
                email TEXT,
                address TEXT,
                qualification TEXT,
                subject TEXT,
                joining_date TEXT,
                status TEXT DEFAULT 'Active',
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # ==========================================
        # TEACHER ATTENDANCE TABLE
        # ==========================================

        connection.execute("""
            CREATE TABLE IF NOT EXISTS teacher_attendance (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                teacher_id INTEGER NOT NULL,
                attendance_date TEXT NOT NULL,
                status TEXT NOT NULL
                    CHECK(status IN ('Present', 'Absent', 'Leave')),
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,

                UNIQUE(teacher_id, attendance_date),

                FOREIGN KEY (teacher_id)
                    REFERENCES teachers(id)
                    ON DELETE CASCADE
            )
        """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_teacher_attendance_date
            ON teacher_attendance(attendance_date)
        """)

        # Annual, admission, and paper fees are independent of monthly fees.
        connection.execute("""
            CREATE TABLE IF NOT EXISTS other_fee_records (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                student_id INTEGER NOT NULL,
                fee_type TEXT NOT NULL
                    CHECK(fee_type IN ('Annual', 'Admission', 'Paper')),
                fee_label TEXT NOT NULL,
                amount_due REAL NOT NULL CHECK(amount_due > 0),
                due_date TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(student_id, fee_type, fee_label),
                FOREIGN KEY(student_id)
                    REFERENCES students(id) ON DELETE CASCADE
            )
        """)

        connection.execute("""
            CREATE TABLE IF NOT EXISTS other_fee_payments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                fee_record_id INTEGER NOT NULL,
                amount_paid REAL NOT NULL CHECK(amount_paid > 0),
                payment_date TEXT NOT NULL,
                receipt_no TEXT UNIQUE,
                notes TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(fee_record_id)
                    REFERENCES other_fee_records(id) ON DELETE CASCADE
            )
        """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_other_fee_student
            ON other_fee_records(student_id)
        """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_other_fee_payment_record
            ON other_fee_payments(fee_record_id)
        """)


        # Exams and results: create tables without changing existing school data.
        connection.execute("""
            CREATE TABLE IF NOT EXISTS exams (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                exam_name TEXT NOT NULL,
                class_name TEXT NOT NULL,
                session TEXT NOT NULL,
                exam_date TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(exam_name, class_name, session)
            )
        """)

        connection.execute("""
            CREATE TABLE IF NOT EXISTS exam_subjects (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                exam_id INTEGER NOT NULL,
                subject_name TEXT NOT NULL,
                total_marks REAL NOT NULL CHECK(total_marks > 0),
                pass_marks REAL NOT NULL CHECK(pass_marks >= 0),
                UNIQUE(exam_id, subject_name),
                FOREIGN KEY(exam_id) REFERENCES exams(id) ON DELETE CASCADE
            )
        """)

        connection.execute("""
            CREATE TABLE IF NOT EXISTS exam_results (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                exam_id INTEGER NOT NULL,
                subject_id INTEGER NOT NULL,
                student_id INTEGER NOT NULL,
                obtained_marks REAL NOT NULL CHECK(obtained_marks >= 0),
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(exam_id, subject_id, student_id),
                FOREIGN KEY(exam_id) REFERENCES exams(id) ON DELETE CASCADE,
                FOREIGN KEY(subject_id) REFERENCES exam_subjects(id) ON DELETE CASCADE,
                FOREIGN KEY(student_id) REFERENCES students(id) ON DELETE CASCADE
            )
        """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_exam_results_student
            ON exam_results(exam_id, student_id)
        """)

# ==========================
# LOGIN AND AUTHENTICATION
# ==========================

from urllib.parse import urlsplit


@app.route("/login", methods=["GET", "POST"])
def login():

    # Redirect already logged-in users to the dashboard.
    if session.get("user_id"):
        return redirect(url_for("dashboard"))

    if request.method == "POST":

        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")

        if not username or not password:
            flash("Please enter both username and password.", "error")
            return render_template("login.html")

        with get_db_connection() as connection:
            user = connection.execute(
                """
                SELECT id, username, password_hash
                FROM users
                WHERE username = ?
                """,
                (username,)
            ).fetchone()

        if user and check_password_hash(
            user["password_hash"], password
        ):
            session.clear()
            session["user_id"] = user["id"]
            session["username"] = user["username"]

            # Only allow safe, local redirects.
            next_url = request.args.get("next", "")

            if (
                next_url
                and next_url.startswith("/")
                and not next_url.startswith("//")
                and urlsplit(next_url).netloc == ""
                and "\\" not in next_url
            ):
                return redirect(next_url)

            return redirect(url_for("dashboard"))

        flash("Invalid username or password.", "error")

    return render_template("login.html")


@app.route("/logout", methods=["POST"])
def logout():

    session.clear()
    flash("You have been logged out successfully.", "success")

    return redirect(url_for("login"))


# ==========================
# LOGIN PROTECTION
# ==========================

@app.before_request
def require_login():

    # These endpoints must work without an active session.
    if request.endpoint in ("login", "static"):
        return None

    if not session.get("user_id"):
        return redirect(
            url_for("login", next=request.path)
        )

    return None


# ==========================
# ADMINISTRATOR PROFILE
# ==========================

@app.route("/profile", methods=["GET", "POST"])
def profile():

    user_id = session.get("user_id")

    # Create profile table if it does not exist.
    with get_db_connection() as connection:

        connection.execute("""
            CREATE TABLE IF NOT EXISTS user_profiles (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL UNIQUE,
                owner_name TEXT NOT NULL DEFAULT '',
                phone TEXT NOT NULL DEFAULT '',
                email TEXT NOT NULL DEFAULT '',
                profile_photo TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(id)
                    ON DELETE CASCADE
            )
        """)

        # Safely add profile_photo to an existing user_profiles table.
        columns = [
            row["name"]
            for row in connection.execute(
                "PRAGMA table_info(user_profiles)"
            ).fetchall()
        ]

        if "profile_photo" not in columns:
            connection.execute("""
                ALTER TABLE user_profiles
                ADD COLUMN profile_photo TEXT NOT NULL DEFAULT ''
            """)

        # Create a profile for this account if needed.
        connection.execute("""
            INSERT OR IGNORE INTO user_profiles
            (user_id, owner_name, phone, email)
            VALUES (?, '', '', '')
        """, (user_id,))

        if request.method == "POST":

            owner_name = request.form.get(
                "owner_name", ""
            ).strip()

            phone = request.form.get(
                "phone", ""
            ).strip()

            email = request.form.get(
                "email", ""
            ).strip()

            if not owner_name:
                flash("Please enter the owner's name.", "error")

            else:
            
                connection.execute("""
                    UPDATE user_profiles
                    SET owner_name = ?,
                        phone = ?,
                        email = ?,
                        updated_at = CURRENT_TIMESTAMP
                    WHERE user_id = ?
                """, (
                    owner_name,
                    phone,
                    email,
                    user_id
                ))
                session["owner_name"] = owner_name

                flash(
                    "Profile updated successfully.",
                    "success"
                )

                return redirect(url_for("profile"))

        profile_data = connection.execute("""
            SELECT owner_name, phone, email, profile_photo
            FROM user_profiles
            WHERE user_id = ?
        """, (user_id,)).fetchone()

        account_data = connection.execute("""
            SELECT username
            FROM users
            WHERE id = ?
        """, (user_id,)).fetchone()

    if profile_data:
        session["owner_name"] = (
            profile_data["owner_name"] or ""
        )
        session["profile_photo"] = (
            profile_data["profile_photo"] or ""
        )

    return render_template(
        "profile.html",
        profile=profile_data,
        account=account_data
    )
@app.route("/profile/upload-photo", methods=["POST"])
def upload_profile_photo():
    user_id = session.get("user_id")

    photo = request.files.get("profile_photo")

    if not photo or not photo.filename:
        flash("Please select a profile photo.", "error")
        return redirect(url_for("profile"))

    allowed_extensions = {"jpg", "jpeg", "png", "webp"}

    extension = (
        photo.filename.rsplit(".", 1)[-1].lower()
        if "." in photo.filename
        else ""
    )

    if extension not in allowed_extensions:
        flash("Please upload JPG, JPEG, PNG or WEBP image.", "error")
        return redirect(url_for("profile"))

    upload_folder = (
        Path(__file__).resolve().parent
        / "static"
        / "uploads"
        / "profiles"
    )

    upload_folder.mkdir(parents=True, exist_ok=True)

    filename = secure_filename(
        secrets.token_hex(16) + "." + extension
    )

    photo.save(upload_folder / filename)

    profile_photo = "uploads/profiles/" + filename

    with get_db_connection() as connection:

        connection.execute("""
            CREATE TABLE IF NOT EXISTS user_profiles (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL UNIQUE,
                owner_name TEXT NOT NULL DEFAULT '',
                phone TEXT NOT NULL DEFAULT '',
                email TEXT NOT NULL DEFAULT '',
                profile_photo TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(id)
                    ON DELETE CASCADE
            )
        """)

        columns = [
            row["name"]
            for row in connection.execute(
                "PRAGMA table_info(user_profiles)"
            ).fetchall()
        ]

        if "profile_photo" not in columns:
            connection.execute("""
                ALTER TABLE user_profiles
                ADD COLUMN profile_photo TEXT NOT NULL DEFAULT ''
            """)

        connection.execute("""
            INSERT OR IGNORE INTO user_profiles
            (user_id, owner_name, phone, email)
            VALUES (?, '', '', '')
        """, (user_id,))

        connection.execute("""
            UPDATE user_profiles
            SET profile_photo = ?,
                updated_at = CURRENT_TIMESTAMP
            WHERE user_id = ?
        """, (profile_photo, user_id))

    session["profile_photo"] = profile_photo

    flash("Profile photo updated successfully.", "success")

    return redirect(request.referrer or url_for("profile"))

# ==========================================
# SCHOOLDESK ANALYTICS DASHBOARD
# ==========================================

@app.route("/")
def dashboard():

    today = date.today()
    today_string = today.strftime("%Y-%m-%d")
    current_month = today.strftime("%Y-%m")

    # Get selected month from dashboard filter
    selected_month = request.args.get("month", current_month)

    # Validate selected month
    try:
        datetime.strptime(selected_month, "%Y-%m")
    except ValueError:
        selected_month = current_month

    month_start = selected_month + "-01"

    # Calculate next month
    selected_date = datetime.strptime(month_start, "%Y-%m-%d")

    if selected_date.month == 12:
        next_month = date(selected_date.year + 1, 1, 1)
    else:
        next_month = date(
            selected_date.year,
            selected_date.month + 1,
            1
        )

    month_end = next_month.strftime("%Y-%m-%d")

    with get_db_connection() as connection:

        
        # ==================================
        # STUDENTS AND CLASSES
        # ==================================
        student_summary = connection.execute("""
            SELECT
                COUNT(*) AS total_students,
                SUM(CASE WHEN status = 'Active' THEN 1 ELSE 0 END) AS active_students
            FROM students
        """).fetchone()

        total_students = student_summary["total_students"] or 0
        active_students = student_summary["active_students"] or 0

        non_active_students = total_students - active_students

        if total_students > 0:
            active_percentage = round((active_students / total_students) * 100, 1)
            non_active_percentage = round((non_active_students / total_students) * 100, 1)
        else:
            active_percentage = 0
            non_active_percentage = 0

        class_count = connection.execute("""
            SELECT COUNT(DISTINCT class_name)
            FROM students
            WHERE status = 'Active'
            AND class_name IS NOT NULL
            AND TRIM(class_name) != ''
        """).fetchone()[0]
                # CLASS-WISE STUDENT COUNT
        class_breakdown = connection.execute("""
            SELECT
                class_name,
                COUNT(*) AS student_count
            FROM students
            WHERE status = 'Active'
              AND class_name IS NOT NULL
              AND TRIM(class_name) != ''
            GROUP BY class_name
            ORDER BY class_name
        """).fetchall()

        # ==================================
        # TEACHERS
        # ==================================

        teacher_summary = connection.execute("""
            SELECT
                COUNT(*) AS total_teachers,
                SUM(CASE WHEN status = 'Active' THEN 1 ELSE 0 END) AS active_teachers
            FROM teachers
        """).fetchone()

        total_teachers = teacher_summary["total_teachers"] or 0
        active_teachers = teacher_summary["active_teachers"] or 0

        non_active_teachers = total_teachers - active_teachers

        if total_teachers > 0:
            active_teacher_percentage = round(
                (active_teachers / total_teachers) * 100, 1
            )

            non_active_teacher_percentage = round(
                (non_active_teachers / total_teachers) * 100, 1
            )
        else:
            active_teacher_percentage = 0
            non_active_teacher_percentage = 0

        # ==================================
        # TODAY'S STUDENT ATTENDANCE
        # ==================================

        student_attendance = connection.execute("""
            SELECT
                SUM(CASE WHEN status = 'Present' THEN 1 ELSE 0 END)
                    AS present,
                SUM(CASE WHEN status = 'Absent' THEN 1 ELSE 0 END)
                    AS absent,
                SUM(CASE WHEN status = 'Leave' THEN 1 ELSE 0 END)
                    AS leave_count
            FROM attendance
            WHERE attendance_date = ?
        """, (today_string,)).fetchone()

        today_present = student_attendance["present"] or 0
        today_absent = student_attendance["absent"] or 0
        today_leave = student_attendance["leave_count"] or 0

        # ==================================
        # SELECTED MONTH STUDENT ATTENDANCE
        # ==================================

        monthly_attendance = connection.execute("""
            SELECT
                SUM(CASE WHEN status = 'Present' THEN 1 ELSE 0 END)
                    AS present,
                SUM(CASE WHEN status = 'Absent' THEN 1 ELSE 0 END)
                    AS absent,
                SUM(CASE WHEN status = 'Leave' THEN 1 ELSE 0 END)
                    AS leave_count
            FROM attendance
            WHERE attendance_date >= ?
              AND attendance_date < ?
        """, (month_start, month_end)).fetchone()

        monthly_present = monthly_attendance["present"] or 0
        monthly_absent = monthly_attendance["absent"] or 0
        monthly_leave = monthly_attendance["leave_count"] or 0

        # ==================================
        # TODAY'S TEACHER ATTENDANCE
        # ==================================

        teacher_attendance = connection.execute("""
            SELECT
                SUM(CASE WHEN status = 'Present' THEN 1 ELSE 0 END)
                    AS present,
                SUM(CASE WHEN status = 'Absent' THEN 1 ELSE 0 END)
                    AS absent,
                SUM(CASE WHEN status = 'Leave' THEN 1 ELSE 0 END)
                    AS leave_count
            FROM teacher_attendance
            WHERE attendance_date = ?
        """, (today_string,)).fetchone()

        teacher_present = teacher_attendance["present"] or 0
        teacher_absent = teacher_attendance["absent"] or 0
        teacher_leave = teacher_attendance["leave_count"] or 0

        # ==================================
        # MONTHLY FEE FINANCE
        # ==================================

        # fee_summary = connection.execute("""
        #     SELECT
        #         COALESCE(SUM(fr.amount_due), 0) AS total_due,
        #         COALESCE(SUM(fp.amount_paid), 0) AS total_paid

        #     FROM fee_records fr

        #     LEFT JOIN fee_payments fp
        #         ON fp.fee_record_id = fr.id

        #     WHERE fr.fee_month = ?
        # """, (selected_month,)).fetchone()
        fee_summary = connection.execute("""
            SELECT
                COALESCE(SUM(fr.amount_due), 0) AS total_due,
                COALESCE(SUM((
                    SELECT COALESCE(SUM(amount_paid), 0)
                    FROM fee_payments
                    WHERE fee_record_id = fr.id
                )), 0) AS total_paid
            FROM fee_records fr
            WHERE fr.fee_month = ?
        """, (selected_month,)).fetchone()

        total_fee_due = fee_summary["total_due"] or 0
        total_fee_paid = fee_summary["total_paid"] or 0

        total_fee_balance = max(
            total_fee_due - total_fee_paid,
            0
        )

        if total_fee_due > 0:
            fee_received_percentage = round(
                (total_fee_paid / total_fee_due) * 100, 1
            )
        else:
            fee_received_percentage = 0

        fee_remaining_percentage = max(
            100 - fee_received_percentage,
            0
        )

        # ==================================
        # EXAMINATION PERFORMANCE
        # ==================================

        performance_rows = connection.execute("""
            SELECT
                COALESCE(
                    NULLIF(TRIM(e.session), ''),
                    SUBSTR(e.exam_date, 1, 4)
                ) AS result_year,

                AVG(
                    100.0 * student_marks.obtained_marks
                    / exam_totals.total_marks
                ) AS average_percentage

            FROM exams e

            JOIN (
                SELECT
                    exam_id,
                    student_id,
                    SUM(obtained_marks) AS obtained_marks,
                    COUNT(*) AS marked_subjects
                FROM exam_results
                GROUP BY exam_id, student_id
            ) student_marks
                ON student_marks.exam_id = e.id

            JOIN (
                SELECT
                    exam_id,
                    SUM(total_marks) AS total_marks,
                    COUNT(*) AS subject_count
                FROM exam_subjects
                GROUP BY exam_id
            ) exam_totals
                ON exam_totals.exam_id = e.id

            WHERE student_marks.marked_subjects = exam_totals.subject_count
              AND exam_totals.total_marks > 0

            GROUP BY result_year
            ORDER BY result_year
        """).fetchall()

        performance_labels = []
        performance_values = []

        for row in performance_rows:
            performance_labels.append(str(row["result_year"]))
            performance_values.append(
                round(row["average_percentage"] or 0, 1)
            )

        if performance_values:
            overall_performance = round(
                sum(performance_values) / len(performance_values),
                1
            )
        else:
            overall_performance = 0

        # ==================================
        # RECENT STUDENTS
        # ==================================

        recent_students = connection.execute("""
            SELECT
                id,
                admission_no,
                roll_no,
                full_name,
                class_name,
                section
            FROM students
            ORDER BY id DESC
            LIMIT 5
        """).fetchall()

    return render_template(
        "dashboard.html",

        total_students=total_students,
        class_count=class_count,
        class_breakdown=class_breakdown,
        total_teachers=total_teachers,

        active_teachers=active_teachers,
        non_active_teachers=non_active_teachers,
        active_teacher_percentage=active_teacher_percentage,
        non_active_teacher_percentage=non_active_teacher_percentage,

        active_students=active_students,
        non_active_students=non_active_students,
        active_percentage=active_percentage,
        non_active_percentage=non_active_percentage,

        today_present=today_present,
        today_absent=today_absent,
        today_leave=today_leave,

        monthly_present=monthly_present,
        monthly_absent=monthly_absent,
        monthly_leave=monthly_leave,

        teacher_present=teacher_present,
        teacher_absent=teacher_absent,
        teacher_leave=teacher_leave,

        total_fee_due=total_fee_due,
        total_fee_paid=total_fee_paid,
        total_fee_balance=total_fee_balance,

        fee_received_percentage=fee_received_percentage,
        fee_remaining_percentage=fee_remaining_percentage,

        overall_performance=overall_performance,
        performance_labels=performance_labels,
        performance_values=performance_values,

        selected_month=selected_month,
        recent_students=recent_students
    )

# ==========================
# STUDENTS
# ==========================

@app.route("/students")
def students():
    search_term = request.args.get("q", "").strip()
    selected_class = request.args.get("class_name", "").strip()
    selected_status = request.args.get("status", "").strip()

    with get_db_connection() as connection:

        # STUDENT SUMMARY
        total_students = connection.execute("""
            SELECT COUNT(*) FROM students
        """).fetchone()[0]

        active_students = connection.execute("""
            SELECT COUNT(*) FROM students
            WHERE COALESCE(status, 'Active') = 'Active'
        """).fetchone()[0]

        inactive_students = connection.execute("""
            SELECT COUNT(*) FROM students
            WHERE status = 'Inactive'
        """).fetchone()[0]

        # TOTAL CLASSES
        total_classes = connection.execute("""
            SELECT COUNT(DISTINCT class_name)
            FROM students
            WHERE TRIM(COALESCE(class_name, '')) != ''
        """).fetchone()[0]

        # CLASS OPTIONS
        class_names = connection.execute("""
            SELECT DISTINCT class_name
            FROM students
            WHERE TRIM(COALESCE(class_name, '')) != ''
            ORDER BY class_name
        """).fetchall()

        # STUDENT SEARCH AND FILTERS
        conditions = []
        params = []

        if search_term:
            pattern = f"%{search_term}%"

            conditions.append("""
                (
                    admission_no LIKE ?
                    OR roll_no LIKE ?
                    OR full_name LIKE ?
                    OR father_name LIKE ?
                    OR class_name LIKE ?
                    OR section LIKE ?
                    OR phone LIKE ?
                )
            """)

            params.extend([pattern] * 7)

        if selected_class:
            conditions.append("class_name = ?")
            params.append(selected_class)

        if selected_status == "Active":
            conditions.append("COALESCE(status, 'Active') = ?")
            params.append("Active")

        elif selected_status == "Inactive":
            conditions.append("status = ?")
            params.append("Inactive")

        where_clause = ""

        if conditions:
            where_clause = "WHERE " + " AND ".join(conditions)

        student_rows = connection.execute(f"""
            SELECT *
            FROM students
            {where_clause}
            ORDER BY class_name, section, roll_no
        """, params).fetchall()

    return render_template(
        "students.html",
        students=student_rows,
        search_term=search_term,
        total_students=total_students,
        active_students=active_students,
        inactive_students=inactive_students,
        total_classes=total_classes,
        class_names=class_names,
        selected_class=selected_class,
        selected_status=selected_status
    )

def validate_student_form(form):
    required_fields = [
        "admission_no",
        "roll_no",
        "full_name",
        "father_name",
        "gender",
        "class_name",
        "admission_date"
    ]

    for field in required_fields:
        if not form.get(field, "").strip():
            return (
                "Please fill in the required field: "
                f"{field.replace('_', ' ').title()}."
            )

    if form.get("gender") not in {"Female", "Male", "Other"}:
        return "Please select a valid gender."

    return None


@app.route("/students/add", methods=["GET", "POST"])
def add_student():
    if request.method == "POST":
        error = validate_student_form(request.form)

        if error:
            flash(error, "error")

            return render_template(
                "student_form.html",
                student=request.form,
                page_title="Add Student"
            )

        values = (
            request.form["admission_no"].strip(),
            request.form["roll_no"].strip(),
            request.form["full_name"].strip(),
            request.form["father_name"].strip(),
            request.form["gender"],
            request.form.get("date_of_birth", "").strip(),
            request.form["class_name"].strip(),
            request.form.get("section", "").strip(),
            request.form.get("phone", "").strip(),
            request.form.get("address", "").strip(),
            request.form["admission_date"],
        )

        try:
            with get_db_connection() as connection:
                connection.execute("""
                    INSERT INTO students (
                        admission_no,
                        roll_no,
                        full_name,
                        father_name,
                        gender,
                        date_of_birth,
                        class_name,
                        section,
                        phone,
                        address,
                        admission_date
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, values)

            flash("Student added successfully.", "success")
            return redirect(url_for("students"))

        except sqlite3.IntegrityError:
            flash(
                "That admission number already exists. "
                "Please use a unique admission number.",
                "error"
            )

    return render_template(
        "student_form.html",
        student={},
        page_title="Add Student"
    )

@app.route("/students/<int:student_id>/edit", methods=["GET", "POST"])
def edit_student(student_id):
    with get_db_connection() as connection:
        existing_student = connection.execute(
            "SELECT * FROM students WHERE id = ?",
            (student_id,)
        ).fetchone()

    if existing_student is None:
        abort(404)

    if request.method == "POST":
        error = validate_student_form(request.form)

        if error:
            flash(error, "error")

            return render_template(
                "student_form.html",
                student=request.form,
                page_title="Edit Student",
                student_id=student_id,
            )

        values = (
            request.form["admission_no"].strip(),
            request.form["roll_no"].strip(),
            request.form["full_name"].strip(),
            request.form["father_name"].strip(),
            request.form["gender"],
            request.form.get("date_of_birth", "").strip(),
            request.form["class_name"].strip(),
            request.form.get("section", "").strip(),
            request.form.get("phone", "").strip(),
            request.form.get("address", "").strip(),
            request.form["admission_date"],
            student_id,
        )

        try:
            with get_db_connection() as connection:
                connection.execute("""
                    UPDATE students SET
                        admission_no = ?,
                        roll_no = ?,
                        full_name = ?,
                        father_name = ?,
                        gender = ?,
                        date_of_birth = ?,
                        class_name = ?,
                        section = ?,
                        phone = ?,
                        address = ?,
                        admission_date = ?
                    WHERE id = ?
                """, values)

            flash("Student updated successfully.", "success")
            return redirect(url_for("students"))

        except sqlite3.IntegrityError:
            flash(
                "That admission number belongs to another student. "
                "Please use a unique one.",
                "error"
            )

            return render_template(
                "student_form.html",
                student=request.form,
                page_title="Edit Student",
                student_id=student_id,
            )

    return render_template(
        "student_form.html",
        student=dict(existing_student),
        page_title="Edit Student",
        student_id=student_id,
    )

@app.route("/students/<int:student_id>/delete", methods=["POST"])
def delete_student(student_id):
    with get_db_connection() as connection:

        # Check whether the student exists.
        student = connection.execute(
            "SELECT id, full_name FROM students WHERE id = ?",
            (student_id,)
        ).fetchone()

        if student is None:
            flash("Student not found.", "error")
            return redirect(url_for("students"))

        # Check attendance history.
        attendance_count = connection.execute(
            "SELECT COUNT(*) FROM attendance WHERE student_id = ?",
            (student_id,)
        ).fetchone()[0]

        # Check monthly fee records.
        monthly_fee_count = connection.execute(
            "SELECT COUNT(*) FROM fee_records WHERE student_id = ?",
            (student_id,)
        ).fetchone()[0]

        # Check payments attached to monthly fee records.
        monthly_payment_count = connection.execute("""
            SELECT COUNT(*)
            FROM fee_payments
            WHERE fee_record_id IN (
                SELECT id FROM fee_records WHERE student_id = ?
            )
        """, (student_id,)).fetchone()[0]

        # Check annual, admission and paper fee records.
        other_fee_count = connection.execute(
            "SELECT COUNT(*) FROM other_fee_records WHERE student_id = ?",
            (student_id,)
        ).fetchone()[0]

        # Check payments attached to other fee records.
        other_payment_count = connection.execute("""
            SELECT COUNT(*)
            FROM other_fee_payments
            WHERE fee_record_id IN (
                SELECT id FROM other_fee_records WHERE student_id = ?
            )
        """, (student_id,)).fetchone()[0]

        # Check examination results.
        exam_result_count = connection.execute(
            "SELECT COUNT(*) FROM exam_results WHERE student_id = ?",
            (student_id,)
        ).fetchone()[0]

        # Preserve the student's history if any linked records exist.
        if any((
            attendance_count,
            monthly_fee_count,
            monthly_payment_count,
            other_fee_count,
            other_payment_count,
            exam_result_count
        )):
            flash(
                "Student cannot be deleted because attendance, fee, "
                "payment, or examination records exist. "
                "The student's history has been preserved.",
                "error"
            )
            return redirect(url_for("students"))

        # Delete only if no linked history exists.
        connection.execute(
            "DELETE FROM students WHERE id = ?",
            (student_id,)
        )

    flash("Student record deleted successfully.", "success")
    return redirect(url_for("students"))


@app.route("/students/<int:student_id>/toggle-status", methods=["POST"])
def toggle_student_status(student_id):
    with get_db_connection() as connection:
        student = connection.execute(
            "SELECT id, full_name, status FROM students WHERE id = ?",
            (student_id,)
        ).fetchone()

        if student is None:
            flash("Student not found.", "error")
            return redirect(url_for("students"))

        current_status = student["status"] or "Active"

        if current_status == "Active":
            new_status = "Inactive"
        else:
            new_status = "Active"

        connection.execute(
            "UPDATE students SET status = ? WHERE id = ?",
            (new_status, student_id)
        )

    if new_status == "Inactive":
        flash(
            f"{student['full_name']} has been marked Inactive. "
            "The student's history has been preserved.",
            "success"
        )
    else:
        flash(
            f"{student['full_name']} has been marked Active again.",
            "success"
        )

    return redirect(url_for("students"))


# ==========================================
# TEACHERS MANAGEMENT
# ==========================================

@app.route("/teachers", methods=["GET", "POST"])
def teachers():

    if request.method == "POST":

        teacher_id = request.form.get("teacher_id", "").strip()
        full_name = request.form.get("full_name", "").strip()
        father_name = request.form.get("father_name", "").strip()
        gender = request.form.get("gender", "").strip()
        phone = request.form.get("phone", "").strip()
        email = request.form.get("email", "").strip()
        address = request.form.get("address", "").strip()
        qualification = request.form.get("qualification", "").strip()
        subject = request.form.get("subject", "").strip()
        joining_date = request.form.get("joining_date", "").strip()

        if not teacher_id or not full_name:
            flash("Teacher ID and Name are required.", "danger")
            return redirect(url_for("teachers"))

        try:
            with get_db_connection() as connection:
                connection.execute("""
                    INSERT INTO teachers (
                        teacher_id, full_name, father_name,
                        gender, phone, email, address,
                        qualification, subject, joining_date
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    teacher_id, full_name, father_name,
                    gender, phone, email, address,
                    qualification, subject, joining_date
                ))

            flash("Teacher added successfully.", "success")

        except sqlite3.IntegrityError:
            flash("This Teacher ID already exists.", "danger")

        return redirect(url_for("teachers"))

    with get_db_connection() as connection:
        teacher_list = connection.execute("""
            SELECT *
            FROM teachers
            ORDER BY id DESC
        """).fetchall()

        total_teachers = connection.execute("""
            SELECT COUNT(*) FROM teachers
            WHERE status = 'Active'
        """).fetchone()[0]

    return render_template(
        "teachers.html",
        teachers=teacher_list,
        total_teachers=total_teachers
    )


# ==========================================
# EDIT TEACHER
# ==========================================

@app.route("/teachers/<int:teacher_id>/edit", methods=["GET", "POST"])
def edit_teacher(teacher_id):

    with get_db_connection() as connection:

        teacher = connection.execute("""
            SELECT * FROM teachers WHERE id = ?
        """, (teacher_id,)).fetchone()

        if teacher is None:
            abort(404)

        if request.method == "POST":

            form = request.form

            try:
                connection.execute("""
                    UPDATE teachers
                    SET teacher_id = ?,
                        full_name = ?,
                        father_name = ?,
                        gender = ?,
                        phone = ?,
                        email = ?,
                        address = ?,
                        qualification = ?,
                        subject = ?,
                        joining_date = ?
                    WHERE id = ?
                """, (
                    form.get("teacher_id", "").strip(),
                    form.get("full_name", "").strip(),
                    form.get("father_name", "").strip(),
                    form.get("gender", "").strip(),
                    form.get("phone", "").strip(),
                    form.get("email", "").strip(),
                    form.get("address", "").strip(),
                    form.get("qualification", "").strip(),
                    form.get("subject", "").strip(),
                    form.get("joining_date", "").strip(),
                    teacher_id
                ))

                flash("Teacher updated successfully.", "success")
                return redirect(url_for("teachers"))

            except sqlite3.IntegrityError:
                flash("Teacher ID already exists.", "danger")

    return render_template(
        "teacher_form.html",
        teacher=teacher,
        page_title="Edit Teacher"
    )

# ==========================================
# TOGGLE TEACHER ACTIVE / INACTIVE STATUS
# ==========================================

@app.route("/teachers/<int:teacher_id>/toggle-status", methods=["POST"])
def toggle_teacher_status(teacher_id):

    with get_db_connection() as connection:

        teacher = connection.execute("""
            SELECT id, status
            FROM teachers
            WHERE id = ?
        """, (teacher_id,)).fetchone()

        if teacher is None:
            abort(404)

        current_status = teacher["status"]

        if current_status == "Active":
            new_status = "Inactive"

        elif current_status == "Inactive":
            new_status = "Active"

        else:
            flash("Invalid teacher status.", "danger")
            return redirect(url_for("teachers"))

        connection.execute("""
            UPDATE teachers
            SET status = ?
            WHERE id = ?
        """, (new_status, teacher_id))

    flash(
        f"Teacher status changed to {new_status} successfully.",
        "success"
    )

    return redirect(url_for("teachers"))


# ==========================================
# DELETE TEACHER
# ==========================================

@app.route("/teachers/<int:teacher_id>/delete", methods=["POST"])
def delete_teacher(teacher_id):

    with get_db_connection() as connection:
        teacher = connection.execute("""
            SELECT id FROM teachers WHERE id = ?
        """, (teacher_id,)).fetchone()

        if teacher is None:
            abort(404)

        connection.execute("""
            DELETE FROM teachers WHERE id = ?
        """, (teacher_id,))

    flash("Teacher deleted successfully.", "success")
    return redirect(url_for("teachers"))

# ==========================================
# ADD TEACHER
# ==========================================

@app.route("/teachers/add", methods=["GET", "POST"])
def add_teacher():

    if request.method == "POST":
        form = request.form

        teacher_id = form.get("teacher_id", "").strip()
        full_name = form.get("full_name", "").strip()

        if not teacher_id or not full_name:
            flash("Teacher ID and Name are required.", "danger")
            return redirect(url_for("add_teacher"))

        try:
            with get_db_connection() as connection:
                connection.execute("""
                    INSERT INTO teachers (
                        teacher_id, full_name, father_name,
                        gender, phone, email, address,
                        qualification, subject, joining_date
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    teacher_id,
                    full_name,
                    form.get("father_name", "").strip(),
                    form.get("gender", "").strip(),
                    form.get("phone", "").strip(),
                    form.get("email", "").strip(),
                    form.get("address", "").strip(),
                    form.get("qualification", "").strip(),
                    form.get("subject", "").strip(),
                    form.get("joining_date", "").strip()
                ))

            flash("Teacher added successfully.", "success")
            return redirect(url_for("teachers"))

        except sqlite3.IntegrityError:
            flash("This Teacher ID already exists.", "danger")

    return render_template(
        "teacher_form.html",
        teacher=None,
        page_title="Add Teacher"
    )

# ==========================
# ATTENDANCE MANAGEMENT
# ==========================


@app.route("/attendance", methods=["GET", "POST"])
def attendance():
    today = date.today().isoformat()

    selected_date = request.values.get(
        "attendance_date",
        today
    ).strip()

    selected_class = request.values.get(
        "class_name",
        ""
    ).strip()

    # Validate date
    try:
        date.fromisoformat(selected_date)
    except ValueError:
        selected_date = today
        flash(
            "Please select a valid attendance date.",
            "error"
        )

    with get_db_connection() as connection:

        # Load classes that have Active students
        classes = connection.execute("""
            SELECT DISTINCT class_name
            FROM students
            WHERE TRIM(class_name) != ''
              AND status = 'Active'
            ORDER BY class_name
        """).fetchall()

        valid_classes = {
            row["class_name"]
            for row in classes
        }

        # Validate selected class
        if selected_class not in valid_classes:
            if selected_class:
                flash(
                    "Please select a valid class with Active students.",
                    "error"
                )
            selected_class = ""

        # SAVE ATTENDANCE
        if request.method == "POST":

            if not selected_class:
                flash(
                    "Please select a class first.",
                    "error"
                )
                return redirect(url_for("attendance"))

            # Only Active students can receive new attendance
            class_students = connection.execute("""
                SELECT
                    id,
                    admission_no,
                    roll_no,
                    full_name,
                    class_name,
                    section
                FROM students
                WHERE class_name = ?
                  AND status = 'Active'
                ORDER BY section, roll_no, full_name
            """, (selected_class,)).fetchall()

            if not class_students:
                flash(
                    "No Active students were found in this class.",
                    "error"
                )
                return redirect(
                    url_for(
                        "attendance",
                        class_name=selected_class,
                        attendance_date=selected_date
                    )
                )

            attendance_values = []

            # Validate each student's status
            for student in class_students:
                student_id = int(student["id"])

                status = request.form.get(
                    f"status_{student_id}",
                    ""
                ).strip()

                if status not in {
                    "Present",
                    "Absent",
                    "Leave"
                }:
                    flash(
                        "Please select a valid attendance status "
                        "for every Active student.",
                        "error"
                    )
                    return redirect(
                        url_for(
                            "attendance",
                            class_name=selected_class,
                            attendance_date=selected_date
                        )
                    )

                attendance_values.append(
                    (
                        student_id,
                        selected_date,
                        status
                    )
                )

            # Insert new attendance or update existing records
            connection.executemany("""
                INSERT INTO attendance (
                    student_id,
                    attendance_date,
                    status
                )
                VALUES (?, ?, ?)

                ON CONFLICT(student_id, attendance_date)
                DO UPDATE SET
                    status = excluded.status
            """, attendance_values)

            flash(
                "Attendance saved successfully.",
                "success"
            )

            return redirect(
                url_for(
                    "attendance",
                    class_name=selected_class,
                    attendance_date=selected_date
                )
            )

        # LOAD STUDENTS AND SAVED ATTENDANCE
        student_rows = []
        attendance_records = {}

        if selected_class:

            # Show only Active students in the attendance form
            student_rows = connection.execute("""
                SELECT
                    id,
                    admission_no,
                    roll_no,
                    full_name,
                    class_name,
                    section
                FROM students
                WHERE class_name = ?
                  AND status = 'Active'
                ORDER BY section, roll_no, full_name
            """, (selected_class,)).fetchall()

            # Load all saved attendance for the selected class/date.
            # Do NOT filter by student status: historical records
            # belonging to Inactive students must remain accessible.
            saved_rows = connection.execute("""
                SELECT
                    a.student_id,
                    a.status
                FROM attendance AS a
                INNER JOIN students AS s
                    ON s.id = a.student_id
                WHERE s.class_name = ?
                  AND a.attendance_date = ?
            """, (
                selected_class,
                selected_date
            )).fetchall()

            attendance_records = {
                int(row["student_id"]): row["status"]
                for row in saved_rows
            }

    return render_template(
        "attendance.html",
        classes=classes,
        students=student_rows,
        selected_class=selected_class,
        selected_date=selected_date,
        attendance_records=attendance_records,
    )


# ==========================================
# COMBINED STUDENT & TEACHER ATTENDANCE HISTORY
# ==========================================

@app.route("/attendance/history", methods=["GET"])
def attendance_history():

    active_tab = request.args.get("tab", "student").strip()

    if active_tab not in ("student", "teacher"):
        active_tab = "student"

    search_term = request.args.get("q", "").strip()
    selected_class = request.args.get("class_name", "").strip()
    selected_date = request.args.get("attendance_date", "").strip()

    # Validate optional date
    if selected_date:
        try:
            date.fromisoformat(selected_date)
        except ValueError:
            selected_date = ""
            flash("Please select a valid date.", "error")

    student_records = []
    teacher_records = []
    classes = []

    with get_db_connection() as connection:

        # ==================================
        # STUDENT ATTENDANCE HISTORY
        # ==================================

        class_rows = connection.execute("""
            SELECT DISTINCT class_name
            FROM students
            WHERE TRIM(class_name) != ''
            ORDER BY class_name
        """).fetchall()

        classes = class_rows

        valid_classes = {
            row["class_name"] for row in class_rows
        }

        if selected_class and selected_class not in valid_classes:
            selected_class = ""
            flash("Please select a valid class.", "error")

        student_sql = """
            SELECT
                a.attendance_date,
                a.status AS attendance_status,
                s.id AS student_id,
                s.admission_no,
                s.roll_no,
                s.full_name,
                s.class_name,
                s.section,
                s.status AS student_status
            FROM attendance AS a
            INNER JOIN students AS s
                ON s.id = a.student_id
            WHERE 1 = 1
        """

        student_params = []

        if search_term:
            student_sql += """
                AND (
                    s.full_name LIKE ?
                    OR s.admission_no LIKE ?
                    OR s.roll_no LIKE ?
                )
            """
            pattern = f"%{search_term}%"
            student_params.extend([pattern, pattern, pattern])

        if selected_class:
            student_sql += " AND s.class_name = ?"
            student_params.append(selected_class)

        if selected_date:
            student_sql += " AND a.attendance_date = ?"
            student_params.append(selected_date)

        student_sql += """
            ORDER BY
                a.attendance_date DESC,
                s.class_name,
                s.section,
                s.roll_no,
                s.full_name
        """

        student_records = connection.execute(
            student_sql,
            student_params
        ).fetchall()

        # ==================================
        # TEACHER ATTENDANCE HISTORY
        # ==================================

        teacher_sql = """
            SELECT
                ta.attendance_date,
                ta.status AS attendance_status,
                t.id AS teacher_db_id,
                t.teacher_id,
                t.full_name,
                t.subject,
                t.phone,
                t.status AS teacher_status
            FROM teacher_attendance AS ta
            INNER JOIN teachers AS t
                ON t.id = ta.teacher_id
            WHERE 1 = 1
        """

        teacher_params = []

        if search_term:
            teacher_sql += """
                AND (
                    t.full_name LIKE ?
                    OR t.teacher_id LIKE ?
                    OR t.subject LIKE ?
                )
            """
            pattern = f"%{search_term}%"
            teacher_params.extend([pattern, pattern, pattern])

        if selected_date:
            teacher_sql += " AND ta.attendance_date = ?"
            teacher_params.append(selected_date)

        teacher_sql += """
            ORDER BY
                ta.attendance_date DESC,
                t.full_name
        """

        teacher_records = connection.execute(
            teacher_sql,
            teacher_params
        ).fetchall()

    # Records for currently selected tab
    records = (
        student_records
        if active_tab == "student"
        else teacher_records
    )

    return render_template(
        "attendance_history.html",
        classes=classes,
        records=records,
        student_records=student_records,
        teacher_records=teacher_records,
        search_term=search_term,
        selected_class=selected_class,
        selected_date=selected_date,
        active_tab=active_tab
    )

# ==========================================
# INDIVIDUAL TEACHER ATTENDANCE
# ==========================================

@app.route("/teacher-attendance", methods=["GET", "POST"])
def teacher_attendance():

    today = date.today().isoformat()

    teacher_id = request.values.get("teacher_id", "").strip()

    selected_date = request.values.get(
        "attendance_date",
        today
    ).strip()

    # Validate teacher ID
    try:
        teacher_id = int(teacher_id)
    except (ValueError, TypeError):
        abort(404)

    # Validate date
    try:
        date.fromisoformat(selected_date)
    except ValueError:
        selected_date = today
        flash("Please select a valid attendance date.", "error")

    with get_db_connection() as connection:

        # Find selected teacher
        teacher = connection.execute("""
            SELECT *
            FROM teachers
            WHERE id = ?
        """, (teacher_id,)).fetchone()

        if teacher is None:
            abort(404)

        # SAVE ATTENDANCE
        if request.method == "POST":

            if teacher["status"] != "Active":
                flash(
                    "Attendance cannot be marked for an Inactive teacher.",
                    "error"
                )
                return redirect(url_for(
                    "teacher_attendance",
                    teacher_id=teacher_id,
                    attendance_date=selected_date
                ))

            status = request.form.get("status", "").strip()

            if status not in {"Present", "Absent", "Leave"}:
                flash("Please select a valid attendance status.", "error")
                return redirect(url_for(
                    "teacher_attendance",
                    teacher_id=teacher_id,
                    attendance_date=selected_date
                ))

            # Insert or update attendance
            connection.execute("""
                INSERT INTO teacher_attendance (
                    teacher_id,
                    attendance_date,
                    status
                )
                VALUES (?, ?, ?)

                ON CONFLICT(teacher_id, attendance_date)
                DO UPDATE SET
                    status = excluded.status
            """, (
                teacher_id,
                selected_date,
                status
            ))

            flash(
                "Teacher attendance saved successfully.",
                "success"
            )

            return redirect(url_for(
                "teacher_attendance",
                teacher_id=teacher_id,
                attendance_date=selected_date
            ))

        # LOAD SAVED ATTENDANCE
        saved_record = connection.execute("""
            SELECT status
            FROM teacher_attendance
            WHERE teacher_id = ?
              AND attendance_date = ?
        """, (
            teacher_id,
            selected_date
        )).fetchone()

        attendance_status = (
            saved_record["status"] if saved_record else "Present"
        )

    return render_template(
        "teacher_attendance.html",
        teacher=teacher,
        selected_date=selected_date,
        attendance_status=attendance_status
    )


# ==========================
# MONTHLY FEES
# ==========================

@app.route("/fees", methods=["GET", "POST"])
def fees():
    current_month = date.today().strftime("%Y-%m")
    current_year = date.today().strftime("%Y")

    if request.method == "POST":
        student_id = request.form.get("student_id", "").strip()
        fee_month = request.form.get("fee_month", "").strip()
        due_date = request.form.get("due_date", "").strip()

        try:
            if not student_id.isdigit():
                raise ValueError

            date.fromisoformat(f"{fee_month}-01")
            date.fromisoformat(due_date)

        except (ValueError, TypeError):
            flash(
                "Select a valid student, fee month and due date.",
                "error"
            )

            return redirect(url_for("fees"))

        try:
            with get_db_connection() as connection:

                student = connection.execute("""
                    SELECT id, class_name
                    FROM students
                    WHERE id = ?
                """, (int(student_id),)).fetchone()

                if student is None:
                    flash(
                        "Selected student was not found.",
                        "error"
                    )

                    return redirect(url_for("fees"))

                class_fee = connection.execute("""
                    SELECT monthly_amount
                    FROM class_fees
                    WHERE class_name = ?
                """, (student["class_name"],)).fetchone()

                if class_fee is None:
                    flash(
                        f"Set the monthly fee for "
                        f"{student['class_name']} first.",
                        "error"
                    )

                    return redirect(
                        url_for("fee_settings")
                    )

                connection.execute("""
                    INSERT INTO fee_records (
                        student_id,
                        fee_month,
                        amount_due,
                        due_date
                    )
                    VALUES (?, ?, ?, ?)
                """, (
                    int(student_id),
                    fee_month,
                    float(class_fee["monthly_amount"]),
                    due_date
                ))

            flash(
                "Monthly fee record created using the class fee.",
                "success"
            )

        except sqlite3.IntegrityError:
            flash(
                "A fee record already exists for this student and month.",
                "error"
            )

        return redirect(url_for("fees"))

    search_term = request.args.get("q", "").strip()

    with get_db_connection() as connection:

        student_rows = connection.execute("""
            SELECT
                id,
                admission_no,
                roll_no,
                full_name,
                class_name,
                section
            FROM students
            ORDER BY class_name, section, full_name
        """).fetchall()

        class_fee_map = {
            row["class_name"]: float(row["monthly_amount"])
            for row in connection.execute(
                "SELECT class_name, monthly_amount FROM class_fees"
            ).fetchall()
        }

        annual_expected_row = connection.execute("""
            SELECT COALESCE(SUM(cf.annual_amount), 0)
                   AS annual_total_due
            FROM students s
            JOIN class_fees cf
                ON cf.class_name = s.class_name
        """).fetchone()

        annual_total_due = float(
            annual_expected_row["annual_total_due"]
        )

        annual_paid_row = connection.execute("""
            SELECT COALESCE(SUM(p.amount_paid), 0)
                   AS annual_total_paid
            FROM other_fee_payments p
            JOIN other_fee_records f
                ON f.id = p.fee_record_id
            WHERE f.fee_type = 'Annual'
              AND f.fee_label = ?
        """, (current_year,)).fetchone()

        annual_total_paid = float(
            annual_paid_row["annual_total_paid"]
        )

        annual_total_balance = max(
            0.0,
            annual_total_due - annual_total_paid
        )

        query = """
            SELECT
                f.id AS fee_id,
                f.fee_month,
                f.amount_due,
                f.due_date,
                s.id AS student_id,
                s.admission_no,
                s.roll_no,
                s.full_name,
                s.class_name,
                COALESCE(SUM(p.amount_paid), 0)
                    AS amount_paid,
                COALESCE(cf.annual_amount, 0)
                    AS annual_fee,
                COALESCE((
                    SELECT SUM(p_year.amount_paid)
                    FROM other_fee_payments p_year
                    JOIN other_fee_records f_year
                        ON f_year.id = p_year.fee_record_id
                    WHERE f_year.student_id = f.student_id
                      AND f_year.fee_type = 'Annual'
                      AND f_year.fee_label =
                          substr(f.fee_month, 1, 4)
                ), 0) AS annual_paid
            FROM fee_records f
            JOIN students s
                ON s.id = f.student_id
            LEFT JOIN fee_payments p
                ON p.fee_record_id = f.id
            LEFT JOIN class_fees cf
                ON cf.class_name = s.class_name
        """

        parameters = ()

        if search_term:
            query += """
                WHERE s.full_name LIKE ?
                   OR s.admission_no LIKE ?
                   OR s.roll_no LIKE ?
                   OR s.class_name LIKE ?
                   OR f.fee_month LIKE ?
            """

            pattern = f"%{search_term}%"

            parameters = (
                pattern,
                pattern,
                pattern,
                pattern,
                pattern
            )

        query += """
            GROUP BY f.id
            ORDER BY f.fee_month DESC,
                     s.class_name,
                     s.full_name
        """

        fee_rows = connection.execute(
            query,
            parameters
        ).fetchall()

    fee_list = []

    total_due = 0.0
    total_paid = 0.0
    total_balance = 0.0

    for row in fee_rows:

        item = dict(row)

        item["amount_due"] = round(
            float(item["amount_due"]),
            2
        )

        item["amount_paid"] = round(
            float(item["amount_paid"]),
            2
        )

        item["balance"] = round(
            item["amount_due"] - item["amount_paid"],
            2
        )

        item["annual_fee"] = round(
            float(item["annual_fee"]),
            2
        )

        item["annual_paid"] = round(
            float(item["annual_paid"]),
            2
        )

        item["annual_balance"] = round(
            max(
                0.0,
                item["annual_fee"] - item["annual_paid"]
            ),
            2
        )

        fee_list.append(item)

        if item["fee_month"] == current_month:
            total_due += item["amount_due"]
            total_paid += item["amount_paid"]
            total_balance += item["balance"]

    return render_template(
        "fees.html",
        students=student_rows,
        fee_records=fee_list,
        search_term=search_term,
        today=date.today().isoformat(),
        current_month=current_month,
        total_due=round(total_due, 2),
        total_paid=round(total_paid, 2),
        total_balance=round(total_balance, 2),
        annual_total_due=round(annual_total_due, 2),
        annual_total_paid=round(annual_total_paid, 2),
        annual_total_balance=round(
            annual_total_balance,
            2
        ),
        class_fee_map=class_fee_map,
    )


# ==========================
# FEE SETTINGS
# ==========================

@app.route("/fee-settings", methods=["GET", "POST"])
def fee_settings():

    if request.method == "POST":

        class_name = request.form.get(
            "class_name",
            ""
        ).strip()

        field_names = {
            "monthly_amount": "Monthly Fee",
            "annual_amount": "Annual Fee",
            "admission_amount": "Admission Fee",
            "paper_amount": "Paper Fee",
        }

        try:

            amounts = {}

            for field, label in field_names.items():

                raw = request.form.get(
                    field,
                    ""
                ).strip()

                value = float(raw)

                if value < 0 or (
                    field == "monthly_amount"
                    and value <= 0
                ):
                    raise ValueError

                amounts[field] = round(
                    value,
                    2
                )

            if not class_name:
                raise ValueError

        except (ValueError, TypeError):

            flash(
                "Enter a class name, a monthly fee above zero, "
                "and valid non-negative amounts for the other fees.",
                "error"
            )

            return redirect(
                url_for("fee_settings")
            )

        with get_db_connection() as connection:

            connection.execute("""
                INSERT INTO class_fees (
                    class_name,
                    monthly_amount,
                    annual_amount,
                    admission_amount,
                    paper_amount,
                    updated_at
                )
                VALUES (?, ?, ?, ?, ?, CURRENT_TIMESTAMP)

                ON CONFLICT(class_name)
                DO UPDATE SET
                    monthly_amount =
                        excluded.monthly_amount,
                    annual_amount =
                        excluded.annual_amount,
                    admission_amount =
                        excluded.admission_amount,
                    paper_amount =
                        excluded.paper_amount,
                    updated_at =
                        CURRENT_TIMESTAMP
            """, (
                class_name,
                amounts["monthly_amount"],
                amounts["annual_amount"],
                amounts["admission_amount"],
                amounts["paper_amount"],
            ))

        flash(
            f"Fee settings saved for {class_name}.",
            "success"
        )

        return redirect(
            url_for("fee_settings")
        )

    with get_db_connection() as connection:

        classes = connection.execute("""
            SELECT DISTINCT class_name
            FROM students
            WHERE TRIM(class_name) != ''
            ORDER BY class_name
        """).fetchall()

        fee_settings_rows = connection.execute("""
            SELECT
                class_name,
                monthly_amount,
                annual_amount,
                admission_amount,
                paper_amount,
                updated_at
            FROM class_fees
            ORDER BY class_name
        """).fetchall()

    return render_template(
        "fee_settings.html",
        classes=classes,
        fee_settings=fee_settings_rows
    )

# ==========================
# MONTHLY ATTENDANCE REPORT
# ==========================

@app.route("/attendance-report")
def attendance_report():
    current_month = date.today().strftime("%Y-%m")

    selected_month = request.args.get(
        "month",
        current_month
    ).strip()

    selected_class = request.args.get(
        "class_name",
        ""
    ).strip()

    # Validate the selected month.
    try:
        parsed_month = date.fromisoformat(
            f"{selected_month}-01"
        )

        if parsed_month.strftime("%Y-%m") != selected_month:
            raise ValueError

    except ValueError:
        selected_month = current_month
        flash("Please select a valid month.", "error")

    month_start = f"{selected_month}-01"

    # Calculate the first day of the following month.
    if selected_month.endswith("-12"):
        next_month = (
            f"{int(selected_month[:4]) + 1}-01-01"
        )
    else:
        year, month = map(int, selected_month.split("-"))

        if month == 12:
            next_month = f"{year + 1}-01-01"
        else:
            next_month = f"{year}-{month + 1:02d}-01"
        # Custom date range (from - to)
    from_date = request.args.get("from_date", "")
    to_date = request.args.get("to_date", "")
    if from_date and to_date:
        try:
            from datetime import timedelta
            month_start = date.fromisoformat(from_date).isoformat()
            next_month = (
                date.fromisoformat(to_date) + timedelta(days=1)
            ).isoformat()
        except ValueError:
            flash("Please select valid dates.", "error")
    with get_db_connection() as connection:

        classes = connection.execute("""
            SELECT DISTINCT class_name
            FROM students
            WHERE TRIM(class_name) != ''
            ORDER BY class_name
        """).fetchall()

        valid_classes = {
            row["class_name"] for row in classes
        }

        if selected_class and selected_class not in valid_classes:
            selected_class = ""
            flash("Invalid class selected.", "error")

        # Apply the optional class filter.
        class_condition = ""
        parameters = [month_start, next_month]

        if selected_class:
            class_condition = "AND s.class_name = ?"
            parameters.append(selected_class)

        # Overall Present, Absent and Leave totals.
        totals = connection.execute(f"""
            SELECT
                SUM(CASE WHEN a.status = 'Present'
                    THEN 1 ELSE 0 END) AS present,
                SUM(CASE WHEN a.status = 'Absent'
                    THEN 1 ELSE 0 END) AS absent,
                SUM(CASE WHEN a.status = 'Leave'
                    THEN 1 ELSE 0 END) AS leave_count,
                COUNT(a.id) AS total_records
            FROM attendance a
            JOIN students s ON s.id = a.student_id
            WHERE a.attendance_date >= ?
              AND a.attendance_date < ?
              {class_condition}
        """, parameters).fetchone()

        # Student-wise attendance summary.
        student_summary = connection.execute(f"""
            SELECT
                s.id,
                s.admission_no,
                s.roll_no,
                s.full_name,
                s.father_name,
                s.class_name,
                s.section,
                SUM(CASE WHEN a.status = 'Present'
                    THEN 1 ELSE 0 END) AS present,
                SUM(CASE WHEN a.status = 'Absent'
                    THEN 1 ELSE 0 END) AS absent,
                SUM(CASE WHEN a.status = 'Leave'
                    THEN 1 ELSE 0 END) AS leave_count,
                COUNT(a.id) AS total_days
            FROM students s
            LEFT JOIN attendance a
                ON a.student_id = s.id
                AND a.attendance_date >= ?
                AND a.attendance_date < ?
            WHERE 1 = 1
              {class_condition}
            GROUP BY s.id
            ORDER BY s.class_name, s.section, s.roll_no
        """, parameters).fetchall()

        # Individual saved attendance records for the month.
        daily_records = connection.execute(f"""
            SELECT
                a.attendance_date,
                a.status,
                s.admission_no,
                s.roll_no,
                s.full_name,
                s.class_name,
                s.section
            FROM attendance a
            JOIN students s ON s.id = a.student_id
            WHERE a.attendance_date >= ?
              AND a.attendance_date < ?
              {class_condition}
            ORDER BY a.attendance_date DESC,
                     s.class_name,
                     s.section,
                     s.roll_no
        """, parameters).fetchall()

    # Prepare safe numeric values and percentages.
    report_students = []

    for row in student_summary:
        item = dict(row)

        item["present"] = item["present"] or 0
        item["absent"] = item["absent"] or 0
        item["leave_count"] = item["leave_count"] or 0
        item["total_days"] = item["total_days"] or 0

        item["percentage"] = (
            round(
                item["present"] / item["total_days"] * 100,
                2
            )
            if item["total_days"] else 0
        )

        report_students.append(item)

    total_present = totals["present"] or 0
    total_absent = totals["absent"] or 0
    total_leave = totals["leave_count"] or 0

    return render_template(
        "attendance_report.html",
        classes=classes,
        selected_class=selected_class,
        selected_month=selected_month,
        current_month=current_month,
        total_present=total_present,
        total_absent=total_absent,
        total_leave=total_leave,
        total_records=totals["total_records"] or 0,
        student_summary=report_students,
        daily_records=daily_records,
    )


# ==========================
# MONTHLY FEE PAYMENT
# ==========================

@app.route("/fees/<int:fee_id>/payment", methods=["POST"])
def add_fee_payment(fee_id):

    amount_text = request.form.get(
        "amount_paid",
        ""
    ).strip()

    payment_date = request.form.get(
        "payment_date",
        ""
    ).strip()

    notes = request.form.get(
        "notes",
        ""
    ).strip()

    try:

        amount_paid = float(amount_text)

        date.fromisoformat(
            payment_date
        )

        if amount_paid <= 0:
            raise ValueError

    except (ValueError, TypeError):

        flash(
            "Enter a valid positive payment amount and date.",
            "error"
        )

        return redirect(
            url_for("fees")
        )

    with get_db_connection() as connection:

        fee_record = connection.execute("""
            SELECT
                f.id,
                f.amount_due,
                COALESCE(
                    SUM(p.amount_paid),
                    0
                ) AS amount_paid
            FROM fee_records f
            LEFT JOIN fee_payments p
                ON p.fee_record_id = f.id
            WHERE f.id = ?
            GROUP BY f.id
        """, (fee_id,)).fetchone()

        if fee_record is None:
            abort(404)

        balance = round(
            float(fee_record["amount_due"])
            - float(fee_record["amount_paid"]),
            2
        )

        if balance <= 0:

            flash(
                "This fee has already been fully paid.",
                "error"
            )

            return redirect(
                url_for("fees")
            )

        if amount_paid > balance + 0.00001:

            flash(
                f"Payment exceeds the remaining "
                f"balance of {balance:.2f}.",
                "error"
            )

            return redirect(
                url_for("fees")
            )

        cursor = connection.execute("""
            INSERT INTO fee_payments (
                fee_record_id,
                amount_paid,
                payment_date,
                notes
            )
            VALUES (?, ?, ?, ?)
        """, (
            fee_id,
            amount_paid,
            payment_date,
            notes
        ))

        payment_id = cursor.lastrowid

        receipt_no = (
            f"FEE-{payment_id:06d}"
        )

        connection.execute("""
            UPDATE fee_payments
            SET receipt_no = ?
            WHERE id = ?
        """, (
            receipt_no,
            payment_id
        ))

    flash(
        f"Payment saved. Receipt number: {receipt_no}",
        "success"
    )

    return redirect(
        url_for("fees")
    )


@app.route("/fees/payment/<int:payment_id>/receipt")
def fee_receipt(payment_id):

    with get_db_connection() as connection:

        payment = connection.execute("""
            SELECT
                p.id AS payment_id,
                p.amount_paid,
                p.payment_date,
                p.receipt_no,
                p.notes,
                f.fee_month,
                f.amount_due,
                f.due_date,
                s.admission_no,
                s.roll_no,
                s.full_name,
                s.father_name,
                s.class_name,
                s.section,
                COALESCE((
                    SELECT SUM(
                        p2.amount_paid
                    )
                    FROM fee_payments p2
                    WHERE p2.fee_record_id = f.id
                ), 0) AS total_paid
            FROM fee_payments p
            JOIN fee_records f
                ON f.id = p.fee_record_id
            JOIN students s
                ON s.id = f.student_id
            WHERE p.id = ?
        """, (payment_id,)).fetchone()

    if payment is None:
        abort(404)

    payment = dict(payment)

    payment["balance"] = round(
        float(payment["amount_due"])
        - float(payment["total_paid"]),
        2
    )

    return render_template(
        "fee_receipt.html",
        payment=payment
    )


@app.route("/fees/history/<int:fee_id>")
def fee_payment_history(fee_id):

    with get_db_connection() as connection:

        fee_record = connection.execute("""
            SELECT
                f.*,
                s.full_name,
                s.admission_no,
                s.class_name
            FROM fee_records f
            JOIN students s
                ON s.id = f.student_id
            WHERE f.id = ?
        """, (fee_id,)).fetchone()

        if fee_record is None:
            abort(404)

        payments = connection.execute("""
            SELECT
                id,
                amount_paid,
                payment_date,
                receipt_no,
                notes
            FROM fee_payments
            WHERE fee_record_id = ?
            ORDER BY payment_date DESC, id DESC
        """, (fee_id,)).fetchall()

        # Calculate total payments received
        total_paid = sum(
            float(payment["amount_paid"] or 0)
            for payment in payments
        )

        # Calculate remaining balance
        total_due = float(fee_record["amount_due"] or 0)
        balance = max(total_due - total_paid, 0)

    return render_template(
        "fee_history.html",
        fee_record=fee_record,
        payments=payments,
        total_paid=total_paid,
        total_due=total_due,
        balance=balance
    )


# ==========================
# ANNUAL, ADMISSION AND PAPER FEES
# ==========================

@app.route("/other-fees", methods=["GET", "POST"])
def other_fees():

    today = date.today().isoformat()
    current_year = date.today().strftime("%Y")

    if request.method == "POST":

        student_id = request.form.get(
            "student_id",
            ""
        ).strip()

        fee_type = request.form.get(
            "fee_type",
            ""
        ).strip()

        due_date = request.form.get(
            "due_date",
            ""
        ).strip()

        paper_label = request.form.get(
            "paper_label",
            ""
        ).strip()

        try:

            if (
                not student_id.isdigit()
                or fee_type not in {
                    "Annual",
                    "Admission",
                    "Paper"
                }
            ):
                raise ValueError

            date.fromisoformat(
                due_date
            )

            if fee_type == "Paper" and not paper_label:
                raise ValueError

        except (ValueError, TypeError):

            flash(
                "Choose a student, fee type, valid due date, "
                "and paper/exam name when applicable.",
                "error"
            )

            return redirect(
                url_for("other_fees")
            )

        if fee_type == "Annual":
            fee_label = current_year

        elif fee_type == "Admission":
            fee_label = "Admission"

        else:
            fee_label = paper_label

        amount_column = {
            "Annual": "annual_amount",
            "Admission": "admission_amount",
            "Paper": "paper_amount",
        }[fee_type]

        with get_db_connection() as connection:

            student = connection.execute("""
                SELECT id, class_name
                FROM students
                WHERE id = ?
            """, (int(student_id),)).fetchone()

            if student is None:

                flash(
                    "Selected student was not found.",
                    "error"
                )

                return redirect(
                    url_for("other_fees")
                )

            class_fee = connection.execute(
                f"""
                SELECT {amount_column} AS amount
                FROM class_fees
                WHERE class_name = ?
                """,
                (student["class_name"],)
            ).fetchone()

            if (
                class_fee is None
                or float(class_fee["amount"]) <= 0
            ):

                flash(
                    f"Configure the {fee_type.lower()} fee "
                    f"for {student['class_name']} "
                    "in Fee Settings first.",
                    "error"
                )

                return redirect(
                    url_for("fee_settings")
                )

            try:

                connection.execute("""
                    INSERT INTO other_fee_records (
                        student_id,
                        fee_type,
                        fee_label,
                        amount_due,
                        due_date
                    )
                    VALUES (?, ?, ?, ?, ?)
                """, (
                    int(student_id),
                    fee_type,
                    fee_label,
                    float(class_fee["amount"]),
                    due_date,
                ))

            except sqlite3.IntegrityError:

                if fee_type == "Admission":

                    message = (
                        "Admission fee record already exists "
                        "for this student."
                    )

                elif fee_type == "Annual":

                    message = (
                        "Annual fee record already exists "
                        "for this student "
                        f"for {current_year}."
                    )

                else:

                    message = (
                        "A paper fee record with this "
                        "exam/paper name already exists "
                        "for this student."
                    )

                flash(
                    message,
                    "error"
                )

                return redirect(
                    url_for("other_fees")
                )

        flash(
            f"{fee_type} fee record created successfully.",
            "success"
        )

        return redirect(
            url_for("other_fees")
        )

    search_term = request.args.get(
        "q",
        ""
    ).strip()

    with get_db_connection() as connection:

        students_rows = connection.execute("""
            SELECT
                id,
                admission_no,
                roll_no,
                full_name,
                class_name
            FROM students
            ORDER BY class_name, full_name
        """).fetchall()

        query = """
            SELECT
                f.id AS fee_id,
                f.student_id,
                f.fee_type,
                f.fee_label,
                f.amount_due,
                f.due_date,
                s.full_name,
                s.admission_no,
                s.class_name,
                COALESCE(
                    SUM(p.amount_paid),
                    0
                ) AS amount_paid
            FROM other_fee_records f
            JOIN students s
                ON s.id = f.student_id
            LEFT JOIN other_fee_payments p
                ON p.fee_record_id = f.id
        """

        params = ()

        if search_term:

            pattern = f"%{search_term}%"

            query += """
                WHERE s.full_name LIKE ?
                   OR s.admission_no LIKE ?
                   OR s.class_name LIKE ?
                   OR f.fee_type LIKE ?
                   OR f.fee_label LIKE ?
            """

            params = (
                pattern,
                pattern,
                pattern,
                pattern,
                pattern
            )

        query += """
            GROUP BY f.id
            ORDER BY f.created_at DESC,
                     s.class_name,
                     s.full_name
        """

        rows = connection.execute(
            query,
            params
        ).fetchall()

    fee_records = []

    for row in rows:

        item = dict(row)

        item["amount_due"] = round(
            float(item["amount_due"]),
            2
        )

        item["amount_paid"] = round(
            float(item["amount_paid"]),
            2
        )

        item["balance"] = round(
            item["amount_due"]
            - item["amount_paid"],
            2
        )

        fee_records.append(item)

    return render_template(
        "other_fees.html",
        students=students_rows,
        fee_records=fee_records,
        today=today,
        current_year=current_year,
        search_term=search_term,
    )


@app.route(
    "/other-fees/<int:fee_id>/payment",
    methods=["POST"]
)
def add_other_fee_payment(fee_id):

    try:

        amount_paid = float(
            request.form.get(
                "amount_paid",
                ""
            ).strip()
        )

        payment_date = request.form.get(
            "payment_date",
            ""
        ).strip()

        notes = request.form.get(
            "notes",
            ""
        ).strip()

        date.fromisoformat(
            payment_date
        )

        if amount_paid <= 0:
            raise ValueError

    except (ValueError, TypeError):

        flash(
            "Enter a valid positive payment amount and date.",
            "error"
        )

        return redirect(
            url_for("other_fees")
        )

    with get_db_connection() as connection:

        record = connection.execute("""
            SELECT
                f.id,
                f.amount_due,
                COALESCE(
                    SUM(p.amount_paid),
                    0
                ) AS paid
            FROM other_fee_records f
            LEFT JOIN other_fee_payments p
                ON p.fee_record_id = f.id
            WHERE f.id = ?
            GROUP BY f.id
        """, (fee_id,)).fetchone()

        if record is None:
            abort(404)

        balance = round(
            float(record["amount_due"])
            - float(record["paid"]),
            2
        )

        if (
            balance <= 0
            or amount_paid > balance + 0.00001
        ):

            flash(
                "Payment must not exceed the remaining "
                f"balance of Rs. {max(0, balance):.2f}.",
                "error"
            )

            return redirect(
                url_for("other_fees")
            )

        cursor = connection.execute("""
            INSERT INTO other_fee_payments (
                fee_record_id,
                amount_paid,
                payment_date,
                notes
            )
            VALUES (?, ?, ?, ?)
        """, (
            fee_id,
            amount_paid,
            payment_date,
            notes
        ))

        payment_id = cursor.lastrowid

        receipt_no = (
            f"EXT-{payment_id:06d}"
        )

        connection.execute("""
            UPDATE other_fee_payments
            SET receipt_no = ?
            WHERE id = ?
        """, (
            receipt_no,
            payment_id
        ))

    flash(
        f"Payment saved. Receipt number: {receipt_no}",
        "success"
    )

    return redirect(
        url_for("other_fees")
    )


@app.route(
    "/other-fees/history/<int:fee_id>"
)
def other_fee_history(fee_id):

    with get_db_connection() as connection:

        record = connection.execute("""
            SELECT
                f.*,
                s.full_name,
                s.admission_no,
                s.class_name
            FROM other_fee_records f
            JOIN students s
                ON s.id = f.student_id
            WHERE f.id = ?
        """, (fee_id,)).fetchone()

        if record is None:
            abort(404)

        payments = connection.execute("""
            SELECT
                id,
                amount_paid,
                payment_date,
                receipt_no,
                notes
            FROM other_fee_payments
            WHERE fee_record_id = ?
            ORDER BY payment_date DESC, id DESC
        """, (fee_id,)).fetchall()

        paid_row = connection.execute("""
            SELECT COALESCE(
                SUM(amount_paid),
                0
            ) AS paid
            FROM other_fee_payments
            WHERE fee_record_id = ?
        """, (fee_id,)).fetchone()

    balance = round(
        float(record["amount_due"])
        - float(paid_row["paid"]),
        2
    )

    return render_template(
        "other_fee_history.html",
        fee_record=record,
        payments=payments,
        total_paid=float(paid_row["paid"]),
        balance=balance,
    )


@app.route(
    "/other-fees/payment/<int:payment_id>/receipt"
)
def other_fee_receipt(payment_id):

    with get_db_connection() as connection:

        payment = connection.execute("""
            SELECT
                p.id AS payment_id,
                p.amount_paid,
                p.payment_date,
                p.receipt_no,
                p.notes,
                f.fee_type,
                f.fee_label,
                f.amount_due,
                f.due_date,
                s.admission_no,
                s.roll_no,
                s.full_name,
                s.father_name,
                s.class_name,
                s.section,
                (
                    SELECT COALESCE(
                        SUM(p2.amount_paid),
                        0
                    )
                    FROM other_fee_payments p2
                    WHERE p2.fee_record_id = f.id
                ) AS total_paid
            FROM other_fee_payments p
            JOIN other_fee_records f
                ON f.id = p.fee_record_id
            JOIN students s
                ON s.id = f.student_id
            WHERE p.id = ?
        """, (payment_id,)).fetchone()

    if payment is None:
        abort(404)

    payment = dict(payment)

    payment["balance"] = round(
        float(payment["amount_due"])
        - float(payment["total_paid"]),
        2
    )

    return render_template(
        "other_fee_receipt.html",
        payment=payment
    )


# ==========================
# EXAMS MANAGEMENT
# ==========================

def valid_exam_date(value):
    try:
        date.fromisoformat(value)
        return True
    except (ValueError, TypeError):
        return False



@app.route("/exams", methods=["GET", "POST"])
def exams():
    if request.method == "POST":
        exam_name = request.form.get("exam_name", "").strip()
        class_name = request.form.get("class_name", "").strip()
        session = request.form.get("session", "").strip()
        exam_date = request.form.get("exam_date", "").strip()

        if (
            not all((exam_name, class_name, session, exam_date))
            or not valid_exam_date(exam_date)
        ):
            flash(
                "Please enter the exam name, class, session, and a valid date.",
                "error"
            )
            return redirect(url_for("exams"))

        try:
            with get_db_connection() as connection:
                connection.execute(
                    """
                    INSERT INTO exams
                    (exam_name, class_name, session, exam_date)
                    VALUES (?, ?, ?, ?)
                    """,
                    (exam_name, class_name, session, exam_date)
                )

            flash("Exam created successfully.", "success")

        except sqlite3.IntegrityError:
            flash(
                "An exam with this name already exists for this class and session.",
                "error"
            )

        return redirect(url_for("exams"))

    with get_db_connection() as connection:
        classes = connection.execute(
            """
            SELECT DISTINCT class_name
            FROM students
            WHERE TRIM(class_name) != ''
            ORDER BY class_name
            """
        ).fetchall()

        exam_rows = connection.execute(
            """
            SELECT
                e.*,

                (
                    SELECT COUNT(*)
                    FROM exam_subjects es
                    WHERE es.exam_id = e.id
                ) AS subject_count,

                (
                    SELECT COUNT(*)
                    FROM students s
                    WHERE s.class_name = e.class_name
                    AND COALESCE(s.status, 'Active') = 'Active'
                ) AS student_count,

                CASE
                    WHEN (
                        SELECT COUNT(*)
                        FROM exam_subjects es
                        WHERE es.exam_id = e.id
                    ) = 0
                    THEN 0

                    ELSE (
                        SELECT COUNT(*)
                        FROM students s
                        WHERE s.class_name = e.class_name
                        AND COALESCE(s.status, 'Active') = 'Active'
                        AND (
                            SELECT COUNT(DISTINCT er.subject_id)
                            FROM exam_results er
                            JOIN exam_subjects es
                                ON es.id = er.subject_id
                            WHERE er.exam_id = e.id
                            AND es.exam_id = e.id
                            AND er.student_id = s.id
                        ) = (
                            SELECT COUNT(*)
                            FROM exam_subjects es2
                            WHERE es2.exam_id = e.id
                        )
                    )
                END AS completed_students

            FROM exams e
            ORDER BY e.exam_date DESC, e.id DESC
            """
        ).fetchall()

    exams_list = []

    for row in exam_rows:
        exam = dict(row)

        student_count = exam["student_count"]
        subject_count = exam["subject_count"]
        completed = exam["completed_students"]

        exam["pending_students"] = (
            student_count - completed
            if subject_count > 0
            else student_count
        )

        if student_count > 0 and subject_count > 0:
            exam["progress_percentage"] = round(
                (completed / student_count) * 100, 1
            )
        else:
            exam["progress_percentage"] = 0

        exams_list.append(exam)

    return render_template(
        "exams.html",
        exams=exams_list,
        classes=classes,
        today=date.today().isoformat()
    )



@app.route("/exams/<int:exam_id>/subjects", methods=["GET", "POST"])
def exam_subjects(exam_id):
    with get_db_connection() as connection:
        exam = connection.execute(
            "SELECT * FROM exams WHERE id = ?", (exam_id,)
        ).fetchone()
        if exam is None:
            abort(404)

        if request.method == "POST":
            subject_name = request.form.get("subject_name", "").strip()
            try:
                total_marks = float(request.form.get("total_marks", ""))
                pass_marks = float(request.form.get("pass_marks", ""))
                if (not subject_name or total_marks <= 0 or pass_marks < 0
                        or pass_marks > total_marks):
                    raise ValueError
            except (ValueError, TypeError):
                flash("Enter a subject, total marks above zero, and pass marks between zero and total marks.", "error")
                return redirect(url_for("exam_subjects", exam_id=exam_id))

            try:
                connection.execute("""
                    INSERT INTO exam_subjects (exam_id, subject_name, total_marks, pass_marks)
                    VALUES (?, ?, ?, ?)
                """, (exam_id, subject_name, total_marks, pass_marks))
                flash("Subject added successfully.", "success")
            except sqlite3.IntegrityError:
                flash("This subject already exists for the selected exam.", "error")
            return redirect(url_for("exam_subjects", exam_id=exam_id))

        subjects = connection.execute("""
            SELECT es.*,
                   (SELECT COUNT(*) FROM exam_results er WHERE er.subject_id = es.id) AS marks_entered
            FROM exam_subjects es
            WHERE es.exam_id = ?
            ORDER BY es.subject_name
        """, (exam_id,)).fetchall()

    return render_template("exam_subjects.html", exam=exam, subjects=subjects)


@app.route("/exams/<int:exam_id>/subjects/<int:subject_id>/delete", methods=["POST"])
def delete_exam_subject(exam_id, subject_id):
    with get_db_connection() as connection:
        subject = connection.execute("""
            SELECT id FROM exam_subjects WHERE id = ? AND exam_id = ?
        """, (subject_id, exam_id)).fetchone()
        if subject is None:
            abort(404)
        connection.execute("DELETE FROM exam_subjects WHERE id = ?", (subject_id,))
    flash("Subject and its marks were deleted.", "success")
    return redirect(url_for("exam_subjects", exam_id=exam_id))





# ==========================
# SUBJECT MARKS ENTRY
# ==========================


@app.route("/exams/<int:exam_id>/marks", methods=["GET", "POST"])
def exam_marks(exam_id):
    selected_subject_text = request.values.get(
        "subject_id", ""
    ).strip()

    with get_db_connection() as connection:
        # Load exam
        exam = connection.execute(
            "SELECT * FROM exams WHERE id = ?",
            (exam_id,)
        ).fetchone()

        if exam is None:
            abort(404)

        # Load subjects belonging to this exam
        subjects = connection.execute("""
            SELECT *
            FROM exam_subjects
            WHERE exam_id = ?
            ORDER BY subject_name
        """, (exam_id,)).fetchall()

        subject_ids = {str(row["id"]) for row in subjects}

        # Select a valid subject
        if selected_subject_text not in subject_ids:
            selected_subject_text = (
                str(subjects[0]["id"]) if subjects else ""
            )

        selected_subject = None
        students_rows = []
        existing_marks = {}

        if selected_subject_text:
            selected_subject = connection.execute("""
                SELECT *
                FROM exam_subjects
                WHERE id = ? AND exam_id = ?
            """, (
                int(selected_subject_text),
                exam_id
            )).fetchone()

        # Save marks
        if request.method == "POST":
            if selected_subject is None:
                flash(
                    "Add a subject before entering marks.",
                    "error"
                )
                return redirect(
                    url_for("exam_subjects", exam_id=exam_id)
                )

            students_rows = connection.execute("""
                SELECT id, admission_no, roll_no, full_name,
                       class_name, section
                FROM students
                WHERE class_name = ?
                ORDER BY section, roll_no, full_name
            """, (exam["class_name"],)).fetchall()

            values = []

            # Validate every submitted value before saving anything.
            try:
                for student in students_rows:
                    raw = request.form.get(
                        f"marks_{student['id']}", ""
                    ).strip()

                    # Blank fields leave existing marks unchanged.
                    if raw == "":
                        continue

                    obtained = float(raw)

                    if (
                        not math.isfinite(obtained)
                        or obtained < 0
                        or obtained > float(
                            selected_subject["total_marks"]
                        )
                    ):
                        raise ValueError

                    values.append((
                        exam_id,
                        selected_subject["id"],
                        student["id"],
                        obtained
                    ))

            except (ValueError, TypeError, OverflowError):
                flash(
                    "Marks must be valid numbers between "
                    f"0 and {float(selected_subject['total_marks']):g}. "
                    "No marks were saved.",
                    "error"
                )
                return redirect(
                    url_for(
                        "exam_marks",
                        exam_id=exam_id,
                        subject_id=selected_subject_text
                    )
                )

            # Save all validated marks in one transaction.
            try:
                with connection:
                    for (
                        result_exam_id,
                        subject_id,
                        student_id,
                        obtained
                    ) in values:
                        connection.execute("""
                            INSERT INTO exam_results (
                                exam_id,
                                subject_id,
                                student_id,
                                obtained_marks
                            )
                            VALUES (?, ?, ?, ?)
                            ON CONFLICT(
                                exam_id, subject_id, student_id
                            )
                            DO UPDATE SET
                                obtained_marks = excluded.obtained_marks,
                                updated_at = CURRENT_TIMESTAMP
                        """, (
                            result_exam_id,
                            subject_id,
                            student_id,
                            obtained
                        ))

            except sqlite3.Error:
                app.logger.exception("Failed to save exam marks.")
                flash(
                    "Marks could not be saved because of a database error. "
                    "Please try again.",
                    "error"
                )
                return redirect(
                    url_for(
                        "exam_marks",
                        exam_id=exam_id,
                        subject_id=selected_subject_text
                    )
                )

            flash("Marks saved successfully.", "success")
            return redirect(
                url_for(
                    "exam_marks",
                    exam_id=exam_id,
                    subject_id=selected_subject_text
                )
            )

        # Load students and previously saved marks
        if selected_subject is not None:
            students_rows = connection.execute("""
                SELECT
                    s.id,
                    s.admission_no,
                    s.roll_no,
                    s.full_name,
                    s.class_name,
                    s.section,
                    er.obtained_marks
                FROM students AS s
                LEFT JOIN exam_results AS er
                    ON er.student_id = s.id
                    AND er.exam_id = ?
                    AND er.subject_id = ?
                WHERE s.class_name = ?
                                  AND (COALESCE(s.status, 'Active') = 'Active'
                       OR er.id IS NOT NULL)
                ORDER BY s.section, s.roll_no, s.full_name
            """, (
                exam_id,
                selected_subject["id"],
                exam["class_name"]
            )).fetchall()

            existing_marks = {
                int(row["id"]): row["obtained_marks"]
                for row in students_rows
                if row["obtained_marks"] is not None
            }

    return render_template(
        "exam_marks.html",
        exam=exam,
        subjects=subjects,
        selected_subject=selected_subject,
        students=students_rows,
        selected_subject_id=selected_subject_text,
        existing_marks=existing_marks
    )


# ==========================
# RESULTS SUMMARY AND RESULT CARD
# ==========================

def build_student_result(connection, exam, student_id):
    student = connection.execute("""
        SELECT * FROM students WHERE id = ? AND class_name = ?
    """, (student_id, exam["class_name"])).fetchone()
    if student is None:
        return None

    subjects = connection.execute("""
        SELECT es.id AS subject_id, es.subject_name, es.total_marks, es.pass_marks,
               er.obtained_marks
        FROM exam_subjects es
        LEFT JOIN exam_results er
          ON er.subject_id = es.id
         AND er.exam_id = es.exam_id
         AND er.student_id = ?
        WHERE es.exam_id = ?
        ORDER BY es.subject_name
    """, (student_id, exam["id"])).fetchall()

    total_marks = sum(float(row["total_marks"]) for row in subjects)
    obtained_marks = sum(float(row["obtained_marks"] or 0) for row in subjects)
    completed = bool(subjects) and all(row["obtained_marks"] is not None for row in subjects)
    percentage = (obtained_marks / total_marks * 100) if total_marks else 0

    if not completed:
        grade = "Pending"
        status = "Incomplete"
    else:
        failed_subjects = [
            row for row in subjects
            if float(row["obtained_marks"]) < float(row["pass_marks"])
        ]
        status = "Fail" if failed_subjects else "Pass"
        if percentage >= 90:
            grade = "A+"
        elif percentage >= 80:
            grade = "A"
        elif percentage >= 70:
            grade = "B"
        elif percentage >= 60:
            grade = "C"
        elif percentage >= 50:
            grade = "D"
        else:
            grade = "F"

    subject_rows = []
    for row in subjects:
        item = dict(row)
        item["obtained_marks"] = (
            float(item["obtained_marks"]) if item["obtained_marks"] is not None else None
        )
        item["percentage"] = (
            round(item["obtained_marks"] / float(item["total_marks"]) * 100, 2)
            if item["obtained_marks"] is not None and float(item["total_marks"]) else None
        )
        item["status"] = (
            "Pass" if item["obtained_marks"] is not None
            and item["obtained_marks"] >= float(item["pass_marks"])
            else ("Fail" if item["obtained_marks"] is not None else "Pending")
        )
        subject_rows.append(item)

    return {
        "student": student,
        "subjects": subject_rows,
        "total_marks": total_marks,
        "obtained_marks": obtained_marks,
        "percentage": round(percentage, 2),
        "grade": grade,
        "status": status,
        "completed": completed,
    }


@app.route("/results")
def results():
    selected_exam_text = request.args.get("exam_id", "").strip()

    with get_db_connection() as connection:
        exams_rows = connection.execute("""
            SELECT * FROM exams ORDER BY exam_date DESC, id DESC
        """).fetchall()

        exam_ids = {str(row["id"]) for row in exams_rows}
        if selected_exam_text not in exam_ids:
            selected_exam_text = str(exams_rows[0]["id"]) if exams_rows else ""

        exam = None
        result_rows = []
        if selected_exam_text:
            exam = connection.execute(
                "SELECT * FROM exams WHERE id = ?", (int(selected_exam_text),)
            ).fetchone()
            # students_rows = connection.execute("""
            #     SELECT id FROM students WHERE class_name = ?
            #     ORDER BY section, roll_no, full_name
            # """, (exam["class_name"],)).fetchall()
            students_rows = connection.execute("""
                SELECT id FROM students
                WHERE class_name = ?
                  AND (COALESCE(status, 'Active') = 'Active'
                       OR id IN (SELECT student_id FROM exam_results
                                 WHERE exam_id = ?))
                ORDER BY section, roll_no, full_name
            """, (exam["class_name"], exam["id"])).fetchall()
               
            for student_row in students_rows:
                result = build_student_result(connection, exam, student_row["id"])
                if result:
                    result_rows.append(result)

    return render_template(
        "results.html", exams=exams_rows, selected_exam_id=selected_exam_text,
        exam=exam, results=result_rows
    )


@app.route("/results/<int:exam_id>/student/<int:student_id>")
def result_card(exam_id, student_id):
    with get_db_connection() as connection:
        exam = connection.execute(
            "SELECT * FROM exams WHERE id = ?", (exam_id,)
        ).fetchone()
        if exam is None:
            abort(404)
        result = build_student_result(connection, exam, student_id)

    if result is None:
        abort(404)

    return render_template("result_card.html", exam=exam, result=result)

# ==========================
# DETAILED STUDENTS REPORT
# ==========================

@app.route("/reports/students")
def student_report():

    search = request.args.get("q", "").strip()
    selected_class = request.args.get("class_name", "").strip()
    selected_status = request.args.get("status", "").strip()

    conditions = []
    params = []

    if search:
        conditions.append("""
            (
                admission_no LIKE ?
                OR roll_no LIKE ?
                OR full_name LIKE ?
                OR father_name LIKE ?
                OR phone LIKE ?
            )
        """)
        search_value = f"%{search}%"
        params.extend([search_value] * 5)

    if selected_class:
        conditions.append("class_name = ?")
        params.append(selected_class)

    if selected_status == "Active":
        conditions.append("COALESCE(status, 'Active') = 'Active'")

    elif selected_status == "Inactive":
        conditions.append("COALESCE(status, 'Active') != 'Active'")

    where_clause = (
        "WHERE " + " AND ".join(conditions)
        if conditions else ""
    )

    with get_db_connection() as connection:

        students = connection.execute(f"""
            SELECT
                id,
                admission_no,
                roll_no,
                full_name,
                father_name,
                gender,
                class_name,
                section,
                phone,
                admission_date,
                COALESCE(status, 'Active') AS status
            FROM students
            {where_clause}
            ORDER BY class_name, section, roll_no, full_name
        """, params).fetchall()

        classes = connection.execute("""
            SELECT DISTINCT class_name
            FROM students
            WHERE TRIM(class_name) != ''
            ORDER BY class_name
        """).fetchall()

    return render_template(
        "reports_students.html",
        students=students,
        classes=classes,
        search=search,
        selected_class=selected_class,
        selected_status=selected_status,
        total_students=len(students)
    )

# ==========================================
# SCHOOLDESK PWA SERVICE WORKER
# ==========================================

@app.route("/service-worker.js")
def service_worker():

    response = app.send_static_file("service-worker.js")

    response.headers["Service-Worker-Allowed"] = "/"
    response.headers["Cache-Control"] = "no-cache"

    return response


# ==========================
# START APPLICATION
# ==========================

# initialize_database()

# if __name__ == "__main__":
#     app.run(host="0.0.0.0", port=5000, debug=True)



initialize_database()

from fixes import register_fixes
register_fixes(app, get_db_connection)

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=False)