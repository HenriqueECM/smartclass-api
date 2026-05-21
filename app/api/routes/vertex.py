import os
import base64
import json
from google.oauth2 import service_account
import vertexai
from vertexai.preview.generative_models import GenerativeModel, Part
from dotenv import load_dotenv
from fastapi import APIRouter
load_dotenv()

router = APIRouter()

@router.get("/")
async def vertex():
    
    gcp_sa_key_base64 = os.getenv("GCP_SA_KEY")
    assert gcp_sa_key_base64, "Variável de ambiente GCP_SA_KEY não está setada!a"

    try:
        gcp_sa_key = base64.b64decode(gcp_sa_key_base64).decode('utf-8')
        sa_key_dict = json.loads(gcp_sa_key)
    except Exception as e:
        print("Erro ao decodificar a chave:", e)
        print("Conteúdo base64:", gcp_sa_key_base64[:50])

    credentials = service_account.Credentials.from_service_account_info(sa_key_dict)

    vertexai.init(
        project="smartclassai",
        location="us-central1",
        credentials=credentials
    )

    gemini_model = GenerativeModel("gemini-2.0-flash-lite")

    prompt = f"""
        E ai
    """

    response = gemini_model.generate_content(prompt)
        
    return {"response": response.text}