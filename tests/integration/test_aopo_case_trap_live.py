"""The aopo:/AOPO: examples in the docs, asked of the public endpoint (#172, #175).

Read-only, and opt-in because it depends on the live data: set AOPWIKI_ENDPOINT_TESTS=1.
The queries are taken from the docs, so the test fails when the docs stop matching the
endpoint, for instance once a release drops the legacy names.
"""
import json
import os
import pathlib
import re
import urllib.parse
import urllib.request

import pytest

ENDPOINT = os.environ.get("AOPWIKI_ENDPOINT", "https://aopwiki.rdf.bigcat-bioinformatics.org/sparql")
DOCS = pathlib.Path(__file__).resolve().parents[2] / "docs"

pytestmark = pytest.mark.skipif(
    os.environ.get("AOPWIKI_ENDPOINT_TESTS") != "1",
    reason="set AOPWIKI_ENDPOINT_TESTS=1 to query the public endpoint")


def ask(query: str) -> set[tuple]:
    data = urllib.parse.urlencode({"query": query}).encode()
    req = urllib.request.Request(
        ENDPOINT, data=data, headers={"Accept": "application/sparql-results+json"})
    with urllib.request.urlopen(req, timeout=120) as resp:
        result = json.load(resp)
    return {tuple(sorted((k, v["value"]) for k, v in b.items()))
            for b in result["results"]["bindings"]}


def blocks(doc: str, start: str, end: str | None = None) -> list[str]:
    """The ```sparql blocks of ``doc`` between the heading ``start`` and ``end``."""
    text = (DOCS / doc).read_text(encoding="utf-8")
    section = text.split(start, 1)[1]
    if end:
        section = section.split(end, 1)[0]
    return re.findall(r"```sparql\n(.*?)```", section, flags=re.S)


def both_prefixes(query: str) -> str:
    head = ("PREFIX aopo: <http://aopkb.org/aop_ontology#>\n"
            "PREFIX AOPO: <http://purl.obolibrary.org/obo/AOPO_>\n")
    return head + re.sub(r"^PREFIX (aopo|AOPO): .*\n", "", query, flags=re.M)


def test_worked_example_same_rows_both_ways():
    legacy, current = blocks("sparql-examples.md", "## 12. The same question on")
    rows = ask(legacy)
    assert rows, "the example returns nothing on the legacy names"
    assert ask(current) == rows


def test_wrong_case_returns_nothing():
    legacy, current = blocks("sparql-examples.md", "## 12. The same question on")
    # the AOPO id under the legacy prefix, and the legacy name under the AOPO prefix
    assert ask(both_prefixes(current.replace("AOPO:0100036", "aopo:0100036"))) == set()
    assert ask(both_prefixes(legacy.replace(
        "aopo:has_molecular_initiating_event", "AOPO:has_molecular_initiating_event"))) == set()


def test_migration_before_and_after_agree():
    before, after = blocks("schema.md", "### Migrating from", "#### Trap 1")
    rows = ask(before)
    assert rows and ask(after) == rows


def test_individual_by_iri_and_by_wording_agree():
    by_iri, by_wording = blocks("schema.md", "#### Trap 2", "Where the string went")[:2]
    n = ask(by_iri)
    assert n and n != {(("n", "0"),)}
    assert ask(by_wording) == n
    as_string = by_iri.replace("AOPO:0100027 AOPO:0300012", 'AOPO:0100027 "High"')
    assert ask(as_string) == {(("n", "0"),)}
