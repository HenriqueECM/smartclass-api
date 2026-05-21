import numpy as np
import pickle
import os
import re

from app.core.config import settings
from app.log.config import setup_logger

from difflib import SequenceMatcher
from langchain_openai import AzureOpenAIEmbeddings
from sklearn.metrics.pairwise import cosine_similarity

logger = setup_logger()
class AzureEmbeddingValueValidator:
    def __init__(self, embeddings_cache_path, threshold=0.75, weight_embed=0.5, weight_token=0.5):
        self.threshold = threshold
        self.weight_embed = weight_embed
        self.weight_token = weight_token
        self.model = AzureOpenAIEmbeddings(model=settings.embedding_model_name)

        with open(embeddings_cache_path, "rb") as f:
            self.embeddings_cache = pickle.load(f)

    # ----------------------------
    # Helpers numéricos e unidades
    # ----------------------------
    @staticmethod
    def _extract_number_and_unit(value: str):
        """Extrai primeiro número e unidade (se houver). Ex: '20 mm' -> (20.0, 'mm')"""
        if not value:
            return None, None
        val = value.strip().replace(".", "").replace(",", ".")  # remove milhar, normaliza decimal
        match = re.match(r"([-+]?\d*\.?\d+)\s*([a-zA-Z%]*)", val)
        if match:
            num = float(match.group(1))
            unit = match.group(2).lower() if match.group(2) else None
            return num, unit
        return None, None

    # ----------------------------
    # Normalização simples
    # ----------------------------
    def normalize(self, response_dict):
        result = {}
        for char, val in response_dict.items():
            decision = self._apply_threshold(char, val)
            result[char] = decision["matched"]
        return result

    def normalize_with_scores(self, response_dict):
        result = {}
        for char, val in response_dict.items():
            decision = self._apply_threshold(char, val, return_alternatives=True)
            result[char] = decision
        return result

    # ----------------------------
    # Decisão final
    # ----------------------------
    def _apply_threshold(self, char, val, return_alternatives=False):
        val_str = str(val).strip()
        logger.info(f"Característica '{char}': valor extraído = '{val_str}'")

        if char not in self.embeddings_cache:
            logger.warning(f"Nenhum embedding cacheado para '{char}' — mantendo valor original.")
            return {
                "original": val_str,
                "matched": val_str,
                "score": 0.0,
                "alternatives": [] if return_alternatives else None
            }

        top_k = 10 if return_alternatives else 1
        top_matches = self._find_best_match(val_str, char, top_k=top_k)
        best = top_matches[0]

        logger.info(f"Melhor correspondência para '{val_str}' => '{best['value']}' (score={best['score']:.4f})")

        if best["score"] >= self.threshold:
            matched_value = best["value"]
        else:
            logger.warning(f"Score abaixo do threshold ({self.threshold}) — mantendo valor original.")
            matched_value = val_str

        if return_alternatives:
            already_included = any(alt["value"] == val_str for alt in top_matches)
            if not already_included:
                top_matches.append({"value": val_str, "score": 0.0})

        return {
            "original": val_str,
            "matched": matched_value,
            "score": round(best["score"], 4),
            "alternatives": [
                {"value": alt["value"], "score": round(alt["score"], 4)}
                for alt in top_matches
            ] if return_alternatives else None
        }

    # ----------------------------
    # Matching com camada numérica
    # ----------------------------
    def _find_best_match(self, target_value, char, top_k: int = 10):
        """Compara valor extraído com embeddings + similaridade textual + comparação numérica."""

        options = self.embeddings_cache[char]["values"]
        option_embeddings = self.embeddings_cache[char]["embeddings"]

        # 1) Tenta ranking numérico (quando dá para parsear número)
        t_num, t_unit = self._extract_number_and_unit(target_value)
        if t_num is not None:
            numeric_scores = []
            for candidate in options:
                c_num, c_unit = self._extract_number_and_unit(candidate)
                if c_num is None:
                    continue

                # unidade: se ambos têm unidade, exige igualdade; se algum não tem, deixa passar
                same_unit = (not t_unit or not c_unit or t_unit == c_unit)

                if not same_unit:
                    continue

                # Diferença relativa (evita penalizar números grandes de forma desproporcional)
                rel_diff = abs(t_num - c_num) / max(abs(t_num), 1.0)

                # score numérico: 1.0 se igual; decai com rel_diff
                # ajuste do "scale" controla quão rápido decai; aqui é uma queda suave
                score = 1.0 / (1.0 + rel_diff * 1000.0)

                numeric_scores.append((candidate, score))

            if numeric_scores:
                numeric_scores.sort(key=lambda x: x[1], reverse=True)
                best_numeric = [{"value": c, "score": float(s)} for c, s in numeric_scores[:max(top_k, 1)]]
                return best_numeric
            # se não achou nenhum candidato numérico compatível, cai para embeddings

        # 2) Embeddings
        target_embedding = self.model.embed_query(target_value)
        embedding_scores = cosine_similarity([target_embedding], option_embeddings)[0]

        # 3) Token similarity + combinação
        combined_scores = []
        for i, candidate in enumerate(options):
            token_score = self._token_similarity(target_value, candidate)
            embed_score = embedding_scores[i]
            combined = self.weight_embed * embed_score + self.weight_token * token_score
            combined_scores.append(combined)

        sorted_indices = np.argsort(combined_scores)[::-1]

        top_k_eff = max(top_k, 1)
        top_indices = sorted_indices[:top_k_eff]

        return [
            {"value": options[idx], "score": float(combined_scores[idx])}
            for idx in top_indices
        ]

    @staticmethod
    def _token_similarity(a, b):
        return SequenceMatcher(None, a.upper(), b.upper()).ratio()
