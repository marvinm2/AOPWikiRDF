"""scripts/build_aopo_registry.py and the AOPO version in the VoID (#178)."""

import importlib.util
import pathlib

import pytest
from rdflib import Graph, URIRef

from aopwiki_rdf.rdf import aopo_provenance
from run_conversion import build_config

ROOT = pathlib.Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "build_aopo_registry", ROOT / "scripts" / "build_aopo_registry.py")
reg = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(reg)

COMMIT = "c" * 40
OWL_HEAD = """<?xml version="1.0"?>
<rdf:RDF xmlns:owl="http://www.w3.org/2002/07/owl#"
  xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"
  xmlns:rdfs="http://www.w3.org/2000/01/rdf-schema#"
  xmlns:obo="http://purl.obolibrary.org/obo/">
 <owl:Ontology rdf:about="http://purl.obolibrary.org/obo/aopo.owl">
  <owl:versionIRI rdf:resource="http://purl.obolibrary.org/obo/aopo/releases/2026-12-16/aopo.owl"/>
  <owl:versionInfo>2026-12-16</owl:versionInfo>
 </owl:Ontology>
"""


def _term(ident, kind, label, definition="", extra=""):
    tag = {"class": "owl:Class", "object_property": "owl:ObjectProperty",
           "data_property": "owl:DatatypeProperty"}[kind]
    d = f"<obo:IAO_0000115>{definition}</obo:IAO_0000115>" if definition else ""
    return (f'<{tag} rdf:about="http://purl.obolibrary.org/obo/AOPO_{ident}">'
            f"<rdfs:label>{label}</rdfs:label>{d}{extra}</{tag}>\n")


def _owl(tmp_path, drop=(), deprecate=(), relabel=None):
    """A tiny aopo.owl holding every non-individual term the converter emits."""
    relabel = relabel or {}
    body = []
    for ident, (local, _, _) in reg.EMISSION.items():
        if ident in drop or ident in reg.pending_ids():
            continue
        kind = "class" if local[0].isupper() else "object_property"
        extra = ("<owl:deprecated rdf:datatype=\"http://www.w3.org/2001/XMLSchema#boolean\">"
                 "true</owl:deprecated>" if ident in deprecate else "")
        label = relabel.get(ident, local.replace("_", " "))
        body.append(_term(ident.split(":")[1], kind, label, f"def of {local}", extra))
    for ident in reg.BORROWED_MAPPINGS:
        if ident not in reg.pending_ids():
            body.append(_term(ident.split(":")[1], "data_property", f"field {ident}"))
    path = tmp_path / "aopo.owl"
    path.write_text(OWL_HEAD + "".join(body) + "</rdf:RDF>\n", encoding="utf-8")
    return path


def _run(tmp_path, owl, *extra):
    out = tmp_path / "aopo-terms.tsv"
    rc = reg.main(["--owl", str(owl), "--commit", COMMIT, "-o", str(out), *extra])
    return rc, out


def test_committed_registry_is_reproducible_offline_from_its_header():
    header, rows = reg.read_registry(reg.REGISTRY)
    assert reg.SHA.fullmatch(header["ontology_commit"])
    assert header["ontology_version_iri"].startswith("http://purl.obolibrary.org/obo/aopo/")
    assert len(rows) == 170


def test_build_writes_provenance_header_and_keeps_curated_columns(tmp_path):
    rc, out = _run(tmp_path, _owl(tmp_path))
    assert rc == 0
    header, rows = reg.read_registry(out)
    assert header["ontology_commit"] == COMMIT
    assert header["ontology_version_info"] == "2026-12-16"
    assert header["ontology_source"].endswith(f"/{COMMIT}/aopo.owl")
    row = rows["AOPO:0100061"]
    assert row["emitted_iri"] == reg.LEGACY + "has_biological_event"
    assert row["beside"] == "aopo:hasBiologicalEvent" and row["status"] == "new"
    assert row["legacy_alias"] == "hasBiologicalEvent"
    assert row["definition"] == "def of has_biological_event"
    # pending terms not in the ontology stay as proposed rows
    assert rows["AOPO:0300050"]["status"] == "proposed"
    assert rows["AOPO:0200046"]["status"] == "mapping-close"


def test_the_registry_loads_in_the_converter(tmp_path):
    from aopwiki_rdf.rdf.aopo import AopoRegistry
    _, out = _run(tmp_path, _owl(tmp_path))
    registry = AopoRegistry(out)
    assert registry.curie("AOPO:0100031") == "aopo:has_key_event"


def test_missing_emitted_term_fails_and_writes_nothing(tmp_path, capsys):
    rc, out = _run(tmp_path, _owl(tmp_path, drop={"AOPO:0100031"}))
    assert rc == 1 and not out.exists()
    assert "AOPO:0100031" in capsys.readouterr().err


def test_deprecated_emitted_term_fails(tmp_path, capsys):
    rc, out = _run(tmp_path, _owl(tmp_path, deprecate={"AOPO:0000105"}))
    assert rc == 1 and not out.exists()
    assert "deprecated" in capsys.readouterr().err


def test_changed_label_is_reported_not_fatal(tmp_path, capsys):
    _run(tmp_path, _owl(tmp_path))
    capsys.readouterr()
    report = tmp_path / "report.md"
    rc, out = _run(tmp_path, _owl(tmp_path, relabel={"AOPO:0000105": "key event (new)"}),
                   "--report", str(report))
    assert rc == 0
    assert "AOPO:0000105 label: 'KeyEvent' -> 'key event (new)'" in report.read_text()
    assert reg.read_registry(out)[1]["AOPO:0000105"]["label"] == "key event (new)"


def test_check_mode_signals_a_change_without_writing(tmp_path):
    _run(tmp_path, _owl(tmp_path))
    before = (tmp_path / "aopo-terms.tsv").read_text()
    rc, out = _run(tmp_path, _owl(tmp_path, relabel={"AOPO:0000105": "x"}), "--check")
    assert rc == 2 and out.read_text() == before
    rc, _ = _run(tmp_path, _owl(tmp_path), "--check")
    assert rc == 0


def test_only_a_new_commit_is_not_a_change(tmp_path, monkeypatch):
    _run(tmp_path, _owl(tmp_path))
    gh_out = tmp_path / "gh"
    monkeypatch.setenv("GITHUB_OUTPUT", str(gh_out))
    reg.main(["--owl", str(_owl(tmp_path)), "--commit", "d" * 40,
              "-o", str(tmp_path / "aopo-terms.tsv")])
    assert "changed=false" in gh_out.read_text()


def test_pending_term_in_the_ontology_takes_its_label(tmp_path, capsys):
    owl = _owl(tmp_path)
    text = owl.read_text().replace("</rdf:RDF>", (
        '<owl:NamedIndividual rdf:about="http://purl.obolibrary.org/obo/AOPO_0300050">'
        '<rdf:type rdf:resource="http://purl.obolibrary.org/obo/AOPO_0000242"/>'
        "<rdfs:label>adult life stage</rdfs:label>"
        "<obo:IAO_0000115>An adult.</obo:IAO_0000115></owl:NamedIndividual></rdf:RDF>"))
    owl.write_text(text)
    rc, out = _run(tmp_path, owl)
    row = reg.read_registry(out)[1]["AOPO:0300050"]
    assert rc == 0
    assert (row["label"], row["definition"], row["status"]) == ("adult life stage", "An adult.", "new")
    assert row["aopwiki_literal"] == "Adult|Adults" and row["local_name"] == "adult"
    assert "drop it from PENDING_*" in capsys.readouterr().err


def test_resolve_commit_passes_a_full_sha_through():
    assert reg.resolve_commit(COMMIT) == COMMIT


# -- VoID ---------------------------------------------------------------------
def test_void_turtle_from_the_committed_header_parses():
    header = aopo_provenance.registry_provenance()
    text = "@prefix x: <http://example.org/> .\n" + aopo_provenance.aopo_void_turtle(header)
    g = Graph().parse(data=text, format="turtle")
    version = URIRef(header["ontology_version_iri"])
    assert (URIRef(aopo_provenance.DATASET),
            URIRef(aopo_provenance.PAV + "importedFrom"), version) in g
    assert (URIRef(header["ontology_iri"]),
            URIRef(aopo_provenance.DCTERMS + "hasVersion"), version) in g
    assert len(g) == 4


def test_void_turtle_is_empty_without_a_version():
    assert aopo_provenance.aopo_void_turtle({"ontology_commit": COMMIT}) == ""


def test_append_keeps_the_void_parseable(tmp_path):
    void = tmp_path / "void.ttl"
    void.write_text("@prefix : <https://aopwiki.rdf.bigcat-bioinformatics.org/> .\n"
                    ":AOPWikiRDF a <http://rdfs.org/ns/void#Dataset> .\n")
    assert aopo_provenance.append_aopo_provenance(void) == 3
    assert len(Graph().parse(void, format="turtle")) == 5


def test_cli_flag_is_off_by_default_and_needs_aopo_terms():
    assert build_config([]).aopo_void_provenance is False
    assert build_config(["--aopo-terms", "--aopo-void-provenance"]).aopo_void_provenance
    with pytest.raises(SystemExit):
        build_config(["--aopo-void-provenance"])


def test_line_breaks_from_upstream_cannot_break_the_tsv(tmp_path):
    """A label or versionInfo with a line break or tab stays on one header line or row."""
    owl = _owl(tmp_path, relabel={"AOPO:0100061": "has\nbiological\tevent"})
    owl.write_text(owl.read_text(encoding="utf-8").replace(
        "<owl:versionInfo>2026-12-16</owl:versionInfo>",
        "<owl:versionInfo>2026-12-16\nnot a header</owl:versionInfo>"), encoding="utf-8")
    rc, out = _run(tmp_path, owl)
    assert rc == 0
    header, rows = reg.read_registry(out)
    assert header["ontology_version_info"] == "2026-12-16 not a header"
    assert rows["AOPO:0100061"]["label"] == "has biological event"
    assert all(line.startswith("#") or line.count("\t") == len(reg.COLUMNS) - 1
               for line in out.read_text(encoding="utf-8").splitlines())
