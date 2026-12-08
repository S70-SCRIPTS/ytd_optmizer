from pathlib import Path
from uuid import uuid4
import base64
import shutil
import io

from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from texfury import ITD

BASE = Path(__file__).parent
WORK = BASE / "work"
WORK.mkdir(exist_ok=True)
MAX_UPLOAD = 512 * 1024 * 1024

app = FastAPI(title="YTD Optimizer")
app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")


class ResizeRequest(BaseModel):
    width: int = Field(ge=4, le=8192)
    height: int = Field(ge=4, le=8192)


class BulkResizeRequest(BaseModel):
    max_dimension: int = Field(ge=4, le=8192)


class CompressionRequest(BaseModel):
    factor: int = Field(ge=2, le=4)


def get_folder(session_id: str) -> Path:
    if not session_id or any(c not in "0123456789abcdef-" for c in session_id):
        raise HTTPException(400, "Invalid session ID")
    folder = WORK / session_id
    if not folder.is_dir():
        raise HTTPException(404, "Session not found. Upload the YTD again.")
    return folder


def get_dictionary(folder: Path):
    path = folder / "working.ytd"
    if not path.exists():
        raise HTTPException(404, "Working YTD not found")
    try:
        return ITD.load(str(path))
    except Exception as exc:
        raise HTTPException(422, f"YTD could not be parsed: {exc}")


def info(tex, include_preview=False):
    result = {
        "name": tex.name,
        "width": int(tex.width),
        "height": int(tex.height),
        "format": getattr(tex.format, "name", str(tex.format)),
        "mip_count": int(tex.mip_count),
        "data_size": len(tex.data),
    }
    if include_preview:
        try:
            image = tex.to_pil(mip=0)
            image.thumbnail((480, 480))
            buffer = io.BytesIO()
            image.save(buffer, format="PNG", optimize=True)
            result["preview"] = "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")
        except Exception:
            result["preview"] = None
    return result


@app.get("/")
def index():
    return FileResponse(BASE / "static" / "index.html")


@app.post("/api/upload")
async def upload(file: UploadFile = File(...)):
    if not file.filename or Path(file.filename).suffix.lower() != ".ytd":
        raise HTTPException(400, "Select a .ytd file")
    raw = await file.read()
    if len(raw) > MAX_UPLOAD:
        raise HTTPException(413, "Maximum upload size is 512 MB")

    session_id = str(uuid4())
    folder = WORK / session_id
    folder.mkdir(parents=True)
    (folder / "original.ytd").write_bytes(raw)
    (folder / "working.ytd").write_bytes(raw)
    (folder / "filename.txt").write_text(Path(file.filename).name, encoding="utf-8")

    try:
        dictionary = ITD.load(str(folder / "working.ytd"))
        textures = [info(tex, include_preview=True) for tex in dictionary.textures]
        game = str(dictionary.game)
    except Exception as exc:
        shutil.rmtree(folder, ignore_errors=True)
        raise HTTPException(422, f"YTD read failed: {exc}")

    return {
        "session_id": session_id,
        "filename": Path(file.filename).name,
        "game": game,
        "texture_count": len(textures),
        "original_file_size": len(raw),
        "textures": textures,
    }


@app.post("/api/{session_id}/resize/{texture_name:path}")
def resize_one(session_id: str, texture_name: str, request: ResizeRequest):
    folder = get_folder(session_id)
    dictionary = get_dictionary(folder)
    texture = dictionary.get(texture_name)
    if texture is None:
        raise HTTPException(404, "Texture not found")
    try:
        resized = texture.resize(
            request.width,
            request.height,
            quality=0.85,
            generate_mipmaps=True,
        )
        dictionary.replace(texture_name, resized)
        dictionary.save(str(folder / "working.ytd"))
        return info(dictionary.get(texture_name), include_preview=True)
    except Exception as exc:
        raise HTTPException(422, f"Resize failed for {texture_name}: {exc}")


@app.post("/api/{session_id}/bulk-resize")
def resize_bulk(session_id: str, request: BulkResizeRequest):
    folder = get_folder(session_id)
    dictionary = get_dictionary(folder)
    changed = []
    try:
        for texture in list(dictionary.textures):
            largest = max(texture.width, texture.height)
            if largest <= request.max_dimension:
                continue
            scale = request.max_dimension / largest
            width = max(4, round(texture.width * scale))
            height = max(4, round(texture.height * scale))
            resized = texture.resize(width, height, quality=0.85, generate_mipmaps=True)
            dictionary.replace(texture.name, resized)
            changed.append(texture.name)
        dictionary.save(str(folder / "working.ytd"))
        refreshed = {t.name: t for t in dictionary.textures}
        return {
            "changed": changed,
            "textures": [info(refreshed[name], include_preview=True) for name in changed],
        }
    except Exception as exc:
        raise HTTPException(422, f"Bulk resize failed: {exc}")


@app.post("/api/{session_id}/compress")
def compress_bulk(session_id: str, request: CompressionRequest):
    """Downscale every texture by the selected factor (2, 3 or 4)."""
    folder = get_folder(session_id)
    dictionary = get_dictionary(folder)
    changed = []
    try:
        for texture in list(dictionary.textures):
            width = max(4, round(texture.width / request.factor))
            height = max(4, round(texture.height / request.factor))
            if width == texture.width and height == texture.height:
                continue
            resized = texture.resize(width, height, quality=0.85, generate_mipmaps=True)
            dictionary.replace(texture.name, resized)
            changed.append(texture.name)
        dictionary.save(str(folder / "working.ytd"))
        refreshed = {t.name: t for t in dictionary.textures}
        return {
            "factor": request.factor,
            "changed": changed,
            "textures": [info(refreshed[name], include_preview=True) for name in changed],
        }
    except Exception as exc:
        raise HTTPException(422, f"Compression failed: {exc}")


@app.post("/api/{session_id}/export")
def export(session_id: str):
    folder = get_folder(session_id)
    dictionary = get_dictionary(folder)
    output = folder / "optimized.ytd"
    try:
        dictionary.save(str(output))
        # Validate that the saved file can be opened and has the same texture names.
        check = ITD.load(str(output))
        if sorted(check.names()) != sorted(dictionary.names()):
            raise RuntimeError("Export validation found a texture-name mismatch")
    except Exception as exc:
        raise HTTPException(422, f"YTD export validation failed: {exc}")

    original_name = (folder / "filename.txt").read_text(encoding="utf-8")
    download_name = Path(original_name).stem + "_optimized.ytd"
    return FileResponse(output, media_type="application/octet-stream", filename=download_name)


@app.get("/api/health")
def health():
    return {"status": "ok"}
