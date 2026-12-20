# Agrupa as fontes gratuitas e suas regras específicas de API/XML, deixando claro como cada provedor é consultado.
"""Raspagem e consulta em fontes gratuitas (Project Gutenberg, Internet Archive e GITenberg)."""

from collections.abc import Sequence
import os
from pathlib import Path
import tarfile
from typing import Any
from urllib.parse import quote_plus
import urllib.request
import xml.etree.ElementTree as ET

from dotenv import dotenv_values
from playwright.sync_api import Page

from text_utils import validar_titulo


def carregar_catalogo_gutenberg(termos_pesquisa: Sequence[str] = ()) -> list[tuple[str, str, dict[str, str]]]:
    """Carrega obras do feed RDF do Project Gutenberg em chaves padronizadas.

    Lê o arquivo compactado 'rdf-files.tar.bz2' em streaming, descarta entradas '.rdf' irrelevantes com base em 'termos_pesquisa' antes do parse XML e classifica
    as URLs de cada obra nas chaves 'PDF' ('.pdf'), 'EPUB' ('.epub.images', '.epub.noimages', '.epub', priorizando versões com imagens),
    'MOBI' ('.kf8.images', '.kindle.images', '.azw3', '.mobi') e 'TXT' ('.txt', '.txt.utf-8').

    Args:
        termos_pesquisa (Sequence[str]): Trechos de pesquisa usados para descartar '.rdf' irrelevantes antes do parse XML.
            Vazio, carrega o catálogo inteiro.

    Returns:
        list[tuple[str, str, dict[str, str]]]: Lista de '(titulo, autores, formatos)'.
    """

    def _detectar_formato(url: str) -> str | None:
        """Identifica a chave padrão de formato digital a partir da extensão da URL informada.

        Remove parâmetros de consulta (query string)
        e mapeia variações de extensão do Project Gutenberg para 'PDF', 'EPUB', 'MOBI' ou 'TXT'.

        Args:
            url (str): Endereço completo do arquivo extraído do catálogo RDF.

        Returns:
            str | None: Chave padrão do formato identificado, ou None se a extensão não for suportada.
        """
        url_base = url.split("?", 1)[0].casefold()
        if url_base.endswith(".pdf"):
            return "PDF"
        if url_base.endswith((".epub.images", ".epub.noimages", ".epub")):
            return "EPUB"
        if url_base.endswith((".kf8.images", ".kindle.images", ".azw3", ".mobi")):
            return "MOBI"
        if url_base.endswith((".txt", ".txt.utf-8")):
            return "TXT"
        return None

    url_req = "/".join(["https:/", "www.gutenberg.org", "cache", "epub", "feeds", "rdf-files.tar.bz2"])
    req = urllib.request.Request(url_req, headers={"User-Agent": "GutenbergCatalogParser/1.0"})
    filtros_bytes = tuple(termo.strip().lower().encode("utf-8") for termo in termos_pesquisa if termo and termo.strip())

    catalogo: list[tuple[str, str, dict[str, str]]] = []
    ns = {
        "dcterms": "/".join(["http:/", "purl.org", "dc", "terms", ""]),
        "pgterms": "/".join(["http:/", "www.gutenberg.org", "2009", "pgterms", ""]),
        "rdf": "/".join(["http:/", "www.w3.org", "1999", "02", "22-rdf-syntax-ns#"]),
    }
    atributo_xml = f"{{{ns['rdf']}}}about"

    with urllib.request.urlopen(req, timeout=60) as resposta:
        with tarfile.open(fileobj=resposta, mode="r|bz2") as tar:
            for cabecalho in tar:
                if not cabecalho.isfile() or not cabecalho.name.endswith(".rdf"):
                    continue
                arquivo_rdf = tar.extractfile(cabecalho)
                if not arquivo_rdf:
                    continue

                arquivo_bytes = arquivo_rdf.read()
                if filtros_bytes:
                    arq_bytes_lower = arquivo_bytes.lower()
                    if not any(filtro in arq_bytes_lower for filtro in filtros_bytes):
                        continue

                try:
                    tag_raiz = ET.fromstring(arquivo_bytes)
                    livro_digital = tag_raiz.find("pgterms:ebook", ns)
                    if livro_digital is None:
                        continue

                    titulo_el = livro_digital.find("dcterms:title", ns)
                    titulo_gut = titulo_el.text.strip() if (titulo_el is not None and titulo_el.text) else ""
                    if not titulo_gut:
                        continue

                    autores = [
                        a.text.strip()
                        for a in livro_digital.findall("dcterms:creator/pgterms:agent/pgterms:name", ns)
                        if a.text and a.text.strip()
                    ]
                    autor_gut = "; ".join(autores)

                    formatos_disponiveis: dict[str, str] = {}
                    for formato in livro_digital.findall("dcterms:hasFormat/pgterms:file", ns):
                        url = formato.attrib.get(atributo_xml, "")
                        if not url:
                            continue
                        formato_detectado = _detectar_formato(url)
                        if formato_detectado is None:
                            continue

                        atual = formatos_disponiveis.get(formato_detectado)
                        if atual is None or (
                            formato_detectado == "EPUB"
                            and url.split("?", 1)[0].casefold().endswith(".epub.images")
                            and not atual.split("?", 1)[0].casefold().endswith(".epub.images")
                        ):
                            formatos_disponiveis[formato_detectado] = url

                    if formatos_disponiveis:
                        catalogo.append((titulo_gut, autor_gut, formatos_disponiveis))
                except ET.ParseError:
                    continue

    return catalogo


def pesquisar_livro_gutenberg(
    catalogo: Sequence[tuple[str, str, dict[str, str]]],
    titulo_buscado: str,
    autor: str,
    formatos_gutenberg: tuple[str, ...] = ("PDF", "EPUB", "MOBI", "TXT"),
) -> tuple[str, str | None]:
    """Pesquisa livro + autor no catálogo RDF do Project Gutenberg por prioridade.

    Usa 'validar_titulo' para alinhar título e sobrenome do autor e escolhe o item que oferece o formato de maior prioridade.

    Args:
        catalogo (Sequence[tuple[str, str, dict[str, str]]]): Catálogo retornado por 'carregar_catalogo_gutenberg'.
        titulo_buscado (str): Título da obra a ser pesquisada.
        autor (str): Nome ou sobrenome do autor da obra.
        formatos_gutenberg (tuple[str, ...]): Formatos aceitos em ordem de prioridade.

    Returns:
        tuple[str, str | None]: Tupla '(url, formato)' do melhor candidato encontrado, ou ('Não encontrado', None).
    """
    if not formatos_gutenberg:
        return "Não encontrado", None

    melhor_rank: int | None = None
    melhor_url: str | None = None
    melhor_formato: str | None = None

    for titulo_item, autores_item, formatos in catalogo:
        if not validar_titulo(
            titulo_encontrado=titulo_item,
            titulo_buscado=titulo_buscado,
            contexto_completo=f"{titulo_item} {autores_item}",
            autor_buscado=autor,
        ):
            continue

        for rank, formato in enumerate(formatos_gutenberg):
            url = formatos.get(formato)
            if not url:
                continue
            if melhor_rank is None or rank < melhor_rank:
                melhor_rank = rank
                melhor_url = url
                melhor_formato = formato
                if melhor_rank == 0:
                    return melhor_url, melhor_formato
            break

    if melhor_url is not None:
        return melhor_url, melhor_formato
    return "Não encontrado", None


def pesquisar_livro_internet_archive(aba: Page, titulo_buscado: str, autor: str, formatos_ia: tuple[str, ...] = ("PDF", "EPUB")) -> tuple[str, str | None]:
    """Pesquisa livro + autor no acervo geral de textos gratuitos do Internet Archive, via API oficial de busca do site.

    Avalia os candidatos válidos e escolhe o item que oferece o formato de maior prioridade.
    Filtra obras abertas em inglês ou português (`mediatype:texts`), normaliza o campo 'format' retornado pela API (que pode vir como texto único ou lista)
    para verificar compatibilidade com os formatos ativos (associando 'Text'/'txt' a 'TXT') e seleciona o candidato válido que oferece o formato de maior prioridade.

    Args:
        aba (Page): Aba ativa do Playwright.
        titulo_buscado (str): Título da obra a ser pesquisada.
        autor (str): Nome do autor da obra.
        formatos_ia (tuple[str, ...]): Formatos aceitos em ordem de prioridade.

    Returns:
        tuple[str, str | None]: Tupla '(url, formato)' do melhor item encontrado, ou ('Não encontrado', None).
    """
    if not formatos_ia:
        return "Não encontrado", None

    sobrenome_autor = autor.split()[-1] if autor else ""
    filtro_formatos = " OR ".join('"Text"' if formato.casefold() == "txt" else f'"{formato}"' for formato in formatos_ia)
    consulta = quote_plus(
        f'title:("{titulo_buscado}") AND creator:({sobrenome_autor}) AND mediatype:(texts) '
        f"AND NOT access-restricted-item:true AND language:(eng OR por) AND format:({filtro_formatos})"
    )
    dominio = "https://archive.org"
    url_api = f"{dominio}/advancedsearch.php?q={consulta}&fl[]=identifier,title,creator,format&rows=5&output=json"

    def _normalizar_formatos_doc(bruto: Any) -> set[str]:
        """Converte o campo de formatos retornado pela API do Internet Archive em um conjunto em minúsculas."""
        if isinstance(bruto, str):
            itens = [bruto]
        elif isinstance(bruto, list):
            itens = [str(x) for x in bruto]
        else:
            return set()
        return {item.casefold() for item in itens}

    def _corresponde_formato_ia(formato: str, formatos_doc: set[str]) -> bool:
        """Verifica se um formato padrão desejado está disponível nos formatos do item do Internet Archive."""
        alvo = formato.casefold()
        if alvo == "txt":
            return any("text" in item or item.endswith("txt") for item in formatos_doc)
        return any(alvo in item for item in formatos_doc)

    try:
        resposta = aba.request.get(url_api, timeout=8000)
        if not resposta.ok:
            return "Não encontrado", None

        dados = resposta.json()
        docs = dados.get("response", {}).get("docs", [])

        melhor_rank: int | None = None
        melhor_url: str | None = None
        melhor_formato: str | None = None

        for doc in docs:
            identificador = doc.get("identifier", "")
            titulo_item = str(doc.get("title", ""))
            criador = str(doc.get("creator", ""))

            if not (identificador and validar_titulo(titulo_encontrado=titulo_item, titulo_buscado=titulo_buscado, contexto_completo=f"{titulo_item} {criador}", autor_buscado=autor)):
                continue

            formatos_doc = _normalizar_formatos_doc(doc.get("format"))
            match = next(((pos, formato) for pos, formato in enumerate(formatos_ia) if _corresponde_formato_ia(formato, formatos_doc)), None)
            if match is None:
                continue

            rank, formato_encontrado = match
            if melhor_rank is None or rank < melhor_rank:
                melhor_rank = rank
                melhor_url = f"{dominio}/details/{identificador}"
                melhor_formato = formato_encontrado
                if melhor_rank == 0:
                    return melhor_url, melhor_formato

        if melhor_url is not None:
            return melhor_url, melhor_formato
    except Exception:
        pass

    return "Não encontrado", None


def obter_github_token(caminho_raiz: Path) -> str | None:
    """Obtém o token do GitHub a partir da variável de ambiente ou do arquivo .env.

    Args:
        caminho_raiz (Path): Caminho do diretório raiz do projeto.

    Returns:
        str | None: O token do GitHub ou None se não for encontrado.
    """
    token = os.getenv("GITHUB_TOKEN")
    if token:
        return token.strip() or None

    env_local = dotenv_values(caminho_raiz / ".env")
    tok = env_local.get("GITHUB_TOKEN")
    return tok.strip() or None if tok else None


def pesquisar_livro_gitenberg(
    aba: Page,
    cab_http: dict[str, str],
    titulo_buscado: str,
    autor: str,
    formatos_gitenberg: tuple[str, ...] = ("PDF", "EPUB", "MOBI", "TXT"),
    aguardar: bool = True,
) -> tuple[str, str | None]:
    """Pesquisa livro + autor no GITenberg via API do GitHub por prioridade de formato.

    Consulta a raiz do repositório ('/contents') e, quando necessário, os assets publicados ('/releases').
    Trata '.txt', '.asciidoc' e '.adoc' como 'TXT' (descartando arquivos administrativos como 'README', 'LICENSE', 'CONTRIBUTING' e 'CHANGELOG' e priorizando arquivos
    principais do livro no desempate), e '.kf8.images', '.kindle.images', '.azw3' e '.mobi' como 'MOBI' (associado a 'kindle'), sem distinção entre variantes
    e descarta repositórios sem formato compatível.

    Args:
        aba (Page): Aba ativa do Playwright.
        cab_http (dict[str, str]): Cabeçalhos HTTP para a requisição à API do GitHub.
        titulo_buscado (str): Título da obra a ser pesquisada.
        autor (str): Nome ou sobrenome do autor da obra.
        formatos_gitenberg (tuple[str, ...]): Formatos aceitos em ordem de prioridade.
        aguardar (bool): Indica se deve aguardar um tempo antes de retornar.

    Returns:
        tuple[str, str | None]: Tupla '(url, formato)' do arquivo ('html_url') ou asset ('browser_download_url') encontrado, ou ('Não encontrado', None).
    """
    if not formatos_gitenberg:
        return "Não encontrado", None

    dominio_api = "https://api.github.com"
    url_busca = f"{dominio_api}/search/repositories?q={quote_plus(f'org:GITenberg "{titulo_buscado}" {autor}')}&per_page=5"
    nomes_ignorados = ("readme", "license", "contributing", "changelog")
    extensoes_por_formato: dict[str, tuple[str, ...]] = {
        "PDF": (".pdf",),
        "EPUB": (".epub",),
        "MOBI": (".kf8.images", ".kindle.images", ".azw3", ".mobi"),
        "TXT": (".txt", ".asciidoc", ".adoc"),
    }

    def _registrar_candidato(encontrados: dict[str, str], nome_arq: str, url_arq: str, candidatos_diretos: set[str]):
        """Avalia e registra a URL de um arquivo ou asset do GITenberg no mapa de formatos encontrados."""
        nome_minuscula = nome_arq.casefold()
        stem = Path(nome_minuscula).stem
        for formato in formatos_gitenberg:
            if not nome_minuscula.endswith(extensoes_por_formato.get(formato, ())):
                continue
            if formato == "TXT" and stem in nomes_ignorados:
                return
            if formato not in encontrados or nome_arq in candidatos_diretos:
                encontrados[formato] = url_arq
            return

    try:
        resp_busca = aba.request.get(url_busca, headers=cab_http, timeout=8000)
        if not resp_busca.ok:
            return "Não encontrado", None

        itens = resp_busca.json().get("items", [])

        for item in itens:
            nome_bruto = item.get("name", "")
            nome_limpo = nome_bruto.replace("-", " ").replace("_", " ")
            descricao = item.get("description") or ""
            url_repo = item.get("html_url", "")

            if not (url_repo and validar_titulo(titulo_encontrado=nome_limpo, titulo_buscado=titulo_buscado, contexto_completo=f"{nome_limpo} {descricao}", autor_buscado=autor)):
                continue

            id_livro = nome_bruto.rsplit("_", 1)[-1] if "_" in nome_bruto else ""
            candidatos_diretos = ({f"{id_livro}-0.txt", f"{id_livro}.txt", "book.asciidoc"} if id_livro else {"book.asciidoc"})

            encontrados: dict[str, str] = {}

            url_conteudo = f"{dominio_api}/repos/GITenberg/{nome_bruto}/contents"
            resp_conteudo = aba.request.get(url_conteudo, headers=cab_http, timeout=8000)
            arquivos = resp_conteudo.json() if resp_conteudo.ok else []

            if isinstance(arquivos, list):
                for arq in arquivos:
                    nome_arq = str(arq.get("name") or "")
                    url_arq = arq.get("html_url")
                    if url_arq:
                        _registrar_candidato(encontrados, nome_arq, url_arq, candidatos_diretos)

            melhor_formato = formatos_gitenberg[0]
            precisa_releases = melhor_formato not in encontrados and any(formato in formatos_gitenberg for formato in ("PDF", "EPUB", "MOBI"))
            if precisa_releases:
                url_releases = f"{dominio_api}/repos/GITenberg/{nome_bruto}/releases?per_page=5"
                resp_releases = aba.request.get(url_releases, headers=cab_http, timeout=8000)
                releases = resp_releases.json() if resp_releases.ok else []

                if isinstance(releases, list):
                    for rel in releases:
                        for asset in rel.get("assets") or []:
                            nome_asset = str(asset.get("name") or "")
                            url_asset = asset.get("browser_download_url")
                            if url_asset:
                                _registrar_candidato(encontrados, nome_asset, url_asset, candidatos_diretos)

            for formato in formatos_gitenberg:
                if formato in encontrados:
                    return encontrados[formato], formato

    except Exception:
        pass
    finally:
        if aguardar:
            aba.wait_for_timeout(1200)

    return "Não encontrado", None
