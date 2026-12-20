# Mostra a arquitetura em cascata (gratuito -> pago e desempate por prioridade) de forma limpa, sem poluição de detalhes de HTML ou HTTP.
"""Orquestração dos níveis de busca em cascata e exportação da planilha atualizada."""

from functools import partial
from operator import itemgetter
from pathlib import Path
from typing import Any

import pandas as pd

from config import definir_fontes_de_busca, registrar_log
from models import Configuracoes, ExecutorPagina
from scrapers_free import (
    carregar_catalogo_gutenberg,
    obter_github_token,
    pesquisar_livro_gitenberg,
    pesquisar_livro_gutenberg,
    pesquisar_livro_internet_archive,
)
from scrapers_paid import (
    buscar_menor_preco_books_to_scrape,
    obter_catalogo_books_to_scrape,
    obter_cotacao_gbp_brl,
    pesquisar_menor_preco_amazon,
)
from text_utils import normalizar_texto


def processar_planilha_livros(caminho_raiz: Path, livros: pd.DataFrame, executar_na_pagina: ExecutorPagina, config: Configuracoes, rotulos_kindle: frozenset[str]):
    """Pesquisa livros nos sites habilitados em config e salva a planilha atualizada.

    Executa a cascata em níveis dinâmicos: primeiro percorre as fontes gratuitas ativas (Project Gutenberg, Internet Archive e GITenberg), comparando cada oferta
    com o ranking de prioridade configurado e encerrando antecipadamente apenas os itens que atingirem o formato #1 ativo; em seguida, consolida os demais gratuitos
    encontrados e pesquisa apenas os livros ainda pendentes nas fontes pagas ativas (Books to Scrape e Amazon Brasil), selecionando o menor preço em reais (BRL)
    antes de exportar para `data/processed/Lista_de_Livros_Atualizada.xlsx`.

    Args:
        caminho_raiz (Path): Caminho raiz do projeto.
        livros (pd.DataFrame): Tabela contendo os nomes e autores dos livros.
        executar_na_pagina (ExecutorPagina): Função mediadora que executa uma tarefa na thread e aba ativas do navegador.
        config (Configuracoes): Configurações validadas da execução.
        rotulos_kindle (frozenset[str]): Rótulos normalizados tratados como equivalentes a 'ebook kindle'.
    """
    exibir_prints = config["outputs"]["exibir_prints_acompanhamento"]
    medias = config["medias"]
    formats = config["formats"]
    sites = definir_fontes_de_busca(config)

    livros["link"] = "Não encontrado"
    livros["preco"] = float("nan")

    pendentes: dict[Any, tuple[str, str]] = {idx: (str(titulo_buscado), str(autor)) for idx, (titulo_buscado, autor) in zip(livros.index, zip(livros["nome"], livros["autor"]))}

    nivel_atual = 0

    formatos_aceitos: dict[str, bool] = {"PDF": formats["pdf_ok"], "EPUB": formats["epub_ok"], "MOBI": formats["kindle"], "TXT": formats["txt_ok"]}
    prioridade_digital = tuple(formato for formato in formats["prioridade"] if formatos_aceitos.get(formato, False))
    if prioridade_digital and (sites["gutenberg"] or sites["internet_archive"] or sites["gitenberg"]):
        registrar_log(f"Prioridade de formatos digitais: {' > '.join(prioridade_digital)}", "INFO", exibir_prints)

    rank_formato = {formato: pos for pos, formato in enumerate(prioridade_digital)}
    melhor_gratuito: dict[Any, tuple[str, int]] = {}

    def _registrar_gratuito(idx: Any, url: str, formato: str | None):
        """Atualiza a melhor oferta gratuita encontrada para um livro e o remove dos pendentes se atingir o formato #1.

        Compara o rank do formato encontrado com o melhor já registrado para 'idx';
        caso seja o formato de maior prioridade (rank 0), grava imediatamente no DataFrame e encerra a busca para esse livro.

        Args:
            idx (Any): Índice da linha correspondente ao livro no DataFrame 'livros'.
            url (str): Link encontrado para o livro ou 'Não encontrado'.
            formato (str | None): Chave padrão do formato encontrado, ou None se não houver.
        """
        if url == "Não encontrado" or formato not in rank_formato:
            return
        rank = rank_formato[formato]
        atual = melhor_gratuito.get(idx)
        if atual is None or rank < atual[1]:
            melhor_gratuito[idx] = (url, rank)
        if rank == 0:
            livros.loc[idx, "link"] = url
            livros.loc[idx, "preco"] = 0.0
            pendentes.pop(idx, None)

    if pendentes and sites["gutenberg"]:
        nivel_atual += 1
        registrar_log(f"--- Iniciando Nível {nivel_atual}: Project Gutenberg ({len(pendentes)} livros) ---", "INFO", exibir_prints)
        titulos_filtro = [titulo_norm for titulo, _ in pendentes.values() if (titulo_norm := normalizar_texto(titulo)) and titulo_norm != "nan"]
        termos_pesquisa = tuple(titulos_filtro) if len(titulos_filtro) == len(pendentes) else ()
        try:
            catalogo_gut = carregar_catalogo_gutenberg(termos_pesquisa=termos_pesquisa)
        except Exception as erro:
            registrar_log(f"Falha ao carregar catálogo do Project Gutenberg: {erro}", "WARNING", exibir_prints)
            catalogo_gut = []

        for idx, (titulo_buscado, autor) in list(pendentes.items()):
            registrar_log(f"Nível {nivel_atual} - Pesquisando: {titulo_buscado} ({autor})", "INFO", exibir_prints)
            link_gut, formato_gut = pesquisar_livro_gutenberg(
                catalogo=catalogo_gut,
                titulo_buscado=titulo_buscado,
                autor=autor,
                formatos_gutenberg=prioridade_digital,
            )
            _registrar_gratuito(idx, link_gut, formato_gut)

    formatos_ia = tuple(formato for formato in prioridade_digital if formato in ("PDF", "EPUB"))
    if pendentes and sites["internet_archive"]:
        nivel_atual += 1
        registrar_log(f"--- Iniciando Nível {nivel_atual}: Internet Archive ({len(pendentes)} livros) ---", "INFO", exibir_prints)
        for idx, (titulo_buscado, autor) in list(pendentes.items()):
            registrar_log(f"Nível {nivel_atual} - Pesquisando: {titulo_buscado} ({autor})", "INFO", exibir_prints)
            link_ia, formato_ia = executar_na_pagina(partial(pesquisar_livro_internet_archive, titulo_buscado=titulo_buscado, autor=autor, formatos_ia=formatos_ia))
            _registrar_gratuito(idx, link_ia, formato_ia)

    if pendentes and sites["gitenberg"]:
        nivel_atual += 1
        registrar_log(f"--- Iniciando Nível {nivel_atual}: GITenberg ({len(pendentes)} livros) ---", "INFO", exibir_prints)
        headers = {"Accept": "application/vnd.github+json"}
        github_token = obter_github_token(caminho_raiz)
        if github_token:
            headers["Authorization"] = f"Bearer {github_token}"
        else:
            registrar_log("GITHUB_TOKEN ausente; pesquisando no GITenberg sem autenticação (limite menor).", "WARNING", exibir_prints)

        itens_gitenberg = list(pendentes.items())
        for pos, (idx, (titulo_buscado, autor)) in enumerate(itens_gitenberg):
            registrar_log(f"Nível {nivel_atual} - Pesquisando: {titulo_buscado} ({autor})", "INFO", exibir_prints)
            tem_proximo = pos < len(itens_gitenberg) - 1
            link, formato = executar_na_pagina(partial(
                pesquisar_livro_gitenberg,
                cab_http=headers,
                titulo_buscado=titulo_buscado,
                autor=autor,
                formatos_gitenberg=prioridade_digital,
                aguardar=tem_proximo,
            ))
            _registrar_gratuito(idx, link, formato)

    for idx, (url, _) in melhor_gratuito.items():
        if idx in pendentes:
            livros.loc[idx, "link"] = url
            livros.loc[idx, "preco"] = 0.0
            del pendentes[idx]

    if pendentes and (sites["books_to_scrape"] or sites["amazon"]):
        ofertas: dict[Any, list[tuple[str, float]]] = {idx: [] for idx in pendentes}

        if sites["books_to_scrape"]:
            cotacao_gbp = executar_na_pagina(partial(obter_cotacao_gbp_brl, exibir_prints=exibir_prints))
            if cotacao_gbp is not None:
                nivel_atual += 1
                registrar_log(f"--- Iniciando Nível {nivel_atual}: Books to Scrape ({len(pendentes)} livros) ---", "INFO", exibir_prints)
                catalogo_bts = obter_catalogo_books_to_scrape(exibir_prints, executar_na_pagina)
                for idx, (titulo_buscado, _) in pendentes.items():
                    registrar_log(f"Nível {nivel_atual} - Pesquisando: {titulo_buscado}", "INFO", exibir_prints)
                    link_bts, preco_bts_gbp = buscar_menor_preco_books_to_scrape(catalogo_bts, titulo_buscado)
                    if link_bts is not None and preco_bts_gbp is not None:
                        preco_bts_brl = round(preco_bts_gbp * cotacao_gbp, 2)
                        ofertas[idx].append((link_bts, preco_bts_brl))

        if sites["amazon"]:
            nivel_atual += 1
            registrar_log(f"--- Iniciando Nível {nivel_atual}: Amazon Brasil ({len(pendentes)} livros) ---", "INFO", exibir_prints)
            formatos_amazon_lista: list[str] = []
            if medias["impressa_ok"]:
                formatos_amazon_lista.extend(["capa comum", "capa dura"])
            if medias["digital_ok"] and formats["kindle"]:
                formatos_amazon_lista.append("ebook kindle")
            formatos_amazon = tuple(formatos_amazon_lista)

            itens_amazon = list(pendentes.items())
            for pos, (idx, (titulo_buscado, autor)) in enumerate(itens_amazon):
                registrar_log(f"Nível {nivel_atual} - Pesquisando: {titulo_buscado} ({autor})", "INFO", exibir_prints)
                tem_proximo = pos < len(itens_amazon) - 1
                link_amz, preco_amz_brl = executar_na_pagina(partial(
                    pesquisar_menor_preco_amazon,
                    titulo_buscado=titulo_buscado,
                    autor=autor,
                    aguardar=tem_proximo,
                    formatos_aceitos=formatos_amazon,
                    rotulos_kindle=rotulos_kindle,
                ))
                if link_amz is not None and preco_amz_brl is not None:
                    ofertas[idx].append((link_amz, preco_amz_brl))

        for idx, lista_ofertas in ofertas.items():
            if lista_ofertas:
                melhor_link, menor_preco = min(lista_ofertas, key=itemgetter(1))
                livros.loc[idx, "link"] = melhor_link
                livros.loc[idx, "preco"] = menor_preco

    pasta_saida = caminho_raiz / "data" / "processed"
    pasta_saida.mkdir(exist_ok=True)
    caminho_saida = pasta_saida / "Lista_de_Livros_Atualizada.xlsx"
    livros.to_excel(caminho_saida, index=False)
    registrar_log(f"Planilha atualizada salva em: {caminho_saida}", "INFO", exibir_prints)
