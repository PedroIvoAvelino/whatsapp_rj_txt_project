# -*- coding: utf-8 -*-
import re, unicodedata
from datetime import datetime
from typing import Optional, Tuple


def remove_diacritics(s: str) -> str:
    if s is None:
        return ""
    return "".join(
        c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn"
    )


def sanitize_empresa(s: str) -> str:
    if not s:
        return ""
    s2 = remove_diacritics(s).lower()
    s2 = re.sub(r"\s*\(.*?\)\s*", " ", s2)
    s2 = re.sub(r"[^a-z0-9\s\.-]", " ", s2)
    s2 = re.sub(r"\s+", " ", s2).strip()
    return s2


def regexp_extract(texto: str, padrao: str) -> Optional[str]:
    if texto is None:
        return None
    m = re.search(padrao, texto, flags=re.IGNORECASE | re.DOTALL)
    return m.group(1) if m else None


def parse_brl(valor: str) -> Optional[float]:
    if not valor:
        return None
    s = (
        valor.strip()
        .replace("R$", "")
        .replace("r$", "")
        .strip()
        .replace(".", "")
        .replace(",", ".")
    )
    try:
        return float(s)
    except ValueError:
        return None


def fmt_brl(v: Optional[float]) -> Optional[str]:
    if v is None:
        return None
    return f"R$ {v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def parse_data_br(s: str) -> Optional[str]:
    try:
        return datetime.strptime(s.strip(), "%d/%m/%Y").strftime("%Y-%m-%d")
    except Exception:
        return None


def parse_data_hora_br(data: str, hora: str) -> Optional[str]:
    try:
        return datetime.strptime(f"{data} {hora}", "%d/%m/%Y %H:%M:%S").strftime(
            "%Y-%m-%d %H:%M:%S"
        )
    except Exception:
        return None


RE_PROCESSO = r"\b(\d{7}-\d{2}\.\d{4}\.\d\.\d{2}\.\d{4})\b"


def extrair_processo(texto: str):
    m = re.search(RE_PROCESSO, texto)
    return m.group(1) if m else None


# --- PATCH Padrão 1 (ADD-ONLY) ---
# OBS: NÃO remova nada do arquivo. Apenas cole este bloco no final.

import re, unicodedata
from datetime import datetime

# Utiliza suas helpers já existentes: remove_diacritics, parse_brl, parse_data_br, regexp_extract.
# Se alguma não existir no seu arquivo, me avisa que eu te mando as versões.


def is_padrao1_texto(texto: str) -> bool:
    if not texto:
        return False
    t = texto.lower()
    chaves = [
        "recuperação judicial",
        "recuperacao judicial",
        "ajuizou",
        "ajuizaram",
        "ingressou",
        "ingressaram",
        "passivo",
        "juiz deferiu",
        "deferiu o pedido",
    ]
    return sum(k in t for k in chaves) >= 2


def extrair_passivo(texto: str):
    m = re.search(r"passivo\s+de\s+R\$\s*([\d\.\s]+,\d{2})", texto, flags=re.IGNORECASE)
    if not m:
        m = re.search(
            r"(?:valor|endividamento)\s+de\s+R\$\s*([\d\.\s]+,\d{2})",
            texto,
            flags=re.IGNORECASE,
        )
    try:
        return parse_brl(m.group(1)) if m else None
    except Exception:
        return None


def extrair_dt_pedido(texto: str):
    padroes = [
        r"recupera(?:ç|c)ão\s+judicial\s+(?:na\s+data|em|no\s+dia)\s+(\d{2}/\d{2}/\d{4})",
        r"ajuiz(?:ou|aram)\s+em\s+(\d{2}/\d{2}/\d{4})",
        r"ingress(?:ou|aram)\s+em\s+(\d{2}/\d{2}/\d{4})",
    ]
    for rx in padroes:
        m = re.search(rx, texto, flags=re.IGNORECASE)
        if m:
            try:
                return parse_data_br(m.group(1))
            except Exception:
                pass
    m2 = re.search(
        r"(?:recupera(?:ç|c)ão\s+judicial|ajuiz(?:ou|aram)|ingress(?:ou|aram))[^\d]{0,80}(\d{2}/\d{2}/\d{4})",
        texto,
        flags=re.IGNORECASE,
    )
    return parse_data_br(m2.group(1)) if m2 else None


def _normalizar_cnj(cnj_raw: str):
    if not cnj_raw:
        return None
    d = re.sub(r"\D", "", cnj_raw)
    if len(d) != 20:
        return None
    return f"{d[0:7]}-{d[7:9]}.{d[9:13]}.{d[13]}.{d[14:16]}.{d[16:20]}"


def extrair_processo(texto: str):
    raw = regexp_extract(texto, r"(\d{7}\D?\d{2}\D?\d{4}\D?\d\D?\d{2}\D?\d{4})")
    return _normalizar_cnj(raw) if raw else None


# Compatibilidade: se seu código antigo usa extrair_processo_flex, mantemos o alias.
try:
    extrair_processo_flex
except NameError:
    extrair_processo_flex = extrair_processo


def _limpa_prefixos(s: str) -> str:
    s2 = s.strip()
    s2 = re.sub(r"^(?:o|a|os|as)\s+", "", s2, flags=re.IGNORECASE)
    s2 = re.sub(r"^(?:a\s+empresa|as\s+empresas)\s+", "", s2, flags=re.IGNORECASE)
    return s2.strip()


def _tira_societario(s: str) -> str:
    s2 = re.sub(
        r"\b(S\.?A\.?|LTDA|EIRELI|MEI|ME|EPP|SPE|SS)\b\.?", "", s, flags=re.IGNORECASE
    )
    s2 = re.sub(r"\s{2,}", " ", s2).strip(" ,;:-")
    return s2


def extrair_grupo(texto: str):
    # 1) entre *asteriscos*
    m_ast = re.search(r"\*([^\*]{3,120})\*", texto)
    if m_ast:
        cand = _limpa_prefixos(m_ast.group(1))
        cand = cand.split(" e ")[0]
        return _tira_societario(cand)
    # 2) do início até gatilhos (, ; : | – ( composto/formado/ajuizou/ajuizaram/ingressou/...)
    gatilhos = r"(?:,|;|:|\||[\-–—]|\(|\bcompost[oa]s?\b|\bformad[oa]s?\b|\bajuiz(?:ou|aram)\b|\bingress(?:ou|aram)\b|\bajuizou\b|\bajuizaram\b)"
    m = re.search(
        r"(?is)^\s*(?:o|a|os|as)?\s*(?:a\s+empresa|as\s+empresas)?\s*(.+?)\s*(?="
        + gatilhos
        + r")",
        texto,
    )
    if m:
        cand = _limpa_prefixos(m.group(1))
        cand = cand.split(" e ")[0]
        return _tira_societario(cand)
    return None


# Compatibilidade: se seu código usa extrair_grupo_padrao1, mantemos alias.
try:
    extrair_grupo_padrao1
except NameError:
    extrair_grupo_padrao1 = extrair_grupo


def extrair_admin(texto: str):
    m = re.search(
        r"nomeou.*?administrador[a]?\s+a\s+empresa\s+([A-Z0-9\s\.\-]+?)\s*(?:\.|$)",
        texto,
        flags=re.IGNORECASE,
    )
    return m.group(1).strip() if m else None


# --- FIM PATCH ---


# ---------- Flag agro (simples, expansível) ----------
def flag_agro(texto: str) -> int:
    if not texto:
        return 0
    t = remove_diacritics(texto).lower()
    termos = [
        "agrícola",
        "agricola",
        "soja",
        "milho",
        "safra",
        "fazenda",
        "cooperativa",
        "insumos",
        "grãos",
        "graos",
        "silo",
    ]
    return 1 if any(k in t for k in termos) else 0


# === SUBSTITUIR NO funcoes.py ===

import re
from typing import Optional, Tuple
# usa parse_data_br já existente no seu arquivo


def extrair_grupo(texto: str) -> Optional[str]:
    """
    Regra pedida:
    - Nome do grupo/empresa vem antes de "(", ",", ";", ":", "-", "composto", "formado",
      "ajuizou/ajuizaram", "ingressou/ingressaram", "LTDA", etc.
    - Remover prefixos: "O", "A", "Os", "As", "A empresa", "As empresas".
    - Se houver " e ", manter só a 1ª empresa.
    - Remover sufixos societários (LTDA, S.A., EIRELI, ME, EPP...).
    """
    if not texto:
        return None

    def _limpa_prefixos(s: str) -> str:
        s2 = s.strip()
        s2 = re.sub(r"^(?:o|a|os|as)\s+", "", s2, flags=re.IGNORECASE)
        s2 = re.sub(r"^(?:a\s+empresa|as\s+empresas)\s+", "", s2, flags=re.IGNORECASE)
        return s2.strip()

    def _tira_societario(s: str) -> str:
        s2 = re.sub(
            r"\b(S\.?A\.?|LTDA|EIRELI|MEI|ME|EPP|SPE|SS)\b\.?",
            "",
            s,
            flags=re.IGNORECASE,
        )
        s2 = re.sub(r"\s{2,}", " ", s2).strip(" ,;:-")
        return s2

    # 1) Se vier entre *asteriscos*, é a fonte mais confiável.
    m_ast = re.search(r"\*([^\*]{3,120})\*", texto)
    if m_ast:
        cand = _limpa_prefixos(m_ast.group(1))
        cand = cand.split(" e ")[0]
        return _tira_societario(cand)

    # 2) Do início do texto até algum gatilho
    gatilhos = r"(?:,|;|:|\||[\-–—]|\(|\bcompost[oa]s?\b|\bformad[oa]s?\b|\bajuiz(?:ou|aram)\b|\bingress(?:ou|aram)\b|\bLTDA\b|\bS\.?A\.?\b)"
    m = re.search(
        r"(?is)^\s*(?:o|a|os|as)?\s*(?:a\s+empresa|as\s+empresas)?\s*(.+?)\s*(?="
        + gatilhos
        + r")",
        texto,
    )
    if m:
        cand = _limpa_prefixos(m.group(1))
        cand = cand.split(" e ")[0]
        return _tira_societario(cand)

    return None


def extrair_datas_eventos(texto: str) -> Tuple[Optional[str], Optional[str]]:
    """
    data_pedido:
      - depois de "Recuperação Judicial na data|em|no dia"
      - ou depois de "ajuizou/ajuizaram em"
      - ou depois de "ingressou/ingressaram em"
    data_deferimento: mantém sua heurística simples (se aparecer).
    Retorna (data_pedido_yyyy_mm_dd, data_deferimento_yyyy_mm_dd)
    """
    data_pedido = None
    data_def = None

    # gatilhos principais para o pedido
    padroes_pedido = [
        r"recupera(?:ç|c)ão\s+judicial\s+(?:na\s+data|em|no\s+dia)\s+(\d{2}/\d{2}/\d{4})",
        r"ajuiz(?:ou|aram)\s+em\s+(\d{2}/\d{2}/\d{4})",
        r"ingress(?:ou|aram)\s+em\s+(\d{2}/\d{2}/\d{4})",
    ]
    for rx in padroes_pedido:
        m = re.search(rx, texto, flags=re.IGNORECASE)
        if m:
            data_pedido = parse_data_br(m.group(1))
            break

    # fallback: primeira data dd/mm/aaaa após palavras-chave de pedido
    if not data_pedido:
        m2 = re.search(
            r"(?:recupera(?:ç|c)ão\s+judicial|ajuiz(?:ou|aram)|ingress(?:ou|aram))[^\d]{0,80}(\d{2}/\d{2}/\d{4})",
            texto,
            flags=re.IGNORECASE,
        )
        if m2:
            data_pedido = parse_data_br(m2.group(1))

    # deferimento (mantém seu padrão anterior)
    m_def = re.search(
        r"em\s+(\d{2}/\d{2}/\d{4}).*?juiz\s+deferiu", texto, flags=re.IGNORECASE
    )
    if m_def:
        data_def = parse_data_br(m_def.group(1))

    return data_pedido, data_def
