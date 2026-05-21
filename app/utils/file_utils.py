from pathlib import Path
import shutil
from fastapi import UploadFile
from typing import List
from app.core.config import settings


def get_upload_dir() -> Path:
    upload_dir = settings.upload_dir
    upload_dir.mkdir(parents=True, exist_ok=True)
    return upload_dir


def save_files(files: List[UploadFile]) -> List[Path]:
    upload_dir = get_upload_dir()
    saved_files: List[Path] = []
    for file in files:
        file_path = upload_dir / file.filename
        with file_path.open("wb") as buffer:
            shutil.copyfileobj(file.file, buffer)
        saved_files.append(file_path)
    return saved_files


def get_file_path(filename: str) -> Path:
    return get_upload_dir() / filename


def delete_file(filename: str) -> bool:
    file_path = get_file_path(filename)
    try:
        if file_path.exists():
            file_path.unlink()
            return True
        else:
            return False  # Arquivo não encontrado
    except Exception as e:
        # Log do erro se necessário
        print(f"Erro ao deletar o arquivo {filename}: {e}")
        return False
