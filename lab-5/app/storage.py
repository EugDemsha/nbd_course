import os
import time
from pathlib import Path

from minio import Minio
from minio.error import S3Error

BUCKET = os.environ.get("MINIO_BUCKET", "receipts")
SAMPLE_DIR = Path(os.environ.get("SAMPLE_DIR", "/sample"))

CONTENT_TYPES = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".pdf": "application/pdf",
    ".txt": "text/plain",
}

client = Minio(
    os.environ.get("MINIO_ENDPOINT", "minio:9000"),
    access_key=os.environ["MINIO_ACCESS_KEY"],
    secret_key=os.environ["MINIO_SECRET_KEY"],
    secure=False,
)


def content_type(name: str) -> str:
    return CONTENT_TYPES.get(Path(name).suffix.lower(), "application/octet-stream")


def wait_for_bucket() -> None:
    deadline = time.monotonic() + 40
    last_error = None
    while time.monotonic() < deadline:
        try:
            if not client.bucket_exists(BUCKET):
                client.make_bucket(BUCKET)
            return
        except Exception as exc:
            last_error = exc
            time.sleep(1)
    raise RuntimeError(f"MinIO is not ready: {last_error}")


def object_key(path: Path, index: int) -> str:
    user_id = (index % 10) + 1
    relative = path.relative_to(SAMPLE_DIR)
    kind = relative.parts[0]
    if kind == "pdf":
        middle = [part.replace(" ", "-") for part in relative.parts[1:-1]]
        folder = "/".join(middle)
        return f"users/{user_id}/{folder}/{path.name}"
    group = "photos" if kind == "jpg" else "scans"
    return f"users/{user_id}/{group}/{path.name}"


def seed_sample() -> int:
    if not SAMPLE_DIR.exists():
        return 0
    files = sorted(
        path for path in SAMPLE_DIR.rglob("*") if path.is_file() and path.suffix
    )
    loaded = 0
    for index, path in enumerate(files):
        key = object_key(path, index)
        try:
            client.stat_object(BUCKET, key)
            continue
        except S3Error as exc:
            if exc.code not in {"NoSuchKey", "NoSuchObject"}:
                raise
        with path.open("rb") as source:
            client.put_object(
                BUCKET,
                key,
                source,
                path.stat().st_size,
                content_type=content_type(path.name),
            )
        loaded += 1
    return loaded


def list_receipts(prefix: str) -> list[dict]:
    items = []
    for obj in client.list_objects(BUCKET, prefix=prefix, recursive=True):
        items.append(
            {
                "key": obj.object_name,
                "size": obj.size,
                "last_modified": obj.last_modified.isoformat() if obj.last_modified else None,
            }
        )
    return items


def bucket_totals() -> tuple[int, int]:
    count = 0
    total = 0
    for obj in client.list_objects(BUCKET, recursive=True):
        count += 1
        total += obj.size or 0
    return count, total


def open_object(key: str):
    try:
        stat = client.stat_object(BUCKET, key)
        response = client.get_object(BUCKET, key)
        return response, stat
    except S3Error as exc:
        if exc.code in {"NoSuchKey", "NoSuchObject"}:
            return None, None
        raise


def delete_object(key: str) -> bool:
    try:
        client.stat_object(BUCKET, key)
    except S3Error as exc:
        if exc.code in {"NoSuchKey", "NoSuchObject"}:
            return False
        raise
    client.remove_object(BUCKET, key)
    return True


def put_stream(key: str, source, size: int, filename: str) -> None:
    client.put_object(
        BUCKET,
        key,
        source,
        size,
        content_type=content_type(filename),
    )
