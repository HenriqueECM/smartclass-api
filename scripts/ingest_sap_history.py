import pandas as pd
import json
from pathlib import Path
from app.services.rag.material_rag import upsert_material_example, _get_vectorstore
from app.core.config import settings
 
 
def clear_collection(class_name_filter: str = None):
    """
    Remove todos os documentos da coleção ChromaDB.
    Se class_name_filter for fornecido, remove apenas documentos daquela classe.
    Use isso para corrigir um banco que foi contaminado com duplicatas de execuções
    anteriores que usavam uuid.uuid4() como ID.
    """
    vs = _get_vectorstore()
    collection = vs._collection
    total_before = collection.count()
 
    if class_name_filter:
        # Normaliza a classe para garantir matching correto
        from app.services.rag.material_rag import _normalize_class
        normalized = _normalize_class(class_name_filter)
        # Busca os IDs da classe e deleta
        result = collection.get(where={"class_name": normalized})
        ids_to_delete = result.get("ids", [])
        if ids_to_delete:
            collection.delete(ids=ids_to_delete)
            print(f"[CLEAR] Removidos {len(ids_to_delete)} documentos da classe '{normalized}'.")
        else:
            print(f"[CLEAR] Nenhum documento encontrado para a classe '{normalized}'.")
    else:
        # Limpa tudo
        all_ids = collection.get()["ids"]
        if all_ids:
            collection.delete(ids=all_ids)
            print(f"[CLEAR] Coleção limpa: {total_before} documentos removidos.")
        else:
            print("[CLEAR] Coleção já estava vazia.")
 
    print(f"[CLEAR] Documentos após limpeza: {collection.count()}")
 
 
def ingest_sap_data(file_path: str, class_name_default: str, clear_before: bool = False, pdf_dir: str | None = None, pdf_column: str = "Documentos"):
    """
    Lê um arquivo Excel do SAP e injeta os dados no ChromaDB (RAG).
 
    Args:
        file_path:         Caminho para o arquivo .xlsx
        class_name_default: Classe padrão usada se a coluna 'Classe' estiver vazia
        clear_before:      Se True, limpa os documentos da mesma classe antes de
                           ingerir. Use na PRIMEIRA vez que rodar após o fix do bug
                           de IDs duplicados para sanitizar o banco.
    """
    file_path_obj = Path(file_path)
 
    if not file_path_obj.exists():
        print(f"ERRO: O arquivo '{file_path}' não foi encontrado.")
        return
 
    print(f"Iniciando ingestão do arquivo: {file_path}")
 
    try:
        df = pd.read_excel(file_path)
    except Exception as e:
        print(f"ERRO ao ler o arquivo Excel: {e}")
        print("Certifique-se de ter instalado: pip install openpyxl")
        return
 
    print(f"Total de linhas encontradas no arquivo: {len(df)}")
 
    # ── Limpeza prévia (opcional, recomendada na primeira execução pós-fix) ──
    if clear_before:
        print(f"\n[INGEST] Flag --clear ativo. Limpando registros da classe '{class_name_default}' antes de reingerir...")
        clear_collection(class_name_filter=class_name_default)
        print()
 
    # Estado do ChromaDB antes da ingestão
    vs = _get_vectorstore()
    docs_before = vs._collection.count()
    print(f"[INGEST] Documentos no ChromaDB antes da ingestão: {docs_before}")
 
    # Colunas que são identificadores e NÃO devem ir para características técnicas
    identificadores = ["Objeto", "Tipo de objeto", "Classe", "Denominação"]
 
    success_count = 0
    error_count = 0
    skipped_count = 0
 
    for index, row in df.iterrows():
        try:
            # ── 1. Extração e limpeza dos campos principais ──────────────────
            material_code = str(row.get("Objeto", "")).strip()
            description = str(row.get("Denominação", "")).strip()
 
            # Limpeza da Classe: remove prefixo "Classe " e espaços extras
            raw_class = str(row.get("Classe", class_name_default)).strip()
            class_name = raw_class.replace("Classe ", "").strip()
 
            # Fallback para classe default se coluna vazia
            if not class_name or class_name.lower() == "nan":
                class_name = class_name_default
 
            # Validação básica
            if not material_code or material_code.lower() == "nan":
                print(f"[SKIP] Linha {index}: código do material vazio.")
                skipped_count += 1
                continue
 
            if not description or description.lower() == "nan":
                print(f"[SKIP] Linha {index} ({material_code}): descrição vazia.")
                skipped_count += 1
                continue
 
            # ── 2. Construção das características técnicas ───────────────────
            characteristics = {
                col: str(row[col])
                for col in df.columns
                if col not in identificadores and str(row[col]).lower() != "nan"
            }
 
            if not characteristics:
                print(
                    f"[WARN] Linha {index} ({material_code}): "
                    "nenhuma característica técnica encontrada além dos identificadores."
                )
                
            print(f"[DEBUG-INGEST] Ingest histórico: code={material_code}, desc={repr(description)}")
            upsert_material_example(
                class_name=class_name,
                material_code=material_code,
                description=description,
                normalized_values=characteristics,
                source="gsm",
                approved=True,
            )
 
            success_count += 1
 
            # Log de progresso a cada 50 itens
            if success_count % 50 == 0:
                print(
                    f"[INGEST] Progresso: {success_count}/{len(df)} materiais processados "
                    f"(últimas características: {len(characteristics)} campos)..."
                )
 
        except Exception as e:
            error_count += 1
            print(
                f"❌ Erro na linha {index} "
                f"(Material: {row.get('Objeto', 'Desconhecido')}): {e}"
            )
 
    # ── Relatório final ───────────────────────────────────────────────────────
    docs_after = vs._collection.count()
    new_docs = docs_after - docs_before
 
    print("\n" + "=" * 40)
    print("✅ PROCESSO DE INGESTÃO CONCLUÍDO")
    print(f"   ✅ Sucessos  : {success_count}")
    print(f"   ⚠️  Pulados   : {skipped_count}")
    print(f"   ❌ Erros     : {error_count}")
    print(f"   📦 Docs antes: {docs_before}")
    print(f"   📦 Docs depois: {docs_after}")
    print(f"   📈 Líquido   : {new_docs:+d} documentos")
    print("=" * 40 + "\n")
 
    if new_docs == 0 and success_count > 0:
        print(
            "ℹ️  NOTA: O número de documentos não mudou. Isso é ESPERADO se você já tinha "
            "ingerido esses materiais com o fix de IDs determinísticos ativo — o upsert "
            "sobrescreveu os existentes sem criar duplicatas."
        )
    elif new_docs > success_count:
        print(
            "⚠️  ALERTA: Mais documentos foram criados do que materiais processados. "
            "Isso pode indicar que o bug de uuid.uuid4() ainda está ativo no material_rag.py. "
            "Verifique se o fix foi aplicado corretamente."
        )
 
 
# ── Ponto de entrada ──────────────────────────────────────────────────────────
if __name__ == "__main__":
    import argparse
 
    parser = argparse.ArgumentParser(description="Ingestão de materiais SAP no ChromaDB (RAG)")
    parser.add_argument(
        "--file",
        default="uploads/MAT_JVEDA_001.xlsx",
        help="Caminho para o arquivo Excel (.xlsx)",
    )
    parser.add_argument(
        "--class",
        dest="class_name",
        default="MAT_JVEDA_001",
        help="Classe SAP padrão (usada quando a coluna 'Classe' está vazia)",
    )
    parser.add_argument(
        "--clear",
        action="store_true",
        default=False,
        help=(
            "Limpa os documentos da classe no ChromaDB antes de reingerir. "
            "USE NA PRIMEIRA EXECUÇÃO após o fix do bug de IDs duplicados "
            "para sanitizar o banco contaminado."
        ),
    )
    args = parser.parse_args()
 
    ingest_sap_data(
        file_path=args.file,
        class_name_default=args.class_name,
        clear_before=args.clear,
    )