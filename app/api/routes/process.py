import uuid
import json

from app.utils.file_utils import save_files
from app.services.classification.processor import process_materials
from app.services.redis.redis_service import init_task, get_task_status, get_task_result, cancel_task
from fastapi import APIRouter, UploadFile, File, BackgroundTasks, HTTPException
from typing import List
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

router = APIRouter()

@router.post("/process")
async def process_files(
    background_tasks: BackgroundTasks,
    files: List[UploadFile] = File(...),
    input_file: UploadFile = File(...)
):
    try:
        input_data = json.loads(await input_file.read())
        
    except json.JSONDecodeError:
        return {"status": "error", "message": "Failed to decode Input File."}

    
    saved_files = save_files(files)
    task_id = str(uuid.uuid4())
    
    try:
        init_task(task_id, len(input_data.get("materials", [])))
    except Exception as e:
        raise HTTPException(status_code=500, detail="Failed to communicate with the server, please contact support.")
    
    background_tasks.add_task(
        process_materials,
        task_id,
        [str(path) for path in saved_files],
        input_data,
    )
    return {"task_id": task_id}

@router.post("/cancel/{task_id}")
async def cancel_classification_task(task_id: str):
    try:
        cancel_task(task_id)
        return {"success": True, "message": f"Task {task_id} cancelada com sucesso."}
    except Exception as e:
        return {"success": False, "message": str(e)}

@router.get("/progress/{task_id}")
async def get_progress(task_id: str):
    return get_task_status(task_id)

@router.get("/result/{task_id}")
async def get_result(task_id: str):
    return get_task_result(task_id)
