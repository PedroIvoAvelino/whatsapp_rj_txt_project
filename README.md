# WhatsApp RJ Automation — Fluxo TXT + Diretórios Locais (V1)

# Rode os scripts em `scripts/` na ordem indicada.

# Executar os comandos no terminal do vscode:

1. cd
2. ls -l
3. cd Downloads/whatsapp_rj_txt_project
4. python3 -m venv env && source env/bin/activate
5. pip install -r requirements.txt
6. pip install tqdm
7. brew install poppler
8. cd scripts
9. python3 configuracoes.py
10. python3 mensagens_padrao1.py
11. python3 capturar_pdfs_padrao2.py
12. python3 estruturar_pdfs_padrao2.py
13. python3 imagens_padrao3.py

# Para Atualizar o git depois de commitado pelo menos uma vez
1. git status # (opcional, só pra ver o que mudou)
2. git add .
3. git commit -m "Mensagem da mudança"
4. git push
