from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import settings
# 1. IMPORTAÇÃO DA FUNÇÃO DE INICIALIZAÇÃO
from app.core.vertexai import init_vertex 
# 2. IMPORTAÇÃO DOS ROUTERS (incluindo o vertex)
from app.api.routes import health, metrics, process, version_controller

@asynccontextmanager
async def lifespan(app: FastAPI):
    init_vertex()
    yield

app = FastAPI(
    title="Smart Class API",
    version="0.0.1",
    docs_url="/api",
    lifespan=lifespan 
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Configurações de Path e Swagger
if settings.root_path is not None:
    app.root_path = settings.root_path

if settings.swagger_servers_list is not None:
    app.servers = list(map(lambda x: { "url": x }, settings.swagger_servers_list.split(",")))

# Registro das Rotas
app.include_router(health.router, prefix="/health")
app.include_router(process.router, prefix="/classification")
app.include_router(metrics.router, prefix="/classification/metrics")
app.include_router(version_controller.router)