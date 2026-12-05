"""CSV parsing for statement/position imports (stage 4, step 2).

Parsing and column mapping only — validation, deduplication and persistence
live in `AccountsService`. Library-first: stdlib `csv`, no storage or HTTP
dependencies. The user supplies a mapping from canonical column names to the
file's headers; canonical names are the default (S2.2).
"""

import csv
import io
from dataclasses import dataclass

from vectorx.accounts.errors import FIELD_REQUIRED, IMPORT_INVALID, AccountsError

CANONICAL_COLUMNS = (
    "asset_kind",
    "asset_ref",
    "unit",
    "quantity",
    "price",
    "price_currency",
    "price_as_of",
    "note",
)

REQUIRED_COLUMNS = ("asset_kind", "asset_ref", "unit", "quantity")


@dataclass(frozen=True, slots=True)
class ParsedImportRow:
    """One data row mapped to canonical columns; empty string means absent."""

    row_no: int
    values: dict[str, str]


def parse_csv_rows(content: str) -> tuple[list[str], list[list[str]]]:
    """Split CSV text into header and rows; the delimiter is sniffed from the
    content (comma, semicolon and tab are supported)."""
    sample = content[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    reader = csv.reader(io.StringIO(content), dialect)
    rows = [row for row in reader if any(cell.strip() for cell in row)]
    if not rows:
        raise AccountsError(IMPORT_INVALID, "the file contains no rows")
    header = [cell.strip() for cell in rows[0]]
    if not any(header):
        raise AccountsError(IMPORT_INVALID, "the first row is not a header")
    return header, rows[1:]


def map_rows(
    header: list[str], rows: list[list[str]], mapping: dict[str, str]
) -> list[ParsedImportRow]:
    """Apply the user mapping (canonical name -> file header). Columns absent
    from the mapping default to the canonical header of the same name."""
    resolved: dict[str, int | None] = {}
    for canonical in CANONICAL_COLUMNS:
        source = mapping.get(canonical, canonical)
        if source in header:
            resolved[canonical] = header.index(source)
        elif source == canonical:
            resolved[canonical] = None
        else:
            raise AccountsError(
                FIELD_REQUIRED,
                f"mapped column {source!r} for {canonical!r} is absent from the file header",
            )
    missing = [name for name in REQUIRED_COLUMNS if resolved[name] is None]
    if missing:
        raise AccountsError(
            FIELD_REQUIRED,
            f"required columns are absent and unmapped: {', '.join(missing)}",
        )
    parsed: list[ParsedImportRow] = []
    for index, row in enumerate(rows, start=2):  # row 1 is the header
        values: dict[str, str] = {}
        for canonical, column in resolved.items():
            if column is None or column >= len(row):
                values[canonical] = ""
            else:
                values[canonical] = row[column].strip()
        parsed.append(ParsedImportRow(row_no=index, values=values))
    return parsed
