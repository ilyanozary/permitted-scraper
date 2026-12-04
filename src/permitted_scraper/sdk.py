"""Public synchronous Python API for schema-driven extraction."""
from dataclasses import dataclass
import csv
import io
import json
from pathlib import Path
from types import MappingProxyType
from typing import Any, Mapping

from .cli import InputError, csv_cell, extract, load_schema, parse_schema, read_rows
from .live import LiveError, extract_live


@dataclass(frozen=True)
class Schema:
    """A reusable, validated record layout with CSS selectors."""
    rows: str
    ready: str | None
    fields: Mapping[str, tuple[str, str | None]]

    @classmethod
    def from_dict(cls, spec: dict[str, Any]) -> "Schema":
        """Build from the same mappings supported by a JSON schema file."""
        rows, ready, fields = parse_schema(spec)
        return cls(rows, ready, MappingProxyType(fields))

    @classmethod
    def from_file(cls, path: str | Path) -> "Schema":
        """Read a UTF-8 JSON schema from disk."""
        rows, ready, fields = load_schema(Path(path))
        return cls(rows, ready, MappingProxyType(fields))


@dataclass(frozen=True)
class Result:
    """Extracted records in schema order and their export methods."""
    records: list[dict[str, str | None]]
    fields: tuple[str, ...]

    def to_jsonl(self) -> str:
        """Return newline-terminated UTF-8-compatible JSON Lines."""
        return "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in self.records)

    def to_csv(self) -> str:
        """Return CSV with spreadsheet formula mitigation."""
        buffer = io.StringIO(newline="")
        writer = csv.DictWriter(buffer, fieldnames=self.fields, lineterminator="\n")
        writer.writerow({name: csv_cell(name) for name in self.fields})
        writer.writerows({name: csv_cell(value) for name, value in row.items()} for row in self.records)
        return buffer.getvalue()


class Scraper:
    """Extract with the same browser and limits as the CLI."""

    def __init__(self, schema: Schema, *, chromium: str | None = None, limit: int = 1000):
        if not isinstance(schema, Schema):
            raise InputError("Pass a Schema created with Schema.from_dict or Schema.from_file")
        if type(limit) is not int or not 1 <= limit <= 10000:
            raise InputError("limit must be an integer between 1 and 10000")
        self.schema, self.chromium, self.limit = schema, chromium, limit

    @property
    def _spec(self):
        return self.schema.rows, self.schema.ready, self.schema.fields

    def _result(self, rows: list[dict[str, str | None]]) -> Result:
        return Result(rows, tuple(self.schema.fields))

    @staticmethod
    def _timeout(value: int) -> None:
        if type(value) is not int or not 1 <= value <= 60000:
            raise InputError("timeout_ms must be an integer between 1 and 60000")

    def from_html(self, path: str | Path, *, allow_inline_js: bool = False,
                  timeout_ms: int = 3000) -> Result:
        """Read one trusted local HTML file, offline by default."""
        self._timeout(timeout_ms)
        file = Path(path)
        if file.suffix.lower() not in {".htm", ".html"} or not file.is_file():
            raise InputError("Expected an existing local .html or .htm file")
        with file.open("rb") as stream:
            html = stream.read(5_000_001)
        if len(html) > 5_000_000:
            raise InputError("HTML exceeds the 5 MB input limit")
        rows = extract(html.decode("utf-8"), self._spec, allow_scripts=allow_inline_js,
                       timeout=timeout_ms, limit=self.limit, chromium=self.chromium)
        return self._result(rows)

    def from_url(self, url: str, *, allowed_origin: str, timeout_ms: int = 20000,
                 max_requests: int = 32, delay_ms: int = 500,
                 allow_loopback: bool = False) -> Result:
        """Extract a rendered page from one explicit, authorized origin."""
        self._timeout(timeout_ms)
        if type(max_requests) is not int or not 1 <= max_requests <= 80:
            raise InputError("max_requests must be an integer between 1 and 80")
        if type(delay_ms) is not int or not 250 <= delay_ms <= 60000:
            raise InputError("delay_ms must be an integer between 250 and 60000")
        rows = extract_live(url, allowed_origin, self._spec, read_rows, timeout=timeout_ms,
                            limit=self.limit, chromium=self.chromium, max_requests=max_requests,
                            delay_ms=delay_ms, loopback=allow_loopback)
        return self._result(rows)


__all__ = ["Schema", "Scraper", "Result", "InputError", "LiveError"]
