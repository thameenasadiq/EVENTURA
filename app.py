from flask import (
    Flask, render_template, request, jsonify,
    session, send_file, redirect
)
import io
import os
import mysql.connector

from datetime import datetime, timedelta
from dotenv import load_dotenv
from mysql.connector import IntegrityError
from openpyxl import Workbook
from werkzeug.security import check_password_hash, generate_password_hash

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv(
    "SECRET_KEY",
    "CHANGE_THIS_TO_A_PRIVATE_SECRET_KEY"
)


# DATABASE CONNECTION
def get_db_connection():
    return mysql.connector.connect(
        host=os.getenv("DB_HOST", "localhost"),
        user=os.getenv("DB_USER", "root"),
        password=os.getenv("DB_PASSWORD"),
        database=os.getenv("DB_NAME", "eventura")
    )


# HOME PAGE
@app.route("/")
def home():

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        cursor.execute("""
            SELECT e.*,
                CASE
                    WHEN e.registration_deadline IS NOT NULL
                     AND e.registration_deadline_time IS NOT NULL
                     AND TIMESTAMP(
                         e.registration_deadline,
                         e.registration_deadline_time
                     ) >= NOW()
                    THEN 1
                    ELSE 0
                END AS registration_open
            FROM events e
            WHERE e.event_date BETWEEN CURDATE()
                AND DATE_ADD(CURDATE(), INTERVAL 3 DAY)
              AND e.is_active = TRUE
              AND NOT EXISTS (
                  SELECT 1
                  FROM events old_event
                  WHERE old_event.event_id < e.event_id
                    AND LOWER(TRIM(old_event.title)) =
                        LOWER(TRIM(e.title))
                    AND LOWER(TRIM(old_event.department)) =
                        LOWER(TRIM(e.department))
                    AND LOWER(TRIM(COALESCE(old_event.category, ''))) =
                        LOWER(TRIM(COALESCE(e.category, '')))
                    AND old_event.event_date = e.event_date
                    AND LOWER(TRIM(COALESCE(old_event.venue, ''))) =
                        LOWER(TRIM(COALESCE(e.venue, '')))
              )
            ORDER BY e.category, e.event_date
        """)

        events = cursor.fetchall()

        registered_event_ids = []

        if session.get("student_id"):
            cursor.execute("""
                SELECT event_id
                FROM registrations
                WHERE student_id = %s
            """, (session["student_id"],))

            registered_event_ids = [
                row["event_id"] for row in cursor.fetchall()
            ]

        return render_template(
            "index.html",
            events=events,
            registered_event_ids=registered_event_ids,
            student_name=session.get("student_name")
        )

    except Exception as error:
        print("Home Page Error:", error)
        return "Unable to load events. Check VS Code Terminal.", 500

    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()


# STUDENT DASHBOARD
@app.route("/student-dashboard")
def student_dashboard():

    if "student_id" not in session:
        return redirect("/")

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        cursor.execute("""
            SELECT
                e.event_id,
                e.title,
                e.department,
                e.category,
                e.event_date,
                e.event_time,
                e.venue,
                e.registration_deadline,
                e.registration_deadline_time,
                r.registered_at
            FROM registrations r
            INNER JOIN events e ON r.event_id = e.event_id
            WHERE r.student_id = %s
              AND e.event_date >= CURDATE()
              AND NOT EXISTS (
                  SELECT 1
                  FROM registrations r2
                  INNER JOIN events e2 ON r2.event_id = e2.event_id
                  WHERE r2.student_id = r.student_id
                    AND e2.event_id < e.event_id
                    AND LOWER(TRIM(e2.title)) =
                        LOWER(TRIM(e.title))
                    AND LOWER(TRIM(e2.department)) =
                        LOWER(TRIM(e.department))
                    AND LOWER(TRIM(COALESCE(e2.category, ''))) =
                        LOWER(TRIM(COALESCE(e.category, '')))
                    AND e2.event_date = e.event_date
                    AND LOWER(TRIM(COALESCE(e2.venue, ''))) =
                        LOWER(TRIM(COALESCE(e.venue, '')))
              )
            ORDER BY e.event_date
        """, (session["student_id"],))

        registered_events = cursor.fetchall()

        cursor.execute("""
            SELECT name, register_number, department,
                   year_of_study, email
            FROM students
            WHERE student_id = %s
        """, (session["student_id"],))

        student_details = cursor.fetchone()

        return render_template(
            "student_dashboard.html",
            registered_events=registered_events,
            student_name=session.get("student_name"),
            student_details=student_details
        )

    except Exception as error:
        print("Student Dashboard Error:", error)
        return "Unable to load Student Dashboard.", 500

    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()


# STUDENT ACCOUNT CREATION
@app.route("/student-register", methods=["POST"])
def student_register():

    connection = None
    cursor = None

    try:
        name = request.form.get("student_name", "").strip()
        register_number = request.form.get("register_number", "").strip()
        department = request.form.get("department", "").strip()
        year = request.form.get("year", "").strip()
        email = request.form.get("email", "").strip()
        password = request.form.get("password", "")

        if not all([
            name, register_number, department,
            year, email, password
        ]):
            return jsonify({
                "success": False,
                "message": "Please fill in all required fields."
            }), 400

        if len(password) < 8:
            return jsonify({
                "success": False,
                "message": "Password must contain at least 8 characters."
            }), 400

        connection = get_db_connection()
        cursor = connection.cursor()

        cursor.execute("""
            INSERT INTO students
            (name, register_number, department,
             year_of_study, email, password)
            VALUES (%s, %s, %s, %s, %s, %s)
        """, (
            name,
            register_number,
            department,
            year,
            email,
            generate_password_hash(password)
        ))

        connection.commit()

        return jsonify({
            "success": True,
            "message": "Account created successfully! You can now login."
        })

    except IntegrityError:
        if connection:
            connection.rollback()

        return jsonify({
            "success": False,
            "message": "Register Number or Email already exists!"
        }), 409

    except Exception as error:
        print("Student Registration Error:", error)

        if connection:
            connection.rollback()

        return jsonify({
            "success": False,
            "message": "Something went wrong. Please try again."
        }), 500

    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()


# STUDENT LOGIN
@app.route("/student-login", methods=["POST"])
def student_login():

    connection = None
    cursor = None

    try:
        name = request.form.get("student_name", "").strip()
        register_number = request.form.get("register_number", "").strip()
        password = request.form.get("password", "")

        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        cursor.execute("""
            SELECT student_id, name, password
            FROM students
            WHERE name = %s AND register_number = %s
        """, (name, register_number))

        student = cursor.fetchone()

        if student and check_password_hash(
            student["password"], password
        ):
            session.clear()
            session["student_id"] = student["student_id"]
            session["student_name"] = student["name"]

            return jsonify({
                "success": True,
                "message": "Student Login Successful!",
                "redirect": "/"
            })

        return jsonify({
            "success": False,
            "message": "Invalid Student Name, Register Number or Password!"
        }), 401

    except Exception as error:
        print("Student Login Error:", error)

        return jsonify({
            "success": False,
            "message": "Student login failed."
        }), 500

    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()

# EVENT REGISTRATION
@app.route("/register-event", methods=["POST"])
def register_event():

    if "student_id" not in session:
        return jsonify({
            "success": False,
            "message": "Please login before registering."
        }), 401

    connection = None
    cursor = None

    try:
        event_id = request.form.get("event_id", "").strip()
        entered_name = request.form.get("student_name", "").strip()
        entered_register_number = request.form.get(
            "register_number", ""
        ).strip()
        entered_email = request.form.get("email", "").strip()

        return_url = request.form.get("return_url", "/")

        # Allow only local website paths.
        if not return_url.startswith("/") or return_url.startswith("//"):
            return_url = "/"

        if not event_id.isdigit():
            return jsonify({
                "success": False,
                "message": "Invalid event."
            }), 400

        if not all([
            entered_name,
            entered_register_number,
            entered_email
        ]):
            return jsonify({
                "success": False,
                "message": "Please fill in all required details."
            }), 400

        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        # Verify student details with logged-in account.
        cursor.execute("""
            SELECT student_id
            FROM students
            WHERE student_id = %s
              AND LOWER(TRIM(name)) = LOWER(TRIM(%s))
              AND LOWER(TRIM(register_number)) =
                  LOWER(TRIM(%s))
              AND LOWER(TRIM(email)) = LOWER(TRIM(%s))
        """, (
            session["student_id"],
            entered_name,
            entered_register_number,
            entered_email
        ))

        student = cursor.fetchone()

        if not student:
            return jsonify({
                "success": False,
                "message": "Your details do not match your student account."
            }), 400

        # Check event availability and deadline.
        cursor.execute("""
            SELECT event_id, title, department, category,
                   event_date, venue
            FROM events
            WHERE event_id = %s
              AND is_active = TRUE
              AND event_date BETWEEN CURDATE()
                  AND DATE_ADD(CURDATE(), INTERVAL 3 DAY)
              AND registration_deadline IS NOT NULL
              AND registration_deadline_time IS NOT NULL
              AND TIMESTAMP(
                  registration_deadline,
                  registration_deadline_time
              ) >= NOW()
        """, (int(event_id),))

        event = cursor.fetchone()

        if not event:
            return jsonify({
                "success": False,
                "message": "Registration is closed or event is unavailable."
            }), 400

        # Prevent duplicate registration for matching event entries.
        cursor.execute("""
            SELECT r.registration_id
            FROM registrations r
            INNER JOIN events registered_event
                ON r.event_id = registered_event.event_id
            WHERE r.student_id = %s
              AND LOWER(TRIM(registered_event.title)) =
                  LOWER(TRIM(%s))
              AND LOWER(TRIM(registered_event.department)) =
                  LOWER(TRIM(%s))
              AND LOWER(TRIM(COALESCE(registered_event.category, ''))) =
                  LOWER(TRIM(COALESCE(%s, '')))
              AND registered_event.event_date = %s
              AND LOWER(TRIM(COALESCE(registered_event.venue, ''))) =
                  LOWER(TRIM(COALESCE(%s, '')))
            LIMIT 1
        """, (
            session["student_id"],
            event["title"],
            event["department"],
            event["category"],
            event["event_date"],
            event["venue"]
        ))

        if cursor.fetchone():
            return jsonify({
                "success": False,
                "message": "You have already registered for this event!"
            }), 409

        # Save registration.
        cursor.execute("""
            INSERT INTO registrations (student_id, event_id)
            VALUES (%s, %s)
        """, (
            session["student_id"],
            int(event_id)
        ))

        connection.commit()

        return jsonify({
            "success": True,
            "message": "Registration Successful!",
            "redirect": return_url
        })

    except IntegrityError:
        if connection:
            connection.rollback()

        return jsonify({
            "success": False,
            "message": "You have already registered for this event!"
        }), 409

    except Exception as error:
        print("Event Registration Error:", error)

        if connection:
            connection.rollback()

        return jsonify({
            "success": False,
            "message": "Event registration failed."
        }), 500

    finally:
        if cursor:
            cursor.close()

        if connection and connection.is_connected():
            connection.close()
           
          
      

# STUDENT LOGOUT
@app.route("/student-logout")
def student_logout():
    session.clear()
    return redirect("/")


# ADMIN LOGIN
@app.route("/admin-login", methods=["POST"])
def admin_login():

    connection = None
    cursor = None

    try:
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")

        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        cursor.execute("""
            SELECT admin_id, username, password
            FROM admins
            WHERE username = %s
        """, (username,))

        admin = cursor.fetchone()

        if admin and check_password_hash(
            admin["password"], password
        ):
            session.clear()
            session["admin_id"] = admin["admin_id"]
            session["admin_username"] = admin["username"]

            return jsonify({
                "success": True,
                "message": "Admin Login Successful!",
                "redirect": "/admin-dashboard"
            })

        return jsonify({
            "success": False,
            "message": "Invalid Admin Username or Password."
        }), 401

    except Exception as error:
        print("Admin Login Error:", error)

        return jsonify({
            "success": False,
            "message": "Admin login failed."
        }), 500

    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()


# ADMIN DASHBOARD
@app.route("/admin-dashboard")
def admin_dashboard():

    if "admin_id" not in session:
        return redirect("/")

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        cursor.execute("""
            SELECT
                e.*,
                (
                    SELECT COUNT(DISTINCT r.student_id)
                    FROM registrations r
                    INNER JOIN events re
                        ON r.event_id = re.event_id
                    WHERE
                        LOWER(TRIM(re.title)) =
                            LOWER(TRIM(e.title))
                        AND LOWER(TRIM(re.department)) =
                            LOWER(TRIM(e.department))
                        AND LOWER(TRIM(COALESCE(re.category, ''))) =
                            LOWER(TRIM(COALESCE(e.category, '')))
                        AND re.event_date = e.event_date
                        AND LOWER(TRIM(COALESCE(re.venue, ''))) =
                            LOWER(TRIM(COALESCE(e.venue, '')))
                ) AS total_students
            FROM events e
            WHERE e.event_id = (
                SELECT MIN(e2.event_id)
                FROM events e2
                WHERE
                    LOWER(TRIM(e2.title)) =
                        LOWER(TRIM(e.title))
                    AND LOWER(TRIM(e2.department)) =
                        LOWER(TRIM(e.department))
                    AND LOWER(TRIM(COALESCE(e2.category, ''))) =
                        LOWER(TRIM(COALESCE(e.category, '')))
                    AND e2.event_date = e.event_date
                    AND LOWER(TRIM(COALESCE(e2.venue, ''))) =
                        LOWER(TRIM(COALESCE(e.venue, '')))
            )
            ORDER BY e.event_date DESC
        """)

        events = cursor.fetchall()

        for event in events:

            cursor.execute("""
                SELECT
                    s.student_id,
                    s.name,
                    s.register_number,
                    s.department,
                    s.year_of_study,
                    s.email,
                    student_reg.registered_at
                FROM (
                    SELECT
                        r.student_id,
                        MIN(r.registered_at) AS registered_at
                    FROM registrations r
                    INNER JOIN events re
                        ON r.event_id = re.event_id
                    WHERE
                        LOWER(TRIM(re.title)) =
                            LOWER(TRIM(%s))
                        AND LOWER(TRIM(re.department)) =
                            LOWER(TRIM(%s))
                        AND LOWER(TRIM(COALESCE(re.category, ''))) =
                            LOWER(TRIM(COALESCE(%s, '')))
                        AND re.event_date = %s
                        AND LOWER(TRIM(COALESCE(re.venue, ''))) =
                            LOWER(TRIM(COALESCE(%s, '')))
                    GROUP BY r.student_id
                ) AS student_reg
                INNER JOIN students s
                    ON s.student_id = student_reg.student_id
                ORDER BY student_reg.registered_at
            """, (
                event["title"],
                event["department"],
                event["category"],
                event["event_date"],
                event["venue"]
            ))

            event["students"] = cursor.fetchall()

        return render_template(
            "admin_dashboard.html",
            events=events,
            admin_username=session.get("admin_username")
        )

    except Exception as error:
        print("Admin Dashboard Error:", error)
        return "Unable to load Admin Dashboard. Check VS Code Terminal.", 500

    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()


# ADMIN ADD EVENT
@app.route("/admin/add-event", methods=["POST"])
def admin_add_event():

    if "admin_id" not in session:
        return redirect("/")

    connection = None
    cursor = None

    try:
        title = request.form.get("title", "").strip()
        department = request.form.get("department", "").strip()
        description = request.form.get("description", "").strip()
        category = request.form.get("category", "").strip()
        venue = request.form.get("venue", "").strip()
        event_date = request.form.get("event_date", "").strip()
        event_time = request.form.get("event_time", "").strip()
        registration_deadline_time = request.form.get(
            "registration_deadline_time", ""
        ).strip()

        if not all([
            title,
            department,
            description,
            category,
            venue,
            event_date,
            event_time,
            registration_deadline_time
        ]):
            return "Please fill in all required event details.", 400

        event_date_value = datetime.strptime(
            event_date, "%Y-%m-%d"
        ).date()

        registration_deadline = (
            event_date_value - timedelta(days=2)
        )

        connection = get_db_connection()
        cursor = connection.cursor()

        cursor.execute("""
            INSERT INTO events
            (
                title,
                department,
                description,
                category,
                event_date,
                event_time,
                registration_deadline,
                registration_deadline_time,
                venue,
                is_active
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, TRUE)
        """, (
            title,
            department,
            description,
            category,
            event_date,
            event_time,
            registration_deadline,
            registration_deadline_time,
            venue
        ))

        connection.commit()
        return redirect("/admin-dashboard")

    except Exception as error:
        print("Add Event Error:", error)

        if connection:
            connection.rollback()

        return "Unable to add event. Check the VS Code Terminal.", 500

    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()


# ADMIN LOGOUT
@app.route("/admin-logout")
def admin_logout():
    session.clear()
    return redirect("/?logged_out=1")


# ADMIN EVENT-WISE EXCEL DOWNLOAD
@app.route("/admin/download-excel/<int:event_id>")
def admin_download_excel(event_id):

    if "admin_id" not in session:
        return redirect("/")

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        cursor.execute("""
            SELECT *
            FROM events
            WHERE event_id = %s
        """, (event_id,))

        event = cursor.fetchone()

        if not event:
            return "Event not found.", 404

        cursor.execute("""
            SELECT
                s.student_id,
                s.name,
                s.register_number,
                s.department,
                s.year_of_study,
                s.email,
                student_reg.registered_at
            FROM (
                SELECT
                    r.student_id,
                    MIN(r.registered_at) AS registered_at
                FROM registrations r
                INNER JOIN events re
                    ON r.event_id = re.event_id
                WHERE
                    LOWER(TRIM(re.title)) =
                        LOWER(TRIM(%s))
                    AND LOWER(TRIM(re.department)) =
                        LOWER(TRIM(%s))
                    AND LOWER(TRIM(COALESCE(re.category, ''))) =
                        LOWER(TRIM(COALESCE(%s, '')))
                    AND re.event_date = %s
                    AND LOWER(TRIM(COALESCE(re.venue, ''))) =
                        LOWER(TRIM(COALESCE(%s, '')))
                GROUP BY r.student_id
            ) AS student_reg
            INNER JOIN students s
                ON s.student_id = student_reg.student_id
            ORDER BY student_reg.registered_at
        """, (
            event["title"],
            event["department"],
            event["category"],
            event["event_date"],
            event["venue"]
        ))

        students = cursor.fetchall()

        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "Student Registrations"

        sheet.append([
            "Student ID",
            "Student Name",
            "Register Number",
            "Department",
            "Year of Study",
            "Email",
            "Registration Date"
        ])

        for student in students:
            sheet.append([
                student["student_id"],
                student["name"],
                student["register_number"],
                student["department"],
                student["year_of_study"],
                student["email"],
                str(student["registered_at"])
            ])

        for column in sheet.columns:
            max_length = max(
                len(str(cell.value or ""))
                for cell in column
            )
            sheet.column_dimensions[
                column[0].column_letter
            ].width = max_length + 4

        output = io.BytesIO()
        workbook.save(output)
        output.seek(0)

        return send_file(
            output,
            as_attachment=True,
            download_name=f"Event_{event_id}_Registrations.xlsx",
            mimetype=(
                "application/vnd.openxmlformats-officedocument."
                "spreadsheetml.sheet"
            )
        )

    except Exception as error:
        print("Excel Download Error:", error)
        return "Unable to download Excel file.", 500

    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()
# CREATE OR UPDATE ADMIN PASSWORD
@app.route("/setup-admin", methods=["POST"])
def setup_admin():

    connection = None
    cursor = None

    try:
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")

        if not username or not password:
            return jsonify({
                "success": False,
                "message": "Username and password are required."
            }), 400

        if len(password) < 8:
            return jsonify({
                "success": False,
                "message": "Password must contain at least 8 characters."
            }), 400

        connection = get_db_connection()
        cursor = connection.cursor()

        password_hash = generate_password_hash(password)

        cursor.execute("""
            UPDATE admins
            SET password = %s
            WHERE username = %s
        """, (password_hash, username))

        if cursor.rowcount == 0:
            return jsonify({
                "success": False,
                "message": "Admin username not found."
            }), 404

        connection.commit()

        return jsonify({
            "success": True,
            "message": "Admin password updated successfully."
        })

    except Exception as error:
        print("Admin Setup Error:", error)

        if connection:
            connection.rollback()

        return jsonify({
            "success": False,
            "message": "Unable to update admin password."
        }), 500

    finally:
        if cursor:
            cursor.close()

        if connection and connection.is_connected():
            connection.close()

if __name__ == "__main__":
    app.run(debug=True)