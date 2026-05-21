# Relatório técnico — SmartClass API

Este documento mapeia a arquitetura atual para suportar decisão de refatoração incremental para fluxo multi-agentes com LangChain/LangGraph.

## 1) Visão geral da arquitetura atual

- API FastAPI com endpoint assíncrono `/process` que recebe PDFs + JSON de entrada e dispara processamento em background (`BackgroundTasks`).
- Pipeline principal concentrado em `process_materials` (orquestração, extração, normalização, RAG, revisão, métricas, persistência de resultado).
- Classificação usa:
  - Azure OpenAI Responses API para extração estruturada por PDF (chunk de campos e páginas);
  - validador por embeddings + similaridade textual/número;
  - recuperação em Chroma para exemplos históricos;
  - revisão final por LLM usando contexto histórico.

Principais módulos:
- `app/api/routes`: endpoints (`process.py`).
- `app/services/classification`: orquestração e dispatcher de extração (`processor.py`, `pdf_service.py`).
- `app/handlers`: integração com LLMs (`llm_handler.py`).
- `app/services/rag`: vetor histórico, retrieval e políticas RAG.
- `app/services/embeddings` e `app/core/validator.py`: cache/validação semântica.
- `app/services/redis`: controle de tarefa assíncrona/progresso.
- `app/services/storage`: envio de métricas para MinIO.

Arquivos-chave de entendimento do fluxo:
1. `app/api/routes/process.py`
2. `app/services/classification/processor.py`
3. `app/services/classification/pdf_service.py`
4. `app/handlers/llm_handler.py`
5. `app/services/rag/material_rag.py`

## 2) Fluxo atual de classificação (passo a passo)

1. **Entrada recebida**
   - `/process` lê `input_file` JSON + múltiplos arquivos, salva localmente, inicia task no Redis e dispara `process_materials` em background.

2. **Extração do PDF**
   - `process_materials` prepara `material_obj` e chama `process_pdf(..., use_agents=False)`, que delega para `llm_handler(... provider="azure")`.
   - `llm_handler_azure` divide campos em chunks e PDF em partes/páginas (exceto perfil visual), envia cada parte via Azure Responses API com output estruturado Pydantic.

3. **Preparação/limpeza**
   - Resultado `body` passa por `strip_units` (remoção de unidades) e é normalizado via `validator.normalize_with_scores`.

4. **Consulta histórico/RAG**
   - `retrieve_similar_examples` consulta Chroma filtrando por classe normalizada e threshold de distância.

5. **Uso de Chroma/vectorstore**
   - `Chroma(... persist_directory="data/chroma_materials", collection="material_history")` criado em `_get_vectorstore`.

6. **Uso de embeddings**
   - Embeddings para allowed values são gerados e cacheados em `.pkl` por classe/idioma (quando não existem), depois usados pelo `AzureEmbeddingValueValidator`.

7. **Chamada da LLM**
   - 1ª chamada: extração estruturada em `llm_handler_azure`.
   - 2ª chamada: `llm_verifier` corrige JSON conforme regras SAP.
   - 3ª chamada (pós-RAG): `llm_rag_reviewer_azure` revisa valores com exemplos históricos.

8. **Decisão da classificação**
   - Valor final por característica é sobrescrito no `result["body"]` com `normalized_clean[char]["matched"]` após revisão RAG/normalização.

9. **Validação/fallback**
   - Se não houver `body`, marca erro de resposta inválida.
   - Em exceções de extração/normalização, gera item com erro e segue lote.
   - Salvamento automático de aprendizado RAG por IA está desativado (`ENABLE_AI_RAG_LEARNING = False`).

10. **Resposta final**
   - `finalize_task` grava resultado completo e referência de CSV de métricas (MinIO opcional).

## 3) Responsabilidades concentradas

### A) `app/services/classification/processor.py::process_materials`
Responsabilidades acumuladas:
- orquestração de lote;
- resolução de arquivos e cleanup;
- chamada de extração LLM;
- normalização/score;
- retrieval RAG;
- revisão LLM pós-RAG;
- política de persistência RAG;
- telemetria e métricas;
- gestão de progresso/cancelamento Redis.

Impacto:
- alto acoplamento entre domínio + infraestrutura;
- difícil testar por unidade;
- mudança em qualquer etapa exige tocar função crítica grande.

Separação sugerida:
- `ClassificationOrchestrator` (fluxo);
- `ExtractionService`; `NormalizationService`; `RagReviewService`;
- `TaskLifecycleService` (redis/progresso);
- `MetricsService`.

### B) `app/handlers/llm_handler.py::llm_handler_azure`
Responsabilidades acumuladas:
- leitura/split de PDF;
- montagem de prompts;
- chunk de campos;
- upload/cleanup de arquivo no provider;
- chamada de modelo;
- merge incremental entre páginas;
- validação final via outra LLM (`llm_verifier`).

Impacto:
- fluxo de inferência pouco modular;
- difícil trocar provider/modelo por etapa;
- risco de regressão em prompt quebrar parsing e regras SAP simultaneamente.

Separação sugerida:
- `PdfPartitioner`, `PromptBuilder`, `StructuredExtractorClient`, `OutputVerifier`.

### C) `app/services/rag/material_rag.py`
Responsabilidades acumuladas:
- inicialização de vectorstore global;
- serialização de documento técnico;
- política de id estável/upsert;
- retrieval com regra heurística por código + threshold.

Impacto:
- regras de ranking/threshold hardcoded;
- mistura de infraestrutura com regra de negócio de seleção.

Separação sugerida:
- `MaterialVectorRepository` (CRUD semântico);
- `HistoricalExampleRanker` (regras de negócio);
- config externa para `k/threshold`.

## 4) RAG, Chroma e embeddings

- **Inicialização Chroma:** `app/services/rag/material_rag.py::_get_vectorstore`.
- **Criação embeddings (RAG):** via `AzureOpenAIEmbeddings` global no mesmo arquivo.
- **Inserção docs:** `upsert_material_example` usa `add_texts` com `stable_id` por classe+material.
- **Similarity search:** `retrieve_similar_examples` com `similarity_search_with_score(k=10, filter=class_name)` + filtro por threshold.
- **Uso na classificação:** `process_materials` busca exemplos e chama `llm_rag_reviewer_azure` para revisar campos.
- **Cache embeddings (validador):** existe em `app/services/embeddings/cache_service.py` (`.json` + `.pkl` por classe/idioma).

Riscos atuais:
- vetorstore instanciado ad hoc por chamada (sem pool/controle explícito);
- threshold fixo com semântica de distância (`score <= threshold`) pode confundir operação/manutenção;
- retrieval retorna texto bruto completo, potencialmente ruidoso;
- aprendizado IA->RAG desligado (bom para segurança), mas sem fluxo formal de aprovação humana integrado.

## 5) LLM e prompts

- **Onde chama LLM:** `llm_handler_azure`, `llm_verifier`, `llm_rag_reviewer_azure`, e fluxo Gemini opcional `llm_handler_gemini`.
- **Provider/modelo:** Azure OpenAI (deployment `gpt-5-chat` em verifier/reviewer e `settings.llm_model_name` na Responses API); Gemini configurado mas não está no caminho principal.
- **Prompts:**
  - `system_prompt` por perfil (`get_system_prompt`);
  - `user_prompt` por chunk/campos (`get_user_prompt`);
  - prompt de validação (`llm_verifier` hardcoded);
  - prompt de revisão RAG (`llm_rag_reviewer_azure` hardcoded).
- **Output:** majoritariamente JSON estruturado.
  - Extração usa `responses.parse` com schema Pydantic (forte).
  - Verifier/reviewer exigem `response_format=json_object`, mas ainda dependem de `json.loads(response.content)`.
- **Validação output:** parcial (checa presença de `body` + normalização por embeddings).

Pontos de inconsistência/alucinação:
- reviewer pós-RAG pode sobrescrever valores sem explicabilidade/score de confiança por campo;
- prompts críticos estão hardcoded em handler, dificultando versionamento e teste A/B;
- campo `old_value` pode ser usado fora de escopo em loop de revisão (bug potencial em logging comparativo).

## 6) Decisão, confiança e fallback

- **Classe final por campo:** vem de `normalized_clean[field]["matched"]` (pós-verifier + pós-reviewer).
- **Score/confiança:** existe score no validador por embeddings/token (`normalize_with_scores`), mas não há score agregado final oficial da decisão.
- **Threshold:** validador usa `settings.validator_threshold`; retrieval usa `threshold` fixo no método.
- **Fallback RAG:** se não há exemplos, pipeline segue sem revisão histórica robusta.
- **Revisão final:** existe (LLM reviewer), porém sem gate formal de “baixa confiança obriga revisão humana”.
- **Risco:** saída final parece definitiva mesmo com score baixo/`NOT FOUND` em campos críticos.

## 7) O que virar Agent/Chain/Service/Tool/Rule

- **PDF Extraction** → **Chain** (não agente).
  - Sequência determinística: split → prompt estruturado → merge.
- **Normalization** → **Service**.
  - Regra algorítmica/embeddings, sem necessidade de autonomia.
- **Quality Gate** → **Rule/Gate**.
  - Threshold, completude, criticidade, decisão de escalonamento.
- **Specialist Analysis** → **Agent** (somente quando gate reprovar e houver ambiguidade real).
- **RAG Retrieval** → **Tool + Service**.
  - Tool para busca vetorial; service para ranking/regras de domínio.
- **Classification** → **Chain**.
  - Extração estruturada + verificação + normalização.
- **Final Review** → **Rule/Gate + opcional Agent**.
  - Default por regra; agente só em casos de conflito.
- **External Search/Fallback** → **Agent com Tool de busca** (já há esboço Gemini).
- **Reclassification** → **Service/Workflow** (reprocessamento determinístico com novo contexto).

Resumo: transformar tudo em agente seria over-engineering; etapas determinísticas devem permanecer services/chains.

## 8) Proposta incremental

### Fase 1 — separar responsabilidades sem mudar comportamento
- Extrair componentes:
  - `extraction_service.py`
  - `normalization_service.py`
  - `rag_review_service.py`
  - `metrics_service.py`
  - `task_state_service.py`
- `process_materials` vira orquestrador fino.

### Fase 2 — output estruturado e estado único
- Definir `ClassificationState` (Pydantic):
  - input, extraído, normalizado, rag_context, reviewed, final_decision, confidences, audit_trail.
- Padronizar erros e motivos de fallback por enum.

### Fase 3 — introduzir LangGraph/LangChain
- Grafo com nós determinísticos:
  - Ingest → Extract → Normalize → RetrieveRAG → Review → Gate → Finalize.
- Persistência de estado por execução (Redis/DB) para reentrada/reprocessamento.

### Fase 4 — agentes especialistas onde faz sentido
- Ativar agente apenas após `QualityGate` falhar:
  - `SpecResearchAgent` (busca externa)
  - `ConflictResolutionAgent` (conflito PDF x histórico)
- Sempre com limite de escopo e budget (tokens/tempo).

## 9) Arquitetura alvo sugerida

Módulos:
- `classification/orchestrator`
- `classification/state`
- `classification/chains` (extract, verify, review)
- `classification/gates` (quality, escalation)
- `rag/repository` e `rag/retrieval`
- `agents/specialists`
- `infra/llm_clients`, `infra/vectorstore`, `infra/task_store`

Agentes sugeridos (mínimos):
- `SpecResearchAgent` (externo, opcional)
- `ConflictResolverAgent` (opcional)

Services necessários:
- `PdfExtractionService`, `FieldNormalizationService`, `RagContextService`, `DecisionService`, `MetricsService`.

Tools:
- `VectorSearchTool`, `WebSearchTool`, `PdfPartUploaderTool`.

Fluxo:
1. Ingest input
2. Extract chain (estruturado)
3. Normalize service
4. RAG retrieval tool/service
5. Gate de confiança
6. (Opcional) especialista agent
7. Final decision + auditoria
8. Persistência e retorno

Fallback controlado:
- Sem RAG: segue com PDF-only + marca `confidence_low`.
- Sem extração válida: erro estruturado + reprocess option.
- Baixa confiança crítica: escalona para agente/humano.

Persistência histórico/feedback:
- manter Chroma para exemplos aprovados;
- criar trilha de feedback humano (aprovado/rejeitado/motivo) e usar apenas aprovados no retrieval primário.

## 10) Resumo executivo para outro arquiteto

### 5 arquivos mais importantes
1. `app/services/classification/processor.py`
2. `app/handlers/llm_handler.py`
3. `app/services/rag/material_rag.py`
4. `app/services/embeddings/cache_service.py`
5. `app/core/validator.py`

### 5 funções/classes mais críticas
1. `process_materials`
2. `llm_handler_azure`
3. `llm_verifier`
4. `retrieve_similar_examples`
5. `AzureEmbeddingValueValidator`

### 5 maiores riscos atuais
1. Orquestração monolítica com alto acoplamento.
2. Prompt/regras críticas hardcoded no handler.
3. Revisão pós-RAG sem score final auditável por campo.
4. Thresholds e heurísticas espalhados/codificados.
5. Falta de gate explícito de escalonamento humano/agente para baixa confiança.

### 5 melhores oportunidades
1. Introduzir `ClassificationState` único.
2. Separar nós determinísticos e gates antes de agentes.
3. Versionar prompts por perfil e por etapa.
4. Tornar RAG repositório + ranker configuráveis.
5. Adicionar trilha de decisão com razões e confiança.

### Perguntas em aberto
1. Quais campos são críticos e exigem confiança mínima por SLA?
2. Qual custo/latência alvo por material (limite para agentes)?
3. Há processo humano de aprovação para alimentar RAG com segurança?
4. Deve haver score agregado por material para bloqueio/aceite?
5. Qual estratégia de observabilidade (traces por nó, prompt/version, custo)?
