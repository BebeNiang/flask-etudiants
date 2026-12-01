import os
from flask import Flask, render_template, request, redirect, url_for, session
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "dev-secret-change-me")

# Chemin absolu fiable sous Windows et Linux
BASE_DIR = os.path.abspath(os.path.dirname(__file__))
db_path = os.path.join(BASE_DIR, "etudiants.db")
app.config["SQLALCHEMY_DATABASE_URI"] = os.environ.get("DATABASE_URL", f"sqlite:///{db_path}")
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

db = SQLAlchemy(app)


class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False, default="student")
    grades = db.relationship("Grade", backref="student", cascade="all, delete-orphan", lazy=True)

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)


class Grade(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    module = db.Column(db.String(120), nullable=False)
    note = db.Column(db.Float, nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)


def init_db():
    db.create_all()
    if not User.query.filter_by(email="admin@univ.mr").first():
        admin = User(name="Admin", email="admin@univ.mr", role="admin")
        admin.set_password("123")
        db.session.add(admin)

    if not User.query.filter_by(email="etudiant1@univ.mr").first():
        student = User(name="Amina", email="etudiant1@univ.mr", role="student")
        student.set_password("123")
        db.session.add(student)
        db.session.flush()
        db.session.add_all([
            Grade(module="Réseaux", note=15.5, user_id=student.id),
            Grade(module="Linux & Système", note=14.0, user_id=student.id),
        ])

    db.session.commit()


with app.app_context():
    init_db()


def is_admin():
    return session.get("role") == "admin"


def is_student():
    return session.get("role") == "student"


@app.route("/", methods=["GET", "POST"])
@app.route("/login", methods=["GET", "POST"])
def login():
    error = None
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        user = User.query.filter_by(email=email).first()
        if user and user.check_password(password):
            session["user_id"] = user.id
            session["email"] = user.email
            session["role"] = user.role
            session["name"] = user.name

            if user.role == "admin":
                return redirect(url_for("admin_dashboard"))
            return redirect(url_for("student_dashboard"))

        error = "Identifiants invalides."

    return render_template("login.html", error=error)


@app.route("/admin")
def admin_dashboard():
    if not is_admin():
        return redirect(url_for("login"))

    edit_id = request.args.get("edit_id", type=int)
    student_to_edit = None
    if edit_id:
        candidate = User.query.filter_by(id=edit_id, role="student").first()
        if candidate:
            student_to_edit = {"id": candidate.id, "email": candidate.email, "name": candidate.name}

    student_rows = User.query.filter_by(role="student").order_by(User.id.asc()).all()
    students = []
    for s in student_rows:
        notes = [{"id": g.id, "module": g.module, "note": g.note} for g in s.grades]
        moyenne = round(sum(n["note"] for n in notes) / len(notes), 2) if notes else None
        students.append({
            "id": s.id,
            "email": s.email,
            "name": s.name,
            "notes": notes,
            "moyenne": moyenne,
        })

    return render_template(
        "admin_dashboard.html",
        name=session.get("name"),
        students=students,
        student_to_edit=student_to_edit,
        message=request.args.get("msg"),
    )


# CREATE étudiant
@app.route("/admin/students/add", methods=["POST"])
def add_student():
    if not is_admin():
        return redirect(url_for("login"))

    name = request.form.get("name", "").strip()
    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "").strip()

    if not name or not email or not password:
        return redirect(url_for("admin_dashboard", msg="Tous les champs sont obligatoires."))

    if User.query.filter_by(email=email).first():
        return redirect(url_for("admin_dashboard", msg="Cet email existe déjà."))

    student = User(name=name, email=email, role="student")
    student.set_password(password)
    db.session.add(student)
    db.session.commit()
    return redirect(url_for("admin_dashboard", msg="Étudiant ajouté en base."))


# UPDATE étudiant
@app.route("/admin/students/update", methods=["POST"])
def update_student():
    if not is_admin():
        return redirect(url_for("login"))

    student_id = request.form.get("student_id", type=int)
    name = request.form.get("name", "").strip()
    password = request.form.get("password", "").strip()

    student = User.query.filter_by(id=student_id, role="student").first()
    if not student or not name:
        return redirect(url_for("admin_dashboard", msg="Modification impossible."))

    student.name = name
    if password:
        student.set_password(password)
    db.session.commit()
    return redirect(url_for("admin_dashboard", msg="Étudiant modifié."))


# DELETE étudiant
@app.route("/admin/students/delete/<int:student_id>", methods=["POST"])
def delete_student(student_id):
    if not is_admin():
        return redirect(url_for("login"))

    student = User.query.filter_by(id=student_id, role="student").first()
    if not student:
        return redirect(url_for("admin_dashboard", msg="Étudiant introuvable."))

    db.session.delete(student)
    db.session.commit()
    return redirect(url_for("admin_dashboard", msg="Étudiant supprimé."))


# Ajouter une note
@app.route("/admin/grades/add", methods=["POST"])
def add_grade():
    if not is_admin():
        return redirect(url_for("login"))

    student_id = request.form.get("student_id", type=int)
    module = request.form.get("module", "").strip()
    note_raw = request.form.get("note", "").strip().replace(",", ".")

    student = User.query.filter_by(id=student_id, role="student").first()
    if not student or not module:
        return redirect(url_for("admin_dashboard", msg="Données de note invalides."))

    try:
        note = float(note_raw)
        if note < 0 or note > 20:
            raise ValueError()
    except ValueError:
        return redirect(url_for("admin_dashboard", msg="La note doit être entre 0 et 20."))

    db.session.add(Grade(module=module, note=note, user_id=student.id))
    db.session.commit()
    return redirect(url_for("admin_dashboard", msg="Note ajoutée."))


# Supprimer une note
@app.route("/admin/grades/delete/<int:grade_id>", methods=["POST"])
def delete_grade(grade_id):
    if not is_admin():
        return redirect(url_for("login"))

    grade = Grade.query.get(grade_id)
    if not grade:
        return redirect(url_for("admin_dashboard", msg="Note introuvable."))

    db.session.delete(grade)
    db.session.commit()
    return redirect(url_for("admin_dashboard", msg="Note supprimée."))


@app.route("/student")
def student_dashboard():
    if not is_student():
        return redirect(url_for("login"))

    user = User.query.filter_by(id=session.get("user_id")).first()
    if not user:
        return redirect(url_for("logout"))

    notes = [{"module": g.module, "note": g.note} for g in user.grades]
    moyenne = round(sum(n["note"] for n in notes) / len(notes), 2) if notes else None
    return render_template(
        "student_dashboard.html",
        name=user.name,
        notes=notes,
        moyenne=moyenne,
    )


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


if __name__ == "__main__":
    app.run(debug=True)