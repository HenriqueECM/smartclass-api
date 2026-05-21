import pandas as pd
import os
import re

class SmartValidationEngine:
    def __init__(self, excel_path: str, csv_folder: str):
        self.excel_path = excel_path
        self.csv_folder = csv_folder
        self.df_sap = None
        self.results_data = []
        self.missing_columns_count = {} 
        self.display_names = {} 
        self.sap_features = []

    def clean_name(self, name: str) -> str:
        """Remove unidades de medida entre parênteses, símbolos e limpa espaços."""
        if not name: return ""
        # Remove conteúdo entre parênteses: "REARME (RESET)" -> "REARME"
        cleaned = re.sub(r'\(.*?\)', '', str(name))
        # Remove caracteres especiais comuns e espaços extras
        cleaned = re.sub(r'[^\w\s]', '', cleaned)
        return cleaned.strip().lower()

    def normalize_value(self, val: str) -> str:
        """Padroniza valores para comparação (troca vírgula por ponto e limpa aspas)."""
        if pd.isna(val) or str(val).strip() == "":
            return ""
        
        # Limpeza básica
        v = str(val).strip().replace('"', '').strip()
        
        # Padronização de decimais (importante para o Brasil: 1,7 -> 1.7)
        # Mas só fazemos isso se não houver múltiplos pontos (como em intervalos 1,7...2,3)
        if ',' in v and '.' not in v:
            v = v.replace(',', '.')
        elif ',' in v and '...' in v:
            # Caso de intervalo: "1,7...2,3" -> "1.7...2.3"
            v = v.replace(',', '.')
            
        return v

    def load_sap_data(self):
        print(f"[*] Carregando referência SAP: {self.excel_path}")
        if not os.path.exists(self.excel_path):
            raise FileNotFoundError(f"Arquivo Excel não encontrado: {self.excel_path}")
            
        # Lendo Excel. O dtype str evita que o pandas converta códigos para números científicos
        self.df_sap = pd.read_excel(self.excel_path, dtype=str)
        
        # Supondo que as características começam na coluna 3 (índice 3)
        self.sap_features = self.df_sap.columns[3:].tolist()
        
        for feat in self.sap_features:
            # Nome para exibição: remove o que está entre parênteses
            self.display_names[feat] = re.sub(r'\(.*?\)', '', feat).strip()

        print(f"[+] {len(self.sap_features)} características detectadas no Excel.")

    def get_mapping_for_df(self, df_llm: pd.DataFrame) -> dict:
        """Cria um mapeamento dinâmico para o DataFrame atual."""
        mapping = {}
        csv_cols = df_llm.columns.tolist()
        
        for excel_col in self.sap_features:
            clean_excel = self.clean_name(excel_col)
            found = False
            for csv_col in csv_cols:
                clean_csv = self.clean_name(csv_col)
                # Match inteligente: se o nome limpo do Excel está contido no CSV ou vice-versa
                if clean_excel in clean_csv or clean_csv in clean_excel:
                    mapping[excel_col] = csv_col
                    found = True
                    break
            if not found:
                mapping[excel_col] = None
        return mapping

    def compare_material(self, sap_row, csv_path):
        try:
            # Forçamos o separador ';' e lemos tudo como string
            df_llm = pd.read_csv(csv_path, sep=';', dtype=str).fillna("")
            if df_llm.empty:
                return {"material_id": str(sap_row["Código Origem"]), "status": "CSV Vazio", "accuracy": 0.0, "matches": {}, "missing_in_this_file": []}

            # Mapeamento gerado especificamente para ESTE arquivo
            mapping = self.get_mapping_for_df(df_llm)
            
            material_results = {
                "material_id": str(sap_row["Código Origem"]),
                "status": "Encontrado",
                "matches": {},
                "correct_count": 0,
                "total_features": len(self.sap_features),
                "accuracy": 0.0,
                "missing_in_this_file": []
            }

            for excel_col in self.sap_features:
                csv_col = mapping.get(excel_col)
                
                sap_val_raw = str(sap_row[excel_col]).strip().replace('"', '')
                sap_val_norm = self.normalize_value(sap_val_raw)

                if csv_col and csv_col in df_llm.columns:
                    # Pega o valor da primeira linha disponível
                    llm_val_raw = str(df_llm[csv_col].iloc[0]).strip().replace('"', '')
                    llm_val_norm = self.normalize_value(llm_val_raw)
                    
                    # Comparação: valores normalizados devem ser iguais e o SAP não pode estar vazio
                    is_match = (sap_val_norm == llm_val_norm) and (sap_val_norm != "")
                    
                    material_results["matches"][excel_col] = is_match
                    if is_match:
                        material_results["correct_count"] += 1
                else:
                    material_results["matches"][excel_col] = False
                    material_results["missing_in_this_file"].append(excel_col)

            material_results["accuracy"] = material_results["correct_count"] / len(self.sap_features)
            return material_results

        except Exception as e:
            return {"material_id": str(sap_row["Código Origem"]), "status": f"Erro: {str(e)}", "accuracy": 0.0, "matches": {}, "missing_in_this_file": []}

    def run(self):
        self.load_sap_data()
        
        csv_files = [f for f in os.listdir(self.csv_folder) if f.endswith(".csv")]
        if not csv_files:
            print("[!] Erro: Nenhum arquivo CSV encontrado.")
            return

        print(f"[*] Processando {len(csv_files)} arquivos...")

        for _, row in self.df_sap.iterrows():
            mat_id = str(row["Código Origem"]).strip()
            # Tenta encontrar o arquivo com o nome exato do ID
            csv_path = os.path.join(self.csv_folder, f"{mat_id}.csv")

            if os.path.exists(csv_path):
                res = self.compare_material(row, csv_path)
                self.results_data.append(res)
                for col in res["missing_in_this_file"]:
                    self.missing_columns_count[col] = self.missing_columns_count.get(col, 0) + 1
            else:
                self.results_data.append({
                    "material_id": mat_id, "status": "CSV não encontrado", 
                    "accuracy": 0.0, "matches": {}, "missing_in_this_file": []
                })

        self.generate_final_outputs()

    def generate_final_outputs(self):
        if not self.results_data:
            print("[!] Nenhum resultado processado.")
            return

        df_res = pd.DataFrame(self.results_data)
        valid_df = df_res[df_res['status'] == "Encontrado"]
        
        total_sap = len(self.df_sap)
        encontrados = len(valid_df)
        global_acc = valid_df["accuracy"].mean() if not valid_df.empty else 0
        
        print("\n" + "="*60)
        print("          DASHBOARD DE VALIDAÇÃO DE CLASSE")
        print("="*60)
        print(f" Materiais no Excel: {total_sap:4} | Encontrados: {encontrados:4}")
        print(f" ASSERTIVIDADE GLOBAL: {global_acc:6.2%}")
        print("-" * 60)

        if not valid_df.empty:
            print(" PERFORMANCE POR CARACTERÍSTICA:")
            # Extrai os matches para calcular a média por coluna
            matches_df = pd.json_normalize(valid_df['matches'])
            
            # Mapeia os nomes limpos para o relatório
            perf_list = []
            for col in self.sap_features:
                if col in matches_df.columns:
                    acc = matches_df[col].mean()
                    display_name = self.display_names.get(col, col)
                    perf_list.append((display_name, acc))
            
            # Ordena do maior para o menor
            perf_list.sort(key=lambda x: x[1], reverse=True)
            for feat, acc in perf_list:
                print(f"  > {feat:<30}: {acc:6.2%}")
        
        if self.missing_columns_count:
            print("-" * 60)
            print(" ⚠️  ATENÇÃO: CARACTERÍSTICAS AUSENTES OU NÃO MAPEADAS:")
            sorted_missing = sorted(self.missing_columns_count.items(), key=lambda x: x[1], reverse=True)
            for col, count in sorted_missing:
                display_name = self.display_names.get(col, col)
                print(f"  [!] {display_name:<30}: {count} materiais")
        
        print("="*60)
        df_res.to_csv("relatorio_detalhado.csv", index=False, sep=';')
        print("[OK] Relatório detalhado salvo em 'relatorio_detalhado.csv'\n")

# --- CONFIGURAÇÃO ---
ARQUIVO_EXCEL = r"C:\Users\hmenel\Downloads\COMPARATION_RESULTS_EXCEL\MAT_RSOBR_001.xlsx" 
PASTA_CSVS = r"C:\Users\hmenel\Downloads\COMPARATION_RESULTS_CSV"

if __name__ == "__main__":
    engine = SmartValidationEngine(ARQUIVO_EXCEL, PASTA_CSVS)
    try:
        engine.run()
    except Exception as e:
        import traceback
        print(f"\n[!] ERRO CRÍTICO: {e}")
        traceback.print_exc()