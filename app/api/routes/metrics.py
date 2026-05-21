from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from app.services.storage.minio_service import download_object_bytes, list_metrics_objects

router = APIRouter()


@router.get("/download")
async def download_metrics_files():
    try:
        object_names = list_metrics_objects()
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to list metrics files: {str(e)}")

    if not object_names:
        raise HTTPException(status_code=404, detail="No metrics files were found in MinIO.")

    zip_buffer = BytesIO()

    try:
        with ZipFile(zip_buffer, mode="w", compression=ZIP_DEFLATED) as zip_file:
            for object_name in object_names:
                file_bytes = download_object_bytes(object_name)
                zip_file.writestr(object_name.split("/")[-1], file_bytes)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to download metrics files: {str(e)}")

    zip_buffer.seek(0)
    return StreamingResponse(
        zip_buffer,
        media_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="classification-metrics.zip"'},
    )
