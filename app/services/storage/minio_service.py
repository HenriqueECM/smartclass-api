from datetime import datetime, timezone
from urllib.parse import urlparse

from minio import Minio

from app.core.config import settings


METRICS_PREFIX = "classification-metrics/"


def _build_client() -> Minio:
    if not settings.minio_endpoint or not settings.minio_access_key or not settings.minio_secret_key:
        raise ValueError("MinIO configuration is incomplete.")

    parsed = urlparse(settings.minio_endpoint)
    if parsed.scheme:
        endpoint = parsed.netloc
        secure = parsed.scheme == "https"
    else:
        endpoint = settings.minio_endpoint
        secure = True

    return Minio(
        endpoint,
        access_key=settings.minio_access_key,
        secret_key=settings.minio_secret_key,
        secure=secure,
    )


def upload_metrics_content(
    content: bytes,
    file_name: str,
    object_name: str | None = None,
    content_type: str = "text/csv",
) -> str:
    if not settings.minio_bucket:
        raise ValueError("MinIO bucket is not configured.")

    client = _build_client()
    bucket_name = settings.minio_bucket

    if not client.bucket_exists(bucket_name):
        client.make_bucket(bucket_name)

    if object_name is None:
        now = datetime.now(timezone.utc)
        object_name = (
            f"{METRICS_PREFIX}"
            f"{now:%Y/%m/%d}/"
            f"{file_name}"
        )

    from io import BytesIO

    data_stream = BytesIO(content)
    client.put_object(
        bucket_name,
        object_name,
        data=data_stream,
        length=len(content),
        content_type=content_type,
    )
    return f"minio://{bucket_name}/{object_name}"


def list_metrics_objects(prefix: str = METRICS_PREFIX) -> list[str]:
    if not settings.minio_bucket:
        raise ValueError("MinIO bucket is not configured.")

    client = _build_client()
    objects = client.list_objects(settings.minio_bucket, prefix=prefix, recursive=True)
    return [obj.object_name for obj in objects if not obj.is_dir]


def download_object_bytes(object_name: str) -> bytes:
    if not settings.minio_bucket:
        raise ValueError("MinIO bucket is not configured.")

    client = _build_client()
    response = client.get_object(settings.minio_bucket, object_name)
    try:
        return response.read()
    finally:
        response.close()
        response.release_conn()
