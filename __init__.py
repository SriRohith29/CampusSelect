import os
import re
from pathlib import Path

import click
from flask import Flask, render_template
from sqlalchemy import inspect, text
from sqlalchemy.exc import SQLAlchemyError

from .extensions import csrf, db, login_manager


def _upgrade_job_search_schema():
    inspector = inspect(db.engine)
    if "job" not in inspector.get_table_names():
        return

    existing_columns = {column["name"] for column in inspector.get_columns("job")}
    additions = {
        "work_mode": "ALTER TABLE job ADD COLUMN work_mode VARCHAR(20) NOT NULL DEFAULT 'on-site'",
        "skills": "ALTER TABLE job ADD COLUMN skills TEXT",
        "eligibility": "ALTER TABLE job ADD COLUMN eligibility TEXT",
    }
    missing_columns = [
        statement for name, statement in additions.items() if name not in existing_columns
    ]
    if missing_columns:
        with db.engine.begin() as connection:
            for statement in missing_columns:
                connection.execute(text(statement))


def _upgrade_profile_schema():
    inspector = inspect(db.engine)
    tables = set(inspector.get_table_names())
    additions_by_table = {
        "student": {
            "resume_storage_name": "ALTER TABLE student ADD COLUMN resume_storage_name VARCHAR(40)",
            "resume_filename": "ALTER TABLE student ADD COLUMN resume_filename VARCHAR(255)",
            "resume_uploaded_at": "ALTER TABLE student ADD COLUMN resume_uploaded_at TIMESTAMP WITH TIME ZONE",
        },
        "application": {
            "resume_storage_name": "ALTER TABLE application ADD COLUMN resume_storage_name VARCHAR(40)",
            "resume_filename": "ALTER TABLE application ADD COLUMN resume_filename VARCHAR(255)",
        },
    }

    for table, additions in additions_by_table.items():
        if table not in tables:
            continue
        existing_columns = {column["name"] for column in inspector.get_columns(table)}
        missing_statements = [
            statement
            for name, statement in additions.items()
            if name not in existing_columns
        ]
        if missing_statements:
            with db.engine.begin() as connection:
                for statement in missing_statements:
                    connection.execute(text(statement))


def _upgrade_admin_moderation_schema():
    inspector = inspect(db.engine)
    tables = set(inspector.get_table_names())

    if "company" in tables:
        company_columns = {column["name"] for column in inspector.get_columns("company")}
        if "approval_status" not in company_columns:
            with db.engine.begin() as connection:
                connection.execute(
                    text(
                        "ALTER TABLE company ADD COLUMN approval_status "
                        "VARCHAR(20) NOT NULL DEFAULT 'pending'"
                    )
                )
                connection.execute(
                    text(
                        "UPDATE company SET approval_status = 'approved' "
                        "WHERE is_verified = TRUE"
                    )
                )

    if "job_report" in tables:
        report_columns = {column["name"] for column in inspector.get_columns("job_report")}
        if "status" not in report_columns:
            with db.engine.begin() as connection:
                connection.execute(
                    text(
                        "ALTER TABLE job_report ADD COLUMN status "
                        "VARCHAR(20) NOT NULL DEFAULT 'open'"
                    )
                )


def create_app(test_config=None):
    app = Flask(__name__, instance_relative_config=True)
    instance_path = Path(app.instance_path)
    database_url = os.getenv("DATABASE_URL")
    if database_url:
        if database_url.startswith("postgres://"):
            database_url = database_url.replace("postgres://", "postgresql+psycopg://", 1)
        elif database_url.startswith("postgresql://"):
            database_url = database_url.replace("postgresql://", "postgresql+psycopg://", 1)

    app.config.from_mapping(
        SECRET_KEY=os.getenv("SECRET_KEY", "dev-only-change-me"),
        SQLALCHEMY_DATABASE_URI=database_url
        or f"sqlite:///{(instance_path / 'campushire.db').as_posix()}",
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        SQLALCHEMY_ENGINE_OPTIONS={"pool_pre_ping": True},
        DEBUG=os.getenv("FLASK_DEBUG", "").lower() in {"1", "true", "yes"},
        SESSION_COOKIE_SECURE=os.getenv(
            "SESSION_COOKIE_SECURE", "true" if os.getenv("RENDER") else "false"
        ).lower()
        in {"1", "true", "yes"},
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        MAX_CONTENT_LENGTH=2 * 1024 * 1024 + 64 * 1024,
        PRIVATE_RESUME_FOLDER=str(instance_path / "private-resumes"),
        RESUME_STORAGE_BACKEND=os.getenv("RESUME_STORAGE_BACKEND", "local"),
        RESUME_S3_BUCKET=os.getenv("RESUME_S3_BUCKET", ""),
        RESUME_S3_REGION=os.getenv("RESUME_S3_REGION", ""),
        RESUME_S3_ENDPOINT_URL=os.getenv("RESUME_S3_ENDPOINT_URL", ""),
        RESUME_S3_PREFIX=os.getenv("RESUME_S3_PREFIX", "campushire/private-resumes"),
    )
    if test_config:
        app.config.update(test_config)

    instance_path.mkdir(parents=True, exist_ok=True)

    db.init_app(app)
    login_manager.init_app(app)
    login_manager.login_view = "auth.login"
    login_manager.login_message = "Please sign in to continue."
    login_manager.login_message_category = "error"
    csrf.init_app(app)

    from . import models
    from .auth import auth

    app.register_blueprint(auth)

    @login_manager.user_loader
    def load_user(user_id):
        return db.session.get(models.User, int(user_id))

    @app.get("/")
    def index():
        return render_template("index.html")

    @app.get("/healthz")
    def health_check():
        db.session.execute(text("SELECT 1"))
        return {"status": "ok"}

    @app.cli.command("init-db")
    def init_db():
        """Create database tables for a new local installation."""
        with app.app_context():
            db.create_all()
            _upgrade_job_search_schema()
            _upgrade_profile_schema()
            _upgrade_admin_moderation_schema()
        click.echo("Database tables created.")

    @app.cli.command("seed-sample-data")
    def seed_sample_data_command():
        """Add or refresh sample company listings in the configured database."""
        from .sample_data import seed_sample_data

        with app.app_context():
            db.create_all()
            _upgrade_job_search_schema()
            _upgrade_profile_schema()
            _upgrade_admin_moderation_schema()
            job_count = seed_sample_data()
        click.echo(f"Sample listings added or refreshed: {job_count}")

    @app.cli.command("create-admin")
    @click.option("--email", prompt=True)
    @click.option("--password", prompt=True, hide_input=True, confirmation_prompt=True)
    def create_admin_command(email, password):
        """Provision an administrator account without public registration."""
        email = email.strip().lower()
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
            raise click.ClickException("Enter a valid email address.")
        if not 8 <= len(password) <= 128:
            raise click.ClickException("Use a password between 8 and 128 characters.")

        with app.app_context():
            existing_user = db.session.scalar(
                db.select(models.User.id).where(models.User.email == email)
            )
            if existing_user is not None:
                raise click.ClickException("An account already uses that email address.")
            admin = models.User(email=email, role=models.UserRole.ADMIN)
            admin.set_password(password)
            db.session.add(admin)
            try:
                db.session.commit()
            except SQLAlchemyError:
                db.session.rollback()
                app.logger.exception("Could not provision admin account %s", email)
                raise click.ClickException("Could not create the administrator account.")
        click.echo(f"Administrator account created for {email}.")

    return app
