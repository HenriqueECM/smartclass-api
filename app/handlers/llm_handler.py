import json
import logging
import uuid
import io
import re
from functools import lru_cache
from pathlib import Path 

# SDK ESTÁVEL (Substitui o ADK quebrado)
from google import genai
from google.genai import types

# Azure & LangChain
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import AzureChatOpenAI
from openai import AzureOpenAI
from pydantic import BaseModel, Field, create_model, ConfigDict

from app.core.config import settings
from app.utils.file_utils import delete_file
from app.utils.pdf_utils import split_pdf_bytes_by_pages
from app.services.prompts.extraction_profiles import get_profile_for_class
from app.services.prompts.system_prompts import get_system_prompt
from app.services.prompts.user_prompts import get_user_prompt

logger = logging.getLogger(__name__)

# 1. CLIENTE GOOGLE (Usa as credenciais que você configurou na main.py)
client_google = genai.Client(
    vertexai=True, 
    project=settings.gcp_project_name,
    location=settings.gcp_location
)

class LLMProcessingError(Exception):
    """Raised when there is an issue with LLM processing."""


def chunk_dict_keys(keys: list, size: int):
    """Divide uma lista de chaves em pedacos e retorna dict com valores vazios."""
    for i in range(0, len(keys), size):
        yield {k: "" for k in keys[i : i + size]}


class StrictChunkOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")


def build_chunk_output_model(fields: list[str]) -> type[BaseModel]:
    return _build_chunk_output_model(tuple(fields))


@lru_cache(maxsize=128)
def _build_chunk_output_model(fields: tuple[str, ...]) -> type[BaseModel]:
    schema_fields = {
        field_name: (
            str,
            Field(
                ...,
                description=f"Extracted value for the field '{field_name}'.",
            ),
        )
        for field_name in fields
    }
    return create_model(
        f"ClassificationChunkOutput_{abs(hash(tuple(fields)))}",
        __base__=StrictChunkOutput,
        **schema_fields,
    )


def build_azure_responses_client() -> AzureOpenAI:
    return AzureOpenAI(
        api_key=settings.azure_openai_api_key,
        api_version=settings.openai_api_version,
        azure_endpoint=settings.azure_openai_endpoint,
    )


def upload_pdf_part(client: AzureOpenAI, part_name: str, part_bytes: bytes) -> str:
    file_stream = io.BytesIO(part_bytes)
    file_stream.name = part_name
    uploaded_file = client.files.create(
        file=file_stream,
        purpose="assistants",
    )
    return uploaded_file.id


def classify_fields_with_pdf_parts(
    client: AzureOpenAI,
    system_prompt: str,
    user_prompt: str,
    pdf_parts: list[tuple[str, bytes]],
    chunk_output_model: type[BaseModel],
) -> dict:
    merged_result: dict = {}

    for part_index, (part_name, part_bytes) in enumerate(pdf_parts, start=1):
        file_id = upload_pdf_part(client, part_name, part_bytes)
        try:
            prompt_with_context = (
                f"{user_prompt}\n"
                f"This is PDF part {part_index} of {len(pdf_parts)}.\n"
                f"Current extracted values:\n{json.dumps(merged_result, ensure_ascii=False, indent=2)}\n\n"
                f"Update values only if this PDF part provides stronger evidence.\n"
                f"Keep previously extracted values when this part does not improve them.\n"
            )

            response = client.responses.parse(
                model=settings.llm_model_name,
                input=[
                    {
                        "role": "system",
                        "content": [
                            {
                                "type": "input_text",
                                "text": system_prompt,
                            }
                        ],
                    },
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "input_text",
                                "text": prompt_with_context,
                            },
                            {
                                "type": "input_file",
                                "file_id": file_id,
                            },
                        ],
                    },
                ],
                text_format=chunk_output_model,
            )
        finally:
            try:
                client.files.delete(file_id)
            except Exception as delete_error:
                logger.warning(
                    f"[LLM][Azure] Failed to delete uploaded PDF part {part_name}: {delete_error}"
                )

        parsed_output = response.output_parsed
        if parsed_output is None:
            response_text = getattr(response, "output_text", "") or ""
            if response_text:
                raise LLMProcessingError(
                    f"Structured output was not returned by Azure Responses API. Raw output: {response_text}"
                )
            raise LLMProcessingError(
                "Empty structured response received from Azure Responses API."
            )

        merged_result.update(parsed_output.model_dump())

    return merged_result


def llm_handler_azure(
    material: dict, files_dir: str, should_delete: bool, chunk_size: int = 20):
    """Processa o material usando Azure Responses API com PDF como entrada."""
    try:
        model_data = material.get("model", {})
        description = material.get("description", "")
        class_name = material.get("class_name", "")
        profile = get_profile_for_class(class_name)

        print(f"[PROMPT PROFILE] Using profile: {profile} for class {class_name}")

        allowed_values_raw = material.get("allowed_values", {})
 
        allowed_values = {}
        allowed_types = {}

        for key, data in allowed_values_raw.items():
            if isinstance(data, dict):
                allowed_types[key] = data.get("type", "CHAR")
                allowed_values[key] = data.get("values", [])
            else:
                allowed_types[key] = "CHAR"
                allowed_values[key] = data

        file_list = material.get("files", [])
        if not file_list:
            raise LLMProcessingError("No file provided in material['files'].")

        pdf_parts: list[tuple[str, bytes]] = []
        for pdf_name in file_list:
            pdf_path = Path(files_dir) / pdf_name
            
            if not str(pdf_path).lower().endswith(".pdf"):
                raise LLMProcessingError(f"Arquivo '{pdf_path.name}' nao e um PDF.")
            
            if profile == "VISUAL_DRAWING":
                with open(pdf_path, "rb") as f:
                    pdf_parts.append((pdf_path.name, f.read()))
            else:
                pdf_parts.extend(split_pdf_bytes_by_pages(pdf_path))

        target_fields = list(model_data.keys())
        if not target_fields:
            raise LLMProcessingError("No target fields found in material['model'].")

        system_prompt = get_system_prompt(profile=profile)
 
        client = build_azure_responses_client()
        final_result = {}

        for chunk in chunk_dict_keys(target_fields, chunk_size):
            fields = list(chunk.keys())
            chunk_output_model = build_chunk_output_model(fields)
            allowed_for_chunk = {
                field: {
                    "type": allowed_types.get(field, "CHAR").upper(),
                    "allowed_values": allowed_values.get(field, []),
                }
                for field in fields
            }

            user_prompt = get_user_prompt(
                description=description,
                fields=fields,
                allowed_for_chunk=allowed_for_chunk,
                profile=profile,
            )

            chunk_result = classify_fields_with_pdf_parts(
                client=client,
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                pdf_parts=pdf_parts,
                chunk_output_model=chunk_output_model,
            )
            final_result.update(chunk_result)

        if should_delete:
            for pdf_name in file_list:
                delete_file(pdf_name)

        validated_result = llm_verifier(final_result, allowed_values, allowed_types)
        return {
            "body": validated_result,
            "media_type": "application/json",
            "status_code": 200,
        }

    except LLMProcessingError as e:
        logger.error(f"[LLM][Azure] Error processing PDF/LLM: {str(e)}")
        return {
            "result": False,
            "error": str(e),
            "status_code": 500,
        }

    except Exception as e:
        logger.error(f"[LLM][Azure] Unexpected error: {str(e)}")
        return {
            "result": False,
            "error": "An unexpected error occurred while processing with LLM Azure.",
            "status_code": 500,
        }
    
async def llm_rag_reviewer_azure(
    material_obj: dict,
    normalized_with_scores: dict,
    historical_examples: list[str],
    allowed_values_dict: dict,
) -> dict:
    system_prompt = """
        You are a senior SAP material data reviewer.

        You receive:
        1. Extracted and normalized values from a PDF.
        2. Historical examples retrieved from a trusted RAG database.
        3. Allowed SAP values.

        Your task is to review the extracted values.

        Rules:
        - The PDF extraction is the primary source.
        - RAG examples are auxiliary historical references.
        - Do not blindly copy RAG values.
        - Only correct a field when historical examples show strong consistency and the current value appears incompatible.
        - Never change MODEL/FABRICANTE unless clearly wrong.
        - For numeric fields, be very conservative.
        - Return only a valid JSON object with the same fields.
    """

    user_prompt = f"""
        MATERIAL:
        {json.dumps(material_obj, ensure_ascii=False, indent=2)}

        CURRENT EXTRACTED VALUES:
        {json.dumps(normalized_with_scores, ensure_ascii=False, indent=2)}

        HISTORICAL RAG EXAMPLES:
        {json.dumps(historical_examples, ensure_ascii=False, indent=2)}

        ALLOWED SAP VALUES:
        {json.dumps(allowed_values_dict, ensure_ascii=False, indent=2)}

        Return the reviewed final JSON.
        Each key must have only the final string value.
    """

    llm = AzureChatOpenAI(
        deployment_name="gpt-5-chat",
        temperature=0,
    )

    response = llm.invoke(
        [
            SystemMessage(content=system_prompt),
            HumanMessage(content=user_prompt),
        ],
        response_format={"type": "json_object"},
    )

    return json.loads(response.content)


async def llm_handler_gemini(material: dict, low_conf_fields: dict, historical_block: str):
    """
    Agente B: Simula o comportamento de 2 agentes (Pesquisador + Formatador)
    usando o SDK estável do Google.
    """

    description = material.get("description", "")
    print(f"[AGENT B - GEMINI] Iniciando pesquisa de certeza real para: {description}")

    if historical_block:
        print(f"[DEBUG - AGENTE B] Contexto Histórico de Apoio:\n{historical_block}\n")
    else:
        print("[DEBUG - AGENTE B] Nenhum histórico de apoio disponível.\n")

    # Ferramenta de busca nativa
    google_search_tool = types.Tool(google_search = types.GoogleSearch())

    research_prompt = f"""
    ROLE: Senior SAP Material Specialist conducting technical research.
    GOAL: Use Google Search to find the official manufacturer specifications for the material below.
    
    MATERIAL TO RESEARCH: {description}
    
    FIELDS REQUIRING CLARIFICATION:
    {json.dumps(low_conf_fields, ensure_ascii=False, indent=2)}
    
    RESEARCH INSTRUCTIONS:
    1. Search for the official manufacturer datasheet or product page.
    2. Identify the exact dimensions and technical specifications for each field above.
    3. Apply terminology translations if needed:
        'Lamiera'  → Steel Sheet
        'Foro'     → Internal Diameter
        'Larghezza' → Width
        'Spessore'  → Thickness
    4. Report the exact values found, including units, and cite the source.
    
    Return a detailed technical research report with the values found for each field.
    """

    try:
        # Chamada do "Agente Pesquisador"
        research_response = client_google.models.generate_content(
            model=settings.gcp_gemini_model,
            contents=research_prompt,
            config=types.GenerateContentConfig(
                tools=[google_search_tool], 
                temperature=0
            )
        )
        
        research_text = research_response.text
        print(f"[AGENT B] Pesquisa concluída ({len(research_text)} chars). Iniciando formatação...")

        format_prompt = f"""
        You are a SAP Data Formatter. Your task is to extract technical values from the research
        report below and format them into a valid SAP JSON object.
        
        RESEARCH REPORT:
        {research_text}
        
        TARGET JSON KEYS: {list(low_conf_fields.keys())}
        
        {historical_block}
        
        SAP FORMATTING RULES (MANDATORY):
        1. Return ONLY a valid JSON object — no explanations, no markdown, no extra text.
        2. SPECIFICITY FIRST: Always prefer the most specific value.
            Example: if research says '6202', return '6202' NOT '6200 series'.
        3. UNITS AND TYPE: ALL values must be returned as JSON strings (not numbers).
           Numeric values: string with comma decimal, no units.
           Example: return \\"15,000\\" not 150, return \\"35\\" not 35.\n
        4. DECIMALS: Use comma as decimal separator (e.g., "25,4" not "25.4").
        5. CATEGORICAL: All categorical (CHAR) values in UPPERCASE.
        6. PATTERN MATCHING: Use the historical examples above (if present) to validate
            that your values match the expected SAP nomenclature for this material class.
            Example: if historical examples use "ACO INOX" and research says "stainless steel",
            return "ACO INOX".
        7. NOT FOUND: If the research did not find a value for a field, return "NOT FOUND".
        
        Return the JSON object now:
        """

        final_response = client_google.models.generate_content(
            model=settings.gcp_gemini_model,
            contents=format_prompt,
            config=types.GenerateContentConfig(temperature=0)
        )

        raw_text = final_response.text
        print(f"[AGENT B] Resposta bruta do formatador:\n{raw_text}\n")

        # Extração final do JSON
        match = re.search(r"(\{[\s\S]*\})", raw_text)
        if match:
            try:
                parsed = json.loads(match.group(1))
                print(f"[AGENT B] JSON extraído com sucesso: {parsed}")
                return parsed
            except json.JSONDecodeError as e:
                logger.warning(f"[AGENT B] Primeira tentativa de parse falhou: {e}")
 
        # Tentativa 2: remove blocos markdown e tenta de novo
        clean_text = re.sub(r"```(?:json)?|```", "", raw_text).strip()
        try:
            parsed = json.loads(clean_text)
            print(f"[AGENT B] JSON extraído após limpeza de markdown: {parsed}")
            return parsed
        except json.JSONDecodeError:
            logger.error(
                f"[AGENT B] Não foi possível extrair JSON válido da resposta do formatador. "
                f"Retornando campos originais sem alteração."
            )
 
        return low_conf_fields

    except Exception as e:
        logger.error(f"[AGENT B] Erro no processamento: {e}")
        return low_conf_fields


def llm_verifier(result_body: dict, allowed_values: dict, allowed_types: dict):
    system_message = """
        You are a validation model specialized in verifying and correcting SAP characteristic values.

        You will receive:
        - A JSON object with extracted characteristic values.
        - A dictionary of allowed SAP values for each characteristic.
        - The data type for each field (CHAR or NUM).

        Your task:

        1. For CHAR fields:
        - If allowed values exist and the extracted value is not in the list,
            select the most semantically equivalent allowed value.
        - If no close match exists, return the allowed value that represents
            'Not Applicable' or 'No Information' (e.g., 'SEM', 'N/A', 'NONE', 'NAO APLICAVEL'),
            if it exists.
        - If allowed values are empty (the field is free-text), keep the extracted value as is.

        2. For NUM fields:
        - Ensure the value is numeric (use comma for decimals).
        - If the value is missing, return "NOT FOUND". Do NOT use "0" unless the document explicitly says zero.

        3. Always maintain the same JSON structure as the input.

        4. Do not remove or rename any fields.
    """

    llm = AzureChatOpenAI(deployment_name="gpt-5-chat", temperature=0)
    user_prompt = f"""
    Classified JSON:
    {json.dumps(result_body, ensure_ascii=False, indent=2)}

    Allowed values:
    {json.dumps(allowed_values, ensure_ascii=False, indent=2)}

    Field types:
    {json.dumps(allowed_types, ensure_ascii=False, indent=2)}

    Return a corrected JSON following the rules above.
    """
    print(f"[LLM VERIFIER] Validando dados extraídos pelo Agente A...")

    response = llm.invoke(
        [SystemMessage(
            content=system_message
            ), 
        HumanMessage(
            content=user_prompt)
        ],
        response_format={"type": "json_object"},
    )
    print(f"[LLM VERIFIER] JSON Validado: {response.content}")

    corrected = json.loads(response.content)

    SPECIAL_FREE_TEXT_FIELDS = {"FABRICANTE", "MANUFACTURER"}

    for field in SPECIAL_FREE_TEXT_FIELDS:
        if field in result_body:
            raw = str(result_body[field]).strip()
            raw_upper = raw.upper()
            # Se o valor extraído pelo Agente A não for vazio nem 'SEM'/'NOT FOUND', preserva
            if raw and raw_upper not in {"SEM", "NOT FOUND", "N/A", "NAO APLICAVEL"}:
                print(f"[LLM VERIFIER] Preservando valor bruto do campo {field}: {raw}")
                corrected[field] = raw

    return corrected

async def llm_handler(material: dict, files_dir: str, should_delete: bool, provider: str = "azure", **kwargs):

    provider = provider.lower()
    if provider == "azure":
        return llm_handler_azure(material, files_dir, should_delete)
    if provider == "gemini":
        return await llm_handler_gemini(
            material=material, 
            low_conf_fields=kwargs.get("low_conf_fields", {}),
            historical_block=kwargs.get("historical_block", "")
        )
    return {"result": False, "error": f"Provider '{provider}' nao suportado.", "status_code": 400,}