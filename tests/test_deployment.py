import os
import unittest
from unittest.mock import patch

from campushire import create_app
from campushire.extensions import db


class DeploymentConfigurationTests(unittest.TestCase):
    @patch.dict(os.environ, {"DATABASE_URL": "postgres://user:pass@db.example.test/portal"})
    def test_render_postgres_url_is_normalized_for_psycopg(self):
        app = create_app({"TESTING": True, "SECRET_KEY": "test-secret"})
        self.assertEqual(
            app.config["SQLALCHEMY_DATABASE_URI"],
            "postgresql+psycopg://user:pass@db.example.test/portal",
        )
        self.assertTrue(app.config["SQLALCHEMY_ENGINE_OPTIONS"]["pool_pre_ping"])
        self.assertTrue(app.config["SESSION_COOKIE_HTTPONLY"])
        self.assertEqual(app.config["SESSION_COOKIE_SAMESITE"], "Lax")

    def test_health_check_verifies_a_database_connection(self):
        app = create_app(
            {
                "TESTING": True,
                "SECRET_KEY": "test-secret",
                "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
            }
        )
        try:
            response = app.test_client().get("/healthz")
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json, {"status": "ok"})
        finally:
            with app.app_context():
                db.session.remove()
                db.engine.dispose()


if __name__ == "__main__":
    unittest.main()
