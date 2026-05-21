import valkey as redis
import json

from app.core.config import settings

redis_client = redis.Redis(
    host=settings.redis_host,
    port=settings.redis_port,
    db=0,
    username=settings.redis_user,
    password=settings.redis_pass,
    decode_responses=True
)

def init_task(task_id: str, total: int):
    redis_client.hset(task_id, mapping={
        "progress": f"0/{total}",
        "status": "processing"
    })

def update_progress(task_id: str, current: int, total: int):
    redis_client.hset(task_id, mapping={
        "progress": f"{current}/{total}",
        "status": "processing"
    })

def finalize_task(task_id: str, result: list, metrics_file: str | None = None, status: str = "done"):
    payload = {
        "progress": f"{len(result)}/{len(result)}",
        "status": status,
        "result": json.dumps(result)
    }
    if metrics_file:
        payload["metrics_file"] = metrics_file

    redis_client.hset(task_id, mapping=payload)
    redis_client.expire(task_id, 3600)

def get_task_status(task_id: str):
    data = redis_client.hgetall(task_id)
    if not data:
        return {"status": "not_found"}
    return data

def get_task_result(task_id: str):
    data = redis_client.hgetall(task_id)
    if not data or data.get("status") != "done":
        return {"status": "not_ready"}
    return {"result": json.loads(data["result"])}

def cancel_task(task_id: str):
    redis_client.hset(task_id, mapping={"status": "cancelled"})

def is_task_cancelled(task_id: str):
    data = redis_client.hgetall(task_id)
    return data.get("status") == "cancelled"
