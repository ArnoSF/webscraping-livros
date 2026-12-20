# Isola toda a infraestrutura (CLI com argparse, fallback de TOML e sistema de auditoria em arquivo).
"""Identificação de ambiente, carregamento de configurações e gestão de logs."""

from collections.abc import Sequence
import logging
from pathlib import Path
import sys
import tomllib
from typing import Any

import pandas as pd

from models import Configuracoes


def identificar_ambiente() -> tuple[bool, Path] | None:
    """Identifica o ambiente de execução e mapeia o caminho raiz do projeto.

    Returns:
        tuple[bool, Path] | None: Sinalizador de ambiente Jupyter Notebook (bool) e caminho raiz do projeto (Path). Havendo erro, retorna None.
    """
    try:
        eh_notebook = "ipykernel" in sys.modules
        caminho_raiz = Path.cwd().parent if eh_notebook else Path(__file__).resolve().parent.parent
        return eh_notebook, caminho_raiz
    except Exception as erro:
        print(f"{pd.Timestamp.now().strftime('%H:%M:%S')} - Erro na identificação do ambiente: {erro}!")
        return None


def configurar_log(caminho_raiz: Path, data_hoje_str_amd: str) -> bool:
    """Configura o arquivo de registro de logs da execução diária.

    Args:
        caminho_raiz (Path): Caminho raiz do projeto.
        data_hoje_str_amd (str): Data atual no formato aaaa-mm-dd.

    Returns:
        bool: True se configurado com sucesso, False em caso de erro.
    """
    try:
        caminho_logs = caminho_raiz / "logs"
        caminho_logs.mkdir(exist_ok=True)
        logging.basicConfig(
            filename=caminho_logs / f"{data_hoje_str_amd}-log.txt",
            level=logging.INFO,
            format="%(asctime)s - %(levelname)s - %(message)s",
            encoding="utf-8",
        )
        return True
    except Exception as erro:
        print(f"{pd.Timestamp.now().strftime('%H:%M:%S')} - Erro na configuração do log: {erro}!")
        return False


def registrar_log(mensagem: str, tipo: str = "INFO", exibir_prints: bool = True) -> bool:
    """Registra um evento no arquivo de log e, opcionalmente, o exibe no console.

    Args:
        mensagem (str): Descrição do evento a ser registrado.
        tipo (str): Nível do log ('INFO', 'DEBUG', 'WARNING', 'ERROR' ou 'CRITICAL').
        exibir_prints (bool): Indica se a mensagem deve ser impressa na tela.

    Returns:
        bool: True se registrado com sucesso, False em caso de erro.
    """
    try:
        horario = pd.Timestamp.now().strftime("%H:%M:%S")
        if tipo == "CRITICAL" or exibir_prints:
            print(f"{horario} - {mensagem}")

        funcao_log = getattr(logging, tipo.lower(), logging.info)
        funcao_log(mensagem)
        return True
    except Exception as erro:
        print(f"{pd.Timestamp.now().strftime('%H:%M:%S')} - Erro no registro de log: {erro}!")
        return False


def encerrar_log():
    """Fecha e remove todos os manipuladores de arquivo do sistema de logs."""
    logger = logging.getLogger()
    for handler in logger.handlers[:]:
        handler.close()
        logger.removeHandler(handler)


def carregar_configuracoes(eh_notebook: bool, caminho_raiz: Path) -> Configuracoes:
    """Carrega as configurações do arquivo config.toml e aplica flags de terminal, se houver.

    Internamente, normaliza a lista de prioridade de formatos digitais (convertendo sinônimos como 'KINDLE' para 'MOBI', removendo duplicatas e completando os formatos
    restantes na ordem padrão 'PDF > EPUB > MOBI > TXT') e aplica fallback automático para os valores padrão sempre que alguma seção estiver vazia ou incompatível.

    Args:
        eh_notebook (bool): Indicador de execução em ambiente Jupyter Notebook.
        caminho_raiz (Path): Caminho raiz do projeto.

    Returns:
        Configuracoes: Dicionário estruturado contendo 'outputs', 'medias', 'formats' e 'targets'.
            Em caso de erro na leitura do arquivo, retorna os valores padrão.
    """
    def _normalizar_prioridade_formatos(config_arq: Any) -> list[str]:
        """Normaliza a lista de prioridade de formatos digitais e completa com os padrões ausentes.

        Converte sinônimos como 'KINDLE' para 'MOBI', elimina duplicatas mantendo a ordem informada e anexa os formatos restantes de ('PDF', 'EPUB', 'MOBI', 'TXT').

        Args:
            config_arq (Any): Valor bruto lido da configuração ou da linha de comando
            (pode ser 'str' separada por vírgula, sequência de strings ou None).

        Returns:
            list[str]: Lista ordenada e completa com as chaves padronizadas de formato.
        """
        prioridade_padrao = ("PDF", "EPUB", "MOBI", "TXT")
        aliases_formato = {"PDF": "PDF", "EPUB": "EPUB", "MOBI": "MOBI", "KINDLE": "MOBI", "TXT": "TXT"}

        if isinstance(config_arq, str):
            itens = [parte.strip() for parte in config_arq.split(",")]
        elif isinstance(config_arq, Sequence) and not isinstance(config_arq, (bytes, bytearray)):
            itens = [str(parte).strip() for parte in config_arq]
        else:
            itens = []

        resultado: list[str] = []
        for item in itens:
            padrao = aliases_formato.get(item.upper())
            if padrao and padrao not in resultado:
                resultado.append(padrao)

        for padrao in prioridade_padrao:
            if padrao not in resultado:
                resultado.append(padrao)

        return resultado
    
    config_padrao: Configuracoes = {
        "outputs": {"exibir_prints_acompanhamento": True},
        "medias": {"digital_ok": True, "impressa_ok": True},
        "formats": {
            "txt_ok": True,
            "pdf_ok": True,
            "epub_ok": True,
            "kindle": False,
            "prioridade": _normalizar_prioridade_formatos(None),
        },
        "targets": {
            "gutenberg_ok": True,
            "internet_archive_ok": True,
            "gitenberg_ok": True,
            "books_to_scrape_ok": True,
            "amazon_ok": True,
        },

    }

    try:
        with open(caminho_raiz / "config.toml", "rb") as arquivo_config:
            config_arq = tomllib.load(arquivo_config)
        config: Configuracoes = {
            "outputs": {"exibir_prints_acompanhamento": bool(config_arq.get("outputs", {}).get("exibir_prints_acompanhamento",  config_padrao["outputs"]["exibir_prints_acompanhamento"]))},
            "medias": {
                "digital_ok": bool(config_arq.get("medias", {}).get("digital_ok", config_padrao["medias"]["digital_ok"])),
                "impressa_ok": bool(config_arq.get("medias", {}).get("impressa_ok", config_padrao["medias"]["impressa_ok"])),
            },
            "formats": {
                "txt_ok": bool(config_arq.get("formats", {}).get("txt_ok", config_padrao["formats"]["txt_ok"])),
                "pdf_ok": bool(config_arq.get("formats", {}).get("pdf_ok", config_padrao["formats"]["pdf_ok"])),
                "epub_ok": bool(config_arq.get("formats", {}).get("epub_ok", config_padrao["formats"]["epub_ok"])),
                "kindle": bool(config_arq.get("formats", {}).get("kindle", config_padrao["formats"]["kindle"])),
                "prioridade": _normalizar_prioridade_formatos(config_arq.get("formats", {}).get("prioridade")),
            },
            "targets": {
                "gutenberg_ok": bool(config_arq.get("targets", {}).get("gutenberg_ok", config_padrao["targets"]["gutenberg_ok"])),
                "internet_archive_ok": bool(config_arq.get("targets", {}).get("internet_archive_ok", config_padrao["targets"]["internet_archive_ok"])),
                "gitenberg_ok": bool(config_arq.get("targets", {}).get("gitenberg_ok", config_padrao["targets"]["gitenberg_ok"])),
                "books_to_scrape_ok": bool(config_arq.get("targets", {}).get("books_to_scrape_ok", config_padrao["targets"]["books_to_scrape_ok"])),
                "amazon_ok": bool(config_arq.get("targets", {}).get("amazon_ok", config_padrao["targets"]["amazon_ok"])),
            },
        }
    except Exception as erro:
        config = {
            "outputs": dict(config_padrao["outputs"]),
            "medias": dict(config_padrao["medias"]),
            "formats": {
                "txt_ok": config_padrao["formats"]["txt_ok"],
                "pdf_ok": config_padrao["formats"]["pdf_ok"],
                "epub_ok": config_padrao["formats"]["epub_ok"],
                "kindle": config_padrao["formats"]["kindle"],
                "prioridade": list(config_padrao["formats"]["prioridade"]),
            },
            "targets": dict(config_padrao["targets"]),  # type: ignore[typeddict-item]
        }
        registrar_log(f"Erro no carregamento do config.toml ({erro}); a execução ocorrerá com os valores padrão.", "WARNING", exibir_prints=True)

    if not eh_notebook:
        import argparse

        parser = argparse.ArgumentParser(description="Web Scraping de Livros")
        parser.add_argument(
            "-s",
            "--silencioso",
            dest="exibir_prints_acompanhamento",
            action="store_true",
            help="Inverte a configuração de exibição de prints de acompanhamento",
        )
        parser.add_argument("-d", "--digital-ok", action="store_true", help="Inverte a configuração de mídia digital")
        parser.add_argument("-i", "--impressa-ok", action="store_true", help="Inverte a configuração de mídia impressa")
        parser.add_argument("-t", "--txt-ok", action="store_true", help="Inverte a configuração de formato TXT")
        parser.add_argument("-p", "--pdf-ok", action="store_true", help="Inverte a configuração de formato PDF")
        parser.add_argument("-e", "--epub-ok", action="store_true", help="Inverte a configuração de formato EPUB")
        parser.add_argument("-k", "--kindle", action="store_true", help="Inverte a configuração de eBook Kindle")
        parser.add_argument(
            "-r",
            "--prioridade-formatos",
            default=None,
            help="Ordem de prioridade dos formatos digitais separada por vírgula (ex.: PDF,EPUB,MOBI,TXT)",
        )
        parser.add_argument("-u", "--gutenberg-ok", action="store_true", help="Inverte a configuração do Projeto Gutenberg")
        parser.add_argument("-a", "--internet-archive-ok", action="store_true", help="Inverte a configuração do Internet Archive")
        parser.add_argument("-g", "--gitenberg-ok", action="store_true", help="Inverte a configuração do GITenberg")
        parser.add_argument("-b", "--books-to-scrape-ok", action="store_true", help="Inverte a configuração do Books to Scrape")
        parser.add_argument("-z", "--amazon-ok", action="store_true", help="Inverte a configuração da Amazon Brasil")
        args = parser.parse_args()

        if args.exibir_prints_acompanhamento:
            config["outputs"]["exibir_prints_acompanhamento"] = not config["outputs"]["exibir_prints_acompanhamento"]

        if args.digital_ok:
            config["medias"]["digital_ok"] = not config["medias"]["digital_ok"]
        if args.impressa_ok:
            config["medias"]["impressa_ok"] = not config["medias"]["impressa_ok"]

        if args.txt_ok:
            config["formats"]["txt_ok"] = not config["formats"]["txt_ok"]
        if args.pdf_ok:
            config["formats"]["pdf_ok"] = not config["formats"]["pdf_ok"]
        if args.epub_ok:
            config["formats"]["epub_ok"] = not config["formats"]["epub_ok"]
        if args.kindle:
            config["formats"]["kindle"] = not config["formats"]["kindle"]
        if args.prioridade_formatos is not None:
            config["formats"]["prioridade"] = _normalizar_prioridade_formatos(args.prioridade_formatos)

        if args.gutenberg_ok:
            config["targets"]["gutenberg_ok"] = not config["targets"]["gutenberg_ok"]
        if args.internet_archive_ok:
            config["targets"]["internet_archive_ok"] = not config["targets"]["internet_archive_ok"]
        if args.gitenberg_ok:
            config["targets"]["gitenberg_ok"] = not config["targets"]["gitenberg_ok"]
        if args.books_to_scrape_ok:
            config["targets"]["books_to_scrape_ok"] = not config["targets"]["books_to_scrape_ok"]
        if args.amazon_ok:
            config["targets"]["amazon_ok"] = not config["targets"]["amazon_ok"]

    if not any(config["medias"].values()):
        config["medias"] = config_padrao["medias"].copy()
        registrar_log("Nenhuma mídia (digital ou impressa) foi habilitada; a execução ocorrerá com os valores padrão para a seção medias!", "WARNING", exibir_prints=True)

    formatos_ativos = (
        config["formats"]["txt_ok"],
        config["formats"]["pdf_ok"],
        config["formats"]["epub_ok"],
        config["formats"]["kindle"],
    )
    if not any(formatos_ativos):
        config["formats"] = {
            "txt_ok": config_padrao["formats"]["txt_ok"],
            "pdf_ok": config_padrao["formats"]["pdf_ok"],
            "epub_ok": config_padrao["formats"]["epub_ok"],
            "kindle": config_padrao["formats"]["kindle"],
            "prioridade": list(config["formats"]["prioridade"]),
        }
        registrar_log("Nenhum formato digital (TXT, PDF, EPUB ou Kindle) foi habilitado; a execução ocorrerá com os valores padrão para a seção formats!", "WARNING", exibir_prints=True)

    if not any(config["targets"].values()):
        config["targets"] = config_padrao["targets"].copy()
        registrar_log("Nenhum site de busca foi habilitado; a execução ocorrerá com os valores padrão para a seção targets!", "WARNING", exibir_prints=True)

    if not any(definir_fontes_de_busca(config).values()):
        config["targets"] = config_padrao["targets"].copy()
        registrar_log("Os sites habilitados são incompatíveis com as mídias e formatos selecionados; a execução ocorrerá com os valores padrão para a seção targets!", "WARNING", exibir_prints=True)

    return config


def definir_fontes_de_busca(config: Configuracoes) -> dict[str, bool]:
    """Determina quais fontes de busca são compatíveis com as configurações ativas.

    Cruza as seções 'medias', 'formats' e 'targets' para evitar divergência entre a validação das configurações e o fluxo de execução.

    Args:
        config (Configuracoes): Configurações carregadas e validadas da execução.

    Returns:
        dict[str, bool]: Mapa indicando se cada site está habilitado para pesquisa ('gutenberg', 'internet_archive', 'gitenberg', 'books_to_scrape' e 'amazon').
    """
    medias = config["medias"]
    formats = config["formats"]
    targets = config["targets"]

    return {
        "gutenberg": (targets["gutenberg_ok"] and medias["digital_ok"] and (formats["pdf_ok"] or formats["epub_ok"] or formats["txt_ok"] or formats["kindle"])),
        "internet_archive": (targets["internet_archive_ok"] and medias["digital_ok"] and (formats["pdf_ok"] or formats["epub_ok"])),
        "gitenberg": (targets["gitenberg_ok"] and medias["digital_ok"] and (formats["pdf_ok"] or formats["epub_ok"] or formats["txt_ok"] or formats["kindle"])),
        "books_to_scrape": (targets["books_to_scrape_ok"] and medias["impressa_ok"]),
        "amazon": (targets["amazon_ok"] and (medias["impressa_ok"] or (medias["digital_ok"] and formats["kindle"]))),
    }
