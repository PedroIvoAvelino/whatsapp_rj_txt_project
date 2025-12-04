import os
import re
import logging
import shutil
import sqlite3
import unicodedata
from datetime import datetime
from typing import Optional, Tuple, Dict, List

from PIL import Image
import pytesseract
import pandas as pd
from configuracoes import CAMINHO_PROJETO


# ==== caminhos base do projeto ====

BASE_DIR = CAMINHO_PROJETO
INPUT_IMG_DIR = os.path.join(BASE_DIR, "input", "imagens")
OUTPUT_DIR = os.path.join(BASE_DIR, "output")
HISTORICO_DIR = os.path.join(INPUT_IMG_DIR, "historico")
DB_PATH = os.path.join(OUTPUT_DIR, "imagens_origem.db")
LOG_PATH = os.path.join(OUTPUT_DIR, "imagens_padrao3.log")


# ==== funções utilitárias ====


def setup_diretorios() -> None:
    os.makedirs(INPUT_IMG_DIR, exist_ok=True)
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    os.makedirs(HISTORICO_DIR, exist_ok=True)


def setup_logging() -> None:
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        handlers=[
            logging.StreamHandler(),
            logging.FileHandler(LOG_PATH, encoding="utf-8"),
        ],
    )


def normalizar_texto(texto: str) -> str:
    if texto is None:
        return ""
    nfkd = unicodedata.normalize("NFKD", texto)
    texto_sem_acento = "".join(c for c in nfkd if not unicodedata.combining(c))
    texto_sem_acento = re.sub(r"\s+", " ", texto_sem_acento)
    return texto_sem_acento.strip().upper()


def parse_filename(nome_arquivo: str) -> Optional[Dict[str, str]]:
    padrao = re.compile(
        r"^(?P<anexo>\d{8})-PHOTO-(?P<ano>\d{4})-(?P<mes>\d{2})-(?P<dia>\d{2})-"
        r"(?P<hora>\d{2})-(?P<min>\d{2})-(?P<seg>\d{2})\.jpe?g$",
        re.IGNORECASE,
    )
    m = padrao.match(nome_arquivo)
    if not m:
        return None

    anexo = m.group("anexo")
    data_whats = f"{m.group('ano')}{m.group('mes')}{m.group('dia')}"
    hora_whats = f"{m.group('hora')}:{m.group('min')}:{m.group('seg')}"
    anexo_int = int(anexo)
    anexo_anterior = f"{anexo_int - 1:08d}" if anexo_int > 0 else None
    anexo_posterior = f"{anexo_int + 1:08d}"

    return {
        "anexo_imagem": anexo,
        "data_whats": data_whats,
        "hora_whats": hora_whats,
        "nome_arquivo": nome_arquivo,
        "anexo_anterior": anexo_anterior,
        "anexo_posterior": anexo_posterior,
    }


def ocr_imagem(caminho_imagem: str) -> str:
    img = Image.open(caminho_imagem)
    # melhora um pouco a legibilidade: escala e cinza
    largura, altura = img.size
    escala = 1.5
    img = img.resize((int(largura * escala), int(altura * escala)))
    img = img.convert("L")  # escala de cinza

    config = "--psm 6"

    try:
        texto = pytesseract.image_to_string(img, lang="por", config=config)
    except Exception:
        texto = pytesseract.image_to_string(img, config=config)
    return texto


def parse_numero_brl(fragmento: str) -> Optional[float]:
    if not fragmento:
        return None
    # pega o primeiro grupo de dígitos com . e ,
    m = re.search(r"(\d[\d\.\,]*)", fragmento)
    if not m:
        return None
    numero = m.group(1)
    numero = numero.replace(".", "").replace(",", ".")
    try:
        return float(numero)
    except ValueError:
        return None


def extrair_valores_tabela(texto_ocr: str) -> Tuple[Optional[float], Optional[float]]:
    """
    A partir do texto OCR da imagem, tenta localizar:
    - Dívida total (linha Total Geral)
    - Dívida Itaú (linha com 'ITAU')
    Retorna (divida_total, divida_itau).
    """
    linhas = [linha.strip() for linha in texto_ocr.splitlines() if linha.strip()]

    divida_total = None
    divida_itau = None

    for linha in linhas:
        linha_norm = normalizar_texto(linha)

        # total geral: primeira linha que contenha "TOTAL"
        if divida_total is None and "TOTAL" in linha_norm:
            # em geral a linha vem algo como:
            # "Total Geral   R$ 29.438.068,00"
            m_brl = re.search(r"R\$\s*([\d\.\,]+)", linha)
            if m_brl:
                divida_total = parse_numero_brl(m_brl.group(1))
            else:
                # fallback: qualquer número da linha
                divida_total = parse_numero_brl(linha)

        # dívida Itaú: linha com ITAU (com ou sem acento, BANCO ITAU, ITAU UNIBANCO etc.)
        if divida_itau is None and "ITAU" in linha_norm:
            m_brl = re.search(r"R\$\s*([\d\.\,]+)", linha)
            if m_brl:
                divida_itau = parse_numero_brl(m_brl.group(1))
            else:
                divida_itau = parse_numero_brl(linha)

    return divida_total, divida_itau


# ==== SQL ====
def inicializar_db(con: sqlite3.Connection) -> None:
    """Cria o banco/imagens se ainda não existir."""
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS imagens (
            anexo_imagem   TEXT PRIMARY KEY,
            data_whats     TEXT,
            hora_whats     TEXT,
            nome_arquivo   TEXT,
            divida_total   REAL,
            divida_itau    REAL,
            share_itau     REAL,
            anexo_anterior TEXT,
            anexo_posterior TEXT
        );
        """
    )
    con.commit()


def inserir_registros(con: sqlite3.Connection, registros: List[Dict]) -> None:
    if not registros:
        return

    sql = """
        INSERT OR IGNORE INTO imagens (
            anexo_imagem,
            data_whats,
            hora_whats,
            nome_arquivo,
            divida_total,
            divida_itau,
            share_itau,
            anexo_anterior,
            anexo_posterior
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?);
    """
    dados = [
        (
            r["anexo_imagem"],
            r["data_whats"],
            r["hora_whats"],
            r["nome_arquivo"],
            r["divida_total"],
            r["divida_itau"],
            r["share_itau"],
            r["anexo_anterior"],
            r["anexo_posterior"],
        )
        for r in registros
    ]
    con.executemany(sql, dados)
    con.commit()


# Função para exportar XLSX + CSV - Ajuda IA
def exportar_excel_e_csv(con: sqlite3.Connection) -> None:
    hoje_str = datetime.now().strftime("%Y%m%d")
    xlsx_path = os.path.join(OUTPUT_DIR, f"imagens_origem_{hoje_str}.xlsx")
    csv_path = os.path.join(OUTPUT_DIR, f"imagens_origem_{hoje_str}.csv")

    df = pd.read_sql_query("SELECT * FROM imagens ORDER BY anexo_imagem", con)

    df.to_excel(xlsx_path, index=False)
    df.to_csv(csv_path, index=False, sep=";", decimal=",")

    logging.info("Exportação concluída: %s e %s", xlsx_path, csv_path)


# ==== Processamento principal de cada imagem ====
def processar_imagem(caminho_imagem: str) -> Optional[Dict]:
    nome_arquivo = os.path.basename(caminho_imagem)
    info_basica = parse_filename(nome_arquivo)
    if not info_basica:
        logging.info(
            "Arquivo ignorado (nome fora do padrão esperado): %s", nome_arquivo
        )
        return None

    texto_ocr = ocr_imagem(caminho_imagem)
    divida_total, divida_itau = extrair_valores_tabela(texto_ocr)

    if divida_total is None:
        logging.warning(
            "Não foi possível encontrar 'Total Geral' na imagem %s – imagem fora do padrão?",
            nome_arquivo,
        )
        # ainda assim consideramos que tentamos processar, mas não geramos registro
        return None

    share_itau: Optional[float] = None
    if divida_itau is not None and divida_total not in (None, 0):
        share_itau = divida_itau / divida_total

    registro = {
        "anexo_imagem": info_basica["anexo_imagem"],
        "data_whats": info_basica["data_whats"],
        "hora_whats": info_basica["hora_whats"],
        "nome_arquivo": info_basica["nome_arquivo"],
        "divida_total": divida_total,
        "divida_itau": divida_itau,
        "share_itau": share_itau,
        "anexo_anterior": info_basica["anexo_anterior"],
        "anexo_posterior": info_basica["anexo_posterior"],
    }

    logging.info(
        "Imagem padrão3 identificada: %s | Total=%.2f | Itaú=%s | Share=%s",
        nome_arquivo,
        divida_total,
        f"{divida_itau:.2f}" if divida_itau is not None else "—",
        f"{share_itau:.4f}" if share_itau is not None else "—",
    )

    return registro


def mover_imagens_processadas(nomes_arquivos: List[str]) -> None:
    if not nomes_arquivos:
        return

    hoje_str = datetime.now().strftime("%Y%m%d")
    destino_data = os.path.join(HISTORICO_DIR, hoje_str)
    os.makedirs(destino_data, exist_ok=True)

    for nome in nomes_arquivos:
        origem = os.path.join(INPUT_IMG_DIR, nome)
        if not os.path.exists(origem):
            continue
        destino = os.path.join(destino_data, nome)
        try:
            shutil.move(origem, destino)
        except Exception as exc:
            logging.error("Falha ao mover %s para histórico: %s", nome, exc)


# ==== main ====
def main() -> None:
    setup_diretorios()
    setup_logging()

    logging.info("Iniciando processamento de imagens padrão 3…")

    # conecta / cria banco
    con = sqlite3.connect(DB_PATH)
    inicializar_db(con)

    registros_validos: List[Dict] = []
    imagens_avaliadas: List[str] = []
    qtd_padrao3 = 0

    # percorre todas as imagens da pasta de entrada
    for nome_arquivo in sorted(os.listdir(INPUT_IMG_DIR)):
        if not nome_arquivo.lower().endswith((".jpg", ".jpeg", ".png")):
            continue

        caminho_imagem = os.path.join(INPUT_IMG_DIR, nome_arquivo)
        imagens_avaliadas.append(nome_arquivo)

        registro = processar_imagem(caminho_imagem)
        if registro is not None:
            registros_validos.append(registro)
            qtd_padrao3 += 1

    # grava no banco (sem duplicar)
    inserir_registros(con, registros_validos)

    # exporta XLSX + CSV
    exportar_excel_e_csv(con)

    con.close()

    # move imagens para histórico
    mover_imagens_processadas(imagens_avaliadas)

    logging.info(
        "Processamento finalizado. %d imagens padrão3 identificadas e salvas em %s.",
        qtd_padrao3,
        DB_PATH,
    )


if __name__ == "__main__":
    main()
