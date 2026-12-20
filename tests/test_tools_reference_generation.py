"""Regression tests for generated Markdown tool parameter tables."""

import asyncio
import re

from scripts import generate_tools_reference as generator


def _cells(row):
    inner = row.strip().strip("|")
    return [cell.strip() for cell in re.split(r"(?<!\\)\|", inner)]


def test_generated_tool_tables_have_four_cells_and_escaped_unions(
    tmp_path, monkeypatch
):
    checked_in = generator.ROOT / "docs" / "tools_reference.md"
    monkeypatch.setattr(generator, "ROOT", tmp_path)
    (tmp_path / "docs").mkdir()
    asyncio.run(generator.main())
    first = (tmp_path / "docs" / "tools_reference.md").read_text(encoding="utf-8")
    asyncio.run(generator.main())
    second = (tmp_path / "docs" / "tools_reference.md").read_text(encoding="utf-8")
    assert first == second
    assert first == checked_in.read_text(
        encoding="utf-8"
    ), "Run python scripts/generate_tools_reference.py and commit docs/tools_reference.md"
    assert "Total tools: 48" in first
    assert first.count("## `") == 48

    rows = [line for line in first.splitlines() if line.startswith("| `")]
    assert rows
    for row in rows:
        assert len(_cells(row)) == 4, row
        assert not re.search(r"(?<!\\)\|", _cells(row)[1]), row

    min_price = next(row for row in rows if row.startswith("| `min_price` |"))
    assert _cells(min_price) == [
        "`min_price`",
        "`integer \\| number \\| string`",
        "no",
        "`null`",
    ]
    min_volume = next(row for row in rows if row.startswith("| `min_volume` |"))
    assert _cells(min_volume)[1] == "`integer \\| number \\| string`"
    assert _cells(min_volume)[2] == "no"
    assert _cells(min_volume)[3] == "`null`"
