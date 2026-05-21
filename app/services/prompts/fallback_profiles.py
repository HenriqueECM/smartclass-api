def should_use_gemini_fallback(field_name: str, field_type: str, profile: str) -> bool:
    field_upper = field_name.upper()

    if field_type == "CHAR":
        return True

    if field_type == "NUM":
        if profile == "VISUAL_DRAWING":
            blocked = {
                "ALTURA",
                "ESPESSURA",
                "LARGURA/DIAMETRO",
                "DIAMETRO FURO FIXACAO",
                "TEMPERATURA MINIMA TRABALHO",
                "TEMPERATURA MAXIMA TRABALHO",
                "VALOR DUREZA VEDACAO",
            }
            return field_upper not in blocked

        return True

    return False