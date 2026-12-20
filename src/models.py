# Centraliza os contratos de dados e evita importações circulares entre config.py, pipeline.py e os scrapers.
"""Estruturas de dados, apelidos de tipo e parsers auxiliares."""

from collections.abc import Callable
from html.parser import HTMLParser
from typing import Any, TypedDict

from playwright.sync_api import Page

__all__ = [
    "TarefaPagina",
    "ExecutorPagina",
    "ConfigOutputs",
    "ConfigMedias",
    "ConfigFormats",
    "ConfigTargets",
    "Configuracoes",
    "_ParserBooksToScrape",
]

type TarefaPagina = Callable[[Page], Any]
type ExecutorPagina = Callable[[TarefaPagina], Any]


class ConfigOutputs(TypedDict):
    exibir_prints_acompanhamento: bool


class ConfigMedias(TypedDict):
    digital_ok: bool
    impressa_ok: bool


class ConfigFormats(TypedDict):
    txt_ok: bool
    pdf_ok: bool
    epub_ok: bool
    kindle: bool
    prioridade: list[str]


class ConfigTargets(TypedDict):
    gutenberg_ok: bool
    internet_archive_ok: bool
    gitenberg_ok: bool
    books_to_scrape_ok: bool
    amazon_ok: bool


class Configuracoes(TypedDict):
    outputs: ConfigOutputs
    medias: ConfigMedias
    formats: ConfigFormats
    targets: ConfigTargets


class _ParserBooksToScrape(HTMLParser):
    """Parser HTML leve para extrair livros e o link de paginação da vitrine Books to Scrape."""

    def __init__(self):
        """Inicializa o estado interno e as coleções de extração do parser."""
        super().__init__()
        self.itens: list[dict[str, str]] = []
        self.url_proxima: str | None = None
        self._no_card = False
        self._no_h3 = False
        self._no_preco = False
        self._no_next = False
        self._atual: dict[str, str] = {}

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]):
        """Processa tags HTML de abertura para capturar títulos, links, preços e paginação.

        Args:
            tag (str): Nome da tag HTML encontrada em minúsculas.
            attrs (list[tuple[str, str | None]]): Lista de pares (atributo, valor) da tag.
        """
        mapa = dict(attrs)
        classes = (mapa.get("class") or "").split()
        if tag == "article" and "product_pod" in classes:
            self._no_card = True
            self._atual = {"titulo": "", "href": "", "preco": ""}
        elif self._no_card and tag == "h3":
            self._no_h3 = True
        elif self._no_h3 and tag == "a":
            self._atual["titulo"] = (mapa.get("title") or "").strip()
            self._atual["href"] = mapa.get("href") or ""
        elif self._no_card and tag == "p" and "price_color" in classes:
            self._no_preco = True
        elif tag == "li" and "next" in classes:
            self._no_next = True
        elif self._no_next and tag == "a":
            self.url_proxima = mapa.get("href")

    def handle_data(self, data: str):
        """Acumula o texto interno da tag de preço quando o parser está dentro de 'price_color'.

        Args:
            data (str): Texto encontrado entre as tags HTML.
        """
        if self._no_preco:
            self._atual["preco"] += data

    def handle_endtag(self, tag: str):
        """Atualiza as bandeiras de contexto ao fechar tags e finaliza o registro do bloco atual.

        Args:
            tag (str): Nome da tag HTML de fechamento em minúsculas.
        """
        if tag == "h3":
            self._no_h3 = False
        elif tag == "p" and self._no_preco:
            self._no_preco = False
        elif tag == "li" and self._no_next:
            self._no_next = False
        elif tag == "article" and self._no_card:
            self.itens.append(self._atual)
            self._no_card = False
