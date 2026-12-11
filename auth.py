import re
import math
from datetime import date, datetime, timedelta, timezone
from functools import wraps
from io import BytesIO
from pathlib import Path
from uuid import uuid4

from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    send_file,
    url_for,
)
from flask_login import current_user, login_required, login_user, logout_user
from sqlalchemy import func, or_
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import joinedload, selectinload
from werkzeug.utils import secure_filename

from .extensions import db
from .forms import (
    AdminCompanyReviewForm,
    AdminReportActionForm,
    AdminUserActionForm,
    ApplicationStatusForm,
    CompanyProfileForm,
    DeleteAccountForm,
    JobForm,
    JobApplicationForm,
    JobReportForm,
    LoginForm,
    PasswordChangeForm,
    RegistrationForm,
    ResumeUploadForm,
    StudentLinkForm,
    StudentProfileForm,
    StudentProjectForm,
)
from .models import (
    Application,
    ApplicationStatus,
    ApplicationStatusHistory,
    Company,
    CompanyApprovalStatus,
    Job,
    JobReport,
    JobReportStatus,
    JobType,
    SavedJob,
    Student,
    StudentLink,
    StudentProject,
    User,
    UserRole,
    WorkMode,
    utc_now,
)
from .resume_storage import (
    ResumeStorageError,
    delete_private_resume,
    read_private_resume,
    save_private_resume,
)

auth = Blueprint("auth", __name__, url_prefix="/auth")

ROLE_DASHBOARDS = {
    UserRole.STUDENT: "student_dashboard",
    UserRole.RECRUITER: "recruiter_dashboard",
    UserRole.ADMIN: "admin_dashboard",
}
JOB_TYPES = {
    JobType.INTERNSHIP.value: "Internship",
    JobType.FULL_TIME.value: "Full-time",
}
WORK_MODES = {
    WorkMode.REMOTE.value: "Remote",
    WorkMode.HYBRID.value: "Hybrid",
    WorkMode.ON_SITE.value: "On-site",
}
APPLICATION_STATUS_ORDER = (
    ApplicationStatus.SUBMITTED,
    ApplicationStatus.REVIEWING,
    ApplicationStatus.SHORTLISTED,
    ApplicationStatus.INTERVIEW,
    ApplicationStatus.SELECTED,
    ApplicationStatus.REJECTED,
)
APPLICATION_STATUS_LABELS = {
    ApplicationStatus.SUBMITTED: "Applied",
    ApplicationStatus.REVIEWING: "In review",
    ApplicationStatus.SHORTLISTED: "Shortlisted",
    ApplicationStatus.INTERVIEW: "Interview",
    ApplicationStatus.SELECTED: "Selected",
    ApplicationStatus.REJECTED: "Rejected",
}
JOB_PAGE_SIZE = 6
MAX_RESUME_SIZE = 2 * 1024 * 1024
MAX_PROFILE_PROJECTS = 20
MAX_PROFILE_LINKS = 20


def _annualized_compensation(compensation):
    if not compensation:
        return None

    normalized = compensation.casefold().replace(",", "").replace("₹", "").replace("inr", "")
    amount_match = re.search(r"\d+(?:\.\d+)?", normalized)
    if amount_match is None:
        return None

    amount = float(amount_match.group())
    if re.search(r"\blpa\b|\blakh", normalized):
        amount *= 100_000
    elif re.search(r"\bk\b", normalized):
        amount *= 1_000
    if re.search(r"month|monthly|/mo\b", normalized):
        amount *= 12
    return amount


def _created_at_sort_value(created_at):
    if created_at is None:
        return 0
    if created_at.tzinfo is not None:
        created_at = created_at.astimezone(timezone.utc).replace(tzinfo=None)
    return created_at.timestamp()


def dashboard_for_role(role):
    return url_for(f"auth.{ROLE_DASHBOARDS[role]}")


def role_required(role):
    def decorator(view):
        @wraps(view)
        @login_required
        def wrapped(*args, **kwargs):
            if current_user.role != role:
                abort(403)
            return view(*args, **kwargs)

        return wrapped

    return decorator


def _get_verified_job(job_id):
    return db.session.execute(
        db.select(Job)
        .join(Company)
        .options(joinedload(Job.company))
        .where(Job.id == job_id, Company.is_verified.is_(True))
    ).scalar_one_or_none()


def _get_owned_job(company_id, job_id):
    return db.session.execute(
        db.select(Job).where(Job.id == job_id, Job.company_id == company_id)
    ).scalar_one_or_none()


def _get_company_application(company_id, application_id):
    return db.session.execute(
        db.select(Application)
        .join(Job)
        .options(
            joinedload(Application.student),
            joinedload(Application.job),
            selectinload(Application.status_history),
        )
        .where(Application.id == application_id, Job.company_id == company_id)
    ).scalar_one_or_none()


def _parse_student_skills(raw_skills):
    skills = []
    seen_skills = set()
    for skill in re.split(r"[,;|/\n•]+", raw_skills or ""):
        skill = skill.strip()
        normalized_skill = skill.casefold()
        if skill and normalized_skill not in seen_skills:
            skills.append(skill)
            seen_skills.add(normalized_skill)
    return skills


def _job_is_open(job, today):
    return job.is_active and (job.deadline is None or job.deadline >= today)


def _render_job_detail(
    job,
    student,
    application_form=None,
    report_form=None,
    active_dialog=None,
):
    today = date.today()
    is_applied = db.session.execute(
        db.select(Application.id).filter_by(student_id=student.id, job_id=job.id)
    ).scalar_one_or_none() is not None
    is_saved = db.session.execute(
        db.select(SavedJob.id).filter_by(student_id=student.id, job_id=job.id)
    ).scalar_one_or_none() is not None
    has_reported = db.session.execute(
        db.select(JobReport.id).filter_by(student_id=student.id, job_id=job.id)
    ).scalar_one_or_none() is not None
    return render_template(
        "job_detail.html",
        job=job,
        student=student,
        today=today,
        is_open=_job_is_open(job, today),
        is_applied=is_applied,
        is_saved=is_saved,
        has_reported=has_reported,
        job_types=JOB_TYPES,
        work_modes=WORK_MODES,
        application_form=application_form or JobApplicationForm(),
        report_form=report_form or JobReportForm(),
        active_dialog=active_dialog,
    )


def _application_timeline(application):
    timeline = [
        {
            "status": event.status,
            "changed_at": event.changed_at,
            "note": event.note,
        }
        for event in application.status_history
    ]
    if not any(event["status"] is ApplicationStatus.SUBMITTED for event in timeline):
        timeline.append(
            {
                "status": ApplicationStatus.SUBMITTED,
                "changed_at": application.applied_at,
                "note": "Application submitted",
            }
        )
    timeline.sort(key=lambda event: event["changed_at"])
    if timeline[-1]["status"] is not application.status:
        timeline.append(
            {
                "status": application.status,
                "changed_at": None,
                "note": "No status change date has been recorded.",
            }
        )
    return timeline


def render_auth(login_form=None, registration_form=None, active_tab="login", status=200):
    return (
        render_template(
            "auth.html",
            login_form=login_form if login_form is not None else LoginForm(),
            registration_form=(
                registration_form if registration_form is not None else RegistrationForm()
            ),
            active_tab=active_tab,
        ),
        status,
    )


@auth.get("/")
def index():
    if current_user.is_authenticated:
        return redirect(dashboard_for_role(current_user.role))
    return redirect(url_for("auth.login"))


@auth.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(dashboard_for_role(current_user.role))

    form = LoginForm()
    if form.validate_on_submit():
        email = form.email.data.strip().lower()
        user = db.session.execute(db.select(User).filter_by(email=email)).scalar_one_or_none()
        if user is None or not user.check_password(form.password.data):
            flash("We couldn't sign you in with those details. Check your email and password.", "error")
            return render_auth(login_form=form, active_tab="login")
        if not user.is_active:
            flash("This account is currently disabled. Contact support for help.", "error")
            return render_auth(login_form=form, active_tab="login")

        login_user(user)
        flash("Welcome back.", "success")
        return redirect(dashboard_for_role(user.role))

    return render_auth(login_form=form, active_tab="login")


@auth.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(dashboard_for_role(current_user.role))

    form = RegistrationForm()
    if form.validate_on_submit():
        email = form.email.data.strip().lower()
        existing_user = db.session.execute(db.select(User).filter_by(email=email)).scalar_one_or_none()
        if existing_user is not None:
            form.email.errors.append("This email is already registered. Try signing in.")
            return render_auth(registration_form=form, active_tab="register")

        role = UserRole(form.role.data)
        user = User(email=email, role=role)
        user.set_password(form.password.data)
        if role is UserRole.STUDENT:
            user.student = Student(full_name=form.full_name.data.strip())
        else:
            user.company = Company(name=form.full_name.data.strip())

        db.session.add(user)
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            current_app.logger.exception("Account registration failed during database commit")
            flash("We couldn't create your account. Please try again.", "error")
            return render_auth(registration_form=form, active_tab="register")

        login_user(user)
        flash("Your CampusHire account is ready.", "success")
        return redirect(dashboard_for_role(user.role))

    return render_auth(registration_form=form, active_tab="register")


@auth.post("/logout")
@login_required
def logout():
    logout_user()
    flash("You have been signed out.", "success")
    return redirect(url_for("auth.login"))


def _validate_private_resume_name(storage_name):
    if not re.fullmatch(r"[a-f0-9]{32}\.pdf", storage_name or ""):
        abort(404)


def _resume_is_attached_to_application(storage_name, student_id):
    return db.session.execute(
        db.select(Application.id).where(
            Application.student_id == student_id,
            Application.resume_storage_name == storage_name,
        )
    ).scalar_one_or_none() is not None


def _profile_template(student, **context):
    return render_template(
        "student_profile.html",
        student=student,
        profile_form=context.get("profile_form") or StudentProfileForm(),
        project_form=context.get("project_form") or StudentProjectForm(),
        link_form=context.get("link_form") or StudentLinkForm(),
        password_form=context.get("password_form") or PasswordChangeForm(),
        delete_form=context.get("delete_form") or DeleteAccountForm(),
        resume_form=context.get("resume_form") or ResumeUploadForm(),
    )


def _flash_form_errors(form):
    for field in form:
        for error in field.errors:
            flash(error, "error")


@auth.route("/profile", methods=["GET", "POST"])
@role_required(UserRole.STUDENT)
def student_profile():
    student = current_user.student
    if student is None:
        abort(404)

    form = StudentProfileForm()
    if request.method == "POST":
        if form.validate_on_submit():
            student.full_name = form.full_name.data.strip()
            student.university = (form.university.data or "").strip() or None
            student.major = (form.major.data or "").strip() or None
            student.graduation_year = form.graduation_year.data
            student.bio = (form.bio.data or "").strip() or None
            student.skills = (form.skills.data or "").strip() or None
            student.resume_url = (form.resume_url.data or "").strip() or None
            try:
                db.session.commit()
            except SQLAlchemyError:
                db.session.rollback()
                current_app.logger.exception("Could not update profile for student %s", student.id)
                flash("We couldn't save your profile. Please try again.", "error")
            else:
                flash("Your profile has been updated.", "success")
                return redirect(url_for("auth.student_profile"))
        else:
            for field in form:
                for error in field.errors:
                    flash(error, "error")
    else:
        form.full_name.data = student.full_name
        form.university.data = student.university
        form.major.data = student.major
        form.graduation_year.data = student.graduation_year
        form.bio.data = student.bio
        form.skills.data = student.skills
        form.resume_url.data = student.resume_url

    if request.method == "POST" and request.form.get("form_name") == "profile":
        return _profile_template(student, profile_form=form)
    return _profile_template(student, profile_form=form)


@auth.post("/profile/projects")
@role_required(UserRole.STUDENT)
def add_profile_project():
    student = current_user.student
    if student is None:
        abort(404)
    form = StudentProjectForm()
    project_count = db.session.scalar(
        db.select(func.count(StudentProject.id)).where(StudentProject.student_id == student.id)
    ) or 0
    if project_count >= MAX_PROFILE_PROJECTS:
        flash("You can add up to 20 projects.", "error")
    elif form.validate_on_submit():
        db.session.add(
            StudentProject(
                student_id=student.id,
                title=form.title.data.strip(),
                description=(form.description.data or "").strip() or None,
                technologies=(form.technologies.data or "").strip() or None,
                project_url=(form.project_url.data or "").strip() or None,
            )
        )
        try:
            db.session.commit()
        except SQLAlchemyError:
            db.session.rollback()
            current_app.logger.exception("Could not add project for student %s", student.id)
            flash("We couldn't add that project. Please try again.", "error")
        else:
            flash("Project added.", "success")
            return redirect(url_for("auth.student_profile"))
    else:
        _flash_form_errors(form)
    return redirect(url_for("auth.student_profile"))


@auth.post("/profile/projects/<int:project_id>")
@role_required(UserRole.STUDENT)
def update_profile_project(project_id):
    student = current_user.student
    if student is None:
        abort(404)
    project = db.session.execute(
        db.select(StudentProject).where(
            StudentProject.id == project_id, StudentProject.student_id == student.id
        )
    ).scalar_one_or_none()
    if project is None:
        abort(404)

    form = StudentProjectForm()
    if form.validate_on_submit():
        project.title = form.title.data.strip()
        project.description = (form.description.data or "").strip() or None
        project.technologies = (form.technologies.data or "").strip() or None
        project.project_url = (form.project_url.data or "").strip() or None
        try:
            db.session.commit()
        except SQLAlchemyError:
            db.session.rollback()
            current_app.logger.exception("Could not update project %s", project_id)
            flash("We couldn't update that project. Please try again.", "error")
        else:
            flash("Project updated.", "success")
            return redirect(url_for("auth.student_profile"))
    else:
        _flash_form_errors(form)
    return redirect(url_for("auth.student_profile"))


@auth.post("/profile/projects/<int:project_id>/delete")
@role_required(UserRole.STUDENT)
def delete_profile_project(project_id):
    student = current_user.student
    if student is None:
        abort(404)
    project = db.session.execute(
        db.select(StudentProject).where(
            StudentProject.id == project_id, StudentProject.student_id == student.id
        )
    ).scalar_one_or_none()
    if project is None:
        abort(404)
    db.session.delete(project)
    try:
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        current_app.logger.exception("Could not delete project %s", project_id)
        flash("We couldn't remove that project. Please try again.", "error")
    else:
        flash("Project removed.", "success")
    return redirect(url_for("auth.student_profile"))


@auth.post("/profile/links")
@role_required(UserRole.STUDENT)
def add_profile_link():
    student = current_user.student
    if student is None:
        abort(404)
    form = StudentLinkForm()
    link_count = db.session.scalar(
        db.select(func.count(StudentLink.id)).where(StudentLink.student_id == student.id)
    ) or 0
    if link_count >= MAX_PROFILE_LINKS:
        flash("You can add up to 20 profile links.", "error")
    elif form.validate_on_submit():
        db.session.add(
            StudentLink(
                student_id=student.id,
                label=form.label.data.strip(),
                url=form.url.data.strip(),
            )
        )
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            flash("That link is already on your profile.", "error")
        except SQLAlchemyError:
            db.session.rollback()
            current_app.logger.exception("Could not add profile link for student %s", student.id)
            flash("We couldn't add that link. Please try again.", "error")
        else:
            flash("Profile link added.", "success")
            return redirect(url_for("auth.student_profile"))
    else:
        _flash_form_errors(form)
    return redirect(url_for("auth.student_profile"))


@auth.post("/profile/links/<int:link_id>")
@role_required(UserRole.STUDENT)
def update_profile_link(link_id):
    student = current_user.student
    if student is None:
        abort(404)
    link = db.session.execute(
        db.select(StudentLink).where(
            StudentLink.id == link_id, StudentLink.student_id == student.id
        )
    ).scalar_one_or_none()
    if link is None:
        abort(404)
    form = StudentLinkForm()
    if form.validate_on_submit():
        link.label = form.label.data.strip()
        link.url = form.url.data.strip()
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            flash("That link is already on your profile.", "error")
        except SQLAlchemyError:
            db.session.rollback()
            current_app.logger.exception("Could not update profile link %s", link_id)
            flash("We couldn't update that link. Please try again.", "error")
        else:
            flash("Profile link updated.", "success")
            return redirect(url_for("auth.student_profile"))
    else:
        _flash_form_errors(form)
    return redirect(url_for("auth.student_profile"))


@auth.post("/profile/links/<int:link_id>/delete")
@role_required(UserRole.STUDENT)
def delete_profile_link(link_id):
    student = current_user.student
    if student is None:
        abort(404)
    link = db.session.execute(
        db.select(StudentLink).where(
            StudentLink.id == link_id, StudentLink.student_id == student.id
        )
    ).scalar_one_or_none()
    if link is None:
        abort(404)
    db.session.delete(link)
    try:
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        current_app.logger.exception("Could not delete profile link %s", link_id)
        flash("We couldn't remove that link. Please try again.", "error")
    else:
        flash("Profile link removed.", "success")
    return redirect(url_for("auth.student_profile"))


@auth.post("/profile/resume")
@role_required(UserRole.STUDENT)
def upload_profile_resume():
    student = current_user.student
    if student is None:
        abort(404)
    form = ResumeUploadForm()
    if not form.validate_on_submit():
        flash("We couldn't validate the upload request. Please try again.", "error")
        return redirect(url_for("auth.student_profile"))

    uploaded_file = form.resume.data
    if uploaded_file is None or not uploaded_file.filename:
        flash("Choose a PDF resume to upload.", "error")
        return redirect(url_for("auth.student_profile"))
    if Path(uploaded_file.filename).suffix.casefold() != ".pdf":
        flash("Resume uploads must be PDF files.", "error")
        return redirect(url_for("auth.student_profile"))

    try:
        uploaded_file.stream.seek(0, 2)
        file_size = uploaded_file.stream.tell()
        uploaded_file.stream.seek(0)
        signature = uploaded_file.stream.read(5)
        uploaded_file.stream.seek(0)
    except (OSError, ValueError):
        flash("We couldn't read that file. Please try another PDF.", "error")
        return redirect(url_for("auth.student_profile"))
    if file_size == 0:
        flash("The selected PDF is empty.", "error")
        return redirect(url_for("auth.student_profile"))
    if file_size > MAX_RESUME_SIZE:
        flash("PDF resumes must be 2 MB or smaller.", "error")
        return redirect(url_for("auth.student_profile"))
    if signature != b"%PDF-":
        flash("The selected file is not a valid PDF.", "error")
        return redirect(url_for("auth.student_profile"))

    safe_stem = secure_filename(Path(uploaded_file.filename).stem)[:240] or "resume"
    display_filename = f"{safe_stem}.pdf"
    storage_name = f"{uuid4().hex}.pdf"
    try:
        save_private_resume(uploaded_file, storage_name)
    except OSError:
        current_app.logger.exception("Could not store uploaded resume for student %s", student.id)
        flash("We couldn't save your resume. Please try again.", "error")
        return redirect(url_for("auth.student_profile"))

    previous_storage_name = student.resume_storage_name
    student.resume_storage_name = storage_name
    student.resume_filename = display_filename
    student.resume_uploaded_at = utc_now()
    try:
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        current_app.logger.exception("Could not update resume record for student %s", student.id)
        try:
            delete_private_resume(storage_name)
        except OSError:
            current_app.logger.exception("Could not remove uncommitted resume %s", storage_name)
        flash("We couldn't update your resume. Please try again.", "error")
    else:
        cleanup_failed = False
        if previous_storage_name and not _resume_is_attached_to_application(previous_storage_name, student.id):
            try:
                delete_private_resume(previous_storage_name)
            except OSError:
                cleanup_failed = True
                current_app.logger.exception("Could not remove replaced resume %s", previous_storage_name)
        if cleanup_failed:
            flash("Resume updated, but the previous private file could not be removed.", "error")
        else:
            flash("Your private PDF resume has been uploaded.", "success")
    return redirect(url_for("auth.student_profile"))


@auth.post("/profile/resume/delete")
@role_required(UserRole.STUDENT)
def delete_profile_resume():
    student = current_user.student
    if student is None:
        abort(404)
    storage_name = student.resume_storage_name
    if storage_name is None:
        flash("There is no uploaded resume to remove.", "error")
        return redirect(url_for("auth.student_profile"))
    student.resume_storage_name = None
    student.resume_filename = None
    student.resume_uploaded_at = None
    try:
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        current_app.logger.exception("Could not remove resume from student %s", student.id)
        flash("We couldn't remove your resume. Please try again.", "error")
    else:
        if not _resume_is_attached_to_application(storage_name, student.id):
            try:
                delete_private_resume(storage_name)
            except OSError:
                current_app.logger.exception("Could not remove private resume %s", storage_name)
                flash("Resume removed from your profile, but its private file could not be deleted.", "error")
        flash("Resume removed from your profile.", "success")
    return redirect(url_for("auth.student_profile"))


@auth.post("/profile/password")
@role_required(UserRole.STUDENT)
def change_password():
    form = PasswordChangeForm()
    if not form.validate_on_submit():
        _flash_form_errors(form)
        return redirect(url_for("auth.student_profile"))
    if not current_user.check_password(form.current_password.data):
        flash("Your current password is incorrect.", "error")
        return redirect(url_for("auth.student_profile"))

    current_user.set_password(form.new_password.data)
    try:
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        current_app.logger.exception("Could not change password for user %s", current_user.id)
        flash("We couldn't change your password. Please try again.", "error")
    else:
        flash("Your password has been changed.", "success")
    return redirect(url_for("auth.student_profile"))


@auth.post("/profile/delete-account")
@role_required(UserRole.STUDENT)
def delete_account():
    form = DeleteAccountForm()
    if not form.validate_on_submit():
        _flash_form_errors(form)
        return redirect(url_for("auth.student_profile"))
    if not current_user.check_password(form.current_password.data):
        flash("Your current password is incorrect.", "error")
        return redirect(url_for("auth.student_profile"))
    if form.confirmation.data != "DELETE":
        flash('Type "DELETE" exactly to confirm account deletion.', "error")
        return redirect(url_for("auth.student_profile"))

    student = current_user.student
    if student is None:
        abort(404)
    user = current_user._get_current_object()
    resume_names = set(
        db.session.scalars(
            db.select(Application.resume_storage_name).where(
                Application.student_id == student.id,
                Application.resume_storage_name.is_not(None),
            )
        ).all()
    )
    if student.resume_storage_name:
        resume_names.add(student.resume_storage_name)
    db.session.delete(user)
    try:
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        current_app.logger.exception("Could not delete account for user %s", user.id)
        flash("We couldn't delete your account. Please try again.", "error")
        return redirect(url_for("auth.student_profile"))

    logout_user()
    cleanup_failed = False
    for storage_name in resume_names:
        try:
            delete_private_resume(storage_name)
        except OSError:
            cleanup_failed = True
            current_app.logger.exception("Could not remove private resume %s", storage_name)
    flash("Your account has been deleted.", "success")
    if cleanup_failed:
        flash("A private resume file could not be removed. Please contact support.", "error")
    return redirect(url_for("auth.login"))


@auth.get("/resumes/<storage_name>")
@login_required
def download_private_resume(storage_name):
    return _send_private_resume(storage_name, as_attachment=True)


@auth.get("/resumes/<storage_name>/view")
@login_required
def view_private_resume(storage_name):
    return _send_private_resume(storage_name, as_attachment=False)


def _send_private_resume(storage_name, as_attachment):
    _validate_private_resume_name(storage_name)
    allowed = _can_access_private_resume(storage_name)
    if not allowed:
        abort(404)
    try:
        resume_content = read_private_resume(storage_name)
    except FileNotFoundError:
        abort(404)
    except ResumeStorageError:
        current_app.logger.exception("Could not read private resume %s", storage_name)
        abort(503, description="Private resume storage is temporarily unavailable.")
    response = send_file(
        BytesIO(resume_content),
        mimetype="application/pdf",
        as_attachment=as_attachment,
        download_name="resume.pdf",
    )
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


def _can_access_private_resume(storage_name):
    if current_user.role is UserRole.STUDENT and current_user.student is not None:
        student = current_user.student
        return student.resume_storage_name == storage_name or _resume_is_attached_to_application(
            storage_name, student.id
        )
    if current_user.role is UserRole.RECRUITER and current_user.company is not None:
        return (
            db.session.execute(
                db.select(Application.id)
                .join(Job)
                .where(
                    Application.resume_storage_name == storage_name,
                    Job.company_id == current_user.company.id,
                )
            ).scalar_one_or_none()
            is not None
        )
    return False


@auth.get("/student")
@role_required(UserRole.STUDENT)
def student_dashboard():
    student = current_user.student
    if student is None:
        abort(404)

    today = date.today()
    closing_cutoff = today + timedelta(days=7)
    active_job_filters = (
        Job.is_active.is_(True),
        Company.is_verified.is_(True),
        or_(Job.deadline.is_(None), Job.deadline >= today),
    )
    active_job_statement = (
        db.select(Job)
        .join(Company)
        .options(joinedload(Job.company))
        .where(*active_job_filters)
    )
    active_jobs = db.session.scalars(
        active_job_statement.order_by(Job.created_at.desc())
    ).all()

    application_count = db.session.scalar(
        db.select(func.count(Application.id)).where(Application.student_id == student.id)
    ) or 0
    shortlisted_count = db.session.scalar(
        db.select(func.count(Application.id)).where(
            Application.student_id == student.id,
            Application.status == ApplicationStatus.SHORTLISTED,
        )
    ) or 0
    saved_count = db.session.scalar(
        db.select(func.count(SavedJob.id)).where(SavedJob.student_id == student.id)
    ) or 0
    applied_job_ids = set(
        db.session.scalars(
            db.select(Application.job_id).where(Application.student_id == student.id)
        ).all()
    )

    skills = _parse_student_skills(student.skills)

    recommendations = []
    for job in active_jobs:
        if not skills or job.id in applied_job_ids:
            continue
        job_text = f"{job.title}\n{job.description}\n{job.skills or ''}".casefold()
        matched_skills = [
            skill
            for skill in skills
            if re.search(
                rf"(?<!\w){re.escape(skill.casefold())}(?!\w)",
                job_text,
            )
        ]
        if matched_skills:
            recommendations.append(
                {
                    "job": job,
                    "matched_skills": matched_skills,
                    "match_percentage": round(100 * len(matched_skills) / len(skills)),
                }
            )
    recommendations.sort(key=lambda match: len(match["matched_skills"]), reverse=True)

    closing_soon = sorted(
        (
            job
            for job in active_jobs
            if job.deadline is not None and today <= job.deadline <= closing_cutoff
        ),
        key=lambda job: job.deadline,
    )[:3]

    search_query = request.args.get("q", "").strip()[:120]
    search_results = []
    if search_query:
        escaped_query = search_query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        search_pattern = f"%{escaped_query}%"
        search_statement = (
            db.select(Job)
            .join(Company)
            .options(joinedload(Job.company))
            .where(
                *active_job_filters,
                or_(
                    Job.title.ilike(search_pattern, escape="\\"),
                    Job.description.ilike(search_pattern, escape="\\"),
                    Job.skills.ilike(search_pattern, escape="\\"),
                    Job.location.ilike(search_pattern, escape="\\"),
                    Company.name.ilike(search_pattern, escape="\\"),
                ),
            )
            .order_by(Job.created_at.desc())
            .limit(30)
        )
        search_results = db.session.scalars(search_statement).all()

    profile_fields = {
        "university": student.university,
        "major": student.major,
        "graduation year": student.graduation_year,
        "bio": student.bio,
        "skills": student.skills,
        "resume": student.resume_url or student.resume_storage_name,
    }
    completed_fields = sum(bool(value and str(value).strip()) for value in profile_fields.values())
    profile_total = len(profile_fields) + 1
    profile_completion = round(100 * (completed_fields + 1) / profile_total)
    incomplete_fields = [name for name, value in profile_fields.items() if not value]

    hour = datetime.now().hour
    if 5 <= hour < 12:
        greeting = "Good morning"
    elif 12 <= hour < 18:
        greeting = "Good afternoon"
    else:
        greeting = "Good evening"

    return render_template(
        "student_dashboard.html",
        student=student,
        greeting=greeting,
        profile_completion=profile_completion,
        completed_profile_fields=completed_fields + 1,
        profile_total=profile_total,
        incomplete_fields=incomplete_fields,
        application_count=application_count,
        shortlisted_count=shortlisted_count,
        saved_count=saved_count,
        recommendations=recommendations[:3],
        closing_soon=closing_soon,
        search_query=search_query,
        search_results=search_results,
        today=today,
    )


@auth.get("/jobs")
@role_required(UserRole.STUDENT)
def job_search():
    student = current_user.student
    if student is None:
        abort(404)

    today = date.today()
    search_query = request.args.get("q", "").strip()[:120]
    sort_option = request.args.get("sort", "newest")
    if sort_option not in {"newest", "pay", "closing"}:
        sort_option = "newest"

    filters_applied = request.args.get("filters_applied") == "1"
    selected_job_types = list(
        dict.fromkeys(value for value in request.args.getlist("job_type") if value in JOB_TYPES)
    )
    selected_work_modes = list(
        dict.fromkeys(value for value in request.args.getlist("work_mode") if value in WORK_MODES)
    )
    if not filters_applied:
        selected_job_types = list(JOB_TYPES)
        selected_work_modes = list(WORK_MODES)

    statement = (
        db.select(Job)
        .join(Company)
        .options(joinedload(Job.company))
        .where(
            Job.is_active.is_(True),
            Company.is_verified.is_(True),
            or_(Job.deadline.is_(None), Job.deadline >= today),
        )
    )

    if filters_applied:
        statement = statement.where(
            Job.job_type.in_(selected_job_types),
            Job.work_mode.in_(selected_work_modes),
        )
    if search_query:
        escaped_query = search_query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        search_pattern = f"%{escaped_query}%"
        statement = statement.where(
            or_(
                Job.title.ilike(search_pattern, escape="\\"),
                Job.description.ilike(search_pattern, escape="\\"),
                Job.skills.ilike(search_pattern, escape="\\"),
                Job.location.ilike(search_pattern, escape="\\"),
                Company.name.ilike(search_pattern, escape="\\"),
            )
        )

    jobs = db.session.scalars(statement).all()
    if sort_option == "pay":
        jobs.sort(
            key=lambda job: (
                _annualized_compensation(job.compensation) is not None,
                _annualized_compensation(job.compensation) or 0,
            ),
            reverse=True,
        )
    elif sort_option == "closing":
        jobs.sort(
            key=lambda job: (
                job.deadline is None,
                job.deadline or date.max,
                -_created_at_sort_value(job.created_at),
            )
        )
    else:
        jobs.sort(key=lambda job: _created_at_sort_value(job.created_at), reverse=True)

    try:
        requested_page = max(1, int(request.args.get("page", "1")))
    except ValueError:
        requested_page = 1
    total_results = len(jobs)
    total_pages = max(1, math.ceil(total_results / JOB_PAGE_SIZE))
    page = min(requested_page, total_pages)
    start_index = (page - 1) * JOB_PAGE_SIZE
    page_jobs = jobs[start_index : start_index + JOB_PAGE_SIZE]

    page_start = max(1, min(page - 2, total_pages - 4))
    page_end = min(total_pages, page_start + 4)
    page_numbers = range(page_start, page_end + 1)

    saved_job_ids = set(
        db.session.scalars(
            db.select(SavedJob.job_id).where(SavedJob.student_id == student.id)
        ).all()
    )
    return render_template(
        "job_search.html",
        jobs=page_jobs,
        saved_job_ids=saved_job_ids,
        search_query=search_query,
        selected_job_types=selected_job_types,
        selected_work_modes=selected_work_modes,
        filters_applied=filters_applied,
        job_types=JOB_TYPES,
        work_modes=WORK_MODES,
        sort_option=sort_option,
        page=page,
        page_numbers=page_numbers,
        total_pages=total_pages,
        total_results=total_results,
        showing_start=start_index + 1 if total_results else 0,
        showing_end=min(start_index + JOB_PAGE_SIZE, total_results),
        today=today,
    )


@auth.get("/jobs/<int:job_id>")
@role_required(UserRole.STUDENT)
def job_detail(job_id):
    student = current_user.student
    if student is None:
        abort(404)
    job = _get_verified_job(job_id)
    if job is None:
        abort(404)

    application_form = JobApplicationForm()
    application_form.resume_url.data = student.resume_url or ""
    return _render_job_detail(job, student, application_form=application_form)


@auth.post("/jobs/<int:job_id>/apply")
@role_required(UserRole.STUDENT)
def apply_to_job(job_id):
    student = current_user.student
    if student is None:
        abort(404)
    job = _get_verified_job(job_id)
    if job is None:
        abort(404)
    if not _job_is_open(job, date.today()):
        flash("Applications are closed for this job.", "error")
        return redirect(url_for("auth.job_detail", job_id=job.id))

    existing_application = db.session.execute(
        db.select(Application.id).filter_by(student_id=student.id, job_id=job.id)
    ).scalar_one_or_none()
    if existing_application is not None:
        flash("You have already applied for this job.", "error")
        return redirect(url_for("auth.job_detail", job_id=job.id))

    form = JobApplicationForm()
    if not form.validate_on_submit():
        return _render_job_detail(
            job,
            student,
            application_form=form,
            active_dialog="apply",
        )

    resume_url = (form.resume_url.data or "").strip() or None
    if not resume_url and not student.resume_storage_name:
        form.resume_url.errors.append(
            "Add a link to your resume or upload a PDF to your profile before applying."
        )
        return _render_job_detail(
            job,
            student,
            application_form=form,
            active_dialog="apply",
        )
    application = Application(
        student_id=student.id,
        job_id=job.id,
        resume_url=resume_url,
        resume_storage_name=student.resume_storage_name if not resume_url else None,
        resume_filename=student.resume_filename if not resume_url else None,
        status=ApplicationStatus.SUBMITTED,
    )
    db.session.add(application)
    if resume_url:
        student.resume_url = resume_url
    try:
        db.session.flush()
        db.session.add(
            ApplicationStatusHistory(
                application_id=application.id,
                status=ApplicationStatus.SUBMITTED,
                changed_at=application.applied_at,
                note="Application submitted",
            )
        )
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        existing_application = db.session.execute(
            db.select(Application.id).filter_by(student_id=student.id, job_id=job.id)
        ).scalar_one_or_none()
        if existing_application is not None:
            flash("You have already applied for this job.", "error")
        else:
            current_app.logger.exception(
                "Could not submit application for job %s by student %s", job.id, student.id
            )
            flash("We couldn't submit your application. Please try again.", "error")
    else:
        flash("Your application has been submitted.", "success")
    return redirect(url_for("auth.job_detail", job_id=job.id))


@auth.get("/applications")
@role_required(UserRole.STUDENT)
def my_applications():
    student = current_user.student
    if student is None:
        abort(404)

    filter_value = request.args.get("status", "all")
    status_filter = None
    if filter_value != "all":
        try:
            status_filter = ApplicationStatus(filter_value)
        except ValueError:
            abort(400)

    count_rows = db.session.execute(
        db.select(Application.status, func.count(Application.id))
        .where(Application.student_id == student.id)
        .group_by(Application.status)
    ).all()
    status_counts = {status: count for status, count in count_rows}
    total_count = sum(status_counts.values())

    statement = (
        db.select(Application)
        .options(
            joinedload(Application.job).joinedload(Job.company),
            selectinload(Application.status_history),
        )
        .where(Application.student_id == student.id)
    )
    if status_filter is not None:
        statement = statement.where(Application.status == status_filter)
    statement = statement.order_by(Application.applied_at.desc(), Application.id.desc())
    applications = db.session.scalars(statement).all()

    selected_id = request.args.get("selected")
    selected_application = None
    if selected_id is not None:
        try:
            selected_id = int(selected_id)
        except ValueError:
            abort(400)
        selected_application = next(
            (application for application in applications if application.id == selected_id),
            None,
        )
        if selected_application is None:
            abort(404)
    elif applications:
        selected_application = applications[0]

    timeline = (
        _application_timeline(selected_application) if selected_application is not None else []
    )
    return render_template(
        "my_applications.html",
        applications=applications,
        selected_application=selected_application,
        timeline=timeline,
        status_order=APPLICATION_STATUS_ORDER,
        status_labels=APPLICATION_STATUS_LABELS,
        status_counts=status_counts,
        status_filter=filter_value,
        status_filter_label=(
            APPLICATION_STATUS_LABELS[status_filter] if status_filter is not None else "All"
        ),
        total_count=total_count,
    )


@auth.post("/jobs/<int:job_id>/report")
@role_required(UserRole.STUDENT)
def report_job(job_id):
    student = current_user.student
    if student is None:
        abort(404)
    job = _get_verified_job(job_id)
    if job is None:
        abort(404)

    existing_report = db.session.execute(
        db.select(JobReport.id).filter_by(student_id=student.id, job_id=job.id)
    ).scalar_one_or_none()
    if existing_report is not None:
        flash("You have already reported this job.", "error")
        return redirect(url_for("auth.job_detail", job_id=job.id))

    form = JobReportForm()
    if not form.validate_on_submit():
        return _render_job_detail(
            job,
            student,
            report_form=form,
            active_dialog="report",
        )

    report = JobReport(
        student_id=student.id,
        job_id=job.id,
        reason=form.reason.data,
        details=form.details.data.strip() if form.details.data else None,
    )
    db.session.add(report)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        existing_report = db.session.execute(
            db.select(JobReport.id).filter_by(student_id=student.id, job_id=job.id)
        ).scalar_one_or_none()
        if existing_report is not None:
            flash("You have already reported this job.", "error")
        else:
            current_app.logger.exception("Could not save report for job %s", job.id)
            flash("We couldn't submit your report. Please try again.", "error")
    else:
        flash("Thanks for reporting this job. Our team will review it.", "success")
    return redirect(url_for("auth.job_detail", job_id=job.id))


@auth.post("/jobs/<int:job_id>/save")
@role_required(UserRole.STUDENT)
def toggle_saved_job(job_id):
    student = current_user.student
    if student is None:
        abort(404)

    today = date.today()
    job = db.session.execute(
        db.select(Job)
        .join(Company)
        .where(
            Job.id == job_id,
            Job.is_active.is_(True),
            Company.is_verified.is_(True),
            or_(Job.deadline.is_(None), Job.deadline >= today),
        )
    ).scalar_one_or_none()
    if job is None:
        abort(404)

    saved_job = db.session.execute(
        db.select(SavedJob).filter_by(student_id=student.id, job_id=job.id)
    ).scalar_one_or_none()
    if saved_job is None:
        db.session.add(SavedJob(student_id=student.id, job_id=job.id))
        message = "Job saved."
    else:
        db.session.delete(saved_job)
        message = "Job removed from saved jobs."

    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        current_app.logger.exception("Could not update saved job %s for student %s", job.id, student.id)
        flash("We couldn't update this saved job. Please try again.", "error")
    else:
        flash(message, "success")

    search_query = request.form.get("q", "").strip()[:120]
    sort_option = request.form.get("sort", "newest")
    if sort_option not in {"newest", "pay", "closing"}:
        sort_option = "newest"
    try:
        page = max(1, int(request.form.get("page", "1")))
    except ValueError:
        page = 1

    redirect_values = {
        "q": search_query or None,
        "sort": sort_option,
        "page": page,
    }
    if request.form.get("filters_applied") == "1":
        redirect_values.update(
            {
                "filters_applied": "1",
                "job_type": [
                    value
                    for value in request.form.getlist("job_type")
                    if value in JOB_TYPES
                ],
                "work_mode": [
                    value
                    for value in request.form.getlist("work_mode")
                    if value in WORK_MODES
                ],
            }
        )
    if request.form.get("return_to") == "details":
        return redirect(url_for("auth.job_detail", job_id=job.id))
    return redirect(url_for("auth.job_search", **redirect_values))


@auth.get("/recruiter")
@role_required(UserRole.RECRUITER)
def recruiter_dashboard():
    company = current_user.company
    if company is None:
        abort(404)

    today = date.today()
    jobs = db.session.scalars(
        db.select(Job)
        .where(Job.company_id == company.id)
        .order_by(Job.created_at.desc(), Job.id.desc())
    ).all()
    application_counts = dict(
        db.session.execute(
            db.select(Application.job_id, func.count(Application.id))
            .join(Job, Application.job_id == Job.id)
            .where(Job.company_id == company.id)
            .group_by(Application.job_id)
        ).all()
    )
    open_jobs = [job for job in jobs if _job_is_open(job, today)]
    closed_jobs = [job for job in jobs if not _job_is_open(job, today)]
    total_applications = sum(application_counts.values())
    return render_template(
        "recruiter_dashboard.html",
        company=company,
        open_jobs=open_jobs,
        closed_jobs=closed_jobs,
        application_counts=application_counts,
        total_applications=total_applications,
        today=today,
    )


@auth.get("/recruiter/applicants")
@role_required(UserRole.RECRUITER)
def recruiter_applicants():
    company = current_user.company
    if company is None:
        abort(404)

    jobs = db.session.scalars(
        db.select(Job)
        .where(Job.company_id == company.id)
        .order_by(Job.created_at.desc(), Job.id.desc())
    ).all()
    jobs_by_id = {job.id: job for job in jobs}

    selected_job_id = None
    raw_job_id = request.args.get("job_id", "").strip()
    if raw_job_id:
        try:
            selected_job_id = int(raw_job_id)
        except ValueError:
            abort(404)
        if selected_job_id not in jobs_by_id:
            abort(404)

    status_filter = request.args.get("status", "all").casefold()
    valid_status_values = {status.value for status in APPLICATION_STATUS_ORDER}
    if status_filter not in valid_status_values and status_filter != "all":
        status_filter = "all"
    status_enum = (
        ApplicationStatus(status_filter) if status_filter != "all" else None
    )
    statement = (
        db.select(Application)
        .join(Job, Application.job_id == Job.id)
        .options(
            joinedload(Application.student),
            joinedload(Application.job),
            selectinload(Application.status_history),
        )
        .where(Job.company_id == company.id)
        .order_by(Application.applied_at.desc(), Application.id.desc())
    )
    if selected_job_id is not None:
        statement = statement.where(Application.job_id == selected_job_id)
    all_applications = db.session.scalars(statement).all()

    available_skills = sorted(
        {
            skill
            for application in all_applications
            for skill in _parse_student_skills(application.student.skills)
        },
        key=str.casefold,
    )
    selected_skill = request.args.get("skill", "").strip()[:100]
    normalized_available_skills = {skill.casefold() for skill in available_skills}
    if selected_skill.casefold() not in normalized_available_skills:
        selected_skill = ""

    applications = all_applications
    if status_enum is not None:
        applications = [
            application
            for application in applications
            if application.status is status_enum
        ]
    if selected_skill:
        normalized_skill = selected_skill.casefold()
        applications = [
            application
            for application in applications
            if normalized_skill
            in {skill.casefold() for skill in _parse_student_skills(application.student.skills)}
        ]

    status_counts = {
        status: sum(application.status is status for application in all_applications)
        for status in APPLICATION_STATUS_ORDER
    }
    return render_template(
        "recruiter_applicants.html",
        company=company,
        jobs=jobs,
        selected_job_id=selected_job_id,
        selected_job=jobs_by_id.get(selected_job_id),
        applications=applications,
        applicant_skills={
            application.id: _parse_student_skills(application.student.skills)
            for application in applications
        },
        status_order=APPLICATION_STATUS_ORDER,
        status_labels=APPLICATION_STATUS_LABELS,
        status_counts=status_counts,
        status_filter=status_filter,
        status_filter_label=(
            APPLICATION_STATUS_LABELS[status_enum] if status_enum is not None else "All"
        ),
        skill_options=available_skills,
        selected_skill=selected_skill,
        applicant_count=len(all_applications),
    )


@auth.post("/recruiter/applications/<int:application_id>/status")
@role_required(UserRole.RECRUITER)
def update_application_status(application_id):
    company = current_user.company
    if company is None:
        abort(404)
    application = _get_company_application(company.id, application_id)
    if application is None:
        abort(404)

    form = ApplicationStatusForm()
    if not form.validate_on_submit():
        _flash_form_errors(form)
        return redirect(
            url_for("auth.recruiter_applicants", job_id=application.job_id)
        )

    new_status = ApplicationStatus(form.status.data)
    if new_status is application.status:
        flash("That applicant already has this status.", "error")
        return redirect(
            url_for("auth.recruiter_applicants", job_id=application.job_id)
        )

    application.status = new_status
    db.session.add(
        ApplicationStatusHistory(
            application_id=application.id,
            status=new_status,
            changed_at=utc_now(),
            note="Status updated by recruiter",
        )
    )
    try:
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        current_app.logger.exception(
            "Could not update application %s for company %s", application.id, company.id
        )
        flash("We couldn't update the applicant status. Please try again.", "error")
    else:
        flash("Applicant status updated.", "success")
    return redirect(url_for("auth.recruiter_applicants", job_id=application.job_id))


@auth.route("/company/profile", methods=["GET", "POST"])
@role_required(UserRole.RECRUITER)
def company_profile():
    company = current_user.company
    if company is None:
        abort(404)

    form = CompanyProfileForm()
    if request.method == "POST":
        if form.validate_on_submit():
            company.name = form.name.data.strip()
            company.website = (form.website.data or "").strip() or None
            company.industry = (form.industry.data or "").strip() or None
            company.location = (form.location.data or "").strip() or None
            company.description = (form.description.data or "").strip() or None
            try:
                db.session.commit()
            except SQLAlchemyError:
                db.session.rollback()
                current_app.logger.exception("Could not update company profile %s", company.id)
                flash("We couldn't save your company profile. Please try again.", "error")
            else:
                flash("Company profile updated.", "success")
                return redirect(url_for("auth.company_profile"))
    else:
        form.name.data = company.name
        form.website.data = company.website
        form.industry.data = company.industry
        form.location.data = company.location
        form.description.data = company.description
    return render_template("company_profile.html", company=company, form=form)


@auth.route("/jobs/new", methods=["GET", "POST"])
@role_required(UserRole.RECRUITER)
def create_job():
    company = current_user.company
    if company is None:
        abort(404)
    if request.method == "POST" and not company.is_verified:
        abort(403)

    form = JobForm()
    if request.method == "POST" and form.validate_on_submit():
        job = Job(
            company_id=company.id,
            title=form.title.data.strip(),
            description=form.description.data.strip(),
            job_type=JobType(form.job_type.data),
            work_mode=WorkMode(form.work_mode.data),
            location=(form.location.data or "").strip() or None,
            compensation=(form.compensation.data or "").strip() or None,
            skills=(form.skills.data or "").strip() or None,
            deadline=form.deadline.data,
            eligibility=(form.eligibility.data or "").strip() or None,
            is_active=True,
        )
        db.session.add(job)
        try:
            db.session.commit()
        except SQLAlchemyError:
            db.session.rollback()
            current_app.logger.exception("Could not create job for company %s", company.id)
            flash("We couldn't publish the job. Please try again.", "error")
        else:
            flash("Job published.", "success")
            return redirect(url_for("auth.recruiter_dashboard"))
    elif request.method == "POST":
        _flash_form_errors(form)

    return render_template(
        "job_form.html",
        company=company,
        form=form,
        page_title="Post a Job",
        submit_label="Publish job",
        can_publish=company.is_verified,
    )


@auth.route("/jobs/<int:job_id>/edit", methods=["GET", "POST"])
@role_required(UserRole.RECRUITER)
def edit_job(job_id):
    company = current_user.company
    if company is None:
        abort(404)
    job = _get_owned_job(company.id, job_id)
    if job is None:
        abort(404)

    form = JobForm()
    if request.method == "POST" and form.validate_on_submit():
        job.title = form.title.data.strip()
        job.description = form.description.data.strip()
        job.job_type = JobType(form.job_type.data)
        job.work_mode = WorkMode(form.work_mode.data)
        job.location = (form.location.data or "").strip() or None
        job.compensation = (form.compensation.data or "").strip() or None
        job.skills = (form.skills.data or "").strip() or None
        job.deadline = form.deadline.data
        job.eligibility = (form.eligibility.data or "").strip() or None
        try:
            db.session.commit()
        except SQLAlchemyError:
            db.session.rollback()
            current_app.logger.exception("Could not update job %s for company %s", job.id, company.id)
            flash("We couldn't save your job changes. Please try again.", "error")
        else:
            flash("Job updated.", "success")
            return redirect(url_for("auth.recruiter_dashboard"))
    elif request.method == "POST":
        _flash_form_errors(form)
    else:
        form.title.data = job.title
        form.description.data = job.description
        form.job_type.data = job.job_type.value
        form.work_mode.data = job.work_mode.value
        form.location.data = job.location
        form.compensation.data = job.compensation
        form.skills.data = job.skills
        form.deadline.data = job.deadline
        form.eligibility.data = job.eligibility

    return render_template(
        "job_form.html",
        company=company,
        form=form,
        job=job,
        page_title="Edit Job",
        submit_label="Save changes",
        can_publish=True,
    )


@auth.post("/jobs/<int:job_id>/close")
@role_required(UserRole.RECRUITER)
def close_job(job_id):
    company = current_user.company
    if company is None:
        abort(404)
    job = _get_owned_job(company.id, job_id)
    if job is None:
        abort(404)
    if not job.is_active:
        flash("This job is already closed.", "error")
        return redirect(url_for("auth.recruiter_dashboard"))

    job.is_active = False
    try:
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        current_app.logger.exception("Could not close job %s for company %s", job.id, company.id)
        flash("We couldn't close the job. Please try again.", "error")
    else:
        flash("Job closed. It is no longer visible to students.", "success")
    return redirect(url_for("auth.recruiter_dashboard"))


@auth.get("/admin")
@role_required(UserRole.ADMIN)
def admin_dashboard():
    pending_companies = db.session.scalars(
        db.select(Company)
        .join(User, Company.user_id == User.id)
        .options(joinedload(Company.user))
        .where(Company.approval_status == CompanyApprovalStatus.PENDING)
        .order_by(User.created_at.desc(), Company.id.desc())
    ).all()

    open_reports = db.session.scalars(
        db.select(JobReport)
        .options(
            joinedload(JobReport.job).joinedload(Job.company),
            joinedload(JobReport.student),
        )
        .where(JobReport.status == JobReportStatus.OPEN)
        .order_by(JobReport.reported_at.desc(), JobReport.id.desc())
    ).all()
    reports_by_job = {}
    for report in open_reports:
        group = reports_by_job.setdefault(
            report.job_id,
            {"job": report.job, "reports": []},
        )
        group["reports"].append(report)

    user_search = request.args.get("user_search", "").strip()[:255]
    users_statement = db.select(User).where(
        User.role.in_((UserRole.STUDENT, UserRole.RECRUITER))
    )
    if user_search:
        users_statement = users_statement.where(User.email.ilike(f"%{user_search}%"))
    users = db.session.scalars(
        users_statement.order_by(User.created_at.desc(), User.id.desc()).limit(30)
    ).all()

    return render_template(
        "admin_panel.html",
        pending_companies=pending_companies,
        reported_jobs=list(reports_by_job.values()),
        pending_approval_count=db.session.scalar(
            db.select(func.count(Company.id)).where(
                Company.approval_status == CompanyApprovalStatus.PENDING
            )
        ),
        reported_listing_count=db.session.scalar(
            db.select(func.count(func.distinct(JobReport.job_id))).where(
                JobReport.status == JobReportStatus.OPEN
            )
        ),
        verified_company_count=db.session.scalar(
            db.select(func.count(Company.id)).where(Company.is_verified.is_(True))
        ),
        active_student_count=db.session.scalar(
            db.select(func.count(User.id)).where(
                User.role == UserRole.STUDENT,
                User.is_active.is_(True),
            )
        ),
        users=users,
        user_search=user_search,
    )


@auth.post("/admin/companies/<int:company_id>/review")
@role_required(UserRole.ADMIN)
def review_company(company_id):
    company = db.session.get(Company, company_id)
    if company is None or company.approval_status is not CompanyApprovalStatus.PENDING:
        abort(404)

    form = AdminCompanyReviewForm()
    if not form.validate_on_submit():
        _flash_form_errors(form)
        return redirect(url_for("auth.admin_dashboard", _anchor="approvals"))

    if form.decision.data == "approve":
        company.approval_status = CompanyApprovalStatus.APPROVED
        company.is_verified = True
        message = f"{company.name} has been approved."
    else:
        company.approval_status = CompanyApprovalStatus.REJECTED
        company.is_verified = False
        message = f"{company.name} has been rejected."

    try:
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        current_app.logger.exception("Could not review company %s", company_id)
        flash("We couldn't save the company decision. Please try again.", "error")
    else:
        flash(message, "success")
    return redirect(url_for("auth.admin_dashboard", _anchor="approvals"))


@auth.post("/admin/reports/<int:job_id>/action")
@role_required(UserRole.ADMIN)
def moderate_reported_job(job_id):
    job = db.session.get(Job, job_id)
    if job is None:
        abort(404)
    reports = db.session.scalars(
        db.select(JobReport).where(
            JobReport.job_id == job_id,
            JobReport.status == JobReportStatus.OPEN,
        )
    ).all()
    if not reports:
        abort(404)

    form = AdminReportActionForm()
    if not form.validate_on_submit():
        _flash_form_errors(form)
        return redirect(url_for("auth.admin_dashboard", _anchor="reported"))

    if form.action.data == "remove":
        job.is_active = False
        report_status = JobReportStatus.REMOVED
        message = f"{job.title} was removed from listings."
    else:
        report_status = JobReportStatus.DISMISSED
        message = f"Reports for {job.title} were dismissed."
    for report in reports:
        report.status = report_status

    try:
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        current_app.logger.exception("Could not moderate reports for job %s", job_id)
        flash("We couldn't save the report decision. Please try again.", "error")
    else:
        flash(message, "success")
    return redirect(url_for("auth.admin_dashboard", _anchor="reported"))


@auth.post("/admin/users/<int:user_id>/action")
@role_required(UserRole.ADMIN)
def moderate_user(user_id):
    user = db.session.get(User, user_id)
    if user is None or user.role not in (UserRole.STUDENT, UserRole.RECRUITER):
        abort(404)

    form = AdminUserActionForm()
    if not form.validate_on_submit():
        _flash_form_errors(form)
        return redirect(url_for("auth.admin_dashboard", _anchor="users"))

    if form.action.data == "block":
        if not user.is_active:
            flash("This account is already blocked.", "error")
            return redirect(url_for("auth.admin_dashboard", _anchor="users"))
        user.is_active = False
        message = f"{user.email} has been blocked."
    else:
        if user.is_active:
            flash("This account is already active.", "error")
            return redirect(url_for("auth.admin_dashboard", _anchor="users"))
        user.is_active = True
        message = f"{user.email} has been unblocked."

    try:
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        current_app.logger.exception("Could not change active state for user %s", user_id)
        flash("We couldn't update the user account. Please try again.", "error")
    else:
        flash(message, "success")
    return redirect(url_for("auth.admin_dashboard", _anchor="users"))
