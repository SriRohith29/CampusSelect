import io
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from campushire import create_app
from campushire.extensions import db
from campushire.models import (
    Application,
    Company,
    Job,
    JobType,
    SavedJob,
    Student,
    StudentLink,
    StudentProject,
    User,
    UserRole,
    WorkMode,
)


class StudentProfileTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = TemporaryDirectory()
        self.resume_directory = Path(self.temp_dir.name) / "private-resumes"
        self.app = create_app(
            {
                "TESTING": True,
                "SECRET_KEY": "test-secret",
                "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
                "WTF_CSRF_ENABLED": False,
                "PRIVATE_RESUME_FOLDER": str(self.resume_directory),
            }
        )
        self.client = self.app.test_client()
        with self.app.app_context():
            db.create_all()
            student_user = User(email="student@example.test", role=UserRole.STUDENT)
            student_user.set_password("secure-password-123")
            student_user.student = Student(full_name="Jordan Lee")
            other_student = User(email="other@example.test", role=UserRole.STUDENT)
            other_student.set_password("other-password-123")
            other_student.student = Student(full_name="Other Student")
            recruiter = User(email="recruiter@example.test", role=UserRole.RECRUITER)
            recruiter.set_password("recruiter-password")
            recruiter.company = Company(name="Verified Labs", is_verified=True)
            other_recruiter = User(email="other-recruiter@example.test", role=UserRole.RECRUITER)
            other_recruiter.set_password("recruiter-password")
            other_recruiter.company = Company(name="Other Labs", is_verified=True)
            job = Job(
                company=recruiter.company,
                title="Software Intern",
                description="Help build web applications.",
                job_type=JobType.INTERNSHIP,
                work_mode=WorkMode.REMOTE,
            )
            db.session.add_all([student_user, other_student, recruiter, other_recruiter])
            db.session.commit()
            self.student_id = student_user.student.id
            self.other_student_id = other_student.student.id
            self.student_user_id = student_user.id
            self.recruiter_user_id = recruiter.id
            self.other_recruiter_user_id = other_recruiter.id
            self.job_id = job.id
        self.client.post(
            "/auth/login",
            data={"email": "student@example.test", "password": "secure-password-123"},
        )

    def tearDown(self):
        with self.app.app_context():
            db.session.remove()
            db.drop_all()
            db.engine.dispose()
        self.temp_dir.cleanup()

    def upload_resume(
        self,
        content=b"%PDF-1.7\nresume contents",
        filename="Jordan Resume.pdf",
        follow_redirects=False,
    ):
        response = self.client.post(
            "/auth/profile/resume",
            data={"resume": (io.BytesIO(content), filename)},
            content_type="multipart/form-data",
            follow_redirects=follow_redirects,
        )
        for request_response in [*response.history, response]:
            request_response.request.environ["wsgi.input"].close()
        return response

    def test_profile_edits_projects_links_and_ownership(self):
        profile = self.client.get("/auth/profile")
        self.assertEqual(profile.status_code, 200)
        self.assertIn(b"Personal details", profile.data)
        self.assertIn(b"Projects", profile.data)
        self.assertIn(b'value="Jordan Lee"', profile.data)

        updated = self.client.post(
            "/auth/profile",
            data={
                "form_name": "profile",
                "full_name": "Jordan Lee",
                "university": "North Campus University",
                "major": "Computer Science",
                "graduation_year": "2028",
                "bio": "Aspiring software engineer.",
                "skills": "Python, SQL, accessibility",
                "resume_url": "https://example.test/jordan-resume.pdf",
            },
            follow_redirects=True,
        )
        self.assertIn(b"Your profile has been updated.", updated.data)
        self.assertIn(b'value="North Campus University"', updated.data)

        added_project = self.client.post(
            "/auth/profile/projects",
            data={
                "title": "Campus Planner",
                "description": "A student scheduling tool.",
                "technologies": "Flask, SQLite",
                "project_url": "https://github.com/jordan/planner",
            },
        )
        self.assertEqual(added_project.status_code, 302)
        added_link = self.client.post(
            "/auth/profile/links",
            data={"label": "GitHub", "url": "https://github.com/jordan"},
        )
        self.assertEqual(added_link.status_code, 302)

        with self.app.app_context():
            student = db.session.get(Student, self.student_id)
            project = db.session.execute(db.select(StudentProject)).scalar_one()
            link = db.session.execute(db.select(StudentLink)).scalar_one()
            self.assertEqual(student.university, "North Campus University")
            self.assertEqual(student.graduation_year, 2028)
            self.assertEqual(student.skills, "Python, SQL, accessibility")
            self.assertEqual(project.title, "Campus Planner")
            self.assertEqual(link.label, "GitHub")
            project_id = project.id
            link_id = link.id

        self.client.post(
            f"/auth/profile/projects/{project_id}",
            data={
                "title": "Campus Planner 2",
                "description": "Updated project.",
                "technologies": "Flask",
                "project_url": "",
            },
        )
        self.client.post(
            f"/auth/profile/links/{link_id}",
            data={"label": "Portfolio", "url": "https://jordan.example.test"},
        )
        self.client.post("/auth/logout")
        self.client.post(
            "/auth/login",
            data={"email": "other@example.test", "password": "other-password-123"},
        )
        unauthorized = self.client.post(
            f"/auth/profile/projects/{project_id}",
            data={
                "title": "Stolen edit",
                "description": "",
                "technologies": "",
                "project_url": "",
            },
        )
        self.assertEqual(unauthorized.status_code, 404)
        self.assertEqual(
            self.client.get("/auth/profile").status_code,
            200,
        )
        with self.app.app_context():
            self.assertEqual(db.session.get(StudentProject, project_id).title, "Campus Planner 2")
            self.assertEqual(db.session.get(StudentLink, link_id).label, "Portfolio")

    def test_private_pdf_size_validation_download_and_application_access(self):
        valid_content = b"%PDF-1.7\n" + b"x" * (2 * 1024 * 1024 - 9)
        uploaded = self.upload_resume(valid_content)
        self.assertEqual(uploaded.status_code, 302)
        with self.app.app_context():
            student = db.session.get(Student, self.student_id)
            storage_name = student.resume_storage_name
            saved_path = self.resume_directory / storage_name
            self.assertTrue(saved_path.is_file())
            self.assertEqual(saved_path.stat().st_size, 2 * 1024 * 1024)
            self.assertEqual(student.resume_filename, "Jordan_Resume.pdf")

        own_download = self.client.get(f"/auth/resumes/{storage_name}")
        self.assertEqual(own_download.status_code, 200)
        self.assertEqual(own_download.mimetype, "application/pdf")
        self.assertEqual(own_download.headers["Cache-Control"], "private, no-store")
        own_download.close()

        bad_extension = self.upload_resume(b"%PDF-1.7\n", "resume.txt", follow_redirects=True)
        self.assertIn(b"must be PDF files", bad_extension.data)
        invalid_signature = self.upload_resume(b"not a pdf", "resume.pdf", follow_redirects=True)
        self.assertIn(b"not a valid PDF", invalid_signature.data)
        oversized = self.upload_resume(
            b"%PDF-" + b"x" * (2 * 1024 * 1024 - 4),
            follow_redirects=True,
        )
        self.assertIn(b"2 MB or smaller", oversized.data)

        with self.app.app_context():
            student = db.session.get(Student, self.student_id)
            self.assertEqual(student.resume_storage_name, storage_name)
        applied = self.client.post(
            f"/auth/jobs/{self.job_id}/apply",
            data={"resume_url": ""},
        )
        self.assertEqual(applied.status_code, 302)
        with self.app.app_context():
            application = db.session.execute(db.select(Application)).scalar_one()
            self.assertEqual(application.resume_storage_name, storage_name)

        self.client.post("/auth/logout")
        self.assertEqual(
            self.client.get(f"/auth/resumes/{storage_name}").status_code,
            302,
        )
        self.client.post(
            "/auth/login",
            data={"email": "recruiter@example.test", "password": "recruiter-password"},
        )
        recruiter_download = self.client.get(f"/auth/resumes/{storage_name}")
        self.assertEqual(recruiter_download.status_code, 200)
        recruiter_download.close()
        self.client.post("/auth/logout")
        self.client.post(
            "/auth/login",
            data={"email": "other-recruiter@example.test", "password": "recruiter-password"},
        )
        self.assertEqual(self.client.get(f"/auth/resumes/{storage_name}").status_code, 404)
        self.client.post("/auth/logout")
        self.client.post(
            "/auth/login",
            data={"email": "other@example.test", "password": "other-password-123"},
        )
        self.assertEqual(self.client.get(f"/auth/resumes/{storage_name}").status_code, 404)

    def test_password_change_and_account_deletion_remove_private_data(self):
        self.upload_resume()
        with self.app.app_context():
            storage_name = db.session.get(Student, self.student_id).resume_storage_name
            project = StudentProject(student_id=self.student_id, title="Project")
            link = StudentLink(student_id=self.student_id, label="Portfolio", url="https://example.test")
            db.session.add_all([project, link, SavedJob(student_id=self.student_id, job_id=self.job_id)])
            db.session.commit()

        wrong_password = self.client.post(
            "/auth/profile/password",
            data={
                "current_password": "wrong-password",
                "new_password": "new-password-123",
                "confirm_password": "new-password-123",
            },
            follow_redirects=True,
        )
        self.assertIn(b"current password is incorrect", wrong_password.data)
        changed = self.client.post(
            "/auth/profile/password",
            data={
                "current_password": "secure-password-123",
                "new_password": "new-password-123",
                "confirm_password": "new-password-123",
            },
            follow_redirects=True,
        )
        self.assertIn(b"Your password has been changed.", changed.data)
        with self.app.app_context():
            user = db.session.get(User, self.student_user_id)
            self.assertTrue(user.check_password("new-password-123"))
            self.assertFalse(user.check_password("secure-password-123"))

        wrong_confirmation = self.client.post(
            "/auth/profile/delete-account",
            data={"current_password": "new-password-123", "confirmation": "delete"},
            follow_redirects=True,
        )
        self.assertIn(b"exactly to confirm account deletion", wrong_confirmation.data)
        with self.app.app_context():
            self.assertIsNotNone(db.session.get(User, self.student_user_id))

        deleted = self.client.post(
            "/auth/profile/delete-account",
            data={"current_password": "new-password-123", "confirmation": "DELETE"},
        )
        self.assertEqual(deleted.status_code, 302)
        self.assertEqual(deleted.headers["Location"], "/auth/login")
        self.assertFalse((self.resume_directory / storage_name).exists())
        with self.app.app_context():
            self.assertIsNone(db.session.get(User, self.student_user_id))
            self.assertEqual(db.session.execute(db.select(Application)).scalars().all(), [])
            self.assertEqual(
                db.session.execute(
                    db.select(StudentProject).where(StudentProject.student_id == self.student_id)
                ).scalars().all(),
                [],
            )
            self.assertEqual(
                db.session.execute(
                    db.select(StudentLink).where(StudentLink.student_id == self.student_id)
                ).scalars().all(),
                [],
            )
            self.assertEqual(
                db.session.execute(
                    db.select(SavedJob).where(SavedJob.student_id == self.student_id)
                ).scalars().all(),
                [],
            )

    def test_profile_routes_are_student_only_and_csrf_protected(self):
        self.client.post("/auth/logout")
        self.client.post(
            "/auth/login",
            data={"email": "recruiter@example.test", "password": "recruiter-password"},
        )
        self.assertEqual(self.client.get("/auth/profile").status_code, 403)
        self.client.post("/auth/logout")

        csrf_app = create_app(
            {
                "TESTING": True,
                "SECRET_KEY": "test-secret",
                "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
                "WTF_CSRF_ENABLED": True,
                "PRIVATE_RESUME_FOLDER": str(self.resume_directory),
            }
        )
        with csrf_app.app_context():
            db.create_all()
            user = User(email="csrf-student@example.test", role=UserRole.STUDENT)
            user.set_password("secure-password-123")
            user.student = Student(full_name="CSRF Student")
            db.session.add(user)
            db.session.commit()
        csrf_client = csrf_app.test_client()
        csrf_client.post(
            "/auth/login",
            data={"email": "csrf-student@example.test", "password": "secure-password-123"},
        )
        response = csrf_client.post("/auth/profile", data={"full_name": "Updated"})
        self.assertEqual(response.status_code, 400)
        with csrf_app.app_context():
            db.session.remove()
            db.drop_all()
            db.engine.dispose()


if __name__ == "__main__":
    unittest.main()
