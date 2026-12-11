import unittest

from campushire import create_app
from campushire.extensions import db
from campushire.models import User, UserRole


class AuthenticationTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app(
            {
                "TESTING": True,
                "SECRET_KEY": "test-secret",
                "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
                "WTF_CSRF_ENABLED": False,
            }
        )
        self.client = self.app.test_client()
        with self.app.app_context():
            db.create_all()

    def tearDown(self):
        with self.app.app_context():
            db.session.remove()
            db.drop_all()
            db.engine.dispose()

    def register(self, role="student", email="student@example.test", **overrides):
        data = {
            "role": role,
            "full_name": "Campus Example",
            "email": email,
            "password": "secure-password-123",
            "terms": "y",
        }
        data.update(overrides)
        return self.client.post("/auth/register", data=data)

    def test_student_registration_hashes_password_and_creates_profile(self):
        response = self.register()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["Location"], "/auth/student")

        with self.app.app_context():
            user = db.session.execute(db.select(User)).scalar_one()
            self.assertEqual(user.role, UserRole.STUDENT)
            self.assertNotEqual(user.password_hash, "secure-password-123")
            self.assertTrue(user.check_password("secure-password-123"))
            self.assertEqual(user.student.full_name, "Campus Example")

    def test_recruiter_registration_creates_company_profile(self):
        response = self.register(role="recruiter", email="recruiter@example.test")
        self.assertEqual(response.headers["Location"], "/auth/recruiter")

        with self.app.app_context():
            user = db.session.execute(db.select(User)).scalar_one()
            self.assertEqual(user.role, UserRole.RECRUITER)
            self.assertEqual(user.company.name, "Campus Example")
            self.assertIsNone(user.student)

    def test_registration_rejects_admin_and_invalid_details(self):
        admin_response = self.register(role="admin", email="admin@example.test")
        self.assertEqual(admin_response.status_code, 200)
        self.assertIn(b"Not a valid choice", admin_response.data)

        invalid_response = self.register(
            email="not-an-email",
            password="short",
            terms="",
        )
        self.assertEqual(invalid_response.status_code, 200)
        self.assertIn(b"Enter a valid email address", invalid_response.data)
        self.assertIn(b"between 8 and 128 characters", invalid_response.data)
        self.assertIn(b"must accept the Terms", invalid_response.data)
        with self.app.app_context():
            self.assertEqual(db.session.execute(db.select(User)).scalars().all(), [])

    def test_duplicate_email_is_rejected(self):
        self.register()
        self.client.post("/auth/logout")
        response = self.register(email="STUDENT@example.test")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"already registered", response.data)

    def test_login_logout_and_role_access(self):
        self.register()
        self.client.post(
            "/auth/logout",
        )
        response = self.client.post(
            "/auth/login",
            data={"email": "STUDENT@example.test", "password": "incorrect-password"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"couldn&#39;t sign you in", response.data)

        response = self.client.post(
            "/auth/login",
            data={"email": "STUDENT@example.test", "password": "secure-password-123"},
        )
        self.assertEqual(response.headers["Location"], "/auth/student")
        self.assertEqual(self.client.get("/auth/recruiter").status_code, 403)
        self.assertEqual(self.client.get("/auth/admin").status_code, 403)

        self.client.post("/auth/logout")
        self.assertEqual(self.client.get("/auth/student").status_code, 302)
        self.assertEqual(self.client.get("/auth/logout").status_code, 405)

    def test_admin_access_is_available_only_to_provisioned_admin(self):
        with self.app.app_context():
            admin = User(email="admin@example.test", role=UserRole.ADMIN)
            admin.set_password("admin-password")
            db.session.add(admin)
            db.session.commit()

        response = self.client.post(
            "/auth/login",
            data={"email": "admin@example.test", "password": "admin-password"},
        )
        self.assertEqual(response.headers["Location"], "/auth/admin")
        self.assertEqual(self.client.get("/auth/admin").status_code, 200)

    def test_create_admin_cli_provisions_an_admin_without_public_registration(self):
        result = self.app.test_cli_runner().invoke(
            args=["create-admin"],
            input="new-admin@example.test\nsecure-admin-password\nsecure-admin-password\n",
        )
        self.assertEqual(result.exit_code, 0, result.output)
        with self.app.app_context():
            admin = db.session.execute(
                db.select(User).filter_by(email="new-admin@example.test")
            ).scalar_one()
            self.assertEqual(admin.role, UserRole.ADMIN)
            self.assertTrue(admin.check_password("secure-admin-password"))

    def test_csrf_rejects_authentication_post_without_token(self):
        csrf_app = create_app(
            {
                "TESTING": True,
                "SECRET_KEY": "test-secret",
                "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
                "WTF_CSRF_ENABLED": True,
            }
        )
        response = csrf_app.test_client().post(
            "/auth/login",
            data={"email": "student@example.test", "password": "password"},
        )
        self.assertEqual(response.status_code, 400)
        with csrf_app.app_context():
            db.engine.dispose()


if __name__ == "__main__":
    unittest.main()
