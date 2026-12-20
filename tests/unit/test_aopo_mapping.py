"""The published legacy-to-AOPO mapping (#175): current, complete and well-formed."""
import csv
import importlib.util
import io
import pathlib
import re

import pytest
import yaml
from rdflib import Graph, URIRef
from rdflib.namespace import SKOS

from aopwiki_rdf.rdf.aopo import NS_AOPO_LEGACY, NS_AOPO_TERM, AopoRegistry
from aopwiki_rdf.rdf.obo_iris import legacy_maps

ROOT = pathlib.Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location(
    "generate_aopo_mapping", ROOT / "scripts" / "generate_aopo_mapping.py")
gen = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gen)

SSSOM = ROOT / gen.SSSOM_TSV
TTL = ROOT / gen.MAPPING_TTL
REQUIRED_COLUMNS = {"subject_id", "predicate_id", "object_id", "mapping_justification"}


@pytest.fixture(scope="module")
def registry():
    return AopoRegistry()


@pytest.fixture(scope="module")
def sssom_parts():
    text = SSSOM.read_text(encoding="utf-8")
    meta_lines = [line[1:] for line in text.splitlines() if line.startswith("#")]
    body = "\n".join(line for line in text.splitlines() if not line.startswith("#"))
    rows = list(csv.DictReader(io.StringIO(body), delimiter="\t"))
    return yaml.safe_load("\n".join(meta_lines)), rows


def test_outputs_are_current():
    """Fails when vocab/aopo-terms.tsv or the docs changed without re-running the generator."""
    assert gen.stale() == [], "run: PYTHONPATH=src python3 scripts/generate_aopo_mapping.py"


def test_every_legacy_term_is_mapped(registry):
    props, classes = legacy_maps(registry)
    rows = gen.mappings(registry)
    assert len(rows) == len(props) + len(classes) == 58
    assert {(m.name, m.role) for m in rows} == (
        {(n, "predicate") for n in props} | {(n, "class") for n in classes})


def test_stale_detects_an_edited_table(tmp_path):
    for path, text in gen.outputs().items():
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_text(text, encoding="utf-8")
    assert gen.stale(base=tmp_path) == []
    schema = tmp_path / gen.SCHEMA_MD
    schema.write_text(schema.read_text().replace(
        "| `AOPO:0100031` | has key event |", "| `AOPO:0100032` | has key event |"))
    (tmp_path / gen.MAPPING_TTL).unlink()
    assert gen.stale(base=tmp_path) == [gen.SCHEMA_MD.as_posix(), gen.MAPPING_TTL.as_posix()]


def test_replace_table_needs_both_markers_once():
    with pytest.raises(ValueError):
        gen.replace_table("no markers here", "x")
    doc = f"a\n{gen.TABLE_BEGIN}\nold\n{gen.TABLE_END}\nb"
    assert gen.replace_table(doc, "NEW") == "a\nNEW\nb"


def test_sssom_metadata(sssom_parts):
    meta, _ = sssom_parts
    for key in ("curie_map", "mapping_set_id", "license"):
        assert meta.get(key), key
    assert meta["curie_map"]["aopo"] == NS_AOPO_LEGACY
    assert meta["curie_map"]["AOPO"] == NS_AOPO_TERM
    assert meta["license"].startswith("https://")


def test_sssom_rows(sssom_parts):
    meta, rows = sssom_parts
    assert len(rows) == 58
    assert REQUIRED_COLUMNS <= set(rows[0])
    prefixes = set(meta["curie_map"])
    seen = set()
    for row in rows:
        assert None not in row.values() and None not in row, row  # no ragged lines
        assert re.fullmatch(r"aopo:[A-Za-z_]+", row["subject_id"]), row
        assert re.fullmatch(r"AOPO:\d{7}", row["object_id"]), row
        assert row["predicate_id"] == "skos:exactMatch"
        assert row["mapping_justification"] == "semapv:ManualMappingCuration"
        for col in ("subject_id", "predicate_id", "object_id", "mapping_justification"):
            assert row[col].split(":")[0] in prefixes, (col, row[col])
        assert row["subject_type"] in {"owl class", "rdf property"}
        assert row["object_type"] in {"owl class", "owl object property", "owl data property"}
        assert (row["subject_type"] == "owl class") == (row["object_type"] == "owl class"), row
        key = (row["subject_id"], row["subject_type"])
        assert key not in seen, key
        seen.add(key)


def test_sssom_agrees_with_registry(registry, sssom_parts):
    _, rows = sssom_parts
    by_id = {r["aopo_id"]: r for r in registry.terms.values()}
    for row in rows:
        assert row["object_id"] in by_id, row["object_id"]
        assert row["object_label"] == by_id[row["object_id"]]["label"].replace("_", " ")


def test_ttl_holds_the_same_pairs(sssom_parts):
    _, rows = sssom_parts
    graph = Graph().parse(TTL, format="turtle")
    expanded = {(URIRef(NS_AOPO_LEGACY + r["subject_id"][5:]),
                 URIRef(NS_AOPO_TERM + r["object_id"][5:])) for r in rows}
    assert set(graph.subject_objects(SKOS.exactMatch)) == expanded
    assert len(graph) == len(expanded)
