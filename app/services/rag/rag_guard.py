def should_save_material_to_rag(
    normalized_clean: dict,
    source: str = "ai",
    approved: bool = False,
) -> tuple[bool, dict]:
    """
    Só salva na RAG quando:
    - veio de fonte confiável, como GSM/planilha validada; ou
    - foi aprovado manualmente.
    
    Nunca salva automaticamente saída da IA apenas por score.
    """

    if source == "ai" and not approved:
        return False, {}

    MIN_GLOBAL_SCORE = 0.80
    MIN_FIELD_SCORE = 0.90
    MIN_VALID_RATIO = 0.70

    total_fields = len(normalized_clean)
    valid_fields = 0
    scores = []
    filtered_values = {}

    invalid_values = {
        "NOT FOUND",
        "ERRO",
        "",
        "NONE",
        "NULL",
        "PLEASE REVIEW",
    }

    for field, info in normalized_clean.items():
        value = str(info["matched"]).strip().upper()
        score = info["score"]

        scores.append(score)

        if value in invalid_values:
            continue

        if score < MIN_FIELD_SCORE:
            continue

        valid_fields += 1
        filtered_values[field] = info["matched"]

    global_score = sum(scores) / len(scores) if scores else 0
    valid_ratio = valid_fields / total_fields if total_fields else 0

    should_save = (
        global_score >= MIN_GLOBAL_SCORE
        and valid_ratio >= MIN_VALID_RATIO
    )

    return should_save, filtered_values