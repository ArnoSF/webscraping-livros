# Isola a lógica de preços, conversão cambial (PTAX) e seletores CSS da Amazon, que são os pontos mais sujeitos a manutenção.
"""Raspagem e consulta em fontes pagas (Books to Scrape e Amazon Brasil) e cotação de câmbio."""

from operator import itemgetter
import re
from typing import Any
from urllib.parse import quote_plus, urljoin

import pandas as pd
from playwright.sync_api import Page

from config import registrar_log
from models import ExecutorPagina, _ParserBooksToScrape
from text_utils import validar_titulo


def obter_cotacao_gbp_brl(aba: Page, exibir_prints: bool) -> float | None:
    """Consulta a cotação oficial mais recente de 1 Libra Esterlina (£) em Reais (R$) via Playwright.

    Args:
        aba (Page): Aba ativa do Playwright.
        exibir_prints (bool): Indica se as mensagens de acompanhamento devem ser exibidas no console.

    Returns:
        float | None: Cotação da libra esterlina em reais ou None em caso de falha na consulta.
    """
    hoje = pd.Timestamp.now()
    data_fim = hoje.strftime("%m-%d-%Y")
    data_ini = (hoje - pd.Timedelta(days=7)).strftime("%m-%d-%Y")

    dominio = "https://" + "olinda." + "bcb.gov.br"
    caminho = "/olinda/servico/PTAX/versao/v1/odata/CotacaoMoedaPeriodo(moeda=@moeda,dataInicial=@dataInicial,dataFinalCotacao=@dataFinalCotacao)"
    params = f"?@moeda='GBP'&@dataInicial='{data_ini}'&@dataFinalCotacao='{data_fim}'&$top=1&$orderby=dataHoraCotacao%20desc&$format=json"
    url = f"{dominio}{caminho}{params}"

    try:
        resposta = aba.request.get(url, timeout=8000)
        dados = resposta.json()
        cotacao = float(dados["value"][0]["cotacaoVenda"])
        registrar_log(f"Cotação GBP/BRL obtida (BCB): R$ {cotacao:.2f}", "INFO", exibir_prints)
        return cotacao
    except Exception as erro:
        registrar_log(f"Falha ao obter cotação online ({erro})", "CRITICAL", exibir_prints)
        return None


def obter_catalogo_books_to_scrape(exibir_prints: bool, _executor: ExecutorPagina) -> tuple[dict[str, Any], ...]:
    """Varre o catálogo da Books to Scrape uma única vez via Playwright.

    Executa a coleta paginada dentro da thread e aba ativas do navegador por meio de '_executor', percorrendo todas as páginas da vitrine com '_ParserBooksToScrape'
    e convertendo os preços em libras esterlinas (£) para valores numéricos.

    Args:
        exibir_prints (bool): Indica se as mensagens de acompanhamento devem ser exibidas no console.
        _executor (ExecutorPagina): Função mediadora que executa uma tarefa na aba e thread ativas do navegador.

    Returns:
        tuple[dict[str, Any], ...]: Tupla de dicionários contendo 'titulo', 'link' e 'preco' (float).
    """
    def _tarefa_raspagem(aba: Page) -> list[dict[str, Any]]:
        """Percorre todas as páginas da Books to Scrape e extrai título, link e preço dos livros.

        Args:
            aba (Page): Aba ativa do Playwright.

        Returns:
            list[dict[str, Any]]: Lista de dicionários contendo 'titulo', 'link' e 'preco' (float).
        """
        catalogo: list[dict[str, Any]] = []
        url_atual: str | None = "https://books.toscrape.com"

        while url_atual:
            resposta = aba.request.get(url_atual, timeout=8000)
            if not resposta.ok:
                break

            parser = _ParserBooksToScrape()
            parser.feed(resposta.text())

            for item in parser.itens:
                preco = float(item["preco"].replace("£", "").replace("Â", "").strip())
                catalogo.append({"titulo": item["titulo"], "link": urljoin(url_atual, item["href"]), "preco": preco})

            url_atual = urljoin(url_atual, parser.url_proxima) if parser.url_proxima else None

        registrar_log(f"Catálogo Books to Scrape mapeado ({len(catalogo)} livros).", "INFO", exibir_prints)
        return catalogo

    return tuple(_executor(_tarefa_raspagem))


def buscar_menor_preco_books_to_scrape(catalogo: tuple[dict[str, Any], ...], titulo_buscado: str) -> tuple[str | None, float | None]:
    """Busca o título no catálogo mapeado da Books to Scrape e retorna o link e o menor preço.

    Args:
        catalogo (tuple[dict[str, Any], ...]): Catálogo extraído da Books to Scrape.
        titulo_buscado (str): Título do livro a ser pesquisado.

    Returns:
        tuple[str | None, float | None]: Tupla (link, menor_preco) ou (None, None) se não encontrar.
    """
    ofertas = [item for item in catalogo if validar_titulo(titulo_encontrado=item["titulo"], titulo_buscado=titulo_buscado)]

    if not ofertas:
        return None, None

    mais_barato = min(ofertas, key=itemgetter("preco"))
    return mais_barato["link"], mais_barato["preco"]


def pesquisar_menor_preco_amazon(
    aba: Page,
    titulo_buscado: str,
    autor: str,
    aguardar: bool = False,
    formatos_aceitos: tuple[str, ...] = ("capa comum", "capa dura"),
    rotulos_kindle: frozenset[str] = frozenset({"ebook kindle", "kindleunlimited", "ebook", "kindle"}),
) -> tuple[str | None, float | None]:
    """Busca o menor preço na Amazon Brasil nos formatos habilitados em até 10 resultados.

    Reutiliza 'aba' para pesquisar na vitrine de livros, avalia até os 10 primeiros resultados compatíveis com 'validar_titulo',
    descarta preços riscados, exemplares usados e ofertas vinculadas a assinatura e inspeciona as edições disponíveis no primeiro candidato válido que retornar variantes.
    Durante a inspeção, extrai códigos ASIN, normaliza URLs para a rota padrão '/dp/', converte valores monetários em reais ('R$'),
    lê opções em botões e listas suspensas e confirma o preço final de exemplar novo diretamente na página do produto escolhido.

    Args:
        aba (Page): Aba ativa do Playwright com o bloqueio de recursos configurado.
        titulo_buscado (str): Título do livro a pesquisar.
        autor (str): Nome do autor usado na consulta e na validação.
        aguardar (bool): Quando 'True', aplica pausa curta ao final da busca.
        formatos_aceitos (tuple[str, ...]): Formatos habilitados conforme 'config.toml'.
        rotulos_kindle (frozenset[str]): Rótulos normalizados tratados como edição Kindle.

    Returns:
        tuple[str | None, float | None]: Tupla '(url_oferta, menor_preco_brl)' da oferta mais barata, ou '(None, None)' se não houver resultado válido.
    """
    dominio_amazon = "https://www.amazon.com.br"
    termos_assinatura = ("audible", "assinante", "assinatura", "grátis com", "exclusivo prime")
    seletores_novo = (
        "#newAccordionRow_0 span.a-price:not(.a-text-price) span.a-offscreen",
        "#corePriceDisplay_desktop_feature_div span.a-price:not(.a-text-price) span.a-offscreen",
        "#corePrice_feature_div span.a-price:not(.a-text-price) span.a-offscreen",
    )
    seletor_formatos_pagina = (
        "#tmmSwatches li, "
        "[id^='tmm-grid-swatch-'], "
        "a.mm-grid-aod-popover-format-entry"
    )
    formatos_ok = frozenset(" ".join(formato.casefold().split()) for formato in formatos_aceitos)
    kindle_norm = frozenset(" ".join(rotulo.casefold().split()) for rotulo in rotulos_kindle)
    aceita_kindle = bool(formatos_ok & kindle_norm)

    def _extrair_asin(url: str) -> str | None:
        """Extrai o código identificador ASIN (Amazon Standard Identification Number, código Amazon de identificador único para um produto,
           de 10 caracteres).

        Args:
            url (str): Endereço completo ou relativo da página de produto ou lista de ofertas.

        Returns:
            str | None: ASIN em letras maiúsculas, ou 'None' se o padrão não for encontrado.
        """
        m = re.search(r"/(?:dp|gp/offer-listing)/([A-Z0-9]{10})", url, re.IGNORECASE)
        return m.group(1).upper() if m else None

    def _formato_permitido(texto_norm: str) -> bool:
        """Verifica se o rótulo do formato é compatível com as mídias habilitadas.

        Descarta ofertas vinculadas a assinaturas e valida edições Kindle ou impressas conforme 'aceita_kindle' e 'formatos_ok'.

        Args:
            texto_norm (str): Texto do formato já normalizado em minúsculas e sem espaços extras.

        Returns:
            bool: True se o formato for permitido e livre de assinatura, senão False.
        """
        if any(termo in texto_norm for termo in termos_assinatura):
            return False
        eh_kindle = texto_norm in kindle_norm or any(rotulo in texto_norm for rotulo in kindle_norm)
        if eh_kindle:
            return aceita_kindle
        return any(formato in texto_norm for formato in formatos_ok)

    def _parse_preco_brl(texto: str) -> float | None:
        """Extrai e converte o primeiro valor monetário em reais (R$) encontrado no texto.

        Args:
            texto (str): Trecho de texto contendo o preço formatado no padrão brasileiro.

        Returns:
            float | None: Valor numérico positivo em reais (BRL), ou None se não houver preço válido.
        """
        m = re.search(r"r\$\s*(\d{1,3}(?:\.\d{3})*,\d{2})", texto.replace(" ", " "), re.IGNORECASE)
        if not m:
            return None
        txt_float = m.group(1).replace(".", "").replace(",", ".")
        try:
            valor_float = float(txt_float)
            return valor_float if valor_float > 0 else None
        except ValueError:
            return None

    def _normalizar_url_variante(href: str) -> str:
        """Converte o link relativo ou de ofertas de uma edição para a URL padrão '/dp/'.

        Args:
            href (str): Valor do atributo 'href' extraído do botão ou link da variante.

        Returns:
            str: URL absoluta limpa apontando para a página de detalhes do produto.
        """
        href_limpo = href.strip()
        if not href_limpo or href_limpo.startswith("javascript"):
            return aba.url.split("?")[0]
        asin = _extrair_asin(href_limpo)
        if asin and "/gp/offer-listing/" in href_limpo.casefold():
            return urljoin(dominio_amazon, f"/dp/{asin}")
        return urljoin(dominio_amazon, href_limpo.split("?")[0])

    def _extrair_formatos_pagina() -> list[tuple[str, float, bool]]:
        """Coleta as variantes de formato e preço disponíveis na página de produto atual.

        Ignora edições usadas e formatos não permitidos, sinalizando quando a oferta foi extraída de um menu expansível (lista suspensa).

        Returns:
            list[tuple[str, float, bool]]: Lista de tuplas '(url_variante, preco_brl, lista_suspensa)' para cada edição válida.
        """
        opcoes: list[tuple[str, float, bool]] = []
        for item in aba.locator(seletor_formatos_pagina).all():
            texto_norm = " ".join(item.inner_text().casefold().split())
            if not _formato_permitido(texto_norm):
                continue

            preco = _parse_preco_brl(texto_norm)
            if preco is None:
                continue

            href = (item.get_attribute("href") or "").strip()
            if not href:
                link = item.locator("a[href]").first
                if link.count() > 0:
                    href = (link.get_attribute("href") or "").strip()

            href_minuscula = href.casefold()
            if "used" in href_minuscula:
                continue

            classe_minuscula = (item.get_attribute("class") or "").casefold()
            lista_suspensa = ("/gp/offer-listing/" in href_minuscula or "mm-grid-aod-popover-format-entry" in classe_minuscula)
            opcoes.append((_normalizar_url_variante(href), preco, lista_suspensa))
        return opcoes

    def _ler_preco_novo_pagina() -> float | None:
        """Lê o menor preço de exemplar novo exibido na caixa de compra da página atual.

        Percorre os seletores configurados em 'seletores_novo', ignorando preços riscados.

        Returns:
            float | None: Preço atual em reais (BRL) do item novo, ou 'None' se não for localizado.
        """
        for seletor in seletores_novo:
            loc = aba.locator(seletor)
            if loc.count() == 0:
                continue
            valor = _parse_preco_brl(loc.first.inner_text())
            if valor is not None:
                return valor
        return None

    url_busca = urljoin(dominio_amazon, f"/s?k={quote_plus(f'{titulo_buscado} {autor}'.strip())}&i=stripbooks")

    try:
        aba.goto(url_busca, wait_until="domcontentloaded", timeout=20000)
        blocos_pesquisa = aba.locator('div[data-component-type="s-search-result"]')

        try:
            blocos_pesquisa.first.wait_for(state="attached", timeout=12000)
        except Exception:
            return None, None

        ofertas: list[tuple[str, float, bool]] = []
        candidatos_pagina: list[str] = []
        asins_candidatos: set[str] = set()

        for bloco_livro in blocos_pesquisa.all()[:10]:
            titulo_el = bloco_livro.locator("h2").first
            if titulo_el.count() == 0:
                continue

            titulo_principal = titulo_el.inner_text()
            texto_completo = bloco_livro.inner_text()

            if not validar_titulo(
                titulo_encontrado=titulo_principal,
                titulo_buscado=titulo_buscado,
                contexto_completo=texto_completo,
                autor_buscado=autor,
            ):
                continue

            for link_formato in bloco_livro.locator('a[href*="/dp/"]').all():
                href = link_formato.get_attribute("href") or ""
                url_pagina = urljoin(dominio_amazon, href.split("?")[0])
                asin = _extrair_asin(url_pagina)
                if asin and asin not in asins_candidatos and len(candidatos_pagina) < 3:
                    asins_candidatos.add(asin)
                    candidatos_pagina.append(urljoin(dominio_amazon, f"/dp/{asin}"))

                texto_link = " ".join(link_formato.inner_text().casefold().split())
                if not _formato_permitido(texto_link):
                    continue

                bloco_formato = link_formato.locator("xpath=ancestor::div[2]")
                texto_bloco = (bloco_formato.inner_text().casefold() if bloco_formato.count() > 0 else "")
                if any(termo in texto_bloco for termo in termos_assinatura):
                    continue
                precos_pagina = bloco_formato.locator("span.a-price:not(.a-text-price) span.a-offscreen").all_inner_texts()

                if not precos_pagina:
                    bloco_maior = link_formato.locator("xpath=ancestor::div[3]")
                    texto_maior = (bloco_maior.inner_text().casefold() if bloco_maior.count() > 0 else "")
                    if not any(termo in texto_maior for termo in termos_assinatura):
                        precos_pagina = bloco_maior.locator("span.a-price:not(.a-text-price) span.a-offscreen").all_inner_texts()

                precos = [valor for valor in (_parse_preco_brl(preco_texto) for preco_texto in precos_pagina) if valor is not None]
                if precos:
                    ofertas.append((url_pagina, min(precos), False))

        for url_candidato in candidatos_pagina:
            try:
                aba.goto(url_candidato, wait_until="domcontentloaded", timeout=20000)
                variantes = _extrair_formatos_pagina()
                if variantes:
                    ofertas.extend(variantes)
                    break
            except Exception:
                continue

        if not ofertas:
            return None, None

        melhor_url, melhor_preco, lista_suspensa = min(ofertas, key=itemgetter(1))
        if lista_suspensa:
            return melhor_url, melhor_preco

        try:
            if _extrair_asin(aba.url) != _extrair_asin(melhor_url):
                aba.goto(melhor_url, wait_until="domcontentloaded", timeout=20000)
            preco_dp = _ler_preco_novo_pagina()
            if preco_dp is not None:
                return melhor_url, min(melhor_preco, preco_dp)
        except Exception:
            pass

        return melhor_url, melhor_preco
    finally:
        if aguardar:
            aba.wait_for_timeout(1500)
