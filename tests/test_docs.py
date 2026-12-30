"""The reader-facing documents must stay true to the repository.

Every relative link resolves, every test a document cites as proof exists,
every ADR is indexed, and no page claims compliance the project cannot have.
"""

import ast
import re
from pathlib import Path
from typing import Final

import pytest

ROOT: Final = Path(__file__).resolve().parents[1]
DOCS: Final = sorted([ROOT / "README.md", *(ROOT / "docs").rglob("*.md")])
LINK: Final = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")
CITED_TEST: Final = re.compile(r"`(test_[a-z0-9_]+)`")
# "Object Lock in compliance mode" is the name of an S3 setting, not a claim.
OVERCLAIM: Final = re.compile(
    r"\b(compliant|complies|in compliance(?! mode)|satisf(y|ies) (the )?(iso|gamp|17025))\b",
    re.I,
)
PROOF_PAGES: Final = ("README.md", "docs/control-mapping.md")


def _rel(path: Path) -> str:
    return str(path.relative_to(ROOT))


def _test_names() -> set[str]:
    names = set()
    for path in (ROOT / "tests").rglob("test_*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.FunctionDef) and node.name.startswith("test_"):
                names.add(node.name)
    return names


def _anchors(path: Path) -> set[str]:
    """GitHub's heading anchors: lower-case, punctuation dropped, spaces to hyphens."""
    headings = re.findall(r"^#{1,6} (.+)$", path.read_text(), re.M)
    return {re.sub(r"[^\w\- ]", "", h).strip().lower().replace(" ", "-") for h in headings}


@pytest.mark.parametrize("page", DOCS, ids=_rel)
def test_every_relative_link_resolves(page: Path) -> None:
    for target in LINK.findall(page.read_text()):
        if re.match(r"[a-z]+:", target) or target.startswith("#"):
            continue
        file_part, _, anchor = target.partition("#")
        resolved = (page.parent / file_part).resolve()
        assert resolved.exists(), f"{_rel(page)}: broken link {target}"
        if anchor and resolved.suffix == ".md":
            assert anchor in _anchors(resolved), f"{_rel(page)}: no heading #{anchor}"


@pytest.mark.parametrize("page", PROOF_PAGES)
def test_every_test_cited_as_proof_exists(page: str) -> None:
    cited = set(CITED_TEST.findall((ROOT / page).read_text()))
    assert cited, f"{page} cites no tests"
    assert not cited - _test_names(), f"{page} cites missing tests"


def test_every_adr_is_in_the_index() -> None:
    index = (ROOT / "docs" / "adr" / "README.md").read_text()
    for adr in sorted((ROOT / "docs" / "adr").glob("0*.md")):
        assert f"]({adr.name})" in index, adr.name


@pytest.mark.parametrize("page", DOCS, ids=_rel)
def test_no_page_claims_compliance(page: str) -> None:
    match = OVERCLAIM.search(page.read_text())
    assert match is None, f"{_rel(page)}: '{match and match.group(0)}' (say 'designed to support')"
