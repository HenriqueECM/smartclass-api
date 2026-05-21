import json
import pickle
from app.core.config import settings, BASE_DIR
from app.core.validator import AzureEmbeddingValueValidator
from pathlib import Path
from langdetect import detect, DetectorFactory
DetectorFactory.seed = 0  # resultado determinístico

def detect_lang_from_values(values_dict):
    all_text = " ".join(
        v for values in values_dict.values() for v in values if isinstance(v, str)
    )
    if not all_text.strip():
        return "en"  
    
    try:
        lang = detect(all_text)
        return "pt" if lang == "pt" else "en"
    except:
        return "en"  

def _get_cache_paths(class_name, lang, folder=settings.embedding_cache_dir):
    """Monta os caminhos dos arquivos de cache para uma classe e idioma"""
    folder = Path(folder)
    if not folder.is_absolute():
        folder = BASE_DIR / folder
    
    json_path = folder / f"embeddings_cache_{class_name}_{lang}.json"
    pkl_path = folder / f"embeddings_cache_{class_name}_{lang}.pkl"
    return json_path, pkl_path


def load_or_update_cache(class_name, allowed_values_dict, lang="pt", folder=settings.embedding_cache_dir):
    """Salva os valores permitidos como JSON (para fins de consulta)"""
    json_path, _ = _get_cache_paths(class_name, lang, folder)

    if not json_path.exists():
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump(allowed_values_dict, f, indent=4, ensure_ascii=False)

    return json_path


def generate_and_save_embeddings(class_name, allowed_values_dict, model, lang="pt", folder=settings.embedding_cache_dir):
    """
    Gera e salva embeddings apenas para características textuais (CHAR),
    compatível com os formatos antigo e novo de allowed_values_dict.
    """
    _, pkl_path = _get_cache_paths(class_name, lang, folder)

    if pkl_path.exists():
        return pkl_path

    embeddings_dict = {}

    for char, data in allowed_values_dict.items():
        # 🔧 retrocompatibilidade: aceita o formato antigo (lista simples)
        if isinstance(data, dict):
            char_type = data.get("type", "CHAR").upper()
            values = data.get("values", [])
        else:
            char_type = "CHAR"
            values = data

        # ⚙️ ignora campos não textuais (NUM, DATE, etc.)
        if char_type != "CHAR":
            continue

        if not values:
            continue

        print(f"[INFO] Gerando embeddings para '{char}' ({char_type}), {len(values)} valores.")
        embeddings_dict[char] = {
            "type": char_type,
            "values": values,
            "embeddings": model.embed_documents(values)
        }

    # 🔒 salva o cache final
    with open(pkl_path, "wb") as f:
        pickle.dump(embeddings_dict, f)

    return pkl_path


def prepare_validator(class_name: str, allowed_values_dict: dict, model=None, lang=None) -> AzureEmbeddingValueValidator:
    """Prepara e retorna uma instância do validador com os embeddings necessários."""
    if not allowed_values_dict:
        raise ValueError(f"[ERRO] allowed_values_dict está vazio para a classe '{class_name}'.")

    # Detecta idioma se não for passado
    if lang is None:
        lang = detect_lang_from_values(allowed_values_dict)
        print(f"[INFO] Idioma detectado automaticamente: {lang}")

    load_or_update_cache(class_name, allowed_values_dict, lang=lang)


    _, pkl_path = _get_cache_paths(class_name, lang)

    if not pkl_path.exists():
        print(f"[INFO] Embeddings para a classe '{class_name}' ({lang}) não encontrados. Gerando agora...")
        generate_and_save_embeddings(class_name, allowed_values_dict, model, lang=lang)

    if not pkl_path.exists():
        raise RuntimeError(f"[ERRO] Falha ao gerar embeddings para a classe '{class_name}' ({lang}).")
    
    return AzureEmbeddingValueValidator(
        embeddings_cache_path=pkl_path,
        threshold=settings.validator_threshold,
        weight_embed=settings.validator_weight_embed,
        weight_token=settings.validator_weight_token
    )