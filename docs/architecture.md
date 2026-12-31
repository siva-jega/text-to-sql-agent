# Where things are

```
question -> framework/agent.py -> tools/ -> framework/ (database, catalog, guides, xray)
                                    |
                                    +-> submit_answer -> evaluation/ or interactive.py
```

| Path | What it does |
| --- | --- |
| `framework/agent.py` | The model loop: calls tools, nudges, reviews the first answer |
| `framework/prompt.py` | System prompt; schema and guide names are read at run time |
| `framework/llm.py` | Model settings, for OpenRouter or a local server |
| `framework/database.py` | Read-only connection without file or network access |
| `framework/catalog.py` | Tables, likely joins, column profiles, value lookup |
| `framework/guides.py` | Splits markdown rules so they can be cited by line |
| `framework/search.py` | Keyword search used by the catalog and the guides |
| `framework/xray.py` | Changes one clause at a time and compares results |
| `framework/receipts.py` | Links clauses to rules, and finds rules nobody used |
| `framework/xray_report.py`, `xray_cli.py` | Terminal and HTML reports; `uv run xray` |
| `tools/` | What the model can call; `registry.py` is the full list |
| `evaluation/evaluate.py` | Hex's scoring script; only the tool list was changed |
| `evaluation/audit.py` | Rule coverage of a question set; `uv run audit` |

## Add a tool

1. Write a function that returns text for the model, and wrap it in a `Tool`. `tools/rules.py` is
   a short example.
2. Add it to `tools/registry.py`. The evaluation and the REPL both pick it up.

A test checks that the declared parameters match the function.

## Use your own data

Nothing is specific to this warehouse:

- **Database:** put any DuckDB file at `hecks.duckdb`.
- **Rules:** put markdown files in `evaluation/data/guides/`, or pass `--guides` to `uv run xray`.
  Name the schema in the title, such as `# Sales rules (SalesDB)`, so tables can link to it.
