import logging
from typing import Dict
from app.services.rag.material_rag import retrieve_similar_examples

logger = logging.getLogger(__name__)


def build_historical_examples_block(material: Dict, top_k: int = 3) -> str:
    class_name = material.get("class_name", "UNKNOWN_CLASS")
    description = material.get("description", "")

    logger.debug(
        f"[RAG] Searching historical examples for class='{class_name}' "
        f"desc='{description[:60]}...'"
    )

    similar_examples = retrieve_similar_examples(
        class_name=class_name,
        description=description,
        top_k=top_k,
    )

    HEADER = "### REFERENCE KNOWLEDGE BASE (HISTORICAL DATA) ###"
    FOOTER = "### END OF REFERENCE KNOWLEDGE ###"

    if not similar_examples:
        return (
            f"{HEADER}\n"
            "No validated historical examples found.\n"
            "Use ONLY the PDF document as source of truth.\n"
            f"{FOOTER}"
        )

    formatted_examples = []
    for i, example_text in enumerate(similar_examples, 1):
        formatted_examples.append(
            f"--- REFERENCE EXAMPLE #{i} ---\n{example_text}"
        )

    examples_text = "\n\n".join(formatted_examples)

    return (
        f"{HEADER}\n"
        "These are validated historical examples from the same SAP class.\n"
        "They are provided ONLY to help understand naming conventions, field formats,\n"
        "units, and expected characteristic structure.\n\n"
        "STRICT RULES:\n"
        "1. NEVER copy values directly from historical examples.\n"
        "2. NEVER use historical examples to override or replace PDF values.\n"
        "3. Historical examples are NOT evidence.\n"
        "4. Use historical examples only for formatting or terminology guidance.\n"
        "5. If a field is missing or ambiguous in PDF, return NOT FOUND instead of guessing.\n\n"
        f"{examples_text}\n\n"
        f"{FOOTER}"
    )