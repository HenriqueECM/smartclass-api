import json
import re
import uuid  # Importante para evitar colisão de IDs
from typing import List, Dict
from langchain_community.vectorstores import Chroma
from pathlib import Path
from langchain_openai import AzureOpenAIEmbeddings
from app.core.config import settings
from dotenv import load_dotenv
load_dotenv(".env")

CHROMA_DIR = Path("data/chroma_materials")
COLLECTION_NAME = "material_history"

embeddings = AzureOpenAIEmbeddings(model=settings.embedding_model_name)

def _get_vectorstore() -> Chroma:
    return Chroma(
        collection_name=COLLECTION_NAME,
        embedding_function=embeddings,
        persist_directory=str(CHROMA_DIR),
    )

def _build_material_text(
    class_name: str,
    material_code: str,
    description: str,
    normalized_values: Dict,
) -> str:
    return (
        f"MATERIAL TYPE: {class_name}\n"
        f"PART NUMBER: {material_code}\n"
        f"DESCRIPTION: {description}\n"
        f"TECHNICAL SPECIFICATIONS:\n"
        f"{json.dumps(normalized_values, ensure_ascii=False, indent=2)}"
    )

def _simplify_normalized_values(normalized_values: Dict) -> Dict:
    """
    Converte o JSON 'rico' (com original/matched/score/alternatives)
    em um dict simples, usando principalmente o valor 'matched'.

    - Se o valor já for escalar (string, número), mantém como está
      (caso da ingestão via Excel).
    - Se for dict com 'matched'/'original', usa o 'matched';
      se não tiver 'matched', cai para 'original'.
    """
    simple: Dict = {}

    for field, value in normalized_values.items():
        # Caso da ingestão histórica: valor já é string/numérico
        if not isinstance(value, dict):
            simple[field] = value
            continue

        # Caso da classificação nova: dict com matched/original
        matched = value.get("matched")
        original = value.get("original")

        if matched not in (None, ""):
            simple[field] = matched
        else:
            simple[field] = original

    return simple

def _normalize_class(class_name: str) -> str:
    """Normalização canônica de classe — usada em TODA ingestão e busca."""
    return class_name.strip().upper().replace(" ", "_").replace("CLASSE_", "")

def upsert_material_example(
    class_name: str,
    material_code: str,
    description: str,
    normalized_values: Dict,
    source: str = "unknown",
    approved: bool = False,
):
    vs = _get_vectorstore()
    
    clean_class = _normalize_class(class_name)

    simple_values = _simplify_normalized_values(normalized_values)

    text = _build_material_text(clean_class, material_code, description, simple_values)

    stable_id = f"{clean_class}::{material_code.strip()}"

    vs.add_texts(
        texts=[text],
        metadatas=[{"class_name": clean_class, "origCode": material_code, "description": description, "source": source, "approved": approved}],
        ids=[stable_id],
    )
    print(f"[RAG] Upsert material {material_code} (class={clean_class}) no vector store")


def retrieve_similar_examples(
    class_name: str,
    description: str,
    top_k: int = 2,
    threshold: float = 0.8
    ,
) -> List[str]:
    vs = _get_vectorstore()
    normalized_class = _normalize_class(class_name)
    query = f"Class: {normalized_class}, Description: {description}"

    # 1. Busca Semântica Normal
    docs = vs.similarity_search_with_score(
        query,
        k=10,
        filter={"class_name": normalized_class},
    )

    codes_in_description = re.findall(r'\b\d{3,6}\b', description) # busca de números de 4 dígitos

    final_list = []

    for doc, score in docs:
        if any(code in doc.page_content for code in codes_in_description):
            if score <= threshold:
                final_list.append(doc.page_content)

    for doc, score in docs:
        if doc.page_content not in final_list and score <= threshold:
            final_list.append(doc.page_content)

    print(f"[RAG-DEBUG] {len(final_list)}/{len(docs)} exemplos passaram no threshold {threshold}")

    print(f"\n[RAG-RETRIEVE] Classe: {normalized_class}")
    print(f"[RAG-RETRIEVE] Query description: {description}")
    print(f"[RAG-RETRIEVE] Total docs returned: {len(docs)}")

    for idx, (doc, score) in enumerate(docs, 1):
        print(f"\n[RAG-RETRIEVE] #{idx}")
        print(f"score/distancia: {score}")
        print(f"class_name: {doc.metadata.get('class_name')}")
        print(f"origCode: {doc.metadata.get('origCode')}")
        print(f"description: {doc.metadata.get('description')}")
        print("content preview:")
        print(doc.page_content[:1200])

    return final_list[:top_k]