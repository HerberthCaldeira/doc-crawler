# Doc Crawler

Varre uma URL de documentação seguindo links relevantes (mesmo domínio + mesmo prefixo de path) e salva cada página como Markdown, em pastas espelhando a URL, para análise posterior por uma IA.

## Setup

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
playwright install chromium
```

## Uso

```bash
python crawler.py "https://docs.exemplo.com/api/" --output output --max-depth 3 --max-pages 200
```

Para varrer várias URLs de uma vez, use um arquivo de texto com uma URL por linha (linhas vazias são ignoradas):

```bash
python crawler.py --input-file urls.txt --output output --max-depth 3 --max-pages 200
```

Opções:
- `--input-file` / `-i`: arquivo com uma URL por linha; usado no lugar do argumento URL para crawlear várias de uma vez
- `--max-depth`: profundidade máxima de links a partir da URL inicial (default 3)
- `--max-pages`: limite total de páginas novas por URL inicial (default 200)
- `--delay`: pausa em segundos entre carregamentos de página (default 0.5)

Gera um arquivo `.md` por página em `output/<domínio>/<path>.md`, espelhando a estrutura da URL (o domínio evita colisão entre sites diferentes). Pode rodar várias vezes, para URLs/domínios diferentes, sem perder histórico:

- `_manifest.jsonl` — registro append-only de toda página já crawleada (qualquer execução), uma linha JSON por página.
- `_index.md` — regenerado a cada execução a partir do manifesto completo (dedup por URL, mantendo a versão mais recente), então sempre reflete o histórico acumulado, não só a última execução.
- `_history.log` — uma linha por execução do crawler (timestamp, URL inicial, profundidade, limite de páginas, quantas páginas foram salvas).
