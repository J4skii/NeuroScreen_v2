
import os
from datetime import datetime
from flask import Flask, render_template, request, redirect, url_for, session, send_file, abort
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash
import csv
import io

def fix_database_url(url: str) -> str:
    # Render/Heroku style postgres:// -> postgresql://
    if url and url.startswith("postgres://"):
        return url.replace("postgres://", "postgresql://", 1)
    return url

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "dev")

db_url = fix_database_url(os.getenv("DATABASE_URL", "sqlite:///app.db"))
app.config["SQLALCHEMY_DATABASE_URI"] = db_url
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
db = SQLAlchemy(app)

# ---------------- Models ----------------
class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), default="student")  # student | advisor
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class Result(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    test_type = db.Column(db.String(50), nullable=False)
    score = db.Column(db.Integer, nullable=False)
    total = db.Column(db.Integer, nullable=False, default=5)
    flag = db.Column(db.Boolean, default=False)
    message = db.Column(db.String(255))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    user = db.relationship("User", backref=db.backref("results", lazy=True))

with app.app_context():
    db.create_all()

# --------------- Helpers ---------------
def current_user():
    if "user_id" in session:
        return User.query.get(session["user_id"])
    return None

def login_required(f):
    from functools import wraps
    @wraps(f)
    def wrapper(*args, **kwargs):
        if not current_user():
            return redirect(url_for("login", next=request.path))
        return f(*args, **kwargs)
    return wrapper

def role_required(role):
    def decorator(f):
        from functools import wraps
        @wraps(f)
        def wrapper(*args, **kwargs):
            u = current_user()
            if not u or u.role != role:
                return abort(403)
            return f(*args, **kwargs)
        return wrapper
    return decorator

# ----------- Scoring Logic ------------
def evaluate_dyslexia(answers):
    # 5 Qs
    correct = ['b', 'b', 'a', 'a', 'b']
    score = sum(1 for a, c in zip(answers, correct) if a == c)
    total = len(correct)
    flag = score < 3
    msg = "Possible signs of dyslexia" if flag else "No major signs detected."
    return {"type": "Dyslexia", "score": score, "total": total, "flag": flag, "message": msg}

def evaluate_dyscalculia(answers):
    correct = ['c', 'b', 'a', 'c', 'a']
    score = sum(1 for a, c in zip(answers, correct) if a == c)
    total = len(correct)
    flag = score < 3
    msg = "Possible signs of dyscalculia" if flag else "No major signs detected."
    return {"type": "Dyscalculia", "score": score, "total": total, "flag": flag, "message": msg}

def evaluate_memory(answers):
    # expects list of chosen items
    correct_set = set(['Apple', 'Book', 'Tiger', 'Spoon'])
    score = sum(1 for a in answers if a in correct_set)
    total = 4
    flag = score < 2
    msg = "Possible working memory challenges" if flag else "Working memory within typical range."
    return {"type": "Working Memory", "score": score, "total": total, "flag": flag, "message": msg}

# ---------------- Routes ----------------
@app.route("/")
def index():
    return render_template("index.html", user=current_user())

@app.route("/signup", methods=["GET", "POST"])
def signup():
    if request.method == "POST":
        name = request.form.get("name","").strip()
        email = request.form.get("email","").lower().strip()
        pwd = request.form.get("password","")
        if not name or not email or not pwd:
            return render_template("signup.html", error="All fields are required.")
        if User.query.filter_by(email=email).first():
            return render_template("signup.html", error="Email already in use.")
        user = User(name=name, email=email, password=generate_password_hash(pwd))
        db.session.add(user)
        db.session.commit()
        session["user_id"] = user.id
        return redirect(url_for("index"))
    return render_template("signup.html")

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email","").lower().strip()
        pwd = request.form.get("password","")
        user = User.query.filter_by(email=email).first()
        if not user or not check_password_hash(user.password, pwd):
            return render_template("login.html", error="Invalid credentials.")
        session["user_id"] = user.id
        return redirect(request.args.get("next") or url_for("index"))
    return render_template("login.html")

@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("index"))

# ---- Tests
@app.route("/test/dyslexia", methods=["GET", "POST"])
@login_required
def test_dyslexia():
    if request.method == "POST":
        answers = [request.form.get(f"q{i}") for i in range(1,6)]
        result = evaluate_dyslexia(answers)
        u = current_user()
        db.session.add(Result(user_id=u.id, test_type=result["type"], score=result["score"], total=result["total"], flag=result["flag"], message=result["message"]))
        db.session.commit()
        return redirect(url_for("results", test_type=result["type"]))
    return render_template("test_dyslexia.html", user=current_user())

@app.route("/test/dyscalculia", methods=["GET", "POST"])
@login_required
def test_dyscalculia():
    if request.method == "POST":
        answers = [request.form.get(f"q{i}") for i in range(1,6)]
        result = evaluate_dyscalculia(answers)
        u = current_user()
        db.session.add(Result(user_id=u.id, test_type=result["type"], score=result["score"], total=result["total"], flag=result["flag"], message=result["message"]))
        db.session.commit()
        return redirect(url_for("results", test_type=result["type"]))
    return render_template("test_dyscalculia.html", user=current_user())

@app.route("/test/memory", methods=["GET", "POST"])
@login_required
def test_memory():
    if request.method == "POST":
        answers = request.form.getlist("recall")
        result = evaluate_memory(answers)
        u = current_user()
        db.session.add(Result(user_id=u.id, test_type=result["type"], score=result["score"], total=result["total"], flag=result["flag"], message=result["message"]))
        db.session.commit()
        return redirect(url_for("results", test_type=result["type"]))
    return render_template("test_memory.html", user=current_user())

@app.route("/results")
@login_required
def results():
    u = current_user()
    test_type = request.args.get("test_type")
    # Get last result of that type
    res = Result.query.filter_by(user_id=u.id)
    if test_type:
        res = res.filter_by(test_type=test_type)
    res = res.order_by(Result.created_at.desc()).first()
    if not res:
        return redirect(url_for("index"))
    return render_template("results.html", result=res, user=u)

# ---- Student Dashboard
@app.route("/dashboard")
@login_required
def dashboard():
    u = current_user()
    results = Result.query.filter_by(user_id=u.id).order_by(Result.created_at.asc()).all()
    # Prepare chart data
    labels = [r.created_at.strftime("%Y-%m-%d") for r in results]
    scores = [r.score for r in results]
    totals = [r.total for r in results]
    types = [r.test_type for r in results]
    # flag counts
    from collections import Counter
    flag_counts = Counter([r.test_type for r in results if r.flag])
    return render_template("dashboard.html", user=u, results=results, labels=labels, scores=scores, totals=totals, types=types, flag_counts=dict(flag_counts))

# ---- Admin Dashboard
@app.route("/admin")
@role_required("advisor")
def admin_dashboard():
    q = Result.query.join(User, Result.user_id == User.id)
    email = request.args.get("email","").strip()
    test_type = request.args.get("test_type","").strip()
    date_from = request.args.get("date_from","").strip()
    date_to = request.args.get("date_to","").strip()
    if email:
        q = q.filter(User.email.ilike(f"%{email}%"))
    if test_type:
        q = q.filter(Result.test_type == test_type)
    if date_from:
        try:
            dt = datetime.fromisoformat(date_from)
            q = q.filter(Result.created_at >= dt)
        except:
            pass
    if date_to:
        try:
            dt = datetime.fromisoformat(date_to)
            q = q.filter(Result.created_at <= dt)
        except:
            pass
    results = q.order_by(Result.created_at.desc()).all()
    return render_template("admin_dashboard.html", user=current_user(), results=results, filters={"email":email,"test_type":test_type,"date_from":date_from,"date_to":date_to})

@app.route("/export_csv")
@role_required("advisor")
def export_csv():
    # mirror filters
    q = Result.query.join(User, Result.user_id == User.id)
    email = request.args.get("email","").strip()
    test_type = request.args.get("test_type","").strip()
    date_from = request.args.get("date_from","").strip()
    date_to = request.args.get("date_to","").strip()
    if email:
        q = q.filter(User.email.ilike(f"%{email}%"))
    if test_type:
        q = q.filter(Result.test_type == test_type)
    if date_from:
        try:
            dt = datetime.fromisoformat(date_from)
            q = q.filter(Result.created_at >= dt)
        except:
            pass
    if date_to:
        try:
            dt = datetime.fromisoformat(date_to)
            q = q.filter(Result.created_at <= dt)
        except:
            pass

    si = io.StringIO()
    cw = csv.writer(si)
    cw.writerow(["User","Email","Test Type","Score","Total","Flag","Message","Timestamp"])
    for r in q.all():
        cw.writerow([r.user.name, r.user.email, r.test_type, r.score, r.total, int(r.flag), r.message, r.created_at.isoformat(timespec="seconds")])
    mem = io.BytesIO(si.getvalue().encode("utf-8"))
    mem.seek(0)
    return send_file(mem, as_attachment=True, download_name="results.csv", mimetype="text/csv")

@app.errorhandler(403)
def forbidden(_):
    return render_template("403.html"), 403

if __name__ == "__main__":
    app.run(debug=True)
