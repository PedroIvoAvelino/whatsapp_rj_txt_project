# -*- coding: utf-8 -*-
"""
estruturar_pdfs_padrao2.py

Etapa: Estruturar PDFs Padrão 2 (INICIAL)

Fluxo:
1) Ler tabela pdfs_origem em output/pdfs.db
2) Para cada anexo ainda não estruturado:
   - Localizar o PDF correspondente em input/pdfs (recursivo, incluindo histórico)
   - Ler primeiras páginas (texto + OCR de fallback)
   - Extrair:
        - processo (CNJ)
        - comarca
        - estado_uf
        - nome_grupo
        - documento (CPF/CNPJ)
        - data_whats / hora_whats (do db)
   - Gravar na tabela pdfs
3) Exportar tabela pdfs para XLSX (pdfs_YYYYMMDD.xlsx)
4) Mover PDFs processados para input/pdfs/historico/AAAAMMDD

Autor: Código Pedro + Ajustes ChatGPT
"""

import os
import re
import logging
import sqlite3
from datetime import datetime
from typing import Dict, List, Optional, Tuple

# ---- Bibliotecas externas (necessário instalar via pip) ----
try:
    import pdfplumber
except ImportError as e:
    raise SystemExit(
        "Erro: pdfplumber não está instalado. Instale com: pip install pdfplumber"
    ) from e

try:
    from pdf2image import convert_from_path
    from PIL import Image
    import pytesseract
except ImportError:
    raise SystemExit(
        "Erro: pdf2image, Pillow ou pytesseract não estão instalados. "
        "Instale com: pip install pdf2image pillow pytesseract"
    )

try:
    import pandas as pd
except ImportError as e:
    raise SystemExit(
        "Erro: pandas não está instalado. Instale com: pip install pandas"
    ) from e

# ---- Caminhos fixos do projeto (ajuste apenas se mudar a estrutura) ----
BASE_DIR = "/Users/macbookpro/Downloads/whatsapp_rj_txt_project"
INPUT_PDFS_DIR = os.path.join(BASE_DIR, "input", "pdfs")
OUTPUT_DIR = os.path.join(BASE_DIR, "output")
DB_PATH = os.path.join(OUTPUT_DIR, "pdfs.db")

# ---- Configuração de logging ----
LOG_FORMAT = "%(asctime)s [%(levelname)s] %(message)s"
logging.basicConfig(level=logging.INFO, format=LOG_FORMAT)


# ============================================================
# Utilidades de banco de dados
# ============================================================


def ensure_output_dir() -> None:
    """Garante que o diretório de saída existe."""
    os.makedirs(OUTPUT_DIR, exist_ok=True)


def connect_db() -> sqlite3.Connection:
    """Abre conexão com o pdfs.db."""
    ensure_output_dir()
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def ensure_pdfs_table(conn: sqlite3.Connection) -> None:
    """
    Cria a tabela pdfs (estruturada), se não existir.
    Não mexe na tabela pdfs_origem.
    """
    cur = conn.cursor()
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS pdfs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            anexo TEXT NOT NULL,
            nome_arquivo TEXT,
            processo TEXT,
            comarca TEXT,
            estado_uf TEXT,
            nome_grupo TEXT,
            documento TEXT,
            data_whats TEXT,
            hora_whats TEXT,
            created_at TEXT DEFAULT (datetime('now', 'localtime'))
        )
        """
    )
    # Índice para busca rápida por anexo
    cur.execute("CREATE INDEX IF NOT EXISTS idx_pdfs_anexo ON pdfs(anexo)")
    conn.commit()


def get_existing_anexos(conn: sqlite3.Connection) -> set:
    """Retorna conjunto de anexos já presentes na tabela pdfs."""
    cur = conn.cursor()
    cur.execute("SELECT DISTINCT anexo FROM pdfs")
    return {row[0] for row in cur.fetchall() if row[0] is not None}


def get_pdfs_origem_columns(conn: sqlite3.Connection) -> Dict[str, Optional[str]]:
    """
    Descobre dinamicamente os nomes das colunas na tabela pdfs_origem.

    Esperado:
        - anexo
        - nome_arquivo (ou arquivo/nome_pdf/arquivo_pdf)
        - data_whats (ou data/data_msg)
        - hora_whats (ou hora/hora_msg)
    """
    cur = conn.cursor()
    cur.execute("PRAGMA table_info(pdfs_origem)")
    cols_info = cur.fetchall()
    if not cols_info:
        raise RuntimeError(
            "Tabela pdfs_origem não encontrada em pdfs.db. "
            "Verifique se a etapa capturar_pdfs_padrao2.py já foi executada."
        )

    col_names = [c[1] for c in cols_info]

    def find_column(candidates: List[str]) -> Optional[str]:
        for cand in candidates:
            if cand in col_names:
                return cand
        # busca por substring
        for cand in candidates:
            for col in col_names:
                if cand.lower() in col.lower():
                    return col
        return None

    anexo_col = find_column(["anexo"])
    nome_col = find_column(["nome_arquivo", "arquivo", "nome_pdf", "arquivo_pdf"])
    data_col = find_column(["data_whats", "data", "data_msg"])
    hora_col = find_column(["hora_whats", "hora", "hora_msg"])

    if not anexo_col or not nome_col:
        raise RuntimeError(
            f"Não foi possível identificar colunas anexo/nome_arquivo em pdfs_origem. "
            f"Colunas encontradas: {col_names}"
        )

    logging.info(
        "Colunas detectadas em pdfs_origem -> anexo: %s | nome_arquivo: %s | data: %s | hora: %s",
        anexo_col,
        nome_col,
        data_col,
        hora_col,
    )

    return {
        "anexo": anexo_col,
        "nome_arquivo": nome_col,
        "data_whats": data_col,
        "hora_whats": hora_col,
    }


def load_pdfs_origem(
    conn: sqlite3.Connection, colmap: Dict[str, Optional[str]]
) -> List[Dict]:
    """Carrega registros da tabela pdfs_origem em uma lista de dicts."""
    cols = [colmap["anexo"], colmap["nome_arquivo"]]
    if colmap["data_whats"]:
        cols.append(colmap["data_whats"])
    if colmap["hora_whats"]:
        cols.append(colmap["hora_whats"])

    sql = f"SELECT {', '.join(cols)} FROM pdfs_origem"
    cur = conn.cursor()
    cur.execute(sql)

    rows = []
    for row in cur.fetchall():
        row_dict = {}
        i = 0
        row_dict["anexo"] = row[i]
        i += 1
        row_dict["nome_arquivo"] = row[i]
        i += 1
        if colmap["data_whats"]:
            row_dict["data_whats"] = row[i]
            i += 1
        else:
            row_dict["data_whats"] = None
        if colmap["hora_whats"]:
            row_dict["hora_whats"] = row[i]
            i += 1
        else:
            row_dict["hora_whats"] = None
        rows.append(row_dict)

    logging.info("Registros carregados de pdfs_origem: %d", len(rows))
    return rows


def insert_pdf_record(conn: sqlite3.Connection, record: Dict) -> None:
    """Insere um registro na tabela pdfs."""
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO pdfs (
            anexo, nome_arquivo, processo, comarca, estado_uf,
            nome_grupo, documento, data_whats, hora_whats
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            record.get("anexo"),
            record.get("nome_arquivo"),
            record.get("processo"),
            record.get("comarca"),
            record.get("estado_uf"),
            record.get("nome_grupo"),
            record.get("documento"),
            record.get("data_whats"),
            record.get("hora_whats"),
        ),
    )
    conn.commit()


# ============================================================
# Extração de informações dos PDFs
# ============================================================

CNJ_RE = re.compile(r"\b\d{7}-\d{2}\.\d{4}\.\d\.\d{2}\.\d{4}\b")


def extract_processo(text: str) -> Optional[str]:
    """Extrai o número de processo no padrão CNJ."""
    if not text:
        return None
    m = CNJ_RE.search(text)
    if m:
        return m.group(0)
    return None


UF_LIST = [
    "AC",
    "AL",
    "AP",
    "AM",
    "BA",
    "CE",
    "DF",
    "ES",
    "GO",
    "MA",
    "MT",
    "MS",
    "MG",
    "PA",
    "PB",
    "PR",
    "PE",
    "PI",
    "RJ",
    "RN",
    "RS",
    "RO",
    "RR",
    "SC",
    "SP",
    "SE",
    "TO",
]


def extract_comarca_estado(text: str) -> Tuple[Optional[str], Optional[str]]:
    """
    Extrai comarca e estado/UF a partir do cabeçalho.

    Heurísticas:
    - COMARCA DE PONTA GROSSA – ESTADO DO PARANÁ
    - COMARCA DE CAMPINAS/SP
    - COMARCA CRIXAS/GO
    - ... VITÓRIA DA CONQUISTA, BAHIA.
    """
    if not text:
        return None, None

    header = text[:3000]  # foco no topo do documento

    # 1) COMARCA DE X – ESTADO DO Y
    pattern1 = re.compile(
        r"COMARCA\s+(?:DE|DA|DO)?\s*([A-ZÁÉÍÓÚÂÊÔÃÕÇ\s\-]+?)\s*[-–]\s*ESTADO\s+DO\s+([A-ZÁÉÍÓÚÂÊÔÃÕÇ\s]+)",
        re.IGNORECASE,
    )
    m = pattern1.search(header)
    if m:
        comarca = m.group(1).strip(" -–,\n\t").upper()
        estado = m.group(2).strip(" -–,\n\t").upper()
        return comarca, estado

    # 2) COMARCA DE X /UF
    pattern2 = re.compile(
        r"COMARCA\s+(?:DE|DA|DO)?\s*([A-ZÁÉÍÓÚÂÊÔÃÕÇ\s\-]+?)[\s,/-]+("
        + "|".join(UF_LIST)
        + r")\b",
        re.IGNORECASE,
    )
    m = pattern2.search(header)
    if m:
        comarca = m.group(1).strip(" -–,\n\t").upper()
        estado = m.group(2).upper()
        return comarca, estado

    # 3) ... DE VITÓRIA DA CONQUISTA, BAHIA
    pattern3 = re.compile(
        r"DE\s+([A-ZÁÉÍÓÚÂÊÔÃÕÇ\s\-]+?),\s+([A-ZÁÉÍÓÚÂÊÔÃÕÇ]{2,})",
        re.IGNORECASE,
    )
    m = pattern3.search(header)
    if m:
        comarca = m.group(1).strip(" -–,\n\t").upper()
        estado = m.group(2).strip(" -–,\n\t").upper()
        return comarca, estado

    return None, None


CNPJ_RE = re.compile(r"\d{2}\.\d{3}\.\d{3}/\d{4}\s*-\s*\d{2}")
CPF_RE = re.compile(r"\d{3}\.\d{3}\.\d{3}\s*-\s*\d{2}")


def infer_nome_grupo_from_filename(filename: str) -> Optional[str]:
    """
    Usa o nome do arquivo como fallback para nome_grupo.
    Ex: 00000537-1. Inicial Cautelar PLANTAGRO - INSUMOS AGRÍCOLAS.pdf
    -> "CAUTELAR PLANTAGRO INSUMOS AGRÍCOLAS"
    """
    if not filename:
        return None

    base = os.path.splitext(os.path.basename(filename))[0]

    # remove prefixo numérico + hífen
    m = re.match(r"\d+\s*-\s*(.*)", base)
    if m:
        base = m.group(1)

    # remove "1." / "2." etc no começo
    base = re.sub(r"^\d+\.\s*", "", base)

    # remove "Inicial" e "Cautelar"
    base = re.sub(r"\bInicial\b", "", base, flags=re.IGNORECASE)
    base = re.sub(r"\bCautelar\b", "", base, flags=re.IGNORECASE)

    # troca hífens por espaço e normaliza espaços
    base = base.replace("-", " ")
    base = re.sub(r"\s+", " ", base).strip(" .-_")

    return base or None


def extract_nome_grupo_e_documento(
    text: str,
    filename: str,
    max_lines: int = 80,
) -> Tuple[Optional[str], Optional[str]]:
    """
    Tenta extrair nome_grupo e primeiro CPF/CNPJ que aparecer.

    Estratégia:
    - olhar as primeiras linhas não vazias
    - se achar CNPJ/CPF na linha, pegar a parte antes da vírgula como nome
    - normalizar doc removendo espaços em excesso
    - fallback: usar nome a partir do nome do arquivo
    """
    if not text:
        return infer_nome_grupo_from_filename(filename), None

    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    doc = None
    nome = None

    for line in lines[:max_lines]:
        m = CNPJ_RE.search(line) or CPF_RE.search(line)
        if m:
            doc = re.sub(r"\s*-\s*", "-", m.group(0))
            # parte antes do doc
            pre = line[: m.start()]
            # corta na primeira vírgula
            if "," in pre:
                pre = pre.split(",")[0]
            # remove sujeira
            nome_candidate = pre.strip(" ,;-")
            if nome_candidate:
                nome = nome_candidate
            break

    # se não achou na janela inicial, procura no texto todo ao menos o doc
    if not doc:
        m = CNPJ_RE.search(text) or CPF_RE.search(text)
        if m:
            doc = re.sub(r"\s*-\s*", "-", m.group(0))

    if not nome:
        nome = infer_nome_grupo_from_filename(filename)

    return nome, doc


# ============================================================
# Leitura de PDFs (texto + OCR)
# ============================================================


def extract_text_from_pdf(pdf_path: str, max_pages: int = 3) -> str:
    """
    Lê as primeiras max_pages páginas via pdfplumber e retorna o texto concatenado.
    """
    texts = []
    try:
        with pdfplumber.open(pdf_path) as pdf:
            num_pages = min(len(pdf.pages), max_pages)
            for i in range(num_pages):
                page = pdf.pages[i]
                page_text = page.extract_text() or ""
                texts.append(page_text)
    except Exception as e:
        logging.error("Erro ao ler texto com pdfplumber (%s): %s", pdf_path, e)
    return "\n".join(texts)


def ocr_pdf_first_pages(pdf_path: str, max_pages: int = 3, dpi: int = 300) -> str:
    """
    Fallback de OCR: converte as primeiras páginas do PDF em imagens
    e roda pytesseract para extrair texto.
    """
    texts = []
    try:
        images = convert_from_path(pdf_path, dpi=dpi, first_page=1, last_page=max_pages)
        for img in images:
            if not isinstance(img, Image.Image):
                img = img.convert("RGB")
            ocr_text = pytesseract.image_to_string(img, lang="por")
            texts.append(ocr_text)
    except Exception as e:
        logging.error("Erro ao executar OCR em %s: %s", pdf_path, e)
    return "\n".join(texts)


# ============================================================
# Arquivos físicos: localizar e mover PDFs
# ============================================================


def find_pdf_file(
    base_dir: str,
    nome_arquivo: Optional[str],
    anexo: Optional[str],
) -> Optional[str]:
    """
    Procura o PDF correspondente em toda a árvore base_dir.

    Critérios:
    - Nome exato igual ao nome_arquivo
    - nome_arquivo + '.pdf'
    - começa com o prefixo 'anexo'
    """
    possible_names = set()

    if nome_arquivo:
        nome_arquivo = os.path.basename(nome_arquivo)
        possible_names.add(nome_arquivo)
        if not nome_arquivo.lower().endswith(".pdf"):
            possible_names.add(nome_arquivo + ".pdf")

    if anexo:
        possible_names.add(f"{anexo}.pdf")

    for root, _, files in os.walk(base_dir):
        for fname in files:
            if not fname.lower().endswith(".pdf"):
                continue
            # match exato
            if fname in possible_names:
                return os.path.join(root, fname)
            # match por prefixo do anexo
            if anexo and fname.startswith(anexo):
                return os.path.join(root, fname)

    return None


def move_processed_pdfs(pdf_paths: List[str]) -> None:
    """
    Move os PDFs processados para a pasta historico/AAAAMMDD.
    Só move arquivos que ainda estão diretamente ou em subpastas
    de input/pdfs, evitando remexer em execuções antigas.
    """
    if not pdf_paths:
        return

    today_str = datetime.now().strftime("%Y%m%d")
    historico_base = os.path.join(INPUT_PDFS_DIR, "historico", today_str)
    os.makedirs(historico_base, exist_ok=True)

    moved = 0
    for path in pdf_paths:
        # garante que está dentro de INPUT_PDFS_DIR
        try:
            abs_input = os.path.abspath(INPUT_PDFS_DIR)
            abs_path = os.path.abspath(path)
            if not abs_path.startswith(abs_input):
                continue
        except Exception:
            continue

        # se já está em /historico/, não mover novamente
        if os.path.sep + "historico" + os.path.sep in abs_path:
            continue

        try:
            dest_path = os.path.join(historico_base, os.path.basename(path))
            if os.path.abspath(path) == os.path.abspath(dest_path):
                continue
            os.replace(path, dest_path)
            moved += 1
        except Exception as e:
            logging.error("Erro ao mover PDF %s -> %s: %s", path, dest_path, e)

    logging.info("PDFs movidos para histórico (%s): %d", today_str, moved)


# ============================================================
# Export para Excel
# ============================================================
def export_pdfs_to_excel(conn: sqlite3.Connection) -> None:
    """Exporta a tabela pdfs para um arquivo XLSX com data da execução."""
    today_str = datetime.now().strftime("%Y%m%d")
    xlsx_path = os.path.join(OUTPUT_DIR, f"pdfs_{today_str}.xlsx")

    df = pd.read_sql_query("SELECT * FROM pdfs", conn)
    df.to_excel(xlsx_path, index=False)
    logging.info("Arquivo Excel gerado: %s (linhas: %d)", xlsx_path, len(df))


# ============================================================
# Função principal
# ============================================================


def main() -> None:
    logging.info("Iniciando estruturar_pdfs_padrao2.py")
    logging.info("Base PDFs: %s", INPUT_PDFS_DIR)
    logging.info("Database: %s", DB_PATH)

    conn = connect_db()
    ensure_pdfs_table(conn)
    colmap = get_pdfs_origem_columns(conn)

    pdfs_origem_rows = load_pdfs_origem(conn, colmap)
    existing_anexos = get_existing_anexos(conn)

    # filtra apenas anexos ainda não estruturados
    rows_to_process = [r for r in pdfs_origem_rows if r["anexo"] not in existing_anexos]

    logging.info(
        "Total em pdfs_origem: %d | Já estruturados em pdfs: %d | A processar agora: %d",
        len(pdfs_origem_rows),
        len(existing_anexos),
        len(rows_to_process),
    )

    processed_paths: List[str] = []
    novos_registros = 0

    for idx, row in enumerate(rows_to_process, start=1):
        anexo = str(row["anexo"]) if row["anexo"] is not None else None
        nome_arquivo = row["nome_arquivo"]
        data_whats = row.get("data_whats")
        hora_whats = row.get("hora_whats")

        logging.info(
            "[%d/%d] Anexo %s | Arquivo base: %s",
            idx,
            len(rows_to_process),
            anexo,
            nome_arquivo,
        )

        pdf_path = find_pdf_file(INPUT_PDFS_DIR, nome_arquivo, anexo)
        if not pdf_path:
            logging.warning(
                "PDF não encontrado para anexo %s (nome_arquivo base: %s). "
                "Pulando este registro.",
                anexo,
                nome_arquivo,
            )
            continue

        logging.info("Arquivo localizado: %s", pdf_path)

        # 1) Tenta texto com pdfplumber
        text = extract_text_from_pdf(pdf_path, max_pages=3)

        # 2) Se texto muito curto, tenta OCR
        if not text or len(text.strip()) < 80:
            logging.info(
                "Texto extraído muito curto (len=%d). Tentando OCR para %s",
                len(text.strip()) if text else 0,
                pdf_path,
            )
            ocr_text = ocr_pdf_first_pages(pdf_path, max_pages=3)
            # se ocr vier maior, substitui; senão concatena
            if len(ocr_text.strip()) > len((text or "").strip()):
                text = ocr_text
            else:
                text = (text or "") + "\n" + ocr_text

        if not text or not text.strip():
            logging.warning(
                "Não foi possível extrair texto util do PDF %s (anexo %s). "
                "Registro não será inserido.",
                pdf_path,
                anexo,
            )
            continue

        # Extrações
        processo = extract_processo(text)
        comarca, estado_uf = extract_comarca_estado(text)
        nome_grupo, documento = extract_nome_grupo_e_documento(
            text, nome_arquivo or pdf_path
        )

        logging.info(
            "Extraído => processo: %s | comarca: %s | estado: %s | nome_grupo: %s | doc: %s",
            processo,
            comarca,
            estado_uf,
            nome_grupo,
            documento,
        )

        record = {
            "anexo": anexo,
            "nome_arquivo": os.path.basename(nome_arquivo)
            if nome_arquivo
            else os.path.basename(pdf_path),
            "processo": processo,
            "comarca": comarca,
            "estado_uf": estado_uf,
            "nome_grupo": nome_grupo,
            "documento": documento,
            "data_whats": data_whats,
            "hora_whats": hora_whats,
        }

        insert_pdf_record(conn, record)
        processed_paths.append(pdf_path)
        novos_registros += 1

    logging.info("Novos registros inseridos em pdfs: %d", novos_registros)

    if novos_registros > 0:
        export_pdfs_to_excel(conn)
        move_processed_pdfs(processed_paths)

    conn.close()
    logging.info("Processamento concluído de estruturar_pdfs_padrao2.py.")


if __name__ == "__main__":
    main()
