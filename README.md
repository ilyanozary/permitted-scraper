![Permitted Scraper · Render, select, export · Built by Ilya Nozary](docs/banner.svg)

# Permitted Scraper

**Turn JavaScript-rendered pages into structured records.**

A Python library and CLI built on Playwright. Describe the data once with CSS selectors, wait for the page to render, and export JSONL or CSV. Use it with saved HTML or with pages you own or are authorized to collect.

[Quickstart](#quickstart) · [Python API](#python-api) · [JavaScript demo](#javascript-demo) · [Boundaries](#boundaries)

## Quickstart

Requires Python 3.10+ and Chromium. Install from this repository:

```bash
git clone https://github.com/ilyanozary/permitted-scraper.git
cd permitted-scraper
python -m venv .venv
source .venv/bin/activate
python -m pip install -e .
python -m playwright install chromium
permitted-scraper examples/catalog.html --schema examples/catalog.schema.json
```

```jsonl
{"name": "دفتر", "price": "25000", "path": "/p/notebook"}
{"name": "مداد", "price": null, "path": "/p/pencil"}
```

Add `--format csv` for CSV. Missing fields are `null` in JSONL and empty in CSV. CSV escapes likely spreadsheet formulas; JSONL preserves the text. If you're on minimal Linux, Playwright can install the browser and its system dependencies with `python -m playwright install --with-deps chromium`.

## Python API

```python
from permitted_scraper import Schema, Scraper

schema = Schema.from_file("examples/catalog.schema.json")
result = Scraper(schema).from_html("examples/catalog.html")

print(result.records[0]["name"])
print(result.to_jsonl(), end="")
```

Use `result.to_csv()` for CSV. To define the schema in code:

```python
schema = Schema.from_dict({
    "rows": "#catalog .product",
    "ready": "#catalog[data-ready='true']",
    "fields": {
        "name": "h2",
        "price": ".price",
        "path": {"selector": "a", "attribute": "href"},
    },
})
```

`rows` selects records, `ready` is an optional marker that the data has finished loading, and each field reads the first matching descendant's text or attribute.

## JavaScript demo

An HTTP 200 response does not mean the data is in the HTML. The bundled demo starts with an empty catalog. Its script makes a same-origin JSON request, adds the product cards, then marks the catalog ready.

Start it with `python examples/demo_server.py`. In another terminal:

```bash
permitted-scraper http://127.0.0.1:8765/catalog \
  --allow-origin http://127.0.0.1:8765 --allow-loopback \
  --schema examples/live.schema.json --format csv
```

Or call the same extractor from Python:

```python
from permitted_scraper import Schema, Scraper

result = Scraper(Schema.from_file("examples/live.schema.json")).from_url(
    "http://127.0.0.1:8765/catalog",
    allowed_origin="http://127.0.0.1:8765",
    allow_loopback=True,  # Local demo only. Use HTTPS for live sites.
)
assert result.records[0]["name"] == "Field Notebook"
```

The demo is reproducible and depends on no third-party storefront.

## Boundaries

| Mode | What the extractor does |
| --- | --- |
| Local HTML | Blocks external requests. Scripts are off by default. |
| Authorized URL | Uses a fresh session and one explicit origin, checks robots.txt, and applies request and time budgets. |
| Denied or throttled | Does not follow redirects and stops without retrying on HTTP 401, 403, or 429. |

Robots rules are not permission. Use live mode only on sources you are allowed to collect. It does not handle logins, stealth, or CAPTCHAs. Sites that require third-party assets may not render completely. The CLI and library are not an isolation boundary for untrusted input.

## Development

```bash
python -m unittest discover -s tests -v
```

Set `SCRAPER_CHROMIUM=/path/to/chromium` to test with a local Chromium executable. CI uses local fixtures only. For a bug report, a minimal HTML fixture and schema are more useful than credentials or private logs.

## Author

Built by **[Ilya Nozary](https://github.com/ilyanozary)**. Released under the [MIT License](LICENSE).

If the project saved you time, a star helps other developers find it.
