# -*- coding: utf-8 -*-
"""
Estrutura PDFs: processo, cnpj/cpf, nome, valor_causa, UF, comarca, datas, texto_bruto
+ Progresso com ETA e arquivo de status JSON.
"""

import sqlite3, re, os, time, json, logging
import configuracoes as CFG
from funcoes import parse_brl, regexp_extract, remove_diacritics, parse_data_br

# Silencia ruídos do pdfminer
logging.getLogger("pdfminer").setLevel(logging.ERROR)
logging.getLogger("pdfminer.pdfinterp").setLevel(logging.ERROR)

STATUS_DIR = os.path.join(CFG.OUTPUT_DIR, "status")
os.makedirs(STATUS_DIR, exist_ok=True)
STATUS_FILE = os.path.join(STATUS_DIR, "estruturar_pdfs_padrao2.status.json")


def ensure_schema(conn):
    cur = conn.cursor()
    cur.execute(f"""
    CREATE TABLE IF NOT EXISTS {CFG.TBL_PDFS_STRUCT} (
        filename TEXT PRIMARY KEY,
        processo TEXT,
        cnpj_cpf TEXT,
        nome TEXT,
        valor_causa REAL,
        uf TEXT,
        comarca TEXT,
        data_pedido TEXT,
        data_deferimento TEXT,
        texto_bruto TEXT
    );
    """)
    conn.commit()


def read_pdf_text(abspath: str) -> str:
    # 1) pdfminer
    try:
        from pdfminer.high_level import extract_text

        txt = extract_text(abspath) or ""
    except Exception:
        txt = ""
    # 2) fallback (opcional) com pdftotext, se instalado
    if len(txt.strip()) < 100:
        try:
            import shutil, subprocess

            if shutil.which("pdftotext"):
                res = subprocess.run(
                    ["pdftotext", "-enc", "UTF-8", "-q", abspath, "-"],
                    capture_output=True,
                    text=True,
                )
                alt = (res.stdout or "").strip()
                if len(alt) > len(txt):
                    txt = alt
        except Exception:
            pass
    return txt


def extrair_campos(txt: str):
    txt_norm = remove_diacritics(txt)
    processo = regexp_extract(txt, r"(\d{7}-\d{2}\.\d{4}\.\d\.\d{2}\.\d{4})") or None
    cnpj = regexp_extract(
        txt_norm, r"cnpj\D+(\d{2}\.?\d{3}\.?\d{3}/?\d{4}-?\d{2})"
    ) or regexp_extract(txt_norm, r"cpf\D+(\d{3}\.?\d{3}\.?\d{3}-?\d{2})")
    nome = regexp_extract(
        txt,
        r"(?i)(?:requerente|autor|empres[a|o]|devedor[a]?).{0,20}:\s*([A-Z0-9 \.\-&]{4,120})",
    )
    if not nome:
        nome = regexp_extract(txt, r"(?i)\b([A-Z][A-Z0-9 \.\-&]{4,120}Ltda|S\.A\.)")
    valor_causa = None
    v = regexp_extract(txt, r"(?i)valor (?:da )?causa[:\s]*R\$\s*([\d\.\,]+)")
    if v:
        valor_causa = parse_brl(v)
    uf = regexp_extract(txt_norm, r"(?i)\buf[:\s]*([A-Z]{2})\b")
    comarca = regexp_extract(txt_norm, r"(?i)comarca[:\s]*([A-Z \-]{3,60})")

    d_pedido = d_def = None
    m1 = re.search(r"(?i)pedido\s+(?:em|no dia)\s+(\d{2}/\d{2}/\d{4})", txt)
    if m1:
        d_pedido = parse_data_br(m1.group(1))
    m2 = re.search(r"(?i)deferimento\s+(?:em|no dia)\s+(\d{2}/\d{2}/\d{4})", txt)
    if m2:
        d_def = parse_data_br(m2.group(1))

    return dict(
        processo=processo,
        cnpj_cpf=cnpj,
        nome=nome,
        valor_causa=valor_causa,
        uf=uf,
        comarca=comarca,
        data_pedido=d_pedido,
        data_deferimento=d_def,
    )


def dump_status(state: dict):
    try:
        with open(STATUS_FILE, "w", encoding="utf-8") as f:
            json.dump(state, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


def main():
    print("== ETAPA: Estruturar PDFs (padrão 2) ==")
    conn = sqlite3.connect(CFG.DB_PDFS_ORIGEM)
    cur = conn.cursor()
    cur.execute(f"SELECT filename, abspath FROM {CFG.TBL_PDFS_ORIGEM};")
    lista = cur.fetchall()
    conn.close()

    conn2 = sqlite3.connect(CFG.DB_PDFS_ORIGEM)
    ensure_schema(conn2)
    cur2 = conn2.cursor()

    # Skipa os que já estão prontos (retomada eficiente)
    cur2.execute(f"SELECT filename FROM {CFG.TBL_PDFS_STRUCT};")
    ja = {r[0] for r in cur2.fetchall()}
    pend = [(f, a) for (f, a) in lista if f not in ja]

    total = len(pend)
    print(
        f"Total na origem: {len(lista)} | Já estruturados: {len(ja)} | Pendentes agora: {total}"
    )

    start = time.time()
    ultima_impressao = start

    for i, (fname, abspath) in enumerate(pend, 1):
        texto = read_pdf_text(abspath)
        campos = extrair_campos(texto)
        cur2.execute(
            f"""
            INSERT OR REPLACE INTO {CFG.TBL_PDFS_STRUCT}
            (filename, processo, cnpj_cpf, nome, valor_causa, uf, comarca, data_pedido, data_deferimento, texto_bruto)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
        """,
            (
                fname,
                campos["processo"],
                campos["cnpj_cpf"],
                campos["nome"],
                campos["valor_causa"],
                campos["uf"],
                campos["comarca"],
                campos["data_pedido"],
                campos["data_deferimento"],
                texto[:200000],
            ),
        )

        # A cada 10 itens ou 2s, imprime progresso + ETA e grava status
        agora = time.time()
        if i == total or i % 10 == 0 or (agora - ultima_impressao) > 2:
            elapsed = agora - start
            rate = i / elapsed if elapsed > 0 else 0.0
            eta = (total - i) / rate if rate > 0 else 0.0
            pct = (i / total * 100) if total else 100.0
            msg = f"[PDFs] {i}/{total} ({pct:.1f}%) | {rate:.1f}/s | ETA {eta / 60:.1f} min"
            print(msg, flush=True)
            dump_status(
                {
                    "etapa": "estruturar_pdfs_padrao2",
                    "processados": i,
                    "pendentes": total - i,
                    "total_pendentes_inicio": total,
                    "taxa_itens_por_segundo": round(rate, 2),
                    "eta_segundos": int(eta),
                    "inicio_epoch": int(start),
                    "agora_epoch": int(agora),
                    "ultima_mensagem": msg,
                }
            )
            ultima_impressao = agora

    conn2.commit()
    conn2.close()
    print("✅ Concluído estruturar PDFs.")
    dump_status({"etapa": "estruturar_pdfs_padrao2", "status": "ok", "concluido": True})


if __name__ == "__main__":
    main()
