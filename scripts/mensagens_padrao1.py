import os
import re
import sqlite3
import logging
import unicodedata
from datetime import datetime
import pandas as pd
from configuracoes import CAMINHO_PROJETO


# =====================================================================
# CONFIGURAÇÕES DE DIRETÓRIOS E ARQUIVOS
# =====================================================================

BASE_DIR = CAMINHO_PROJETO
INPUT_DIR = os.path.join(BASE_DIR, "input")
OUTPUT_DIR = os.path.join(BASE_DIR, "output")
INPUT_FILE = os.path.join(INPUT_DIR, "_chat.txt")
DB_PATH = os.path.join(OUTPUT_DIR, "mensagens.db")


# =====================================================================
# Parametros e funções auxiliares
# =====================================================================

NUM_PROCESSO_RE = re.compile(r"\b(\d{7}-\d{2}\.\d{4}\.\d\.\d{2}\.\d{4})\b")
DATE_RE = r"\d{2}/\d{2}/\d{4}"


def remove_accents(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch))


def normalize_text(text: str) -> str:
    return remove_accents(text).lower()


# =====================================================================
# Funções
# =====================================================================
def parse_header(header: str):
    m = re.match(r"^\[(%s), (\d{2}:\d{2}(?::\d{2})?)\]\s*(.*)$" % DATE_RE, header)
    if not m:
        return None

    data_whats, hora_whats, rest = m.groups()

    sender = None
    msg_start = ""
    if ": " in rest:
        sender, msg_start = rest.split(": ", 1)
    else:
        msg_start = rest

    return data_whats, hora_whats, sender, msg_start


def parse_chat_messages(path: str):
    header_re = re.compile(r"^\[%s, \d{2}:\d{2}(?::\d{2})?\]" % DATE_RE)

    messages = []
    cur_header = None
    cur_body_lines = []

    with open(path, "r", encoding="utf-8") as f:
        for raw_line in f:
            line = raw_line.rstrip("\n")
            stripped = line.lstrip("\u200e")  # remove marcador invisível do Whats

            if header_re.match(stripped):
                # fecha mensagem anterior
                if cur_header is not None:
                    parsed = parse_header(cur_header)
                    if parsed:
                        data_whats, hora_whats, sender, first_line = parsed
                        body_lines = []
                        if first_line:
                            body_lines.append(first_line)
                        body_lines.extend(cur_body_lines)
                        mensagem = "\n".join(
                            l.strip() for l in body_lines if l is not None
                        )
                        messages.append(
                            {
                                "data_whats": data_whats,
                                "hora_whats": hora_whats,
                                "sender": sender,
                                "mensagem": mensagem,
                            }
                        )

                # inicia nova mensagem
                cur_header = stripped
                cur_body_lines = []
            else:
                # linha de continuação
                if cur_header is not None:
                    cur_body_lines.append(stripped)

        # última mensagem do arquivo
        if cur_header is not None:
            parsed = parse_header(cur_header)
            if parsed:
                data_whats, hora_whats, sender, first_line = parsed
                body_lines = []
                if first_line:
                    body_lines.append(first_line)
                body_lines.extend(cur_body_lines)
                mensagem = "\n".join(l.strip() for l in body_lines if l is not None)
                messages.append(
                    {
                        "data_whats": data_whats,
                        "hora_whats": hora_whats,
                        "sender": sender,
                        "mensagem": mensagem,
                    }
                )

    return messages


# =====================================================================
# BUSCA PADRÃO 1
# =====================================================================
def is_padrao1(msg: dict) -> bool:
    """
    Critérios:
    - Contém 'recuperação judicial' (qualquer caixa/acentuação)
    - Contém número de processo no formato CNJ
    """
    texto = msg.get("mensagem") or ""
    norm = normalize_text(texto)

    if "recuperacao judicial" not in norm:
        return False

    if not NUM_PROCESSO_RE.search(texto):
        return False

    return True


# tentei pegar o nome do grupo entre asteriscos (*).
def extract_nome_grupo(text: str):
    m = re.search(r"\*([^*]+)\*", text)
    if not m:
        return None

    nome = m.group(1).strip()
    # limpa aspas típicas
    nome = nome.strip('“”"')
    return nome.strip()


# Gerado via IA. A função tenta capturar a data do pedido de recuperação judicial.
def extract_data_rj(text: str):
    norm = normalize_text(text)

    patterns = [
        # ...pedido de recuperação judicial no dia 16/07/2025...
        rf"pedido de recuperacao judicial[^\.]{{0,80}}?no dia\s+({DATE_RE})",
        # ...pedido de recuperação judicial na data de 16/07/2025...
        rf"pedido de recuperacao judicial[^\.]{{0,80}}?na data de\s+({DATE_RE})",
        # ...pedido de recuperação judicial em 16/07/2025...
        rf"pedido de recuperacao judicial[^\.]{{0,80}}?em\s+({DATE_RE})",
        # Em 19/05/2025 protocolaram o pedido de recuperação judicial...
        rf"em\s+({DATE_RE})[^\.]{{0,80}}?pedido de recuperacao judicial",
        # na data de 30/05/2025 ... pedido de recuperação judicial
        rf"na data de\s+({DATE_RE})[^\.]{{0,80}}?pedido de recuperacao judicial",
    ]

    for pat in patterns:
        m = re.search(pat, norm, flags=re.IGNORECASE)
        if m:
            return m.group(1)

    # Fallback: pega a data mais próxima do termo "recuperacao judicial"
    dates = [(m.group(0), m.start()) for m in re.finditer(DATE_RE, text)]
    if not dates:
        return None

    idx_rj = norm.find("recuperacao judicial")
    if idx_rj == -1:
        # se por algum motivo não encontrar, devolve a primeira data
        return dates[0][0]

    best = min(dates, key=lambda tup: abs(tup[1] - idx_rj))
    return best[0]


# Função que pega os valores.
def extract_valor_rj(text: str):
    patterns = [
        r"passivo(?: total)? de\s*(R\$\s*[\d\.]+,\d{2})",
        r"valor da causa(?: de)?\s*(R\$\s*[\d\.]+,\d{2})",
        r"no valor de\s*(R\$\s*[\d\.]+,\d{2})",
    ]

    for pat in patterns:
        m = re.search(pat, text, flags=re.IGNORECASE)
        if m:
            return m.group(1)

    # Fallback: primeira ocorrência de R$
    m = re.search(r"R\$\s*[\d\.]+,\d{2}", text)
    if m:
        return m.group(0)

    return None


# =====================================================================
# Cria o banco de dados SQL
# =====================================================================
def init_db(conn: sqlite3.Connection):
    cur = conn.cursor()

    # Tabela 1: mensagens_origem
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS mensagens_origem (
            data_whats    TEXT NOT NULL,
            horario_whats TEXT NOT NULL,
            nome_grupo    TEXT,
            mensagem      TEXT,
            UNIQUE (data_whats, horario_whats, nome_grupo, mensagem)
        )
        """
    )

    # Tabela 2: mensagens
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS mensagens (
            data_whats      TEXT NOT NULL,
            hora_whats      TEXT NOT NULL,
            nome_grupo      TEXT,
            numero_processo TEXT,
            data_rj         TEXT,
            valor_rj        TEXT,
            UNIQUE (data_whats, hora_whats, nome_grupo, numero_processo)
        )
        """
    )

    conn.commit()


# =====================================================================
# EXPORT PARA EXCEL
# =====================================================================
def export_to_excel(conn: sqlite3.Connection):
    hoje_str = datetime.now().strftime("%Y%m%d")

    df_origem = pd.read_sql_query(
        """
        SELECT data_whats, horario_whats, nome_grupo, mensagem
        FROM mensagens_origem
        ORDER BY data_whats, horario_whats
        """,
        conn,
    )

    df_msgs = pd.read_sql_query(
        """
        SELECT data_whats, hora_whats, nome_grupo,
               numero_processo, data_rj, valor_rj
        FROM mensagens
        ORDER BY data_whats, hora_whats
        """,
        conn,
    )

    origem_path = os.path.join(OUTPUT_DIR, f"mensagens_origem_{hoje_str}.xlsx")
    msgs_path = os.path.join(OUTPUT_DIR, f"mensagens_{hoje_str}.xlsx")

    df_origem.to_excel(origem_path, index=False)
    df_msgs.to_excel(msgs_path, index=False)

    logging.info(f"Arquivo Excel gerado: {origem_path}")
    logging.info(f"Arquivo Excel gerado: {msgs_path}")


# ================ PRINCIPAL ==============================================
def main():
    # Garante que a pasta de saída existe
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    # Configuração de LOG
    log_file = os.path.join(
        OUTPUT_DIR,
        f"mensagens_padrao1_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log",
    )
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        handlers=[
            logging.FileHandler(log_file, encoding="utf-8"),
            logging.StreamHandler(),
        ],
    )

    logging.info("Iniciando processamento de mensagens padrão 1.")
    logging.info(f"Arquivo de entrada: {INPUT_FILE}")

    if not os.path.exists(INPUT_FILE):
        logging.error(f"Arquivo não encontrado: {INPUT_FILE}")
        return

    # 1) olha o txt para pegar mensagens
    messages = parse_chat_messages(INPUT_FILE)
    logging.info(f"Total de mensagens no chat: {len(messages)}")

    # 2) Filtra padrão 1
    padrao1_msgs = [m for m in messages if is_padrao1(m)]
    logging.info(f"Total de mensagens padrão 1 identificadas: {len(padrao1_msgs)}")

    # 3) Conecta ao DB e cria tabelas
    conn = sqlite3.connect(DB_PATH)
    init_db(conn)
    cur = conn.cursor()

    # Contagens antes (para ver quantos novos entram)
    before_origem = cur.execute("SELECT COUNT(*) FROM mensagens_origem").fetchone()[0]
    before_msgs = cur.execute("SELECT COUNT(*) FROM mensagens").fetchone()[0]

    # 4) Monta linhas para inserção
    origem_rows = []
    msgs_rows = []

    for msg in padrao1_msgs:
        data_whats = msg["data_whats"]
        hora_whats = msg["hora_whats"]
        texto = msg["mensagem"] or ""

        nome_grupo = extract_nome_grupo(texto)
        num_match = NUM_PROCESSO_RE.search(texto)

        if not num_match:
            # Pela lógica do is_padrao1, isso não deveria acontecer
            logging.warning(
                f"Mensagem padrão 1 sem número de processo detectado? "
                f"{data_whats} {hora_whats}"
            )
            continue

        numero_processo = num_match.group(1)
        data_rj = extract_data_rj(texto)
        valor_rj = extract_valor_rj(texto)

        origem_rows.append((data_whats, hora_whats, nome_grupo, texto))

        msgs_rows.append(
            (
                data_whats,
                hora_whats,
                nome_grupo,
                numero_processo,
                data_rj,
                valor_rj,
            )
        )

        logging.info(
            f"Mensagem padrão 1 identificada: "
            f"{data_whats} {hora_whats} | "
            f"grupo={nome_grupo} | "
            f"processo={numero_processo} | "
            f"data_rj={data_rj} | valor_rj={valor_rj}"
        )

    # 5) INSERT OR IGNORE para evitar duplicidades
    cur.executemany(
        """
        INSERT OR IGNORE INTO mensagens_origem
        (data_whats, horario_whats, nome_grupo, mensagem)
        VALUES (?, ?, ?, ?)
        """,
        origem_rows,
    )

    cur.executemany(
        """
        INSERT OR IGNORE INTO mensagens
        (data_whats, hora_whats, nome_grupo,
         numero_processo, data_rj, valor_rj)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        msgs_rows,
    )

    conn.commit()

    # 6) Contagens depois (para ver quantas novas entraram)
    after_origem = cur.execute("SELECT COUNT(*) FROM mensagens_origem").fetchone()[0]
    after_msgs = cur.execute("SELECT COUNT(*) FROM mensagens").fetchone()[0]

    logging.info(
        f"mensagens_origem: {before_origem} -> {after_origem} linhas "
        f"({after_origem - before_origem} novas inserções)."
    )
    logging.info(
        f"mensagens: {before_msgs} -> {after_msgs} linhas "
        f"({after_msgs - before_msgs} novas inserções)."
    )

    # 7) Exporta para Excel
    export_to_excel(conn)

    conn.close()

    logging.info("Processamento concluído com sucesso.")
    logging.info(f"Log salvo em: {log_file}")


if __name__ == "__main__":
    main()
# Fim .... IPA
