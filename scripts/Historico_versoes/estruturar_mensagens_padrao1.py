# -*- coding: utf-8 -*-
import sqlite3, re
from datetime import datetime, timedelta

import configuracoes as CFG
from funcoes import (
    extrair_datas_eventos,
    is_padrao1_texto,
    extrair_passivo,
    extrair_dt_pedido,
    extrair_processo,
    extrair_grupo,
    extrair_admin,
)


def ensure_schema(conn):
    cur = conn.cursor()
    # Mantém o MESMO esquema que você já tinha
    cur.execute(f"""
    CREATE TABLE IF NOT EXISTS {CFG.TBL_PADRAO1} (
        id INTEGER PRIMARY KEY,
        data TEXT,
        hora TEXT,
        autor TEXT,
        texto TEXT,
        grupo_economico TEXT,
        data_pedido TEXT,
        data_deferimento TEXT,
        passivo_total REAL,
        processo TEXT,
        administrador TEXT,
        anexo_inicial TEXT,
        anexo_credores TEXT,
        anexo_imagem TEXT
    );
    """)
    conn.commit()


def _classifica_anexo(nome: str) -> str:
    n = (nome or "").lower()
    base = n.rsplit("/", 1)[-1]

    if base.endswith(".pdf") and re.search(
        r"\bpeti[cç][aã]o\s+inicial\b|\binicial\b", base
    ):
        return "inicial"
    if base.endswith(".pdf") and re.search(
        r"\bcredor(?:es)?\b|\blista\s+de\s+credor", base
    ):
        return "credores"
    if any(base.endswith(ext) for ext in [".jpg", ".jpeg", ".png"]):
        return "imagem"

    # fallback comum: "-1." -> inicial; "-2." -> credores
    if base.endswith(".pdf"):
        if re.search(r"[\s\-\_\.]1[\.\s\-\_]", base):
            return "inicial"
        if re.search(r"[\s\-\_\.]2[\.\s\-\_]", base):
            return "credores"
    return "outro"


def map_attachments(conn):
    """
    Mantém a lógica V1 (mesmo autor + janela), mas evita NULL:
    - Palavras-chave ("inicial", "credor/credores", imagem).
    - Reconhece índice no nome: "-1." → inicial, "-2." → credores.
    - Fallback final: se ainda não achou, usa a ordem dos PDFs anexados no intervalo.
    """
    cur = conn.cursor()
    cur.execute(f"""
        SELECT rowid, data, hora, autor, tipo, texto, attachment_filename, datahora_envio
        FROM {CFG.TBL_PADRAO1_RAW}
        ORDER BY rowid;
    """)
    rows = cur.fetchall()
    from datetime import datetime, timedelta

    ultimo_texto = None  # (rowid, autor, datetime)
    links = {}
    jan = timedelta(minutes=CFG.ANEXO_JANELA_MINUTOS)

    def cat_from_name(name: str):
        n = (name or "").lower()
        base = n.rsplit("/", 1)[-1]
        if base.endswith(".pdf") and (
            "inicial" in n or "petição inicial" in n or "peticao inicial" in n
        ):
            return "inicial"
        if base.endswith(".pdf") and (
            "credor" in n or "credores" in n or "lista de credor" in n
        ):
            return "credores"
        if any(base.endswith(ext) for ext in [".jpg", ".jpeg", ".png"]):
            return "imagem"
        # índice comum: -1.  -> inicial ; -2. -> credores
        if base.endswith(".pdf"):
            if re.search(r"[\s\-\_\.]1[\.\s\-\_]", base):
                return "inicial"
            if re.search(r"[\s\-\_\.]2[\.\s\-\_]", base):
                return "credores"
        return None

    for rid, data, hora, autor, tipo, texto, att, _dt_envio in rows:
        dt = datetime.strptime(f"{data} {hora}", "%Y-%m-%d %H:%M:%S")
        if tipo == "texto":
            ultimo_texto = (rid, autor, dt)
        else:
            if ultimo_texto and att:
                tid, tauthor, tdt = ultimo_texto
                if autor == tauthor and (dt - tdt) <= jan:
                    cat = cat_from_name(att)
                    d = links.setdefault(
                        tid,
                        {
                            "inicial": None,
                            "credores": None,
                            "imagem": None,
                            "outros": [],
                        },
                    )
                    if cat == "inicial" and not d["inicial"]:
                        d["inicial"] = att
                    elif cat == "credores" and not d["credores"]:
                        d["credores"] = att
                    elif cat == "imagem" and not d["imagem"]:
                        d["imagem"] = att
                    else:
                        d["outros"].append(att)

    # Fallback final por ordem de PDFs, para evitar NULL
    for tid, d in links.items():
        if (not d["inicial"] or not d["credores"]) and d["outros"]:
            pdfs = [x for x in d["outros"] if x.lower().endswith(".pdf")]
            pdfs.sort()
            if not d["inicial"] and len(pdfs) >= 1:
                d["inicial"] = pdfs[0]
            if not d["credores"] and len(pdfs) >= 2:
                d["credores"] = pdfs[1]
    return links


def main():
    print("▶️  Início do processo estruturar_mensagens_padrao1.py")  # <--- ADD
    conn = sqlite3.connect(CFG.DB_MENSAGENS)
    ensure_schema(conn)
    cur = conn.cursor()
    cur.execute(
        f"SELECT rowid, data, hora, autor, texto FROM {CFG.TBL_PADRAO1_RAW} WHERE tipo='texto' ORDER BY rowid;"
    )
    textos = cur.fetchall()
    anexos_map = map_attachments(conn)
    inseridos = 0
    for rid, data, hora, autor, texto in textos:
        if not is_padrao1_texto(texto):
            continue
        grupo = extrair_grupo(texto)
        processo = extrair_processo(texto) or None
        passivo = extrair_passivo(texto)
        data_pedido, data_def = extrair_datas_eventos(texto)
        admin = extrair_admin(texto)
        links = anexos_map.get(rid, {})
        cur.execute(
            f"""
            INSERT OR REPLACE INTO {CFG.TBL_PADRAO1}
            (id, data, hora, autor, texto, grupo_economico, data_pedido, data_deferimento, passivo_total, processo, administrador, anexo_inicial, anexo_credores, anexo_imagem)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
        """,
            (
                rid,
                data,
                hora,
                autor,
                texto,
                grupo,
                data_pedido,
                data_def,
                passivo,
                processo,
                admin,
                links.get("inicial"),
                links.get("credores"),
                links.get("imagem"),
            ),
        )
        inseridos += 1
    conn.commit()
    print(f"✅ Estruturadas {inseridos} mensagens em {CFG.TBL_PADRAO1}")  # <--- mantém
    conn.close()
    print("⏹️  Fim do processo estruturar_mensagens_padrao1.py")  # <--- ADD
