# -*- coding: utf-8 -*-
import sqlite3
import configuracoes as CFG
from funcoes import ocr_imagem, extrair_linhas_valores
from tqdm import tqdm


def ensure_schema(conn):
    cur = conn.cursor()
    cur.execute(f"""
    CREATE TABLE IF NOT EXISTS {CFG.TBL_CREDORES} (
        id INTEGER PRIMARY KEY AUTOINCREMENT, filename TEXT, credor TEXT, valor REAL
    );""")
    conn.commit()


def main():
    conn_src = sqlite3.connect(CFG.DB_PADRAO3_ORIGEM)
    cur = conn_src.cursor()
    cur.execute(f"SELECT filename, abspath FROM {CFG.TBL_IMG_ORIGEM} WHERE aprovado=1;")
    imgs = cur.fetchall()
    conn_src.close()
    conn_out = sqlite3.connect(CFG.DB_CREDORES)
    ensure_schema(conn_out)
    cur2 = conn_out.cursor()
    total = 0
    for fname, abspath in tqdm(imgs, total=len(imgs), desc="IMAGENS", unit="img"):
        txt = ocr_imagem(abspath)
        pares = extrair_linhas_valores(txt)
        for credor, valor in pares:
            cur2.execute(
                f"INSERT INTO {CFG.TBL_CREDORES} (filename, credor, valor) VALUES (?, ?, ?);",
                (fname, credor, valor),
            )
            total += 1
    conn_out.commit()
    conn_out.close()
    print(
        f"✅ Linhas de credores estruturadas: {total} → {CFG.DB_CREDORES}:{CFG.TBL_CREDORES}"
    )


if __name__ == "__main__":
    main()
