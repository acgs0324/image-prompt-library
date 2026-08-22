from io import BytesIO
from pathlib import Path
import stat
from urllib.parse import quote

from fastapi import APIRouter, File, Form, HTTPException, Request, Response, UploadFile
from PIL import Image
from PIL import UnidentifiedImageError
from backend.repositories import ItemRepository, StoredImageInput
from backend.services.image_store import store_image
router = APIRouter()

MAX_UPLOAD_BYTES = 30 * 1024 * 1024
DOWNLOAD_IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".gif"}


def latest_download_image(downloads_path: Path) -> tuple[str, bytes, str] | None:
    try:
        candidates = []
        for path in downloads_path.iterdir():
            if path.suffix.lower() not in DOWNLOAD_IMAGE_SUFFIXES or path.is_symlink():
                continue
            try:
                file_stat = path.stat()
            except OSError:
                continue
            if stat.S_ISREG(file_stat.st_mode) and file_stat.st_size <= MAX_UPLOAD_BYTES:
                candidates.append((file_stat.st_mtime_ns, path))
    except OSError:
        return None

    for _, path in sorted(candidates, key=lambda candidate: (candidate[0], candidate[1].name), reverse=True):
        try:
            data = path.read_bytes()
            with Image.open(BytesIO(data)) as image:
                image.verify()
                media_type = Image.MIME.get(image.format or "", "application/octet-stream")
        except (OSError, ValueError, UnidentifiedImageError):
            continue
        return path.name, data, media_type
    return None


@router.get("/local/latest-download-image")
def get_latest_download_image(request: Request):
    latest = latest_download_image(request.app.state.downloads_path)
    if latest is None:
        raise HTTPException(404, "No supported image was found in Downloads")
    filename, data, media_type = latest
    return Response(
        content=data,
        media_type=media_type,
        headers={
            "X-Image-Filename": quote(filename, safe=""),
            "Cross-Origin-Resource-Policy": "same-origin",
            "Cache-Control": "no-store",
        },
    )

@router.post("/items/{item_id}/images")
async def upload_image(request: Request, item_id: str, file: UploadFile = File(...), role: str = Form("result_image")):
    if role not in {"result_image", "reference_image"}:
        raise HTTPException(400, "Invalid image role")
    repository = ItemRepository(request.app.state.library_path)
    try:
        repository.get_item(item_id)
    except KeyError as exc:
        raise HTTPException(404, "Item not found") from exc
    data = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, "Image upload too large")
    try:
        stored = store_image(request.app.state.library_path, data, file.filename or "image.png")
    except (ValueError, UnidentifiedImageError) as exc:
        raise HTTPException(400, str(exc)) from exc
    rec = repository.add_image(item_id, StoredImageInput(stored.original_path, stored.thumb_path, stored.preview_path, width=stored.width, height=stored.height, file_sha256=stored.file_sha256, role=role))
    return rec
