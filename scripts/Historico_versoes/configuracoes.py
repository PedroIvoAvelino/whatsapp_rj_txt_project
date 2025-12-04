# -*- coding: utf-8 -*-
import os
from datetime import datetime

# ==== Diretórios base ====
BASE_DIR = os.path.abspath(os.path.dirname(__file__))  # pasta /scripts
PROJETO_DIR = os.path.abspath(os.path.join(BASE_DIR, os.pardir))
INPUT_DIR = os.path.join(PROJETO_DIR, "input")  # coloque aqui _chat.txt, PDFs e imagens
DIRETORIO_PDFS = os.path.join(INPUT_DIR, "pdfs")
DIRETORIO_IMAGENS = os.path.join(INPUT_DIR, "imagens")

# ==== Arquivos de entrada ====
WHATS_TEXTO = os.path.join(INPUT_DIR, "_chat.txt")  # export do WhatsApp

# ==== Saídas & bancos de dados ====
OUTPUT_DIR = os.path.join(PROJETO_DIR, "output_mensagens")
os.makedirs(OUTPUT_DIR, exist_ok=True)

# Mensagens Padrão 1
DB_MENSAGENS = os.path.join(OUTPUT_DIR, "mensagens.db")
TBL_PADRAO1_RAW = "mensagens_padrao1_raw"
TBL_PADRAO1 = "mensagens_padrao1"

# PDFs Padrão 2
PDF_OUTPUT_DIR = os.path.join(OUTPUT_DIR, "pdfs")
os.makedirs(PDF_OUTPUT_DIR, exist_ok=True)
DB_PDFS_ORIGEM = os.path.join(PDF_OUTPUT_DIR, "pdfs_origem.db")
TBL_PDFS_ORIGEM = "pdfs_origem"
TBL_PDFS_STRUCT = "pdfs_struct"

# Imagens Padrão 3 (credor)
IMG_OUTPUT_DIR = os.path.join(OUTPUT_DIR, "imagens_credores")
os.makedirs(IMG_OUTPUT_DIR, exist_ok=True)
DB_PADRAO3_ORIGEM = os.path.join(IMG_OUTPUT_DIR, "padrao3.db")
DB_CREDORES = os.path.join(IMG_OUTPUT_DIR, "credores.db")
TBL_IMG_ORIGEM = "imagens_origem"
TBL_CREDORES = "credores"

# Ex.: [28/07/2025, 09:39:06] ~ Jaison: *GRUPO A* ...
RE_MSG = r"^\[(\d{2}/\d{2}/\d{4}),\s+(\d{2}:\d{2}:\d{2})\]\s+(.*?):\s+(.*)$"
# Mensagens do tipo "anexado: nome.ext" (pode vir com caractere invisível antes)
RE_ANEXO = r"anexado:\s*([^\>]+?\.(?:pdf|jpg|jpeg|png))\>"

# Padrões de conteúdo Padrão 1 (flexível)
KEYS_PADRAO1 = [
    "ajuizou pedido de recuperação judicial",
    "pedido de recuperação judicial",
    "passivo de R$",
    "juiz deferiu",
    "administrador",
]

# Heurística para mapear anexos ao texto anterior (minutos)
ANEXO_JANELA_MINUTOS = 10

# Compatibilidade histórica
GRUPO_ALVO = "2.Notícias, RJ’s e informações de Mercado. (Jaison - Multiplike)"


def agora_str():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


# Novo: tabela FINAL do Padrão 1 (sem admin/anexos)
TBL_PADRAO1_FINAL = "mensagens_padrao1"  # usamos este nome p/ manter compatibilidade

# Novo: tabela de LINKS (anexos vinculados)
TBL_PADRAO1_LINKS = "mensagens_padrao1_links"

# Regex de parsing do WhatsApp (se já existir, ignore; se não, deixe aqui)
RE_MSG = r"^\[(\d{2}/\d{2}/\d{4}),\s+(\d{2}:\d{2}:\d{2})\]\s+(.*?):\s+(.*)$"
RE_ANEXO = r"anexado:\s*([^\>]+?\.(?:pdf|jpg|jpeg|png))\>"

# Janela para grudar anexos na última mensagem do mesmo autor
ANEXO_JANELA_MINUTOS = 10



