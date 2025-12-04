import os
from pathlib import Path
import re
import sqlite3
import logging
import unicodedata
from datetime import datetime
import pandas as pd


# =====================================================================
# CONFIGURAÇÕES DE DIRETÓRIOS E ARQUIVOS
# =====================================================================

# identificação do usuário (RACF)
racf = "SUA RACF"

# nome da pasta do projeto
folder = "whatsapp_rj_txt_project"

# Ajuste para Windows
CAMINHO_PROJETO = Path("C:\\Users\\{racf}\\Donwloads\\{}".format(folder, racf=racf)).resolve()

# Ajuste para MAC/Linux
# CAMINHO_PROJETO = "/Users/macbookpro/Downloads/whatsapp_rj_txt_project"
