import json
import re
import logging
from app.handlers.agents import create_validation_crew # type: ignore

logger = logging.getLogger(__name__)

class AgentProcessingError(Exception):
    """Raised when the agent response is invalid or cannot be parsed."""


def agents_handler(material: dict):
    """
    Processa o material usando agentes (crew/agents).
    """
    try:
        model_data = material.get('model', {})
        description = material.get('description', '')

        if not model_data:
            raise AgentProcessingError("Missing 'model' data in material.")

        characteristics_list = list(model_data.keys())
        user_question = ", ".join(f'{k}: {v}' for k, v in model_data.items())

        validation_crew = create_validation_crew()
        response = validation_crew.kickoff(inputs={
            "material_description": description,
            "characteristics": ", ".join(characteristics_list),
            "material_model": user_question
        })

        
        match = re.search(r'{.*}', response.raw, re.DOTALL)
        if not match:
            raise AgentProcessingError("No JSON object found in agent response.")

        try:
            result = json.loads(match.group())
        except json.JSONDecodeError:
            raise AgentProcessingError("The response returned by the agents is not a valid JSON object.")

        return {
            "body": result,
            "media_type": "application/json",
            "status_code": 200
        }

    except AgentProcessingError as e:
        logger.error(f"[AGENTS] Error processing agent response: {str(e)}")
        return {
            "result": False,
            "error": str(e),
            "status_code": 500
        }

    except Exception as e:
        logger.error(f"[AGENTS] Unexpected error: {str(e)}")
        return {
            "result": False,
            "error": "An unexpected error occurred while processing with agents.",
            "status_code": 500
        }
