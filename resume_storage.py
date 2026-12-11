import re
from pathlib import Path

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError
from flask import current_app


_RESUME_NAME_PATTERN = re.compile(r"[a-f0-9]{32}\.pdf\Z")


class ResumeStorageError(OSError):
    pass


def _validate_storage_name(storage_name):
    if not _RESUME_NAME_PATTERN.fullmatch(storage_name or ""):
        raise FileNotFoundError("Resume not found.")
    return storage_name


def _backend():
    backend = current_app.config["RESUME_STORAGE_BACKEND"].strip().casefold()
    if backend not in {"local", "s3"}:
        raise ResumeStorageError("RESUME_STORAGE_BACKEND must be 'local' or 's3'.")
    return backend


def _local_path(storage_name):
    return Path(current_app.config["PRIVATE_RESUME_FOLDER"]) / storage_name


def _s3_bucket():
    bucket = current_app.config.get("RESUME_S3_BUCKET", "").strip()
    if not bucket:
        raise ResumeStorageError("RESUME_S3_BUCKET is required for S3 resume storage.")
    return bucket


def _s3_client():
    endpoint_url = current_app.config.get("RESUME_S3_ENDPOINT_URL", "").strip() or None
    addressing_style = "path" if endpoint_url else "virtual"
    return boto3.client(
        "s3",
        endpoint_url=endpoint_url,
        region_name=current_app.config.get("RESUME_S3_REGION", "").strip() or None,
        config=Config(
            signature_version="s3v4",
            s3={"addressing_style": addressing_style},
        ),
    )


def _s3_key(storage_name):
    prefix = current_app.config.get("RESUME_S3_PREFIX", "").strip("/")
    return f"{prefix}/{storage_name}" if prefix else storage_name


def save_private_resume(uploaded_file, storage_name):
    _validate_storage_name(storage_name)
    if _backend() == "local":
        path = _local_path(storage_name)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            uploaded_file.save(path)
        except OSError as exc:
            raise ResumeStorageError("Could not save private resume locally.") from exc
        return

    try:
        _s3_client().put_object(
            Bucket=_s3_bucket(),
            Key=_s3_key(storage_name),
            Body=uploaded_file.stream,
            ContentType="application/pdf",
        )
    except (BotoCoreError, ClientError) as exc:
        raise ResumeStorageError("Could not save private resume to object storage.") from exc


def read_private_resume(storage_name):
    _validate_storage_name(storage_name)
    if _backend() == "local":
        try:
            return _local_path(storage_name).read_bytes()
        except FileNotFoundError:
            raise
        except OSError as exc:
            raise ResumeStorageError("Could not read private resume locally.") from exc

    try:
        response = _s3_client().get_object(
            Bucket=_s3_bucket(),
            Key=_s3_key(storage_name),
        )
    except ClientError as exc:
        error_code = exc.response.get("Error", {}).get("Code")
        if error_code in {"404", "NoSuchKey", "NotFound"}:
            raise FileNotFoundError("Resume not found.") from exc
        raise ResumeStorageError("Could not read private resume from object storage.") from exc
    except BotoCoreError as exc:
        raise ResumeStorageError("Could not read private resume from object storage.") from exc

    body = response.get("Body")
    if body is None:
        raise ResumeStorageError("Object storage returned an empty resume response.")
    try:
        return body.read()
    except (BotoCoreError, OSError) as exc:
        raise ResumeStorageError("Could not read private resume from object storage.") from exc
    finally:
        body.close()


def delete_private_resume(storage_name):
    _validate_storage_name(storage_name)
    if _backend() == "local":
        try:
            _local_path(storage_name).unlink(missing_ok=True)
        except OSError as exc:
            raise ResumeStorageError("Could not delete private resume locally.") from exc
        return

    try:
        _s3_client().delete_object(
            Bucket=_s3_bucket(),
            Key=_s3_key(storage_name),
        )
    except (BotoCoreError, ClientError) as exc:
        raise ResumeStorageError("Could not delete private resume from object storage.") from exc
