import csv
import json
import re
import time
from collections import Counter
from datetime import datetime, timezone
from io import StringIO
from pathlib import Path

from app.core.config import settings
from app.handlers.llm_handler import llm_handler, llm_rag_reviewer_azure

from app.services.rag.material_rag import (
    upsert_material_example,
    retrieve_similar_examples,
)
from app.services.classification.pdf_service import process_pdf
from app.services.embeddings.cache_service import prepare_validator
from app.services.redis.redis_service import (
    update_progress,
    finalize_task,
    is_task_cancelled,
)
from app.services.redis.redis_service import (
    update_progress,
    finalize_task,
    is_task_cancelled,
)
from app.services.storage.minio_service import upload_metrics_content
from app.utils.file_utils import delete_file
from app.utils.utils import extract_allowed_values
from app.services.prompts.extraction_profiles import get_profile_for_class
from app.services.rag.rag_guard import should_save_material_to_rag
from langchain_openai import AzureOpenAIEmbeddings


def strip_units(text: str) -> str:
    """Remove unidades comuns (mm, kV, V, A, etc.) e espaços extras"""
    text = re.sub(
        r"(?<=\d|\s)(mm|cm|m|kV|V|A|kg|Hz|ohm|Ω)(?=\s|$)", "", text, flags=re.IGNORECASE
    )
    return text.strip()


def build_saved_files_index(saved_files: list[str]) -> dict[str, list[Path]]:
    indexed_files: dict[str, list[Path]] = {}
    for saved_file in saved_files:
        saved_path = Path(saved_file)
        indexed_files.setdefault(saved_path.name, []).append(saved_path)
    return indexed_files


def build_metric_row(
    task_id: str,
    project: str,
    class_name: str,
    material_code: str,
    material_description: str,
    material_files: list[str],
    status: str,
    duration_ms: float,
    started_at: datetime,
    finished_at: datetime,
    error: str = "",
) -> dict:
    total_seconds = max(0, int(round(duration_ms / 1000)))
    duration_hh_mm_ss = time.strftime("%H:%M:%S", time.gmtime(total_seconds))

    return {
        "task_id": task_id,
        "date": started_at.date().isoformat(),
        "project": project,
        "class_name": class_name,
        "origin_code": material_code,
        "material_description": material_description,
        "documents": ";".join(material_files),
        "status": status,
        "duration": duration_hh_mm_ss,
        "started_at_utc": started_at.isoformat(),
        "finished_at_utc": finished_at.isoformat(),
        "error": error,
    }


def build_metrics_csv_content(
    task_id: str, metrics_rows: list[dict]
) -> tuple[str, bytes] | None:
    if not metrics_rows:
        return None

    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    file_name = f"classification_metrics_{timestamp}_{task_id}.csv"
    fieldnames = [
        "task_id",
        "date",
        "project",
        "class_name",
        "origin_code",
        "material_description",
        "documents",
        "status",
        "duration",
        "started_at_utc",
        "finished_at_utc",
        "error",
    ]

    csv_buffer = StringIO()
    writer = csv.DictWriter(csv_buffer, fieldnames=fieldnames)
    writer.writeheader()
    writer.writerows(metrics_rows)

    return file_name, csv_buffer.getvalue().encode("utf-8")


async def process_materials(task_id: str, saved_files: list[str], input_data: dict):
    processed_results = []
    metrics_rows = []
    file_usage_counter = Counter()
    saved_files_index = build_saved_files_index(saved_files)
    materials = input_data.get("materials", [])
    total = len(materials)
    final_status = "done"

    class_def = input_data.get("classDefinition", {})
    class_name = class_def.get("name", "CLASSE_DESCONHECIDA")
    profile = get_profile_for_class(class_name)
    project = input_data.get("project", "")
    allowed_values_dict = extract_allowed_values(class_def)

    print("[DEBUG] Allowed values stats")
    for k, info in allowed_values_dict.items():
        t = info.get("type")
        n = len(info.get("values") or [])
        if t == "NUM":
            print(f"  {k}: type={t}, n={n}, sample={info.get('values')[:8]}")

    validator = prepare_validator(
        class_name,
        allowed_values_dict,
        model=AzureOpenAIEmbeddings(model=settings.embedding_model_name),
    )

    for material in materials:
        material_files = material.get("documents", "").split(";")
        for doc in material_files:
            doc = doc.strip()
            if doc:
                file_usage_counter[doc] += 1

    for idx, material in enumerate(materials):
        if is_task_cancelled(task_id):
            update_progress(task_id, idx, total)
            final_status = "cancelled"
            break

        material_files = [
            doc.strip()
            for doc in material.get("documents", "").split(";")
            if doc.strip()
        ]
        material_code = material.get("origCode", "Código não disponível")

        raw_desc = (
            material.get("description")
            or material.get("Denominação")
            or material.get("denominação")
            or material.get("origDesc")
        )
        if (
            raw_desc is None
            or str(raw_desc).strip() == ""
            or str(raw_desc).strip().lower() == "nan"
        ):
            raw_desc = "Descrição não disponível"

        material_description = str(raw_desc).strip()
        started_at = datetime.now(timezone.utc)
        timer_start = time.perf_counter()
        metric_status = "done"
        metric_error = ""

        file_paths = []
        for doc in material_files:
            candidate_paths = saved_files_index.get(doc, [])
            file_path = next((path for path in candidate_paths if path.exists()), None)
            if file_path is not None:
                file_paths.append(file_path)
            else:
                metric_status = "file_not_found"
                metric_error = "Arquivo Não encontrado"
                processed_results.append(
                    {
                        "origCode": material_code,
                        "file": doc,
                        "description": material_description,
                        "error": "Arquivo Não encontrado",
                    }
                )

        if not file_paths:
            finished_at = datetime.now(timezone.utc)
            metrics_rows.append(
                build_metric_row(
                    task_id=task_id,
                    project=project,
                    class_name=class_name,
                    material_code=material_code,
                    material_description=material_description,
                    material_files=material_files,
                    status=metric_status,
                    duration_ms=(time.perf_counter() - timer_start) * 1000,
                    started_at=started_at,
                    finished_at=finished_at,
                    error=metric_error,
                )
            )
            update_progress(task_id, idx + 1, total)
            continue

        material_obj = {
            "origCode": material_code,
            "files": [f.name for f in file_paths],
            "description": material_description,
            "model": class_def.get("model", "Modelo não disponível"),
            "allowed_values": allowed_values_dict,
            "class_name": class_name,
        }

        try:
            should_delete = all(file_usage_counter[f.name] == 1 for f in file_paths)
            result = await process_pdf(
                material_obj, str(file_paths[0].parent), False, should_delete
            )
            for f in file_paths:
                file_usage_counter[f.name] -= 1

        except Exception as e:
            metric_status = "processing_error"
            metric_error = str(e)
            processed_results.append(
                {
                    "origCode": material_code,
                    "files": [f.name for f in file_paths],
                    "description": material_description,
                    "error": f"Erro ao processar PDFs: {str(e)}",
                }
            )
            finished_at = datetime.now(timezone.utc)
            metrics_rows.append(
                build_metric_row(
                    task_id=task_id,
                    project=project,
                    class_name=class_name,
                    material_code=material_code,
                    material_description=material_description,
                    material_files=material_files,
                    status=metric_status,
                    duration_ms=(time.perf_counter() - timer_start) * 1000,
                    started_at=started_at,
                    finished_at=finished_at,
                    error=metric_error,
                )
            )
            update_progress(task_id, idx + 1, total)
            continue

        if "body" not in result:
            metric_status = "invalid_ai_response"
            metric_error = (
                "Resposta da IA invÃ¡lida ou bloqueada pela polÃ­tica da Azure OpenAI."
            )
            material["output"] = result
            material["error"] = "Erro: resposta da IA nÃ£o continha campo 'body'."
            processed_results.append(
                {
                    "origCode": material_code,
                    "file": [f.name for f in file_paths],
                    "description": material_description,
                    "error": "Resposta da IA invÃ¡lida ou bloqueada pela polÃ­tica da Azure OpenAI.",
                    "output": result,
                }
            )
            finished_at = datetime.now(timezone.utc)
            metrics_rows.append(
                build_metric_row(
                    task_id=task_id,
                    project=project,
                    class_name=class_name,
                    material_code=material_code,
                    material_description=material_description,
                    material_files=material_files,
                    status=metric_status,
                    duration_ms=(time.perf_counter() - timer_start) * 1000,
                    started_at=started_at,
                    finished_at=finished_at,
                    error=metric_error,
                )
            )
            update_progress(task_id, idx + 1, total)
            continue

        try:
            result_body_clean = {
                k: strip_units(str(v)) if isinstance(v, str) else v
                for k, v in result["body"].items()
            }

            normalized_with_scores = validator.normalize_with_scores(result_body_clean)

            similar_examples = retrieve_similar_examples(
                class_name=class_name,
                description=material_description,
                top_k=3,
                threshold=0.8,
            )

            reviewed_body = await llm_rag_reviewer_azure(
                material_obj=material_obj,
                normalized_with_scores=normalized_with_scores,
                historical_examples=similar_examples,
                allowed_values_dict=allowed_values_dict,
            )

            for char, value in reviewed_body.items():
                if char in normalized_with_scores:
                    old_value = normalized_with_scores[char]["matched"]
                    normalized_with_scores[char]["matched"] = str(value)
                    normalized_with_scores[char]["rag_reviewer_previous"] = old_value

                if str(old_value).strip() != str(value).strip():
                    print(f"[RAG-REVIEWER][UPDATE] {char}: {old_value} -> {value}")

            # normalized_with_scores = apply_rag_after_extraction(
            #     material_obj=material_obj,
            #     normalized_with_scores=normalized_with_scores,
            #     allowed_values_dict=allowed_values_dict,
            # )

            print(
                "[DEBUG-RAG-AFTER]",
                json.dumps(normalized_with_scores, ensure_ascii=False, indent=2),
            )

            # 2. Limpeza final dos dados para o output (mesma lógica de antes)
            normalized_clean = {
                char: {
                    "original": strip_units(info["original"]),
                    "matched": strip_units(info["matched"]),
                    "score": info["score"],
                    "alternatives": [
                        {
                            "value": strip_units(alt["value"]),
                            "score": round(alt["score"], 4),
                        }
                        for alt in info.get("alternatives", [])
                    ],
                }
                for char, info in normalized_with_scores.items()
            }

            for char, info in normalized_clean.items():
                result["body"][char] = info["matched"]

            ENABLE_AI_RAG_LEARNING = False

            should_save, clean_for_rag = should_save_material_to_rag(normalized_clean)

            if ENABLE_AI_RAG_LEARNING and should_save:
                try:
                    upsert_material_example(
                        class_name=class_name,
                        material_code=material_code,
                        description=material_description,
                        normalized_values=clean_for_rag,
                        source="ai",
                        approved=False,
                    )
                    print(f"[RAG] Material {material_code} salvo via IA.")
                except Exception as e:
                    print(
                        f"[VECTORSTORE] Erro ao tentar salvar material {material_code}: {e}"
                    )
            else:
                print(
                    f"[RAG-SKIP-SAVE] Salvamento IA bloqueado "
                    f"(enable={ENABLE_AI_RAG_LEARNING}, should_save={should_save})."
                )

            material["output"] = result
            material["normalized"] = normalized_clean

            processed_results.append(
                {
                    "origCode": material_code,
                    "description": material_description,
                    "file": [f.name for f in file_paths],
                    "output": result,
                    "normalized": normalized_clean,
                }
            )

        except Exception as e:
            metric_status = "normalization_error"
            metric_error = str(e)
            processed_results.append(
                {
                    "origCode": material_code,
                    "description": material_description,
                    "file": [f.name for f in file_paths],
                    "error": f"Erro ao normalizar com validador: {str(e)}",
                    "output": result,
                }
            )

        finished_at = datetime.now(timezone.utc)
        metrics_rows.append(
            build_metric_row(
                task_id=task_id,
                project=project,
                class_name=class_name,
                material_code=material_code,
                material_description=material_description,
                material_files=material_files,
                status=metric_status,
                duration_ms=(time.perf_counter() - timer_start) * 1000,
                started_at=started_at,
                finished_at=finished_at,
                error=metric_error,
            )
        )
        update_progress(task_id, idx + 1, total)

    try:
        for file_name, count in file_usage_counter.items():
            if count <= 0:
                file_path = next(
                    (
                        path
                        for path in saved_files_index.get(file_name, [])
                        if path.exists()
                    ),
                    settings.upload_dir / file_name,
                )
                if file_path.exists():
                    delete_file(file_name)
    except Exception as e:
        print(f"[CLEANUP] Erro ao tentar remover arquivos restantes: {e}")

    metrics_reference = None
    metrics_payload = build_metrics_csv_content(task_id, metrics_rows)
    if metrics_payload:
        file_name, file_content = metrics_payload
        try:
            metrics_reference = upload_metrics_content(
                file_content, file_name=file_name
            )
        except Exception as e:
            print(f"[METRICS] Erro ao enviar CSV para o MinIO: {e}")

    finalize_task(
        task_id, processed_results, metrics_file=metrics_reference, status=final_status
    )
