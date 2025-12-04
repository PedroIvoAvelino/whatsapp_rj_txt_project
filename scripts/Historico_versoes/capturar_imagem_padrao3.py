# -*- coding: utf-8 -*-
import os, sqlite3
from datetime import datetime
import configuracoes as CFG
from funcoes import ocr_imagem
def ensure_schema(conn):
    cur = conn.cursor(); cur.execute(f"""
    CREATE TABLE IF NOT EXISTS {CFG.TBL_IMG_ORIGEM} (
        id INTEGER PRIMARY KEY AUTOINCREMENT, filename TEXT UNIQUE, abspath TEXT, ocr_snippet TEXT, aprovado INTEGER DEFAULT 0, cadastrado_em TEXT
    );"""); conn.commit()
def aprovado_por_ocr(txt:str) -> bool:
    t = txt.lower(); return any(k in t for k in ["credor","soma","total"])
def main():
    base = CFG.DIRETORIO_IMAGENS
    if not os.path.isdir(base): print(f"❌ Diretório de imagens não encontrado: {base}"); return
    conn = sqlite3.connect(CFG.DB_PADRAO3_ORIGEM); ensure_schema(conn); cur = conn.cursor(); total = 0
    for root, _, files in os.walk(base):
        for f in files:
            if not f.lower().endswith((".jpg",".jpeg",".png")): continue
            abspath = os.path.join(root, f); txt = ocr_imagem(abspath); aprovado = 1 if aprovado_por_ocr(txt) else 0
            cur.execute(f"""
                INSERT OR REPLACE INTO {CFG.TBL_IMG_ORIGEM} (filename, abspath, ocr_snippet, aprovado, cadastrado_em)
                VALUES (?, ?, ?, ?, ?);
            """, (f, abspath, (txt[:500] if txt else ""), aprovado, datetime.now().strftime("%Y-%m-%d %H:%M:%S"))); total += 1
    conn.commit(); conn.close(); print(f"✅ Registradas {total} imagens em {CFG.DB_PADRAO3_ORIGEM}:{CFG.TBL_IMG_ORIGEM}")
if __name__ == "__main__": main()
