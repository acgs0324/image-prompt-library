from io import BytesIO
from pathlib import Path
import stat
from urllib.parse import quote

from fastapi import APIRouter, File, Form, HTTPException, Query, Request, Response, UploadFile
from PIL import Image
from PIL import UnidentifiedImageError
from backend.repositories import ItemRepository, StoredImageInput
from backend.services.image_store import store_image
router = APIRouter()

MAX_UPLOAD_BYTES = 30 * 1024 * 1024
DOWNLOAD_IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
MAX_RECENT_DOWNLOAD_IMAGES = 100


def load_download_image(path: Path) -> tuple[str, bytes, str] | None:
    if path.suffix.lower() not in DOWNLOAD_IMAGE_SUFFIXES or path.is_symlink():
        return None
    try:
        file_stat = path.stat()
        if not stat.S_ISREG(file_stat.st_mode) or file_stat.st_size > MAX_UPLOAD_BYTES:
            return None
        data = path.read_bytes()
        with Image.open(BytesIO(data)) as image:
            image.verify()
            media_type = Image.MIME.get(image.format or "", "application/octet-stream")
    except (OSError, ValueError, UnidentifiedImageError):
        return None
    return path.name, data, media_type


def recent_download_images(downloads_path: Path, limit: int) -> list[tuple[str, bytes, str]]:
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
        return []

    images = []
    for _, path in sorted(candidates, key=lambda candidate: (candidate[0], candidate[1].name), reverse=True):
        loaded = load_download_image(path)
        if loaded is not None:
            images.append(loaded)
            if len(images) == limit:
                break
    return images


def latest_download_image(downloads_path: Path) -> tuple[str, bytes, str] | None:
    images = recent_download_images(downloads_path, 1)
    return images[0] if images else None


def download_image_response(image: tuple[str, bytes, str]) -> Response:
    filename, data, media_type = image
    return Response(
        content=data,
        media_type=media_type,
        headers={
            "X-Image-Filename": quote(filename, safe=""),
            "Cross-Origin-Resource-Policy": "same-origin",
            "Cache-Control": "no-store",
        },
    )


@router.get("/local/latest-download-image")
def get_latest_download_image(request: Request):
    latest = latest_download_image(request.app.state.downloads_path)
    if latest is None:
        raise HTTPException(404, "No supported image was found in Downloads")
    return download_image_response(latest)


@router.get("/local/recent-download-images")
def get_recent_download_images(request: Request, count: int = Query(ge=1, le=MAX_RECENT_DOWNLOAD_IMAGES)):
    images = recent_download_images(request.app.state.downloads_path, count)
    if not images:
        raise HTTPException(404, "No supported image was found in Downloads")
    return [{"name": filename} for filename, _, _ in images]


@router.get("/local/download-image")
def get_download_image(request: Request, name: str):
    if not name or Path(name).name != name:
        raise HTTPException(404, "Image not found")
    image = load_download_image(request.app.state.downloads_path / name)
    if image is None:
        raise HTTPException(404, "Image not found")
    return download_image_response(image)


def matching_download_source(downloads_path: Path, filename: str, data: bytes) -> Path | None:
    if not filename or Path(filename).name != filename:
        return None
    candidate = downloads_path / filename
    loaded = load_download_image(candidate)
    if loaded is None or loaded[1] != data:
        return None
    return candidate


@router.post("/items/{item_id}/images")
async def upload_image(
    request: Request,
    item_id: str,
    file: UploadFile = File(...),
    role: str = Form("result_image"),
    import_mode: str = Form("copy"),
):
    if role not in {"result_image", "reference_image"}:
        raise HTTPException(400, "Invalid image role")
    if import_mode not in {"move", "copy"}:
        raise HTTPException(400, "Invalid image import mode")
    repository = ItemRepository(request.app.state.library_path)
    try:
        repository.get_item(item_id)
    except KeyError as exc:
        raise HTTPException(404, "Item not found") from exc
    data = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, "Image upload too large")
    filename = file.filename or "image.png"
    source_path = None
    if import_mode == "move":
        source_path = matching_download_source(request.app.state.downloads_path, filename, data)
        if source_path is None:
            raise HTTPException(409, "Move import requires an identical source file in Downloads")
    try:
        stored = store_image(request.app.state.library_path, data, filename)
    except (ValueError, UnidentifiedImageError) as exc:
        raise HTTPException(400, str(exc)) from exc
    rec = repository.add_image(item_id, StoredImageInput(stored.original_path, stored.thumb_path, stored.preview_path, width=stored.width, height=stored.height, file_sha256=stored.file_sha256, role=role))
    response = rec.model_dump()
    if source_path is not None:
        verified_source = matching_download_source(request.app.state.downloads_path, filename, data)
        if verified_source is None:
            response["source_removed"] = False
            response["import_warning"] = "The source changed after import and was not removed"
        else:
            try:
                verified_source.unlink()
                response["source_removed"] = True
            except OSError:
                response["source_removed"] = False
                response["import_warning"] = "The image was saved, but the Downloads source could not be removed"
    return response
