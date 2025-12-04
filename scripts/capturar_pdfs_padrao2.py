import os
import re
import sqlite3
from datetime import datetime
import pandas as pd
from configuracoes import CAMINHO_PROJETO


# =====================================================================
# CONFIGURAÇÕES DE CAMINHO
# =====================================================================

BASE_DIR = BASE_DIR = CAMINHO_PROJETO
INPUT_TXT_PATH = os.path.join(BASE_DIR, "input", "_chat.txt")
OUTPUT_DIR = os.path.join(BASE_DIR, "output")
DB_PATH = os.path.join(OUTPUT_DIR, "pdfs.db")

# caracteres de controle usados pelo WhatsApp (LTR mark, narrow no-break space etc.)
SPECIAL_TRANSLATION = {
    ord("\u200e"): None,  # LTR mark
    ord("\u200f"): None,  # RTL mark (por garantia)
    ord("\u202f"): " ",  # narrow no-break space -> espaço normal
    ord("\ufeff"): None,  # BOM, se existir
}


# =====================================================================
# FUNÇÕES DE PARSE DO TEXTO DO WHATSAPP
# =====================================================================


def clean_whatsapp_line(line: str) -> str:
    """
    Remove caracteres invisíveis do WhatsApp e quebra de linha.
    """
    return line.translate(SPECIAL_TRANSLATION).rstrip("\n")


# verifica alguns padroes
def is_padrao2_line(line: str) -> bool:
    norm = line.lower()
    return ("1. inicial" in norm) and ("<anexado:" in norm) and (".pdf>" in norm)


# Extrai data e hora
def extract_datetime(line: str):
    m = re.match(r"\[(\d{2}/\d{2}/\d{4}),\s*([\d:]{8})\]", line)
    if not m:
        return None, None
    return m.group(1), m.group(2)


def extract_message_content(line: str) -> str:
    if "]" not in line:
        return ""

    # tudo após o colchete de fechamento
    after_bracket = line.split("]", 1)[1].lstrip()

    # primeiro ":" separa remetente do conteúdo
    if ":" in after_bracket:
        _, content = after_bracket.split(":", 1)
        return content.strip()
    else:
        # em teoria não deveria acontecer para esse padrão, mas deixamos robusto
        return after_bracket.strip()


def clean_nome_grupo(grupo_raw: str) -> str:
    """
    Limpa o nome do grupo econômico a partir do trecho entre
    '1. Inicial' e '.pdf'.

    Regras:
      - Remove prefixos como:
        'Cautelar', 'Cautelar -', 'RJ', 'RJ-', 'pedido de RJ', 'pedido RJ'.
      - Remove hífen isolado no começo ("- Grupo X" -> "Grupo X").
      - Remove pontuação final solta (pontos, ponto-e-vírgula, espaços).
    """
    s = grupo_raw.strip()

    # remove prefixos indesejados (case-insensitive)
    patterns = [
        r"^\s*cautelar\s*-\s*",
        r"^\s*cautelar\s+",
        r"^\s*pedido\s+de\s+rj\s*-\s*",
        r"^\s*pedido\s+de\s+rj\s+",
        r"^\s*pedido\s+rj\s*-\s*",
        r"^\s*pedido\s+rj\s+",
        r"^\s*rj\s*-\s*",
        r"^\s*rj\s+",
    ]
    for pat in patterns:
        s_new = re.sub(pat, "", s, flags=re.IGNORECASE)
        if s_new != s:
            s = s_new.strip()

    # se sobrar apenas um hífen no começo, remove também
    s = re.sub(r"^[\-\u2013\u2014]+\s*", "", s)

    # remove pontuação e espaços no final (.; e espaços)
    s = re.sub(r"[.;\s]+$", "", s)

    return s


def parse_padrao2_line(line: str):
    line = clean_whatsapp_line(line)

    if not is_padrao2_line(line):
        return None

    data_whats, horario_whats = extract_datetime(line)
    if not data_whats:
        return None

    nome_pdf = extract_message_content(line)

    # nome_grupo: parte entre "1. Inicial" e ".pdf"
    m_grupo = re.search(r"1\.\s*Inicial\s+(.+?)\.pdf", nome_pdf, flags=re.IGNORECASE)
    if not m_grupo:
        return None
    grupo_raw = m_grupo.group(1)
    nome_grupo = clean_nome_grupo(grupo_raw)

    # anexo: número após "<anexado:" até o primeiro "-"
    m_anexo = re.search(r"<anexado:\s*([0-9A-Za-z]+)-", nome_pdf, flags=re.IGNORECASE)
    if not m_anexo:
        return None
    anexo = m_anexo.group(1)

    return {
        "data_whats": data_whats,
        "horario_whats": horario_whats,
        "nome_pdf": nome_pdf,
        "nome_grupo": nome_grupo,
        "anexo": anexo,
    }


# =====================================================================
# SQL
# =====================================================================


def init_db(db_path: str = DB_PATH) -> sqlite3.Connection:
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    conn = sqlite3.connect(db_path)
    cur = conn.cursor()

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS pdfs_origem (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            data_whats   TEXT NOT NULL,
            horario_whats TEXT NOT NULL,
            nome_pdf     TEXT NOT NULL,
            nome_grupo   TEXT NOT NULL,
            anexo        TEXT NOT NULL
        )
        """
    )

    # índice único garante que não haja duplicação da mesma mensagem
    cur.execute(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS idx_pdfs_origem_unique
        ON pdfs_origem (data_whats, horario_whats, nome_pdf, anexo)
        """
    )

    conn.commit()
    return conn


def insert_records(conn: sqlite3.Connection, records) -> int:
    sql = """
        INSERT OR IGNORE INTO pdfs_origem
        (data_whats, horario_whats, nome_pdf, nome_grupo, anexo)
        VALUES (?, ?, ?, ?, ?)
    """
    cur = conn.cursor()
    inserted = 0
    for r in records:
        cur.execute(
            sql,
            (
                r["data_whats"],
                r["horario_whats"],
                r["nome_pdf"],
                r["nome_grupo"],
                r["anexo"],
            ),
        )
        inserted += cur.rowcount  # 1 se inseriu, 0 se ignorou (duplicado)
    conn.commit()
    return inserted


def deduplicate(conn: sqlite3.Connection) -> int:
    cur = conn.cursor()
    cur.execute(
        """
        DELETE FROM pdfs_origem
        WHERE rowid NOT IN (
            SELECT MIN(rowid)
            FROM pdfs_origem
            GROUP BY data_whats, horario_whats, nome_pdf, anexo
        )
        """
    )
    removed = cur.rowcount
    conn.commit()
    return removed


def export_to_excel(conn: sqlite3.Connection, output_dir: str = OUTPUT_DIR) -> str:
    df = pd.read_sql_query(
        """
        SELECT data_whats,
               horario_whats,
               nome_pdf,
               nome_grupo,
               anexo
        FROM pdfs_origem
        ORDER BY data_whats, horario_whats, anexo
        """,
        conn,
    )

    today_str = datetime.now().strftime("%Y%m%d")
    os.makedirs(output_dir, exist_ok=True)
    out_path = os.path.join(output_dir, f"pdfs_origem_{today_str}.xlsx")
    df.to_excel(out_path, index=False)

    return out_path


# =====================================================================
# PIPELINE PRINCIPAL
# =====================================================================


def process_chat_file():
    """
    Orquestra o processamento:
      - lê _chat.txt;
      - identifica mensagens padrão 2;
      - grava no banco;
      - exporta Excel;
      - imprime logs.
    """
    print("🔍 Iniciando processamento de PDFs padrão 2...")

    if not os.path.exists(INPUT_TXT_PATH):
        print(f"❌ Arquivo de entrada não encontrado: {INPUT_TXT_PATH}")
        return

    total_encontrados = 0
    parsed_records = []

    with open(INPUT_TXT_PATH, "r", encoding="utf-8") as f:
        for line in f:
            rec = parse_padrao2_line(line)
            if rec:
                total_encontrados += 1
                parsed_records.append(rec)
                print(
                    f"[PDF Padrão 2] {rec['data_whats']} {rec['horario_whats']} | "
                    f"anexo={rec['anexo']} | nome_grupo='{rec['nome_grupo']}'"
                )

    print(
        f"\n➡️ Total de mensagens padrão 2 encontradas no arquivo: {total_encontrados}"
    )

    if not parsed_records:
        print("Nenhuma mensagem padrão 2 encontrada. Nada a gravar.")
        print("✅ Processamento concluído (sem registros).")
        return

    # Banco de dados
    conn = init_db(DB_PATH)
    inseridos = insert_records(conn, parsed_records)
    removidos = deduplicate(conn)

    # Exporta para Excel
    xlsx_path = export_to_excel(conn, OUTPUT_DIR)

    # Só pra informação extra
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM pdfs_origem")
    total_no_banco = cur.fetchone()[0]

    conn.close()

    print(f"🧾 Registros novos inseridos no banco: {inseridos}")
    if removidos:
        print(f"♻️ Registros duplicados removidos: {removidos}")
    print(f"📊 Total de registros na tabela pdfs_origem: {total_no_banco}")
    print(f"📁 Export Excel: {xlsx_path}")
    print("✅ Processamento concluído.")


if __name__ == "__main__":
    process_chat_file()
