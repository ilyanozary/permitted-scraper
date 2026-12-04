import argparse
import csv
import json
import sys
from pathlib import Path

from playwright.sync_api import Error as BrowserError, sync_playwright

from .live import LiveError, extract_live


class InputError(ValueError):
    pass


def css(value):
    if not isinstance(value, str) or not value.strip():
        raise InputError("Expected a non-empty CSS selector")
    return "css=" + value.strip()


def load_schema(path):
    return parse_schema(json.loads(path.read_text(encoding="utf-8")))


def parse_schema(spec):
    if not isinstance(spec, dict) or set(spec) - {"rows", "ready", "fields"}:
        raise InputError("Schema must contain rows and fields, with optional ready")
    rows = css(spec.get("rows"))
    ready = css(spec["ready"]) if "ready" in spec else None
    raw_fields = spec.get("fields")
    if not isinstance(raw_fields, dict) or not raw_fields:
        raise InputError("fields must be a non-empty mapping")
    fields = {}
    for name, rule in raw_fields.items():
        if isinstance(rule, str):
            rule = {"selector": rule}
        if not name.strip() or not isinstance(rule, dict) or set(rule) - {"selector", "attribute"}:
            raise InputError(f"Invalid field: {name!r}")
        attribute = rule.get("attribute")
        if attribute is not None and (not isinstance(attribute, str) or not attribute.strip()):
            raise InputError(f"Invalid attribute in field {name!r}")
        fields[name] = (css(rule.get("selector")), attribute)
    return rows, ready, fields


def read_rows(page, spec, limit):
    rows_selector, ready_selector, fields = spec
    if ready_selector:
        page.locator(ready_selector).first.wait_for(state="attached")
    rows = page.locator(rows_selector)
    rows.first.wait_for(state="attached")
    count = rows.count()
    if count > limit:
        raise InputError(f"Found {count} rows; limit is {limit}")
    result = []
    for index in range(count):
        row = rows.nth(index)
        record = {}
        for name, (selector, attribute) in fields.items():
            node = row.locator(selector).first
            if not node.count():
                record[name] = None
                continue
            value = node.get_attribute(attribute) if attribute else node.text_content()
            record[name] = value.strip() if value is not None else None
        result.append(record)
    return result


def extract(html, spec, *, allow_scripts=False, timeout=3000, limit=1000, chromium=None):
    fixture = "https://fixture.invalid/index.html"
    csp = (
        "default-src 'none'; script-src "
        + ("'unsafe-inline'" if allow_scripts else "'none'")
        + "; connect-src 'none'; base-uri 'none'; form-action 'none'; frame-src 'none'"
    )
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=chromium)
        try:
            ctx = browser.new_context(java_script_enabled=allow_scripts, service_workers="block")
            served = False

            def intercept(route):
                nonlocal served
                req = route.request
                if req.url == fixture and req.is_navigation_request() and not served:
                    served = True
                    route.fulfill(status=200, headers={
                        "content-type": "text/html; charset=utf-8",
                        "content-security-policy": csp,
                    }, body=html)
                else:
                    route.abort()

            ctx.route("**/*", intercept)
            page = ctx.new_page()
            page.set_default_timeout(timeout)
            page.goto(fixture, wait_until="domcontentloaded", timeout=timeout)
            return read_rows(page, spec, limit)
        finally:
            browser.close()


def csv_cell(text):
    if text is not None and (
        text.startswith(("\t", "\r", "\n")) or text.lstrip().startswith(("=", "+", "-", "@"))
    ):
        return "'" + text
    return text


def main(argv=None):
    parser = argparse.ArgumentParser(description="Extract records from local HTML or one explicitly authorized URL.")
    parser.add_argument("source")
    parser.add_argument("--allow-origin", help="Exact authorized origin; required for a URL")
    parser.add_argument("--allow-loopback", action="store_true", help="Allow local HTTP fixtures")
    parser.add_argument("--max-requests", type=int, default=32, help="Live requests excluding robots.txt")
    parser.add_argument("--delay-ms", type=int, default=500, help="Minimum gap for live requests")
    parser.add_argument("--schema", type=Path, required=True)
    parser.add_argument("--format", choices=("jsonl", "csv"), default="jsonl")
    parser.add_argument("--timeout-ms", type=int)
    parser.add_argument("--limit", type=int, default=1000)
    parser.add_argument("--chromium", help="Path to a local Chromium executable")
    parser.add_argument("--allow-inline-js", action="store_true", help="Trusted fixtures only")
    args = parser.parse_args(argv)
    try:
        live = args.source.startswith(("https://", "http://"))
        timeout = args.timeout_ms if args.timeout_ms is not None else (20000 if live else 3000)
        if not 1 <= timeout <= 60000 or not 1 <= args.limit <= 10000:
            raise InputError("Timeout must be 1–60000 ms and limit must be 1–10000")
        if not 1 <= args.max_requests <= 80 or not 250 <= args.delay_ms <= 60000:
            raise InputError("Live limits: 1–80 requests and minimum gap of 250–60000 ms")
        spec = load_schema(args.schema)
        if live:
            result = extract_live(args.source, args.allow_origin, spec, read_rows, timeout=timeout,
                                  limit=args.limit, chromium=args.chromium, max_requests=args.max_requests,
                                  delay_ms=args.delay_ms, loopback=args.allow_loopback)
        else:
            path = Path(args.source)
            if path.suffix.lower() not in {".htm", ".html"} or not path.is_file():
                raise InputError("Input must be an existing local .html/.htm file or authorized HTTP(S) URL")
            with path.open("rb") as html_file:
                html = html_file.read(5_000_001)
            if len(html) > 5_000_000:
                raise InputError("HTML exceeds the 5 MB input limit")
            result = extract(html.decode("utf-8"), spec, allow_scripts=args.allow_inline_js,
                             timeout=timeout, limit=args.limit, chromium=args.chromium)
        if args.format == "csv":
            writer = csv.DictWriter(sys.stdout, fieldnames=list(spec[2]), lineterminator="\n")
            writer.writerow({name: csv_cell(name) for name in spec[2]})
            writer.writerows({k: csv_cell(v) for k, v in record.items()} for record in result)
        else:
            for record in result:
                print(json.dumps(record, ensure_ascii=False))
        return 0
    except (OSError, ValueError, BrowserError, LiveError) as exc:
        print(f"permitted-scraper: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
