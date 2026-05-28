import sys
import os
import uuid

sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from flask import Flask, render_template, request, redirect, url_for, flash, session
from dotenv import load_dotenv
from werkzeug.security import generate_password_hash, check_password_hash
from supabase import create_client, Client
from werkzeug.utils import secure_filename

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "supersecret")
app.config["UPLOAD_FOLDER"] = "static/uploads"

SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_KEY = os.getenv("SUPABASE_KEY")

if not SUPABASE_URL or not SUPABASE_KEY:
    raise ValueError("SUPABASE_URL or SUPABASE_KEY is missing in .env file")

supabase: Client = create_client(SUPABASE_URL, SUPABASE_KEY)

os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)

ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "gif", "webp"}

def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS

def save_local_image(file, upload_folder):
    ext = file.filename.rsplit(".", 1)[1].lower()
    filename = f"{uuid.uuid4().hex}.{ext}"
    safe_name = secure_filename(filename)
    path = os.path.join(upload_folder, safe_name)
    file.save(path)
    return f"/static/uploads/{safe_name}"

def current_user():
    return session.get("user")

def login_required():
    return "user" in session

def admin_required():
    return login_required() and session.get("user", {}).get("role") == "admin"

@app.route("/")
def landing():
    return render_template("landing.html")

@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        if not name or not email or not password:
            flash("All fields are required.", "error")
            return redirect(url_for("register"))

        existing = supabase.table("users").select("id").eq("email", email).execute()
        if existing.data:
            flash("Email already registered.", "error")
            return redirect(url_for("register"))

        hashed_password = generate_password_hash(password)

        supabase.table("users").insert({
            "name": name,
            "email": email,
            "password": hashed_password,
            "role": "student",
            "status": "pending"
        }).execute()

        flash("Registration successful. Wait for admin approval.", "success")
        return redirect(url_for("login"))

    return render_template("register.html")

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        if not email or not password:
            flash("Email and password are required.", "error")
            return redirect(url_for("login"))

        result = supabase.table("users").select("*").eq("email", email).execute()

        if not result.data:
            flash("Invalid email or password.", "error")
            return redirect(url_for("login"))

        user = result.data[0]

        if not check_password_hash(user["password"], password):
            flash("Invalid email or password.", "error")
            return redirect(url_for("login"))

        if user["role"] == "student" and user["status"] != "approved":
            flash("Your account is pending admin approval.", "warning")
            return redirect(url_for("login"))

        session["user"] = {
            "id": user["id"],
            "name": user["name"],
            "email": user["email"],
            "role": user["role"]
        }

        if user["role"] == "admin":
            return redirect(url_for("admin_home"))
        return redirect(url_for("student_home"))

    return render_template("login.html")

@app.route("/logout")
def logout():
    session.clear()
    flash("Logged out successfully.", "success")
    return redirect(url_for("landing"))

@app.route("/student/home")
def student_home():
    if not login_required() or current_user().get("role") != "student":
        return redirect(url_for("login"))

    search = request.args.get("search", "").strip()

    query = supabase.table("notices").select("*")

    if search:
        query = query.ilike("title", f"%{search}%")

    notices = query.order("is_important", desc=True).order("created_at", desc=True).execute().data

    return render_template(
        "student_home.html",
        notices=notices,
        user=current_user(),
        search=search
    )

@app.route("/admin/home")
def admin_home():
    if not admin_required():
        return redirect(url_for("login"))

    notices = supabase.table("notices").select("*").order("is_important", desc=True).order("created_at", desc=True).execute().data
    pending_students = (
        supabase.table("users")
        .select("*")
        .eq("role", "student")
        .eq("status", "pending")
        .execute()
        .data
    )

    return render_template(
        "admin_home.html",
        notices=notices,
        pending_students=pending_students,
        user=current_user()
    )

@app.route("/admin/students")
def admin_students():
    if not admin_required():
        return redirect(url_for("login"))

    pending_students = (
        supabase.table("users")
        .select("*")
        .eq("role", "student")
        .eq("status", "pending")
        .execute()
        .data
    )

    approved_students = (
        supabase.table("users")
        .select("*")
        .eq("role", "student")
        .eq("status", "approved")
        .execute()
        .data
    )

    return render_template(
        "admin_students.html",
        pending_students=pending_students,
        approved_students=approved_students,
        user=current_user()
    )

@app.route("/admin/approve/<user_id>")
def approve_student(user_id):
    if not admin_required():
        return redirect(url_for("login"))

    supabase.table("users").update({"status": "approved"}).eq("id", user_id).execute()
    flash("Student approved successfully.", "success")
    return redirect(url_for("admin_students"))

@app.route("/admin/reject/<user_id>")
def reject_student(user_id):
    if not admin_required():
        return redirect(url_for("login"))

    supabase.table("users").delete().eq("id", user_id).execute()
    flash("Student request rejected.", "error")
    return redirect(url_for("admin_students"))

@app.route("/admin/create-notice", methods=["GET", "POST"])
def create_notice():
    if not admin_required():
        return redirect(url_for("login"))

    if request.method == "POST":
        title = request.form.get("title", "").strip()
        subject = request.form.get("subject", "").strip()
        description = request.form.get("description", "").strip()
        image = request.files.get("image")
        importance = request.form.get("importance", "normal")
        image_url = ""

        if not title or not description:
            flash("Title and description are required.", "error")
            return redirect(url_for("create_notice"))

        is_important = True if importance == "important" else False

        if image and image.filename:
            if allowed_file(image.filename):
                image_url = save_local_image(image, app.config["UPLOAD_FOLDER"])
            else:
                flash("Invalid image format.", "error")
                return redirect(url_for("create_notice"))

        supabase.table("notices").insert({
            "title": title,
            "subject": subject,
            "description": description,
            "image_url": image_url,
            "created_by": current_user().get("name"),
            "is_important": is_important
        }).execute()

        flash("Notice uploaded successfully.", "success")
        return redirect(url_for("admin_home"))

    return render_template("create_notice.html", user=current_user())

@app.route("/notice/<notice_id>")
def view_notice(notice_id):
    if not login_required():
        return redirect(url_for("login"))

    result = supabase.table("notices").select("*").eq("id", notice_id).execute()

    if not result.data:
        flash("Notice not found.", "error")
        return redirect(url_for("admin_home"))

    return render_template("view_notice.html", notice=result.data[0], user=current_user())

@app.route("/admin/delete-notice/<notice_id>", methods=["POST"])
def delete_notice(notice_id):
    if not admin_required():
        return redirect(url_for("login"))

    supabase.table("notices").delete().eq("id", notice_id).execute()
    flash("Notice deleted successfully.", "success")
    return redirect(url_for("admin_home"))

@app.route("/settings")
def settings():
    if not login_required():
        return redirect(url_for("login"))

    return render_template("settings.html", user=current_user())

if __name__ == "__main__":
    app.run(debug=True)