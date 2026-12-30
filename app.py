from flask import (
    Flask, render_template, request, jsonify,
    session, send_file, redirect
)
import io
import mysql.connector
from mysql.connector import IntegrityError
from openpyxl import Workbook
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)

# Change this to your own private secret key
app.secret_key = "CHANGE_THIS_TO_A_PRIVATE_SECRET_KEY"


# DATABASE CONNECTION
import os
from dotenv import load_dotenv

load_dotenv()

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
            SELECT *
            FROM events
            WHERE event_date BETWEEN CURDATE()
            AND DATE_ADD(CURDATE(), INTERVAL 3 DAY)
            AND is_active = TRUE
            AND registration_deadline >= NOW()
            ORDER BY category ASC, event_date ASC
        """)

        events = cursor.fetchall()

        registered_events = []

        if session.get("student_id"):
            cursor.execute("""
                SELECT e.*
                FROM events e
                INNER JOIN registrations r
                    ON e.event_id = r.event_id
                WHERE r.student_id = %s
                ORDER BY e.event_date ASC
            """, (session["student_id"],))

            registered_events = cursor.fetchall()

        return render_template(
            "index.html",
            events=events,
            registered_events=registered_events,
            student_name=session.get("student_name")
        )

    except Exception as error:
        print("Home Page Error:", error)
        return "Unable to load events. Please check database connection.", 500

    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()


# STUDENT REGISTRATION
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

        if not all([name, register_number, department, year, email, password]):
            return jsonify({
                "success": False,
                "message": "Please fill in all required fields."
            }), 400

        hashed_password = generate_password_hash(password)

        connection = get_db_connection()
        cursor = connection.cursor()

        cursor.execute("""
            INSERT INTO students
            (name, register_number, department, year_of_study, email, password)
            VALUES (%s, %s, %s, %s, %s, %s)
        """, (
            name,
            register_number,
            department,
            year,
            email,
            hashed_password
        ))

        connection.commit()

        return jsonify({
            "success": True,
            "message": "Registration Successful! Your account has been created."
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
        register_number = request.form.get("register_number", "").strip()
        password = request.form.get("password", "")

        if not register_number or not password:
            return jsonify({
                "success": False,
                "message": "Please enter Register Number and Password."
            }), 400

        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        cursor.execute("""
            SELECT student_id, name, password
            FROM students
            WHERE register_number = %s
        """, (register_number,))

        student = cursor.fetchone()

        if student and check_password_hash(student["password"], password):
            session.pop("admin_id", None)
            session.pop("admin_username", None)

            session["student_id"] = student["student_id"]
            session["student_name"] = student["name"]

            return jsonify({
                "success": True,
                "message": f"Welcome, {student['name']}! Login Successful."
            })

        return jsonify({
            "success": False,
            "message": "Invalid Register Number or Password!"
        }), 401

    except Exception as error:
        print("Student Login Error:", error)

        return jsonify({
            "success": False,
            "message": "Something went wrong. Please try again."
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
            "message": "Please login before registering for an event."
        }), 401

    connection = None
    cursor = None

    try:
        event_id = request.form.get("event_id", "").strip()

        if not event_id.isdigit():
            return jsonify({
                "success": False,
                "message": "Invalid event."
            }), 400

        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        cursor.execute("""
            SELECT event_id
            FROM events
            WHERE event_id = %s
            AND is_active = TRUE
            AND event_date BETWEEN CURDATE()
            AND DATE_ADD(CURDATE(), INTERVAL 3 DAY)
            AND registration_deadline >= NOW()
        """, (int(event_id),))

        event = cursor.fetchone()

        if not event:
            return jsonify({
                "success": False,
                "message": "Registration deadline has passed or event is unavailable."
            }), 400

        cursor.execute("""
            INSERT INTO registrations (student_id, event_id)
            VALUES (%s, %s)
        """, (session["student_id"], int(event_id)))

        connection.commit()

        return jsonify({
            "success": True,
            "message": "Event Registration Successful!"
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
            "message": "Something went wrong. Please try again."
        }), 500

    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()


# STUDENT LOGOUT
@app.route("/student-logout")
def student_logout():
    session.pop("student_id", None)
    session.pop("student_name", None)

    return redirect("/")


# ADMIN LOGIN
@app.route("/admin-login", methods=["POST"])
def admin_login():

    connection = None
    cursor = None

    try:
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")

        if not username or not password:
            return jsonify({
                "success": False,
                "message": "Enter username and password."
            }), 400

        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        cursor.execute("""
            SELECT admin_id, username, password
            FROM admins
            WHERE username = %s
        """, (username,))

        admin = cursor.fetchone()

        if admin and check_password_hash(admin["password"], password):

            session.pop("student_id", None)
            session.pop("student_name", None)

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
            "message": "Admin login failed. Please try again."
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

        # Select the most frequently stored date for each event title.
        # Show one row per event title and count registrations
        # across all records matching that title and selected date.

        cursor.execute("""
            SELECT
                MIN(e.event_id) AS event_id,
                e.title,
                e.department,
                e.event_date,
                e.venue,
                COUNT(DISTINCT r.registration_id) AS total_students

            FROM events e

            LEFT JOIN registrations r
                ON e.event_id = r.event_id

            WHERE e.event_date = (
                SELECT e2.event_date
                FROM events e2
                WHERE e2.title = e.title

                GROUP BY e2.event_date

                ORDER BY
                    COUNT(*) DESC,
                    e2.event_date DESC

                LIMIT 1
            )

            GROUP BY
                e.title,
                e.department,
                e.event_date,
                e.venue

            ORDER BY MIN(e.event_id)
        """)

        events = cursor.fetchall()

        return render_template(
            "admin_dashboard.html",
            events=events,
            admin_username=session.get("admin_username")
        )

    except Exception as error:
        print("Admin Dashboard Error:", error)
        return "Unable to load Admin Dashboard.", 500

    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()


# ADMIN LOGOUT
@app.route("/admin-logout")
def admin_logout():

    session.pop("admin_id", None)
    session.pop("admin_username", None)

    return redirect("/")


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

        # Get selected event title and date
        cursor.execute("""
            SELECT title, event_date
            FROM events
            WHERE event_id = %s
        """, (event_id,))

        event = cursor.fetchone()

        if not event:
            return "Event not found.", 404

        # Get registrations from all records
        # having the same event title and selected date
        cursor.execute("""
            SELECT
                s.name,
                s.register_number,
                s.department,
                s.year_of_study,
                s.email,
                r.registered_at

            FROM registrations r

            INNER JOIN students s
                ON r.student_id = s.student_id

            INNER JOIN events e
                ON r.event_id = e.event_id

            WHERE e.title = %s
            AND e.event_date = %s

            ORDER BY r.registered_at ASC
        """, (
            event["title"],
            event["event_date"]
        ))

        students = cursor.fetchall()

        # Create Excel workbook
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "Student Registrations"

        # Excel headings
        sheet.append([
            "Student Name",
            "Register Number",
            "Department",
            "Year of Study",
            "Email",
            "Registration Date"
        ])

        # Add registered student details
        for student in students:
            sheet.append([
                student["name"],
                student["register_number"],
                student["department"],
                student["year_of_study"],
                student["email"],
                str(student["registered_at"])
            ])

        # Adjust Excel column widths
        for column in sheet.columns:

            max_length = max(
                len(str(cell.value or ""))
                for cell in column
            )

            sheet.column_dimensions[
                column[0].column_letter
            ].width = max_length + 4

        # Prepare Excel file
        output = io.BytesIO()

        workbook.save(output)
        output.seek(0)

        filename = f"Event_{event_id}_Registrations.xlsx"

        return send_file(
            output,
            as_attachment=True,
            download_name=filename,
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


# RUN APPLICATION
if __name__ == "__main__":
    app.run(debug=True)