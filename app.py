import os
import sqlite3
from flask import (
    Flask, render_template, request,
    redirect, url_for, flash
)
from werkzeug.utils import secure_filename
from matching import extract_text, match_resume

app = Flask(__name__)
app.secret_key = "college-project-secret-key"

UPLOAD_FOLDER = "uploads"
ALLOWED_EXTENSIONS = {"pdf", "docx"}

app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER

os.makedirs(UPLOAD_FOLDER, exist_ok=True)


def get_db():
    connection = sqlite3.connect("screening.db")
    connection.row_factory = sqlite3.Row
    return connection


def init_db():
    connection = get_db()

    connection.execute("""
        CREATE TABLE IF NOT EXISTS jobs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            description TEXT NOT NULL
        )
    """)
    # Check whether job_id column exists
    column = connection.execute(
     "PRAGMA table_info(candidates)"
    ).fetchall()

    column_names = [column[1] for column in column]

# Add job_id if it does not exist
    if "job_id" not in column_names:
      connection.execute("""
        ALTER TABLE candidates
        ADD COLUMN job_id INTEGER
    """)

    connection.commit()
    connection.execute("""
        CREATE TABLE IF NOT EXISTS candidates (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            filename TEXT NOT NULL,
            job_id INTEGER,
            score REAL,
            FOREIGN KEY(job_id) REFERENCES jobs(id)
        )
    """)

    connection.commit()
    connection.close()


def allowed_file(filename):
    return (
        "." in filename and
        filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS
    )


@app.route("/")
def index():
    connection = get_db()

    jobs = connection.execute(
        "SELECT * FROM jobs ORDER BY id DESC"
    ).fetchall()

    candidates = connection.execute(
        "SELECT * FROM candidates"
    ).fetchall()

    total_jobs = len(jobs)
    total_candidates = len(candidates)

    avg_score = (
        round(sum(c["score"] or 0 for c in candidates)
              / total_candidates, 1)
        if total_candidates else 0
    )

    connection.close()

    return render_template(
        "index.html",
        jobs=jobs,
        total_jobs=total_jobs,
        total_candidates=total_candidates,
        avg_score=avg_score
    )


@app.route("/jobs", methods=["GET", "POST"])
def jobs():
    connection = get_db()

    if request.method == "POST":
        title = request.form.get("title", "").strip()
        description = request.form.get(
            "description", ""
        ).strip()

        if title and description:
            connection.execute(
                "INSERT INTO jobs (title, description) VALUES (?, ?)",
                (title, description)
            )
            connection.commit()
            flash("Job added successfully!", "success")
        else:
            flash("Please enter all job details.", "error")

        connection.close()
        return redirect(url_for("jobs"))

    all_jobs = connection.execute(
        "SELECT * FROM jobs ORDER BY id DESC"
    ).fetchall()

    connection.close()

    return render_template("jobs.html", jobs=all_jobs)


@app.route("/upload", methods=["GET", "POST"])
def upload():
    connection = get_db()

    jobs_list = connection.execute(
        "SELECT * FROM jobs ORDER BY id DESC"
    ).fetchall()

    if request.method == "POST":
        name = request.form.get("name", "").strip()
        job_id = request.form.get("job_id")
        file = request.files.get("resume")

        if not name or not job_id or not file or not file.filename:
            flash("Please complete all fields.", "error")
            connection.close()
            return redirect(url_for("upload"))

        if not allowed_file(file.filename):
            flash("Only PDF and DOCX files are supported.", "error")
            connection.close()
            return redirect(url_for("upload"))

        job = connection.execute(
            "SELECT * FROM jobs WHERE id = ?", (job_id,)
        ).fetchone()

        if not job:
            flash("Selected job does not exist.", "error")
            connection.close()
            return redirect(url_for("upload"))

        filename = secure_filename(file.filename)
        stored_name = (
            f"{os.urandom(8).hex()}_{filename}"
        )
        filepath = os.path.join(
            app.config["UPLOAD_FOLDER"], stored_name
        )

        file.save(filepath)

        try:
            resume_text = extract_text(filepath)

            if not resume_text.strip():
                raise ValueError("No readable text found in resume.")

            score = match_resume(
                resume_text,
                job["description"]
            )

            connection.execute("""
                INSERT INTO candidates
                (name, filename, job_id, score)
                VALUES (?, ?, ?, ?)
            """, (name, stored_name, job_id, score))

            connection.commit()
            flash(
                f"Resume screened successfully! Match score: {score}%",
                "success"
            )

        except Exception as error:
            if os.path.exists(filepath):
                os.remove(filepath)
            flash(f"Screening failed: {error}", "error")

        connection.close()
        return redirect(url_for("rankings"))

    connection.close()
    return render_template("upload.html", jobs=jobs_list)


@app.route("/rankings")
def rankings():
    connection = get_db()

    candidates = connection.execute("""
        SELECT candidates.*, jobs.title AS job_title
        FROM candidates
        LEFT JOIN jobs ON candidates.job_id = jobs.id
        ORDER BY candidates.score DESC
    """).fetchall()

    connection.close()

    return render_template(
        "rankings.html",
        candidates=candidates
    )


if __name__ == "__main__":
    init_db()
    app.run(debug=True)
