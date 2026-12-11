import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from campushire import create_app
from campushire.extensions import db
from campushire.models import (
    Application,
    ApplicationStatus,
    ApplicationStatusHistory,
    Company,
    Job,
    JobType,
    Student,
    User,
    UserRole,
    WorkMode,
)


class RecruiterApplicantReviewTests(unittest.TestCase):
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
            recruiter = User(email="recruiter@example.test", role=UserRole.RECRUITER)
            recruiter.set_password("recruiter-password")
            recruiter.company = Company(name="Northstar Labs", is_verified=True)
            other_recruiter = User(email="other-recruiter@example.test", role=UserRole.RECRUITER)
            other_recruiter.set_password("other-recruiter-password")
            other_recruiter.company = Company(name="Other Company", is_verified=True)
            first_student = User(email="first-student@example.test", role=UserRole.STUDENT)
            first_student.set_password("student-password")
            first_student.student = Student(
                full_name="Ananya Sharma",
                university="IIT Delhi",
                skills="React, TypeScript",
            )
            second_student = User(email="second-student@example.test", role=UserRole.STUDENT)
            second_student.set_password("student-password")
            second_student.student = Student(
                full_name="Rohan Verma",
                university="NIT Surathkal",
                skills="React, Python",
            )
            other_student = User(email="other-student@example.test", role=UserRole.STUDENT)
            other_student.set_password("student-password")
            other_student.student = Student(
                full_name="Private Candidate",
                university="Other University",
                skills="Python",
            )
            own_job = Job(
                company=recruiter.company,
                title="Frontend Engineering Intern",
                description="Build accessible product experiences.",
                job_type=JobType.INTERNSHIP,
                work_mode=WorkMode.HYBRID,
            )
            other_job = Job(
                company=other_recruiter.company,
                title="Confidential Backend Role",
                description="This role belongs to another company.",
                job_type=JobType.FULL_TIME,
                work_mode=WorkMode.REMOTE,
            )
            db.session.add_all(
                [
                    recruiter,
                    other_recruiter,
                    first_student,
                    second_student,
                    other_student,
                ]
            )
            db.session.commit()
            self.company_id = recruiter.company.id
            self.other_company_id = other_recruiter.company.id
            self.own_job_id = own_job.id
            self.other_job_id = other_job.id
            self.first_student_id = first_student.student.id
            self.second_student_id = second_student.student.id
            self.other_student_id = other_student.student.id
            self.private_resume_name = "a" * 32 + ".pdf"
            self.resume_directory.mkdir(parents=True, exist_ok=True)
            (self.resume_directory / self.private_resume_name).write_bytes(
                b"%PDF-1.7\nprivate candidate resume"
            )
            private_application = Application(
                student_id=self.first_student_id,
                job_id=self.own_job_id,
                status=ApplicationStatus.SUBMITTED,
                resume_storage_name=self.private_resume_name,
            )
            external_application = Application(
                student_id=self.second_student_id,
                job_id=self.own_job_id,
                status=ApplicationStatus.INTERVIEW,
                resume_url="https://files.example.test/rohan-resume.pdf",
            )
            other_application = Application(
                student_id=self.other_student_id,
                job_id=self.other_job_id,
                status=ApplicationStatus.SHORTLISTED,
            )
            db.session.add_all(
                [private_application, external_application, other_application]
            )
            db.session.commit()
            self.private_application_id = private_application.id
            self.other_application_id = other_application.id
        self.login_recruiter()

    def tearDown(self):
        with self.app.app_context():
            db.session.remove()
            db.drop_all()
            db.engine.dispose()
        self.temp_dir.cleanup()

    def login_recruiter(self):
        return self.client.post(
            "/auth/login",
            data={"email": "recruiter@example.test", "password": "recruiter-password"},
        )

    def test_applicant_list_is_scoped_and_filters_by_status_and_skill(self):
        response = self.client.get(
            f"/auth/recruiter/applicants?job_id={self.own_job_id}"
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Ananya Sharma", response.data)
        self.assertIn(b"Rohan Verma", response.data)
        self.assertNotIn(b"Private Candidate", response.data)
        self.assertNotIn(b"Confidential Backend Role", response.data)
        self.assertIn(b"React", response.data)
        self.assertIn(b"View resume", response.data)

        by_status = self.client.get(
            f"/auth/recruiter/applicants?job_id={self.own_job_id}&status=interview"
        )
        self.assertIn(b"Rohan Verma", by_status.data)
        self.assertNotIn(b"Ananya Sharma", by_status.data)

        by_skill = self.client.get(
            f"/auth/recruiter/applicants?job_id={self.own_job_id}&skill=TypeScript"
        )
        self.assertIn(b"Ananya Sharma", by_skill.data)
        self.assertNotIn(b"Rohan Verma", by_skill.data)

    def test_foreign_job_and_application_ids_are_not_accessible(self):
        self.assertEqual(
            self.client.get(
                f"/auth/recruiter/applicants?job_id={self.other_job_id}"
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.post(
                f"/auth/recruiter/applications/{self.other_application_id}/status",
                data={"status": "rejected"},
            ).status_code,
            404,
        )

    def test_resume_view_is_inline_and_authorized_to_the_job_owner(self):
        response = self.client.get(
            f"/auth/resumes/{self.private_resume_name}/view"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, "application/pdf")
        self.assertIn("inline", response.headers["Content-Disposition"])
        self.assertEqual(response.headers["Cache-Control"], "private, no-store")
        response.close()

        self.client.post("/auth/logout")
        self.client.post(
            "/auth/login",
            data={
                "email": "other-recruiter@example.test",
                "password": "other-recruiter-password",
            },
        )
        self.assertEqual(
            self.client.get(
                f"/auth/resumes/{self.private_resume_name}/view"
            ).status_code,
            404,
        )

    def test_status_update_records_history_and_student_sees_new_stage(self):
        updated = self.client.post(
            f"/auth/recruiter/applications/{self.private_application_id}/status?job_id={self.own_job_id}",
            data={"status": "reviewing"},
            follow_redirects=True,
        )
        self.assertIn(b"Applicant status updated.", updated.data)
        with self.app.app_context():
            application = db.session.get(Application, self.private_application_id)
            self.assertEqual(application.status, ApplicationStatus.REVIEWING)
            events = db.session.execute(
                db.select(ApplicationStatusHistory).where(
                    ApplicationStatusHistory.application_id == application.id
                )
            ).scalars().all()
            self.assertEqual(len(events), 1)
            self.assertEqual(events[0].status, ApplicationStatus.REVIEWING)
            self.assertEqual(events[0].note, "Status updated by recruiter")

        self.client.post("/auth/logout")
        self.client.post(
            "/auth/login",
            data={"email": "first-student@example.test", "password": "student-password"},
        )
        student_page = self.client.get(
            f"/auth/applications?selected={self.private_application_id}"
        )
        self.assertIn(b"In review", student_page.data)
        self.assertIn(b"Status updated by recruiter", student_page.data)


if __name__ == "__main__":
    unittest.main()
