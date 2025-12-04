# -*- coding: utf-8 -*-
import os, sqlite3
from datetime import datetime
import configuracoes as CFG
import logging

logging.getLogger("pdfminer").setLevel(logging.ERROR)
logging.getLogger("pdfminer.pdfinterp").setLevel(logging.ERROR)


def ensure_schema(conn):
    cur = conn.cursor()
    cur.execute(f"""
    CREATE TABLE IF NOT EXISTS {CFG.TBL_PDFS_ORIGEM} (
        id INTEGER PRIMARY KEY AUTOINCREMENT, filename TEXT UNIQUE, abspath TEXT, size_bytes INTEGER, mtime TEXT, cadastrado_em TEXT
    );""")
    conn.commit()


def main():
    base = CFG.DIRETORIO_PDFS
    if not os.path.isdir(base):
        print(f"❌ Diretório de PDFs não encontrado: {base}")
        return
    conn = sqlite3.connect(CFG.DB_PDFS_ORIGEM)
    ensure_schema(conn)
    cur = conn.cursor()
    count = 0
    for root, _, files in os.walk(base):
        for f in files:
            if not f.lower().endswith(".pdf"):
                continue
            abspath = os.path.join(root, f)
            st = os.stat(abspath)
            cur.execute(
                f"""
                INSERT OR IGNORE INTO {CFG.TBL_PDFS_ORIGEM} (filename, abspath, size_bytes, mtime, cadastrado_em)
                VALUES (?, ?, ?, ?, ?);
            """,
                (
                    f,
                    abspath,
                    st.st_size,
                    datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
                    datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                ),
            )
            count += 1
    conn.commit()
    conn.close()
    print(
        f"✅ Registrados/atualizados {count} PDFs em {CFG.DB_PDFS_ORIGEM}:{CFG.TBL_PDFS_ORIGEM}"
    )


if __name__ == "__main__":
    main()
