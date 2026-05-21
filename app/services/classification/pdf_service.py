import logging
from app.handlers.agents_handler import agents_handler 
from app.handlers.llm_handler import llm_handler 

logger = logging.getLogger(__name__)

async def process_pdf(material, files_dir, use_agents: bool, should_delete: bool):
    try:
        if use_agents:
            # Se o agents_handler for síncrono, mantenha assim. 
            # Se ele também for async, adicione await agents_handler(material)
            return agents_handler(material)
        else:
            # ADICIONADO O AWAIT AQUI: Essencial porque o llm_handler agora é async
            return await llm_handler(material, files_dir, should_delete, provider="azure")
            
    except Exception as e:
        logger.error(f"[PROCESS] Internal error: {str(e)}")
        return {
            "result": False,
            "error": "An internal error occurred. Please contact support.",
            "status_code": 500
        }