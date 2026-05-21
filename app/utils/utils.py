def extract_allowed_values(class_def: dict) -> dict:
    """
    Extrai tipos e valores permitidos de classDefinition["characteristics"].

    Retorna:
      {
        "RATED VOLTAGE": {"type": "CHAR", "values": ["690VAC", ...]},
        "NUMBER OF POLES": {"type": "NUM", "values": ["1","2","3","4"]}  # se existirem
      }

    Compatível com:
      - values: ["A", "B", ...]
      - values: [{"id": "00001", "text": "A"}, ...]
    """
    allowed: dict = {}

    for char_dict in class_def.get("characteristics", []):
        if not isinstance(char_dict, dict):
            continue

        for _, char_info in char_dict.items():
            if not isinstance(char_info, dict):
                continue

            desc = char_info.get("description")
            char_type = char_info.get("type", "CHAR")
            raw_values = char_info.get("values", []) or []

            # Normaliza values para lista de strings (texto)
            values_text: list[str] = []
            for v in raw_values:
                if isinstance(v, str):
                    txt = v.strip()
                    if txt:
                        values_text.append(txt)
                elif isinstance(v, dict):
                    # novo formato {id, text}
                    txt = (v.get("text") or "").strip()
                    if txt:
                        values_text.append(txt)
                else:
                    # ignora tipos inesperados
                    continue

            # opcional: remover duplicados preservando ordem
            seen = set()
            values_text_unique = []
            for t in values_text:
                if t not in seen:
                    seen.add(t)
                    values_text_unique.append(t)

            if desc:
                allowed[desc] = {
                    "type": char_type,
                    "values": values_text_unique,
                }

    return allowed
