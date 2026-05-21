import json
import re
from collections import Counter
from typing import Dict, Any

from app.services.rag.material_rag import retrieve_similar_examples


INVALID_VALUES = {
    "",
    "NOT FOUND",
    "NONE",
    "NULL",
    "N/A",
    "NAO APLICAVEL",
    "NÃO APLICÁVEL",
    "SEM",
    "PLEASE REVIEW",
}


def _extract_json_from_example(example_text: str) -> dict:
    """
    Extrai o bloco JSON que fica depois de TECHNICAL SPECIFICATIONS.
    """
    match = re.search(
        r"TECHNICAL SPECIFICATIONS:\s*(\{[\s\S]*\})",
        example_text,
        re.IGNORECASE,
    )

    if not match:
        return {}

    try:
        return json.loads(match.group(1))
    except json.JSONDecodeError:
        return {}


def _is_low_confidence(info: Dict[str, Any], threshold: float) -> bool:
    matched = str(info.get("matched", "")).strip().upper()
    score = float(info.get("score", 0))

    if matched in INVALID_VALUES:
        return True

    if score < threshold:
        return True

    return False


def _choose_consensus_value(values: list[str], min_votes: int = 2) -> str | None:
    """
    Só aceita valor vindo da RAG se aparecer em pelo menos 2 exemplos.
    Isso evita copiar valor aleatório de um único material histórico.
    """
    clean_values = [
        str(v).strip()
        for v in values
        if str(v).strip().upper() not in INVALID_VALUES
    ]

    if not clean_values:
        return None

    counter = Counter(clean_values)
    value, votes = counter.most_common(1)[0]

    if votes >= min_votes:
        return value

    return None


def apply_rag_after_extraction(
    material_obj: dict,
    normalized_with_scores: Dict[str, Any],
    allowed_values_dict: Dict[str, Any],
    threshold: float = 0.60,
    top_k: int = 2,
) -> Dict[str, Any]:
    """
    Usa RAG APÓS a extração do PDF.

    Regras:
    - Não mexe em campo com score alto.
    - Não mexe em NUM.
    - Não inventa valor único.
    - Só usa RAG quando existe consenso entre exemplos históricos.
    - Só altera campo CHAR de baixa confiança ou NOT FOUND.
    """

    class_name = material_obj.get("class_name", "")
    description = material_obj.get("description", "")

    similar_examples = retrieve_similar_examples(
        class_name=class_name,
        description=description,
        top_k=top_k,
        threshold=0.8,
    )

    for i, example in enumerate(similar_examples, 1):
        print(f"\n[RAG-POST][EXAMPLE #{i}]")
        print(example[:1500])

    if not similar_examples:
        print("[RAG-POST] Nenhum exemplo histórico encontrado.")
        return normalized_with_scores

    historical_specs = [
        _extract_json_from_example(example)
        for example in similar_examples
    ]

    historical_specs = [spec for spec in historical_specs if spec]

    if not historical_specs:
        print("[RAG-POST] Exemplos encontrados, mas sem JSON técnico válido.")
        return normalized_with_scores

    for field, info in normalized_with_scores.items():
        field_type = allowed_values_dict.get(field, {}).get("type", "CHAR").upper()

        # Segurança: no primeiro momento, RAG não preenche NUM
        if field_type == "NUM":
            continue

        if not _is_low_confidence(info, threshold):
            continue

        candidate_values = []

        for spec in historical_specs:
            if field in spec:
                candidate_values.append(spec[field])

        consensus_value = _choose_consensus_value(candidate_values, min_votes=2)

        if not consensus_value:
            print(f"[RAG-POST][SKIP] Campo {field}: sem consenso histórico.")
            continue

        old_value = info.get("matched")

        normalized_with_scores[field]["matched"] = consensus_value
        normalized_with_scores[field]["rag_applied"] = True
        normalized_with_scores[field]["rag_previous_value"] = old_value

    return normalized_with_scores