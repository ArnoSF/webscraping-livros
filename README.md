# Automação de Webscraping e Pesquisa de Livros

[![Python 3.12+](https://shields.io)](https://python.org)
[![License: MIT](https://shields.io)](LICENSE)

Rotina automatizada em Python para busca, validação bibliográfica, comparação de formatos digitais/impressos e consolidação de preços de livros a partir de uma planilha Excel (`data/raw/Lista de Livros.xlsx`), exportando os melhores links e valores encontrados em `data/processed/Lista_de_Livros_Atualizada.xlsx`.

🔗 **[Acesse a Documentação Técnica Online (GitHub Pages)](https://arnosf.github.io/webscraping-livros/)**

---

## Destaques e Particularidades Técnicas

- **Cascata Dinâmica em Níveis (Gratuito $\rightarrow$ Pago):** Prioriza acervos gratuitos (**Project Gutenberg**, **Internet Archive** e **GITenberg**) antes de consultar fontes pagas (**Books to Scrape** e **Amazon Brasil**), numerando os níveis dinamicamente conforme as mídias, formatos e sites habilitados.
- **Desempate por Prioridade de Formatos Digitais (`formats.prioridade`):** Respeita a hierarquia configurada (padrão `PDF > EPUB > MOBI > TXT`, aceitando `KINDLE` como sinônimo de `MOBI`). Nas fontes gratuitas, um livro só encerra a busca antecipadamente se atingir o formato `#1` ativo; caso contrário, continua nas demais fontes gratuitas em busca de um formato superior.
- **Leitor HTML Sob Medida (`_ParserBooksToScrape(HTMLParser)`):** Implementa um parser próprio herdando da biblioteca nativa `html.parser` para extrair títulos, links e preços das 50 páginas da vitrine *Books to Scrape* diretamente sobre o HTML retornado via `aba.request.get`, eliminando a necessidade de renderizar cada página no DOM do Chromium ou instalar bibliotecas externas como `BeautifulSoup` e `lxml`.
- **Streaming RDF e Equivalência de Formatos:**
  - No **Project Gutenberg**, lê o feed `rdf-files.tar.bz2` em streaming e filtra os arquivos `.rdf` em bytes pelos títulos pendentes antes do *parse* XML (`ElementTree`), preferindo edições `.epub.images` dentro de `EPUB`.
  - No **GITenberg**, consulta `/contents` e `/releases` via API do GitHub (com suporte opcional a `GITHUB_TOKEN`), tratando arquivos ASCII (`.asciidoc`, `.adoc`) e `.txt` como equivalentes (`TXT`), ignorando arquivos administrativos (`README`, `LICENSE`, `CONTRIBUTING`, `CHANGELOG`) e associando `.kf8.images`, `.kindle.images`, `.azw3` e `.mobi` a `MOBI`.
- **Conversão Cambial Oficial (PTAX) e Filtro na Amazon Brasil:** Consulta a cotação oficial de venda GBP/BRL dos últimos 7 dias na API do Banco Central (BCB) para converter os preços em libras da *Books to Scrape*, e varre até 10 resultados e variantes de edição na *Amazon Brasil* descartando preços riscados, exemplares usados e ofertas vinculadas a assinaturas (*Kindle Unlimited*, *Audible*, *Prime*).
- **Higienização e Validação Bibliográfica (`text_utils.py`):** Normaliza textos via decomposição Unicode (`NFKD`) e `casefold()`, exige presença do título e de todos os nomes relevantes do autor e descarta automaticamente obras derivadas (*summary*, *resumo*, *workbook*, *study guide*, *companion*, *box set*).
- **Configuração Híbrida (`config.toml` + CLI):** Combina arquivo declarativo (`tomllib`) com sobrescrita completa por flags booleanas e listas via `argparse`, aplicando *fallback* automático caso alguma seção fique vazia ou incompatível.
- **Sessão Única do Playwright com Bloqueio de Rede:** Reutiliza uma única aba *headless* do Chromium com interceptação de rotas (`route.abort()`) para bloquear imagens, CSS, fontes e mídia — operando nativamente em scripts `.py` e isolada em *thread* dedicada (`ThreadPoolExecutor`) no Jupyter Notebook.

---

## Fluxo de Execução

O diagrama abaixo ilustra a arquitetura de decisão em cascata, desde o carregamento das configurações até a consolidação final da planilha:

![Diagrama do Fluxo de Execução](assets/fluxo_webscraping_livros.svg)

### Etapas do Pipeline

1. **Preparação e Auditoria:** Detecta o ambiente (Jupyter Notebook ou Python script), inicializa o log diário em `logs/<aaaa-mm-dd>-log.txt` e lê `config.toml` + flags da CLI, cruza `medias`, `formats` e `targets` para ativar apenas fontes compatíveis.
2. **Leitura e Navegador:** Valida e carrega `data/raw/Lista de Livros.xlsx` e abre uma instância única do Chromium via **Playwright** com bloqueio de recursos visuais pesados.
3. **Níveis Gratuitos (Project Gutenberg $\rightarrow$ Internet Archive $\rightarrow$ GITenberg):** Busca ofertas gratuitas nos formatos digitais habilitados, registrando o link com `preco = 0.0` e encerrando antes dos próximos níveis apenas quando o formato `#1` da fila de prioridade é encontrado.
4. **Níveis Pagos (Books to Scrape $\rightarrow$ Amazon Brasil):** Para os títulos ainda sem opção gratuita, consulta o câmbio GBP/BRL no BCB, mapeia o catálogo da *Books to Scrape*, pesquisa edições habilitadas (*Capa comum*, *Capa dura* e/ou *Kindle*) na *Amazon Brasil* e seleciona o menor preço em reais (`BRL`).
5. **Exportação:** Grava a planilha consolidada em `data/processed/Lista_de_Livros_Atualizada.xlsx` e encerra os manipuladores de log com segurança.

---

## Demonstração de Resultados (`samples/`)

A pasta `samples/` contém um exemplo real da planilha gerada automaticamente após a execução completa do pipeline:

- 📊 **Planilha Atualizada (Excel):**
  - [Exemplo de Lista de Livros Atualizada (XLSX)](samples/planilhas/exemplo_Lista_de_Livros_Atualizada.xlsx)

---

## Estrutura do Projeto

```text
webscraping-livros/
│
├── assets/                                  # Recursos estáticos do projeto
│   └── fluxo_webscraping_livros.svg         # Diagrama visual do fluxo de execução
│
├── data/                                    # Armazenamento de dados
│   ├── raw/                                 # Bases de dados originais (entrada)
│   │   └── Lista de Livros.xlsx             # Planilha de entrada com colunas 'nome' e 'autor'
│   └── processed/                           # Planilhas processadas geradas na execução (ignorado pelo Git)
│       └── .gitkeep
│
├── docs/                                    # Documentação técnica estática gerada pelo pdoc (GitHub Pages)
│   ├── index.html                           # Página inicial de redirecionamento
│   ├── search.js                            # Motor de busca instantânea
│   ├── src.html                             # Visão geral do pacote src
│   └── src/                                 # Documentação detalhada de cada módulo
│       ├── config.html                      # Ambiente, config.toml, flags CLI e logs
│       ├── io_browser.html                  # Leitura da planilha Excel e sessão do Playwright
│       ├── main.html                        # Fluxo principal da aplicação
│       ├── models.html                      # Estruturas TypedDict, Type Aliases e _ParserBooksToScrape
│       ├── pipeline.html                    # Orquestração em cascata e exportação
│       ├── scrapers_free.html               # Project Gutenberg, Internet Archive e GITenberg
│       ├── scrapers_paid.html               # Cotação PTAX (BCB), Books to Scrape e Amazon Brasil
│       └── text_utils.html                  # Normalização Unicode e validação de título/autor
│
├── logs/                                    # Registros diários de auditoria da execução (ignorados pelo Git)
│   └── .gitkeep
│
├── notebooks/                               # Versão exploratória e interativa do pipeline
│   └── webscraping_livros.ipynb             # Jupyter Notebook completo
│
├── samples/                                 # Exemplos ilustrativos das saídas geradas pelo sistema
│   └── planilhas/                           # Exemplos de planilhas Excel geradas (.xlsx)
│       └── exemplo_Lista_de_Livros_Atualizada.xlsx
│
├── src/                                     # Código-fonte modularizado para produção
│   ├── __init__.py                          # Inicializador do pacote Python
│   ├── config.py                            # Infraestrutura: ambiente, config.toml, CLI e logs
│   ├── io_browser.py                        # Camada de I/O: leitura do Excel e ciclo de vida do Chromium
│   ├── main.py                              # Ponto de entrada e orquestrador geral da rotina
│   ├── models.py                            # Contratos de dados (TypedDicts) e _ParserBooksToScrape
│   ├── pipeline.py                          # Arquitetura em cascata (gratuito -> pago) e consolidação
│   ├── scrapers_free.py                     # Consultas às fontes gratuitas (Gutenberg, IA e GITenberg)
│   ├── scrapers_paid.py                     # Câmbio PTAX (BCB) e raspagem paga (Books to Scrape e Amazon)
│   └── text_utils.py                        # Funções puras de normalização e validação bibliográfica
│
├── .env.example                             # Modelo de variáveis de ambiente opcionais
├── .gitignore                               # Regras de arquivos e pastas ignorados pelo Git
├── config.toml                              # Parâmetros configuráveis de saída, mídias, formatos e sites
├── README.md                                # Apresentação e guia de uso do projeto
└── requirements.txt                         # Dependências e bibliotecas do projeto
```

---

## Pré-requisitos e Instalação

- **Python 3.12 ou superior** (obrigatório devido ao uso da sintaxe moderna de `type` aliases da PEP 695 e da biblioteca nativa `tomllib`).

1. **Clone o repositório e acesse a pasta do projeto:**

   ```bash
   git clone https://github.com/ArnoSF/webscraping-livros.git
   cd webscraping-livros
   ```

2. **Crie e ative um ambiente virtual:**

   ```bash
   python -m venv .venv
   # Windows:
   .venv\Scripts\activate
   # Linux/macOS:
   source .venv/bin/activate
   ```

3. **Instale as dependências Python e o navegador do Playwright:**

   ```bash
   pip install -r requirements.txt
   playwright install chromium
   ```

---

## Configuração

### 1. Variáveis de Ambiente (`.env` — Opcional)

Para aumentar o limite de requisições na API do GitHub durante a busca no **GITenberg**, copie `.env.example` para `.env` na raiz do projeto e informe um token pessoal:

```env
GITHUB_TOKEN=seu_github_token
```

*(Nota: Caso o arquivo `.env` ou a variável `GITHUB_TOKEN` não estejam configurados, o sistema registra um aviso no log e executa a pesquisa no GITenberg normalmente sem autenticação).*

### 2. Parâmetros de Execução (`config.toml`)

Defina as mídias, formatos, ordem de prioridade e sites habilitados por padrão no arquivo `config.toml`:

```toml
[outputs]
exibir_prints_acompanhamento = true

[medias]
digital_ok = true
impressa_ok = true

[formats]
txt_ok = true
pdf_ok = true
epub_ok = true
kindle = false
prioridade = ["PDF", "EPUB", "MOBI", "TXT"]

[targets]
gutenberg_ok = true
internet_archive_ok = true
gitenberg_ok = true
books_to_scrape_ok = true
amazon_ok = true
```

---

## Como Executar

### Via Terminal (Produção / Agendamento)

Execute o script principal diretamente pela linha de comando:

```bash
python src/main.py
```

Você pode alternar temporariamente qualquer parâmetro booleano do `config.toml` utilizando flags no terminal (`store_true` inverte o valor definido no arquivo de configuração: se estiver `true`, passa a `false`; se estiver `false`, passa a `true`):

| Flag                                      | Descrição                                                                                 |
| :---------------------------------------- | :---------------------------------------------------------------------------------------- |
| `-s`, `--silencioso`                      | Inverte a exibição dos prints de acompanhamento no console (com o padrão `true`, oculta). |
| `-d`, `--digital-ok`                      | Inverte a busca por mídia digital.                                                        |
| `-i`, `--impressa-ok`                     | Inverte a busca por mídia impressa.                                                       |
| `-t`, `--txt-ok`                          | Inverte o formato `TXT` (inclui `.txt` e arquivos ASCII no GITenberg).                    |
| `-p`, `--pdf-ok`                          | Inverte o formato `PDF`.                                                                  |
| `-e`, `--epub-ok`                         | Inverte o formato `EPUB`.                                                                 |
| `-k`, `--kindle`                          | Inverte eBooks Kindle / `MOBI`.                                                           |
| `-r`, `--prioridade-formatos`             | Define a ordem de prioridade separada por vírgula (ex.: `EPUB,PDF,MOBI,TXT`).             |
| `-u`, `--gutenberg-ok`                    | Inverte a pesquisa no **Project Gutenberg**.                                              |
| `-a`, `--internet-archive-ok`             | Inverte a pesquisa no **Internet Archive**.                                               |
| `-g`, `--gitenberg-ok`                    | Inverte a pesquisa no **GITenberg**.                                                      |
| `-b`, `--books-to-scrape-ok`              | Inverte a pesquisa no **Books to Scrape**.                                                |
| `-z`, `--amazon-ok`                       | Inverte a pesquisa na **Amazon Brasil**.                                                  |

**Exemplos de execução via CLI (considerando os valores padrão do `config.toml`):**

```bash
# Buscar apenas livros digitais gratuitos priorizando EPUB sobre PDF, em modo silencioso:
python src/main.py -s -i -r EPUB,PDF,TXT

# Buscar apenas mídia impressa (Books to Scrape e Amazon Brasil):
python src/main.py -d

# Buscar apenas na Amazon Brasil (mídia impressa + eBook Kindle):
python src/main.py -k -u -a -g -b
```

> **Nota sobre o modo silencioso (`-s`):** Mesmo quando os prints de acompanhamento estão desativados, a mensagem inicial de identificação do ambiente, eventuais avisos de *fallback* do `config.toml` e erros críticos (`CRITICAL`) continuam sendo exibidos no console para garantir visibilidade imediata de falhas operacionais. Todas as etapas continuam sendo gravadas normalmente no arquivo de log diário em `logs/<aaaa-mm-dd>-log.txt`.

### Via Jupyter Notebook

Abra o arquivo `notebooks/webscraping_livros.ipynb` no VS Code ou Jupyter Lab e execute todas as células. O código identifica automaticamente o ambiente interativo (`ipykernel`) e utiliza `ThreadPoolExecutor(max_workers=1)` para gerenciar a sessão do Playwright sem conflitar com o loop assíncrono do notebook.

---

## Documentação Técnica

A referência completa das funções, assinaturas, tipos personalizados (`TypedDict` e `TypeAlias`) e da classe `_ParserBooksToScrape` está publicada online via GitHub Pages e também armazenada localmente na pasta `docs/`.

- **Acesso Online:** [https://arnosf.github.io/webscraping-livros/](https://arnosf.github.io/webscraping-livros/)
- **Atualização Local (PowerShell):**
  ```powershell
  $env:PYTHONPATH="src"; pdoc ./src -o ./docs; Remove-Item Env:PYTHONPATH
  ```

---

## Tecnologias Utilizadas

- **Automação Web, HTTP e Raspagem:** Playwright (Chromium *headless*), `html.parser` (`HTMLParser`), `urllib.request`, `xml.etree.ElementTree`, `tarfile`
- **Manipulação de Dados e Planilhas:** Pandas, OpenPyXL
- **Configuração, Logs e Ambiente:** `tomllib`, `logging`, `python-dotenv`, `argparse`
