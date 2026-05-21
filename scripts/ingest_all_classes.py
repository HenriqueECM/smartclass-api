from pathlib import Path
import argparse

# importa a função que você já tem
from .ingest_sap_history import ingest_sap_data


def ingest_all_from_folder(
    folder: str,
    clear_each: bool = False,
    pdf_root: str | None = None,
    pdf_column: str = "Documentos",
):
    """
    Percorre todos os .xlsx em 'folder', infere a classe pelo nome do arquivo
    (sem extensão) e chama ingest_sap_data para cada um.

    Exemplos:
        uploads/MAT_PCSIM_001.xlsx -> class_name_default = 'MAT_PCSIM_001'
    """

    base_dir = Path(folder)
    if not base_dir.exists():
        print(f"[INGEST-ALL] Pasta '{folder}' não existe.")
        return

    xlsx_files = sorted(base_dir.glob("*.xlsx"))
    if not xlsx_files:
        print(f"[INGEST-ALL] Nenhum .xlsx encontrado em '{folder}'.")
        return

    print(f"[INGEST-ALL] Encontrados {len(xlsx_files)} arquivos .xlsx em '{folder}'.\n")

    for file_path in xlsx_files:
        class_name = file_path.stem  # ex.: MAT_PCSIM_001
        print("=" * 80)
        print(f"[INGEST-ALL] Processando arquivo: {file_path}")
        print(f"[INGEST-ALL] Classe inferida a partir do nome: {class_name}")

        # Se quiser usar PDFs históricos no futuro, pode montar um pdf_dir por classe:
        # ex.: pdf_root/MAT_PCSIM_001_HIST
        if pdf_root:
            pdf_dir = str(Path(pdf_root) / f"{class_name}_HIST")
        else:
            pdf_dir = None

        try:
            ingest_sap_data(
                file_path=str(file_path),
                class_name_default=class_name,
                clear_before=clear_each,
                pdf_dir=pdf_dir,
                pdf_column=pdf_column,
            )
        except Exception as e:
            print(f"[INGEST-ALL] Erro ao ingerir '{file_path}' (classe {class_name}): {e}")

        print()  # linha em branco entre classes


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Ingestão em lote de todas as classes (todos os .xlsx de uma pasta) no ChromaDB (RAG)."
    )
    parser.add_argument(
        "--folder",
        dest="folder",
        default="uploads",
        help="Pasta onde estão os arquivos Excel (.xlsx). Default: 'uploads'",
    )
    parser.add_argument(
        "--clear-each",
        dest="clear_each",
        action="store_true",
        default=False,
        help=(
            "Se definido, limpa os documentos da classe correspondente ANTES de ingerir "
            "o arquivo dessa classe. Útil na primeira carga ou para reprocessar classes."
        ),
    )
    parser.add_argument(
        "--pdf-root",
        dest="pdf_root",
        default=None,
        help=(
            "Pasta raiz dos PDFs históricos (opcional). "
            "Se definido, o script assume subpastas por classe, ex.: "
            "pdf_root/MAT_PCSIM_001_HIST. Se não definido, PDFs são ignorados."
        ),
    )
    parser.add_argument(
        "--pdf-column",
        dest="pdf_column",
        default="Documentos",
        help="Nome da coluna no Excel que contém o nome do arquivo PDF (default: 'Documentos').",
    )

    args = parser.parse_args()

    ingest_all_from_folder(
        folder=args.folder,
        clear_each=args.clear_each,
        pdf_root=args.pdf_root,
        pdf_column=args.pdf_column,
    )