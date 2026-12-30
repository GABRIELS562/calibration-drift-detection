"""Every alert has a runbook, and every runbook says what it means and what to do."""

import re
from pathlib import Path
from typing import Final

ROOT: Final = Path(__file__).resolve().parents[1]
RULES: Final = ROOT / "deploy" / "chart" / "templates" / "prometheusrule.yaml"
RUNBOOKS: Final = ROOT / "docs" / "runbooks"
REQUIRED_SECTIONS: Final = ("## What it means", "## What to do")


def _alert_blocks() -> dict[str, str]:
    text = RULES.read_text()
    starts = list(re.finditer(r"- alert: (\w+)", text))
    return {
        m.group(1): text[m.start() : (starts[i + 1].start() if i + 1 < len(starts) else None)]
        for i, m in enumerate(starts)
    }


def test_there_is_exactly_one_runbook_per_alert() -> None:
    runbooks = {p.stem for p in RUNBOOKS.glob("*.md")} - {"README"}

    assert runbooks == set(_alert_blocks())


def test_every_runbook_says_what_it_means_and_what_to_do() -> None:
    for name in _alert_blocks():
        text = (RUNBOOKS / f"{name}.md").read_text()
        assert text.startswith(f"# {name}\n"), name
        for section in REQUIRED_SECTIONS:
            assert section in text, f"{name}: missing {section!r}"


def test_every_alert_links_to_its_runbook() -> None:
    for name, block in _alert_blocks().items():
        assert f'runbook_url: "{{{{ .Values.runbookBaseUrl }}}}/{name}.md"' in block, name


def test_the_runbook_index_lists_every_alert() -> None:
    index = (RUNBOOKS / "README.md").read_text()

    for name in _alert_blocks():
        assert f"[{name}]({name}.md)" in index, name
