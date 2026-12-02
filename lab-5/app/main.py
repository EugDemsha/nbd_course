from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import StreamingResponse
from prometheus_client import Counter, Gauge
from prometheus_fastapi_instrumentator import Instrumentator

import storage

UPLOADS = Counter("receipt_uploads_total", "Receipt objects uploaded through the API")
DOWNLOADS = Counter("receipt_downloads_total", "Receipt objects downloaded through the API")
LISTS = Counter("receipt_lists_total", "Receipt listing requests")
OBJECTS = Gauge("receipt_objects", "Objects in the receipts bucket")
STORED_BYTES = Gauge("receipt_bytes", "Total size of objects in the receipts bucket")


def refresh_totals() -> None:
    count, total = storage.bucket_totals()
    OBJECTS.set(count)
    STORED_BYTES.set(total)


@asynccontextmanager
async def lifespan(app: FastAPI):
    storage.wait_for_bucket()
    storage.seed_sample()
    refresh_totals()
    yield


app = FastAPI(title="Receipt archive", lifespan=lifespan)
Instrumentator(
    should_group_status_codes=False,
    excluded_handlers=["/metrics", "/health"],
).instrument(app).expose(app, endpoint="/metrics")


def listing_prefix(user_id: int | None, prefix: str) -> str:
    cleaned = prefix.strip().strip("/")
    if ".." in cleaned.split("/"):
        raise HTTPException(status_code=400, detail="bad prefix")
    if user_id is None:
        return f"{cleaned}/" if cleaned else ""
    base = f"users/{user_id}"
    return f"{base}/{cleaned}/" if cleaned else f"{base}/"


@app.get("/health")
def health():
    try:
        ready = storage.client.bucket_exists(storage.BUCKET)
    except Exception:
        ready = False
    return {"status": "ok" if ready else "down", "bucket": storage.BUCKET, "minio": ready}


@app.get("/receipts")
def receipts(
    user_id: int | None = Query(default=None, ge=1),
    prefix: str = "",
):
    LISTS.inc()
    return storage.list_receipts(listing_prefix(user_id, prefix))


@app.get("/files/{key:path}")
def download(key: str):
    response, stat = storage.open_object(key)
    if response is None:
        raise HTTPException(status_code=404, detail="object not found")
    DOWNLOADS.inc()
    filename = Path(key).name

    def chunks():
        try:
            yield from response.stream(32 * 1024)
        finally:
            response.close()
            response.release_conn()

    return StreamingResponse(
        chunks(),
        media_type=stat.content_type or storage.content_type(filename),
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.delete("/files/{key:path}", status_code=204)
def delete(key: str):
    if not storage.delete_object(key):
        raise HTTPException(status_code=404, detail="object not found")
    refresh_totals()


@app.post("/receipts", status_code=201)
def upload(
    user_id: int = Form(ge=1),
    folder: str = Form(min_length=1),
    file: UploadFile = File(),
):
    cleaned = folder.strip().strip("/").replace("\\", "/").replace(" ", "-")
    if not cleaned or ".." in cleaned.split("/"):
        raise HTTPException(status_code=400, detail="bad folder")
    filename = Path(file.filename or "receipt.bin").name
    if not filename:
        raise HTTPException(status_code=400, detail="bad filename")
    file.file.seek(0, 2)
    size = file.file.tell()
    file.file.seek(0)
    key = f"users/{user_id}/{cleaned}/{filename}"
    storage.put_stream(key, file.file, size, filename)
    UPLOADS.inc()
    refresh_totals()
    return {"key": key, "size": size}
