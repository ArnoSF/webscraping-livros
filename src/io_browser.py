# Separa a camada de entrada/saída e o gerenciamento de ciclo de vida do Chromium (com bloqueio de rede) da regra de negócio.
"""Leitura da planilha de entrada e gerenciamento da sessão do Playwright."""

from collections.abc import Callable, Generator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pandas as pd
from playwright.sync_api import Page, sync_playwright

from config import registrar_log
from models import ExecutorPagina


def ler_lista_livros(caminho_raiz: Path) -> pd.DataFrame | None:
    """Lê a lista de livros de um arquivo Excel.

    Args:
        caminho_raiz (Path): Caminho do diretório raiz do projeto.

    Returns:
        pd.DataFrame | None: DataFrame contendo a lista de livros ou None em caso de erro.
    """
    caminho_arquivo = caminho_raiz / "data" / "raw"
    try:
        if not caminho_arquivo.is_dir():
            registrar_log(f'Diretório de dados originais "{caminho_arquivo}" não encontrado!', "CRITICAL")
            return None
        caminho_arquivo = caminho_arquivo / "Lista de Livros.xlsx"
        if not caminho_arquivo.is_file():
            registrar_log(f'Arquivo com a lista de livros "{caminho_arquivo}" não encontrado!', "CRITICAL")
            return None
        return pd.read_excel(caminho_arquivo)
    except Exception as erro:
        registrar_log(f'Erro ao ler o arquivo "{caminho_arquivo}": {erro}!', "CRITICAL")
        return None


@contextmanager
def iniciar_sessao_navegador(eh_notebook: bool) -> Generator[ExecutorPagina]:
    """Gerencia uma sessão única do Chromium compatível com Jupyter Notebook e scripts .py.

    Args:
        eh_notebook (bool): Indica se a execução ocorre em ambiente Jupyter Notebook.

    Yields:
        Generator[ExecutorPagina]: Função mediadora que executa uma tarefa na aba e thread ativas do navegador.
    """
    def configurar_bloqueio_recursos(aba: Page):
        """Configura um interceptador de rede no Playwright para bloquear arquivos pesados e visuais durante o carregamento das páginas.

        Args:
            aba (Page): A aba do navegador onde o interceptador será configurado.
        """
        aba.route("**/*", lambda route: route.abort() if route.request.resource_type in ("image", "stylesheet", "font", "media") else route.continue_())

    if eh_notebook:
        executor = ThreadPoolExecutor(max_workers=1)
        pw = executor.submit(sync_playwright().start).result()
        navegador = executor.submit(pw.chromium.launch).result()
        aba = executor.submit(navegador.new_page).result()
        executor.submit(configurar_bloqueio_recursos, aba).result()
        try:
            def executar_na_pagina(tarefa: Callable[[Page], Any]) -> Any:
                """Executa uma tarefa na aba ativa do Chromium dentro da thread dedicada do navegador.

                Args:
                    tarefa (Callable[[Page], Any]): Função que recebe a instância 'Page' e executa a raspagem.

                Returns:
                    Any: Resultado retornado pela execução de 'tarefa'.
                """
                return executor.submit(tarefa, aba).result()

            yield executar_na_pagina
        finally:
            executor.submit(navegador.close).result()
            executor.submit(pw.stop).result()
            executor.shutdown(wait=True)
    else:
        with sync_playwright() as pw:
            navegador = pw.chromium.launch()
            aba = navegador.new_page()
            configurar_bloqueio_recursos(aba)
            try:
                def executar_na_pagina(tarefa: Callable[[Page], Any]) -> Any:
                    return tarefa(aba)

                yield executar_na_pagina
            finally:
                navegador.close()
