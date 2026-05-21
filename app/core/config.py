from pydantic_settings import BaseSettings
from typing import Optional
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent  


class Settings(BaseSettings):

    # ================================= IA MODELS SELECT ======================================
    embedding_model_name: str 
    agent_model_name: str 
    llm_model_name: str 
    

    azure_openai_endpoint : str
    azure_openai_api_key : str
    azure_api_base : str
    openai_api_key : str
    openai_api_version : str
    openai_api_type : str
    serper_api_key: str
    gcp_sa_key: str
    gcp_project_name: str
    gcp_location: str
    gcp_gemini_model: str

    # ================================ VALIDATOR THRESHOLDS ===================================
    validator_threshold: float
    validator_weight_embed: float 
    validator_weight_token: float 

    # ================================== REDIS CONFIG =========================================
    redis_host: str 
    redis_port: int 
    redis_db: str 
    redis_user: str
    redis_pass: str

    # ================================== MINIO CONFIG =========================================
    minio_endpoint: Optional[str] = None
    minio_bucket: Optional[str] = None
    minio_access_key: Optional[str] = None
    minio_secret_key: Optional[str] = None

    # ================================= IMPORTANT PATHS ========================================
    upload_dir: Path 
    embedding_cache_dir: str

    # ================================== EXTRAS ===============================================
    root_path: Optional[str] = None
    swagger_servers_list: Optional[str]  = None
    jwt_issuer: Optional[str] 
    jwt_audience: Optional[str] 

    # =============================== DATABASE CONFIG =======================================
    # pgvector_connection_string: str

    anonymized_telemetry: bool

    class Config:
        env_file = ".env"
        extra="ignore"
        env_file_encoding="utf-8"


settings = Settings()  # type: ignore
