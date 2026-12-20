# Serve como vitrine de leitura rápida: um recrutador abre o main.py e entende todo o fluxo do sistema em menos de 40 linhas.
"""Ponto de entrada da aplicação de web scraping de livros."""

import pandas as pd

from config import carregar_configuracoes, configurar_log, encerrar_log, identificar_ambiente, registrar_log
from io_browser import iniciar_sessao_navegador, ler_lista_livros
from pipeline import processar_planilha_livros


def main():
    """Coordena todo o fluxo de raspagem de dados."""
    agora = pd.Timestamp.now()
    data_hoje = agora.normalize()
    data_hoje_str_amd = data_hoje.strftime("%Y-%m-%d")
    rotulos_kindle = frozenset({"ebook kindle", "kindleunlimited", "ebook", "kindle"})

    print(f"{agora.strftime('%H:%M:%S')} - Identificação do ambiente de execução")
    ambiente = identificar_ambiente()
    if ambiente is None:
        print(f"{agora.strftime('%H:%M:%S')} - Ambiente de execução não identificado")
        return
    eh_notebook, caminho_raiz = ambiente

    if not configurar_log(caminho_raiz, data_hoje_str_amd):
        return

    config = carregar_configuracoes(eh_notebook, caminho_raiz)
    exibir_prints = config["outputs"]["exibir_prints_acompanhamento"]

    registrar_log("Configuração do log", "INFO", exibir_prints)
    registrar_log("Início geral da execução", "INFO", exibir_prints)

    try:
        registrar_log("Leitura da lista de livros", "INFO", exibir_prints)
        livros = ler_lista_livros(caminho_raiz)
        if not isinstance(livros, pd.DataFrame):
            return

        livros["nome"] = livros["nome"].astype(str).str.strip()
        livros["autor"] = livros["autor"].astype(str).str.strip()

        with iniciar_sessao_navegador(eh_notebook) as executar_na_pagina:
            processar_planilha_livros(caminho_raiz, livros, executar_na_pagina, config, rotulos_kindle)

    finally:
        registrar_log("Finalização da execução", "INFO", exibir_prints)
        encerrar_log()


if __name__ == "__main__":
    main()
