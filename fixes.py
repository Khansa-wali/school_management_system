import io
import math
import re
import secrets
import sqlite3
from datetime import date, datetime

from flask import (request, redirect, url_for, flash, session,
                   render_template, send_file)
from werkzeug.security import generate_password_hash, check_password_hash

from backup import create_backup, BASE_DIR, DATABASE_PATH


def register_fixes(app, get_db):

    # 1. Har installation ki apni secret key
    key_file = BASE_DIR / "secret.key"
    if not key_file.exists():
        key_file.write_text(secrets.token_hex(32))
    app.config["SECRET_KEY"] = key_file.read_text().strip()

    # 2. App start hote hi aaj ka backup
    create_backup()

    def stop(message, category="error"):
        flash(message, category)
        return redirect(request.referrer or url_for("dashboard"))

    def count(sql, value):
        with get_db() as connection:
            return connection.execute(sql, (value,)).fetchone()[0]

        # 3. Server-side form validation
    @app.before_request
    def check_forms():
        if request.method != "POST":
            return None

        token = session.get("csrf_token")
        if not token or request.form.get("csrf_token") != token:
            return stop("Your session page expired. Please try again.")

        page = request.endpoint
        args = request.view_args or {}
        form = request.form

        if page in ("add_fee_payment", "add_other_fee_payment"):
            try:
                amount = float(form.get("amount_paid", ""))
            except ValueError:
                amount = 0
            if not math.isfinite(amount) or amount <= 0:
                return stop("Please enter a valid amount.")

        if page in ("attendance", "teacher_attendance"):
            if form.get("attendance_date", "") > date.today().isoformat():
                return stop("Attendance cannot be marked for a future date.")

        if page in ("add_teacher", "edit_teacher", "teachers"):
            required = ("teacher_id", "full_name", "phone",
                        "gender", "joining_date")
            if not all(form.get(name, "").strip() for name in required):
                return stop("Teacher ID, name, phone, gender and joining date are required.", "danger")
            if not re.fullmatch(r"\+?[0-9\- ]{10,15}", form["phone"].strip()):
                return stop("Please enter a valid phone number (10 to 15 digits).", "danger")

        if page == "delete_teacher":
            if count("SELECT COUNT(*) FROM teacher_attendance WHERE teacher_id = ?",
                     args["teacher_id"]):
                return stop("This teacher has attendance records. Mark them as Inactive instead.", "danger")

        if page == "delete_exam_subject":
            if count("SELECT COUNT(*) FROM exam_results WHERE subject_id = ?",
                     args["subject_id"]):
                return stop("This subject cannot be deleted because marks have been entered.")

        if page == "upload_profile_photo":
            photo = request.files.get("profile_photo")
            if photo and photo.filename:
                head = photo.stream.read(12)
                photo.stream.seek(0)
                real = (head.startswith(b"\xff\xd8\xff")
                        or head.startswith(b"\x89PNG")
                        or (head[:4] == b"RIFF" and head[8:12] == b"WEBP"))
                if not real:
                    return stop("The selected file is not a valid image.")
        return None

    # 4. Add the CSRF token to every POST form
    @app.after_request
    def add_csrf_token(response):
        if response.mimetype != "text/html" or response.direct_passthrough:
            return response
        token = session.get("csrf_token")
        if not token:
            token = session["csrf_token"] = secrets.token_hex(16)
        field = f'<input type="hidden" name="csrf_token" value="{token}">'
        html = re.sub(
            r'(<form\b[^>]*?method\s*=\s*["\']post["\'][^>]*>)',
            lambda match: match.group(1) + field,
            response.get_data(as_text=True),
            flags=re.IGNORECASE,
        )
        response.set_data(html)
        return response

    # 5. Settings: change password
    @app.route("/settings", methods=["GET", "POST"])
    def settings():
        if request.method == "POST":
            old = request.form.get("old_password", "")
            new = request.form.get("new_password", "")
            again = request.form.get("confirm_password", "")
            with get_db() as connection:
                user = connection.execute(
                    "SELECT password_hash FROM users WHERE id = ?",
                    (session["user_id"],)).fetchone()
                if not check_password_hash(user["password_hash"], old):
                    flash("The current password is incorrect.", "error")
                elif len(new) < 8:
                    flash("The new password must be at least 8 characters.", "error")
                elif new != again:
                    flash("The new passwords do not match.", "error")
                else:
                    connection.execute(
                        "UPDATE users SET password_hash = ? WHERE id = ?",
                        (generate_password_hash(new), session["user_id"]))
                    flash("Password updated successfully.", "success")
            return redirect(url_for("settings"))
        return render_template("settings.html")

    # 6. Settings: backup download
    @app.route("/settings/backup", methods=["POST"])
    def download_backup():
        folder = BASE_DIR / "backups"
        folder.mkdir(exist_ok=True)
        name = f"SchoolDesk_{datetime.now():%Y-%m-%d_%H-%M-%S}.db"
        source = sqlite3.connect(str(DATABASE_PATH))
        target = sqlite3.connect(str(folder / name))
        source.backup(target)
        target.close()
        source.close()
        return send_file(io.BytesIO((folder / name).read_bytes()),
                         as_attachment=True, download_name=name)