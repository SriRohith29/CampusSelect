import io
import unittest
from unittest.mock import ANY, patch

from botocore.exceptions import ClientError
from werkzeug.datastructures import FileStorage

from campushire import create_app
from campushire.resume_storage import (
    ResumeStorageError,
    delete_private_resume,
    read_private_resume,
    save_private_resume,
)


class FakeS3Client:
    def __init__(self):
        self.objects = {}
        self.put_calls = []
        self.deleted = []

    def put_object(self, **kwargs):
        self.put_calls.append(kwargs)
        self.objects[(kwargs["Bucket"], kwargs["Key"])] = kwargs["Body"].read()

    def get_object(self, Bucket, Key):
        try:
            content = self.objects[(Bucket, Key)]
        except KeyError as exc:
            raise ClientError(
                {"Error": {"Code": "NoSuchKey", "Message": "Missing key"}},
                "GetObject",
            ) from exc
        return {"Body": io.BytesIO(content)}

    def delete_object(self, Bucket, Key):
        self.deleted.append((Bucket, Key))
        self.objects.pop((Bucket, Key), None)


class ResumeStorageTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app(
            {
                "TESTING": True,
                "SECRET_KEY": "test-secret",
                "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
                "RESUME_STORAGE_BACKEND": "s3",
                "RESUME_S3_BUCKET": "campushire-private",
                "RESUME_S3_REGION": "auto",
                "RESUME_S3_ENDPOINT_URL": "https://objects.example.test",
                "RESUME_S3_PREFIX": "private/resumes",
            }
        )
        self.storage_name = "a" * 32 + ".pdf"
        self.fake_s3 = FakeS3Client()
        self.s3_client_patch = patch(
            "campushire.resume_storage.boto3.client",
            return_value=self.fake_s3,
        )
        self.mock_client = self.s3_client_patch.start()
        self.addCleanup(self.s3_client_patch.stop)

    def test_s3_private_resume_round_trip_uses_a_private_object_key(self):
        content = b"%PDF-1.7\nprivate resume"
        upload = FileStorage(
            stream=io.BytesIO(content),
            filename="candidate-resume.pdf",
            content_type="application/pdf",
        )
        with self.app.app_context():
            save_private_resume(upload, self.storage_name)
            self.assertEqual(
                read_private_resume(self.storage_name),
                content,
            )
            delete_private_resume(self.storage_name)

        put_call = self.fake_s3.put_calls[0]
        self.assertEqual(put_call["Bucket"], "campushire-private")
        self.assertEqual(put_call["Key"], f"private/resumes/{self.storage_name}")
        self.assertEqual(put_call["ContentType"], "application/pdf")
        self.assertNotIn("ACL", put_call)
        self.assertEqual(
            self.fake_s3.deleted,
            [("campushire-private", f"private/resumes/{self.storage_name}")],
        )
        self.mock_client.assert_called_with(
            "s3",
            endpoint_url="https://objects.example.test",
            region_name="auto",
            config=ANY,
        )

    def test_missing_s3_resume_is_reported_as_not_found(self):
        with self.app.app_context():
            with self.assertRaises(FileNotFoundError):
                read_private_resume(self.storage_name)

    def test_s3_backend_requires_a_bucket_and_rejects_unsafe_keys(self):
        self.app.config["RESUME_S3_BUCKET"] = ""
        with self.app.app_context():
            with self.assertRaises(ResumeStorageError):
                delete_private_resume(self.storage_name)
            with self.assertRaises(FileNotFoundError):
                read_private_resume("../resume.pdf")


if __name__ == "__main__":
    unittest.main()
