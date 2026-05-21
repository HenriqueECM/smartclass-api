from fastapi import APIRouter
from fastapi.responses import FileResponse
from pathlib import Path

router = APIRouter()

BASE_DIR = Path(__file__).resolve().parent.parent
DIST_DIR = BASE_DIR / "releases"

@router.get("/latest.yml")
def get_latest_yml():
    file_path = DIST_DIR / "latest.yml"
    if not file_path.exists():
        return {"error": "latest.yml not found"}
    return FileResponse(file_path, media_type="text/yaml")

@router.get("/{file_name}")
def get_release_file(file_name: str):
    file_path = DIST_DIR / file_name
    if file_path.exists():
        return FileResponse(file_path)
    return {"error": "File not found"}
