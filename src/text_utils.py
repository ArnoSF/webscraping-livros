# Funções puras e sem efeitos colaterais — fáceis de ler, reutilizar e testar unitariamente.
"""Funções puras de normalização textual e validação de título/autor."""

import re
import unicodedata


def normalizar_texto(texto: str) -> str:
    """Normaliza o texto removendo acentos, pontuação e espaços extras."""
    sem_acentos = "".join(car for car in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(car))
    sem_pontuacao = re.sub(r"[^\w\s]", " ", sem_acentos)
    return " ".join(sem_pontuacao.casefold().split())


def validar_titulo(titulo_encontrado: str, titulo_buscado: str, contexto_completo: str = "", autor_buscado: str = "") -> bool:
    """Valida se o item encontrado corresponde realmente ao título e autor buscados.

    Normaliza os textos e exige a presença do título e de todos os nomes relevantes do autor
    (ignorando preposições ou iniciais de até 2 caracteres), além de descartar guias e resumos.

    Args:
        titulo_encontrado (str): Título do livro encontrado na pesquisa.
        titulo_buscado (str): Título do livro buscado.
        contexto_completo (str, optional): Contexto completo do livro (ex.: título + autor + descrição). Defaults to "".
        autor_buscado (str, optional): Autor do livro buscado. Defaults to "".

    Returns:
        bool: True se o item encontrado corresponde ao título e autor buscados, False caso contrário.
    """
    titulo_norm = normalizar_texto(titulo_encontrado)
    buscado_norm = normalizar_texto(titulo_buscado)
    if buscado_norm not in titulo_norm:
        return False

    contexto_norm = normalizar_texto(contexto_completo)
    autor_norm = normalizar_texto(autor_buscado)
    palavras_autor = autor_norm.split()
    partes_autor = (palavras_autor if len(palavras_autor) == 1 else [palavra for palavra in palavras_autor if len(palavra) > 2])
    if partes_autor and contexto_norm and not all(palavra in contexto_norm for palavra in partes_autor):
        return False

    termos_indesejados = (
        "summary",
        "resumo",
        "workbook",
        "study guide",
        "analysis",
        "companion",
        "collection set",
        "books collection",
        "books set",
        "box set",
        "collection",
    )
    if any(termo in titulo_norm and termo not in buscado_norm for termo in termos_indesejados):
        return False

    return True
