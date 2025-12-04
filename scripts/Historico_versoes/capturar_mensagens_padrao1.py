# -*- coding: utf-8 -*-
"""
capturar_mensagens_padrao1.py — captura bruta do TXT (mensagens + anexos) → mensagens_padrao1_raw
"""

import os, re, sqlite3
import configuracoes as CFG
from funcoes import parse_data_hora_br

RE_MSG = re.compile(CFG.RE_MSG)
RE_ANEXO = re.compile(CFG.RE_ANEXO, flags=re.IGNORECASE)


def ensure_schema(conn):
    cur = conn.cursor()
    cur.execute(f"""
    CREATE TABLE IF NOT EXISTS {CFG.TBL_PADRAO1_RAW} (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        data TEXT,      -- YYYY-MM-DD
        hora TEXT,      -- HH:MM:SS
        autor TEXT,
        tipo TEXT,      -- 'texto' | 'anexo'
        texto TEXT,
        attachment_filename TEXT,
        attachment_type TEXT,    -- 'pdf' | 'jpg' | 'png' | NULL
        datahora_envio TEXT      -- YYYY-MM-DD HH:MM:SS
    );
    """)
    conn.commit()


def parse_chat_lines(lines):
    for line in lines:
        line = line.rstrip("\n")
        m = RE_MSG.match(line)
        if not m:
            continue
        data, hora, autor, texto = m.groups()
        # normaliza data/hora
        from datetime import datetime

        data_iso = datetime.strptime(data, "%d/%m/%Y").strftime("%Y-%m-%d")
        datahora_envio = parse_data_hora_br(data, hora)

        anexos = RE_ANEXO.findall(texto)
        if anexos:
            for arq in anexos:
                ext = arq.strip().split(".")[-1].lower()
                yield {
                    "data": data_iso,
                    "hora": hora,
                    "autor": autor,
                    "tipo": "anexo",
                    "texto": texto,
                    "attachment_filename": arq.strip(),
                    "attachment_type": ext,
                    "datahora_envio": datahora_envio,
                }
        else:
            yield {
                "data": data_iso,
                "hora": hora,
                "autor": autor,
                "tipo": "texto",
                "texto": texto,
                "attachment_filename": None,
                "attachment_type": None,
                "datahora_envio": datahora_envio,
            }


def main():
    print("▶️  Início do processo capturar_mensagens_padrao1.py")
    if not os.path.exists(CFG.WHATS_TEXTO):
        print(f"❌ Arquivo não encontrado: {CFG.WHATS_TEXTO}")
        return
    conn = sqlite3.connect(CFG.DB_MENSAGENS, timeout=30)
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA busy_timeout=5000;")
    ensure_schema(conn)
    cur = conn.cursor()

    with open(CFG.WHATS_TEXTO, "r", encoding="utf-8", errors="ignore") as f:
        rows = list(parse_chat_lines(f))

    cur.executemany(
        f"""
        INSERT INTO {CFG.TBL_PADRAO1_RAW}
        (data, hora, autor, tipo, texto, attachment_filename, attachment_type, datahora_envio)
        VALUES (:data, :hora, :autor, :tipo, :texto, :attachment_filename, :attachment_type, :datahora_envio);
    """,
        rows,
    )
    conn.commit()
    print(
        f"✅ Inseridas {len(rows)} linhas em {CFG.DB_MENSAGENS}:{CFG.TBL_PADRAO1_RAW}"
    )
    conn.close()
    print("⏹️  Fim do processo capturar_mensagens_padrao1.py")


if __name__ == "__main__":
    main()
