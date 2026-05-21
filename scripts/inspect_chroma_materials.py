import argparse
import json

from app.services.rag.material_rag import _get_vectorstore, _normalize_class

def check_material_codes(material_codes: list[str]):
    vs = _get_vectorstore()
    col = vs._collection

    print("=" * 80)
    print("VERIFICAÇÃO DE CÓDIGOS NO CHROMA")
    print("=" * 80)

    for code in material_codes:
        result = col.get(
            where={"origCode": code.strip()},
            include=["metadatas"],
            limit=1,
        )

        found = len(result.get("ids", [])) > 0

        if found:
            meta = result["metadatas"][0]
            print(f"[FOUND] {code}")
            print(f"   class_name: {meta.get('class_name')}")
            print(f"   description: {meta.get('description')}")
        else:
            print(f"[NOT FOUND] {code}")

        print("-" * 40)


def _extract_specs_json(doc_text: str) -> dict | None:
    marker = "TECHNICAL SPECIFICATIONS:"
    idx = doc_text.find(marker)
    if idx == -1:
        return None

    # Procura o primeiro '{' após o marcador
    json_start = doc_text.find("{", idx)
    if json_start == -1:
        return None

    json_str = doc_text[json_start:].strip()

    # Tenta carregar direto
    try:
        return json.loads(json_str)
    except json.JSONDecodeError:
        # Se tiver lixo depois do último '}', corta
        last_brace = json_str.rfind("}")
        if last_brace != -1:
            try:
                return json.loads(json_str[: last_brace + 1])
            except json.JSONDecodeError:
                return None
        return None


def inspect_chroma(
    class_name: str | None = None,
    material_code: str | None = None,
    limit: int = 20,
):
    vs = _get_vectorstore()
    col = vs._collection

    print("=" * 80)
    print(f"Total de documentos na coleção: {col.count()}")
    print("=" * 80)

    # Filtro de metadados
    where: dict = {}

    if class_name:
        normalized = _normalize_class(class_name)
        where["class_name"] = normalized
    else:
        normalized = None

    if material_code:
        where["origCode"] = str(material_code).strip()

    if where:
        print(f"[INFO] Filtro where = {where}")
    else:
        print("[INFO] Sem filtro (atenção: pode trazer muitos documentos).")

    # Busca documentos
    result = col.get(
        where=where or None,
        include=["documents", "metadatas"],
        limit=limit,
    )

    ids = result.get("ids", [])
    docs = result.get("documents", [])
    metas = result.get("metadatas", [])

    if not ids:
        print("\n[INFO] Nenhum documento encontrado para o filtro informado.")
        if normalized:
            print(f"       class_name (normalizado): {normalized}")
        return

    print(f"\n[INFO] Retornados {len(ids)} documentos (limit={limit}).\n")

    for doc_id, doc_text, meta in zip(ids, docs, metas):
        print("=" * 80)
        print(f"ID          : {doc_id}")
        print(f"class_name  : {meta.get('class_name')}")
        print(f"origCode    : {meta.get('origCode')}")
        print(f"description : {meta.get('description')}")
        pdf_obj = meta.get("pdf_object_name")
        if pdf_obj:
            print(f"pdf_object  : {pdf_obj}")
        print("-" * 80)

        specs = _extract_specs_json(doc_text or "")
        if specs is None:
            print("[WARN] Não foi possível extrair o JSON de TECHNICAL SPECIFICATIONS.")
            print("Texto bruto (primeiras 200 chars):")
            print((doc_text or "")[:200])
        else:
            print("JSON TECHNICAL SPECIFICATIONS:")
            print(json.dumps(specs, ensure_ascii=False, indent=2))

        print()  # linha em branco entre materiais


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Inspeção dos materiais salvos na RAG (Chroma) para uma classe."
    )
    parser.add_argument(
        "--class",
        dest="class_name",
        default=None,
        help="Classe SAP para filtrar (ex.: MAT_PCSIM_001). Se omitido, não filtra por classe.",
    )
    parser.add_argument(
        "--code",
        nargs="+",
        dest="material_code",
        default=None,
        help="Código do material (origCode) para filtrar. Opcional.",
    )
    parser.add_argument(
        "--limit",
        dest="limit",
        type=int,
        default=100,
        help="Número máximo de documentos a exibir (default=100).",
    )

    args = parser.parse_args()

    if args.material_code:
        for code in args.material_code:
            inspect_chroma(
                material_code=code,
                limit=1,
            )
    else:
        inspect_chroma(
            class_name=args.class_name,
            material_code=None,
            limit=args.limit,
        )