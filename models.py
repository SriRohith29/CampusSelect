from datetime import datetime, timezone
from enum import Enum

from flask_login import UserMixin
from werkzeug.security import check_password_hash, generate_password_hash

from .extensions import db


class UserRole(str, Enum):
    STUDENT = "student"
    RECRUITER = "recruiter"
    ADMIN = "admin"


class ApplicationStatus(str, Enum):
    SUBMITTED = "submitted"
    REVIEWING = "reviewing"
    SHORTLISTED = "shortlisted"
    INTERVIEW = "interview"
    SELECTED = "selected"
    REJECTED = "rejected"


class CompanyApprovalStatus(str, Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class JobReportStatus(str, Enum):
    OPEN = "open"
    DISMISSED = "dismissed"
    REMOVED = "removed"


class JobType(str, Enum):
    INTERNSHIP = "internship"
    FULL_TIME = "full-time"


class WorkMode(str, Enum):
    REMOTE = "remote"
    HYBRID = "hybrid"
    ON_SITE = "on-site"


def utc_now():
    return datetime.now(timezone.utc)


class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(255), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(
        db.Enum(UserRole, native_enum=False, values_callable=lambda enum: [item.value for item in enum]),
        nullable=False,
        default=UserRole.STUDENT,
    )
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utc_now)

    student = db.relationship(
        "Student", back_populates="user", uselist=False, cascade="all, delete-orphan"
    )
    company = db.relationship(
        "Company", back_populates="user", uselist=False, cascade="all, delete-orphan"
    )

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)


class Student(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("user.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    full_name = db.Column(db.String(160), nullable=False)
    university = db.Column(db.String(200))
    major = db.Column(db.String(160))
    graduation_year = db.Column(db.Integer)
    bio = db.Column(db.Text)
    skills = db.Column(db.Text)
    resume_url = db.Column(db.String(2048))
    resume_storage_name = db.Column(db.String(40))
    resume_filename = db.Column(db.String(255))
    resume_uploaded_at = db.Column(db.DateTime(timezone=True))

    user = db.relationship("User", back_populates="student")
    applications = db.relationship(
        "Application", back_populates="student", cascade="all, delete-orphan"
    )
    saved_jobs = db.relationship(
        "SavedJob", back_populates="student", cascade="all, delete-orphan"
    )
    job_reports = db.relationship(
        "JobReport", back_populates="student", cascade="all, delete-orphan"
    )
    projects = db.relationship(
        "StudentProject",
        back_populates="student",
        cascade="all, delete-orphan",
        order_by="StudentProject.id",
    )
    links = db.relationship(
        "StudentLink",
        back_populates="student",
        cascade="all, delete-orphan",
        order_by="StudentLink.id",
    )


class StudentProject(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(
        db.Integer, db.ForeignKey("student.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title = db.Column(db.String(160), nullable=False)
    description = db.Column(db.Text)
    technologies = db.Column(db.String(250))
    project_url = db.Column(db.String(2048))

    student = db.relationship("Student", back_populates="projects")


class StudentLink(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(
        db.Integer, db.ForeignKey("student.id", ondelete="CASCADE"), nullable=False, index=True
    )
    label = db.Column(db.String(80), nullable=False)
    url = db.Column(db.String(2048), nullable=False)

    __table_args__ = (
        db.UniqueConstraint("student_id", "url", name="uq_student_link_url"),
    )

    student = db.relationship("Student", back_populates="links")


class Company(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("user.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    name = db.Column(db.String(200), nullable=False)
    website = db.Column(db.String(2048))
    industry = db.Column(db.String(160))
    description = db.Column(db.Text)
    location = db.Column(db.String(200))
    is_verified = db.Column(db.Boolean, nullable=False, default=False)
    approval_status = db.Column(
        db.Enum(
            CompanyApprovalStatus,
            native_enum=False,
            values_callable=lambda enum: [item.value for item in enum],
        ),
        nullable=False,
        default=CompanyApprovalStatus.PENDING,
        server_default=CompanyApprovalStatus.PENDING.value,
    )

    user = db.relationship("User", back_populates="company")
    jobs = db.relationship("Job", back_populates="company", cascade="all, delete-orphan")


class Job(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    company_id = db.Column(
        db.Integer, db.ForeignKey("company.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title = db.Column(db.String(200), nullable=False, index=True)
    description = db.Column(db.Text, nullable=False)
    location = db.Column(db.String(200))
    job_type = db.Column(
        db.Enum(JobType, native_enum=False, values_callable=lambda enum: [item.value for item in enum]),
        nullable=False,
        default=JobType.INTERNSHIP,
    )
    work_mode = db.Column(
        db.Enum(WorkMode, native_enum=False, values_callable=lambda enum: [item.value for item in enum]),
        nullable=False,
        default=WorkMode.ON_SITE,
        server_default=WorkMode.ON_SITE.value,
    )
    skills = db.Column(db.Text)
    eligibility = db.Column(db.Text)
    compensation = db.Column(db.String(120))
    deadline = db.Column(db.Date)
    is_active = db.Column(db.Boolean, nullable=False, default=True, index=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utc_now)

    company = db.relationship("Company", back_populates="jobs")
    applications = db.relationship(
        "Application", back_populates="job", cascade="all, delete-orphan"
    )
    saved_by = db.relationship("SavedJob", back_populates="job", cascade="all, delete-orphan")
    reports = db.relationship("JobReport", back_populates="job", cascade="all, delete-orphan")


class Application(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(
        db.Integer, db.ForeignKey("student.id", ondelete="CASCADE"), nullable=False, index=True
    )
    job_id = db.Column(
        db.Integer, db.ForeignKey("job.id", ondelete="CASCADE"), nullable=False, index=True
    )
    status = db.Column(
        db.Enum(
            ApplicationStatus,
            native_enum=False,
            values_callable=lambda enum: [item.value for item in enum],
        ),
        nullable=False,
        default=ApplicationStatus.SUBMITTED,
    )
    cover_letter = db.Column(db.Text)
    resume_url = db.Column(db.String(2048))
    resume_storage_name = db.Column(db.String(40))
    resume_filename = db.Column(db.String(255))
    applied_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utc_now)

    __table_args__ = (
        db.UniqueConstraint("student_id", "job_id", name="uq_application_student_job"),
    )

    student = db.relationship("Student", back_populates="applications")
    job = db.relationship("Job", back_populates="applications")
    status_history = db.relationship(
        "ApplicationStatusHistory",
        back_populates="application",
        cascade="all, delete-orphan",
        order_by="ApplicationStatusHistory.changed_at",
    )


class ApplicationStatusHistory(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    application_id = db.Column(
        db.Integer,
        db.ForeignKey("application.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    status = db.Column(
        db.Enum(
            ApplicationStatus,
            native_enum=False,
            values_callable=lambda enum: [item.value for item in enum],
        ),
        nullable=False,
    )
    note = db.Column(db.String(500))
    changed_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utc_now)

    application = db.relationship("Application", back_populates="status_history")


class SavedJob(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(
        db.Integer, db.ForeignKey("student.id", ondelete="CASCADE"), nullable=False, index=True
    )
    job_id = db.Column(
        db.Integer, db.ForeignKey("job.id", ondelete="CASCADE"), nullable=False, index=True
    )
    saved_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utc_now)

    __table_args__ = (db.UniqueConstraint("student_id", "job_id", name="uq_saved_job_student_job"),)

    student = db.relationship("Student", back_populates="saved_jobs")
    job = db.relationship("Job", back_populates="saved_by")


class JobReport(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(
        db.Integer, db.ForeignKey("student.id", ondelete="CASCADE"), nullable=False, index=True
    )
    job_id = db.Column(
        db.Integer, db.ForeignKey("job.id", ondelete="CASCADE"), nullable=False, index=True
    )
    reason = db.Column(db.String(40), nullable=False)
    details = db.Column(db.Text)
    reported_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utc_now)
    status = db.Column(
        db.Enum(
            JobReportStatus,
            native_enum=False,
            values_callable=lambda enum: [item.value for item in enum],
        ),
        nullable=False,
        default=JobReportStatus.OPEN,
        server_default=JobReportStatus.OPEN.value,
    )

    __table_args__ = (
        db.UniqueConstraint("student_id", "job_id", name="uq_job_report_student_job"),
    )

    student = db.relationship("Student", back_populates="job_reports")
    job = db.relationship("Job", back_populates="reports")
