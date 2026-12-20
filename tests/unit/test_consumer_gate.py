"""Unit tests for the consumer gate (#177): scripts/consumer_corpora.py and the gate
helpers in scripts/preflight_downstream.py. No endpoint is queried; the clone tests use
throw-away git repositories under tmp_path."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS_DIR = Path(__file__).resolve().parents[2] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import consumer_corpora as cc  # noqa: E402
import preflight_downstream as pf  # noqa: E402

XSD_INT = "http://www.w3.org/2001/XMLSchema#integer"


# --------------------------------------------------------------------------- #
# Results and verdicts
# --------------------------------------------------------------------------- #

def _int(n):
    return {"type": "literal", "datatype": XSD_INT, "value": str(n)}


def test_count_of_nothing_is_zero_rows():
    assert pf.summarise_bindings([{"n": _int(0)}]).rows == 0
    assert pf.summarise_bindings([{}]).rows == 0
    assert pf.summarise_bindings([{"n": _int(3)}]).rows == 1
    assert pf.summarise_bindings([{"n": _int(3)}]).numbers == {"n": 3.0}


def test_rows_keep_value_counts_per_column():
    res = pf.summarise_bindings([{"a": {"value": "x"}}, {"a": {"value": "y"}, "b": {"value": "z"}}])
    assert res.rows == 2
    assert res.values == {"a": 2, "b": 1}


@pytest.mark.parametrize("pre,post,verdict", [
    (pf.QueryResult(rows=5), pf.QueryResult(rows=0), "DROPS TO 0"),
    (pf.QueryResult(rows=5), pf.QueryResult(error="HTTP 400"), "NEW ERROR"),
    (pf.QueryResult(rows=0), pf.QueryResult(rows=0), "NOT EXERCISED"),
    (pf.QueryResult(error="x"), pf.QueryResult(rows=3), "BASELINE ERROR"),
    (pf.QueryResult(error="x"), pf.QueryResult(error="y"), "ERROR ON BOTH"),
    (pf.QueryResult(rows=5), pf.QueryResult(rows=5), "OK"),
    (pf.QueryResult(rows=5), pf.QueryResult(rows=4), "LESS"),
])
def test_compare_results(pre, post, verdict):
    assert pf.compare_results(pre, post)[0] == verdict


def test_less_names_emptied_columns_and_lower_counts():
    pre = pf.QueryResult(rows=1, values={"a": 1, "n": 1}, numbers={"n": 10})
    post = pf.QueryResult(rows=1, values={"a": 0, "n": 1}, numbers={"n": 4})
    verdict, detail = pf.compare_results(pre, post)
    assert verdict == "LESS"
    assert "empty now: ?a" in detail and "?n 10 to 4" in detail


def test_prefixes_are_case_sensitive():
    lines = ["PREFIX aopo: <http://aopkb.org/aop_ontology#>", "PREFIX AOPO: <http://example.org/>"]
    out = pf.apply_prefixes("PREFIX aopo: <x#> SELECT * WHERE { ?s ?p ?o }", lines)
    assert out.count("PREFIX aopo:") == 1
    assert "PREFIX AOPO:" in out


def test_legacy_terms():
    q = "SELECT * WHERE { ?a a aopo:KeyEvent ; <http://aopkb.org/aop_ontology#has_key_event> ?k }"
    assert pf.legacy_terms(q) == ["KeyEvent", "has_key_event"]


def _section(verdicts, status="current", problem=""):
    clone = cc.CloneState("o/r", "main", "a" * 40, "2026-12-14", status)
    return {"name": "X", "clone": clone, "problem": problem, "notes": [],
            "results": [{"name": f"q{i}", "verdict": v, "detail": "", "pre": 1, "post": 0,
                         "terms": []} for i, v in enumerate(verdicts)]}


def test_section_verdict():
    assert pf.section_verdict(_section(["OK", "LESS"])) == "PASS"
    assert pf.section_verdict(_section(["OK", "DROPS TO 0"])) == "FAIL"
    assert pf.section_verdict(_section(["OK"], status="stale")) == "NOT VERIFIED"
    assert pf.section_verdict(_section(["OK"], problem="no clone")) == "NOT VERIFIED"
    assert pf.section_verdict(_section([])) == "NOT VERIFIED"


def test_report_lists_broken_queries(tmp_path):
    path = tmp_path / "r.md"
    pf.write_gate_report([_section(["DROPS TO 0", "OK"])], path,
                         {"baseline": "both", "candidate": "aopo"})
    text = path.read_text()
    assert "| X | aaaaaaaa (2026-12-14) | current | 2 | 1 | 0 |" in text
    assert "### Broken on the candidate (1)" in text


# --------------------------------------------------------------------------- #
# Query extraction
# --------------------------------------------------------------------------- #

PY = '''
"""Module docstring: SELECT ?x WHERE { ?x ?p ?o }"""
def f(ke_id):
    """SELECT ?doc WHERE { ?doc ?p ?o }"""
    q = f"""SELECT ?ke WHERE {{ ?ke rdfs:label "{ke_id}" }}"""
    other = "SELECT ?pw WHERE { ?pw a wp:Pathway } # wikipathways"
    plain = "SELECT ?a WHERE { ?a a aopo:AdverseOutcomePathway }"
    unbound = f"SELECT ?a WHERE {{ ?a ?p {thing} }}"
'''


def test_python_queries_skips_docstrings():
    found = cc.python_queries(PY, "m.py")
    assert [q.function for q in found] == ["f"] * 4
    assert found[0].holes() == ["ke_id"]
    assert found[0].render({"ke_id": "KE 18"}).endswith('"KE 18" }')


def test_load_python_corpus_bindings_and_notes(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "m.py").write_text(PY)
    records, notes = cc.load_python_corpus(tmp_path, ("src/*.py",), "S", {"ke_id": ("KE 1", "KE 2")})
    assert len(records) == 3  # two renderings of the f-string, one plain query
    assert any("[KE 2]" in r["name"] for r in records)
    assert any("no example value for thing" in n for n in notes)
    assert any("WikiPathways" in n for n in notes)


def test_snorql_config(tmp_path):
    (tmp_path / "config.js").write_text(
        "var c = { search: { aop: { sparql: 'SELECT ?a WHERE { ' +\n"
        "  '?a a aopo:AdverseOutcomePathway }' }, other: { label: 'x' } } };\n")
    records, _ = cc.load_snorql_config(tmp_path, cc.LoadContext())
    assert records == [{"source": "AOP-Wiki-Snorql-UI", "name": "aop",
                        "query": "SELECT ?a WHERE { ?a a aopo:AdverseOutcomePathway }"}]


def test_example_ttls(tmp_path):
    head = ("@prefix sh: <http://www.w3.org/ns/shacl#> . @prefix dct: <http://purl.org/dc/terms/> .\n"
            "@prefix owl: <http://www.w3.org/2002/07/owl#> . @prefix schema: <https://schema.org/> .\n")
    (tmp_path / "a.ttl").write_text(head + '<#e> dct:identifier "A1" ; sh:select "SELECT ?s WHERE { ?s ?p ?o }" .')
    (tmp_path / "b.ttl").write_text(head + '<#e> owl:deprecated true ; sh:select "SELECT ?s WHERE { ?s ?p ?o }" .')
    (tmp_path / "c.ttl").write_text(head + '<#e> schema:target <https://sparql.wikipathways.org/sparql> ;'
                                    ' sh:select "SELECT ?s WHERE { ?s ?p ?o }" .')
    records, notes = cc.load_example_ttls(tmp_path, cc.LoadContext())
    assert [r["name"] for r in records] == ["A1 a"]
    assert len(notes) == 2


# --------------------------------------------------------------------------- #
# Clones
# --------------------------------------------------------------------------- #

def _git(*args, cwd):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=cwd,
                   check=True, capture_output=True)


@pytest.fixture
def remote_and_clone(tmp_path):
    """A 'remote' repository named AOP-Wiki-Queries and a clone of it."""
    remote = tmp_path / "AOP-Wiki-Queries"
    remote.mkdir()
    _git("init", "-q", "-b", "main", cwd=remote)
    (remote / "q.ttl").write_text("one")
    _git("add", ".", cwd=remote)
    _git("commit", "-q", "-m", "one", cwd=remote)
    clone = tmp_path / "local-name"
    _git("clone", "-q", str(remote), str(clone), cwd=tmp_path)
    (remote / "q.ttl").write_text("two")
    _git("commit", "-q", "-am", "two", cwd=remote)
    return remote, clone


def _head(path):
    return subprocess.run(["git", "-C", str(path), "rev-parse", "HEAD"], capture_output=True,
                          text=True, check=True).stdout.strip()


def test_stale_clone_is_reported(remote_and_clone):
    remote, clone = remote_and_clone
    state = cc.resolve_clone(clone, "o/AOP-Wiki-Queries", mode="check")
    assert state.status == "stale" and not state.verified
    assert state.commit != _head(remote)


def test_fetch_reads_the_remote_commit_without_touching_the_worktree(remote_and_clone, tmp_path):
    remote, clone = remote_and_clone
    state = cc.resolve_clone(clone, "o/AOP-Wiki-Queries", mode="fetch")
    assert state.status == "current" and state.commit == _head(remote)
    assert (clone / "q.ttl").read_text() == "one"  # nothing checked out
    tree = cc.export_tree(clone, state.commit, tmp_path / "tree")
    assert (tree / "q.ttl").read_text() == "two"


def test_offline_is_unverified(remote_and_clone):
    _, clone = remote_and_clone
    assert cc.resolve_clone(clone, "o/AOP-Wiki-Queries", mode="offline").status == "unverified"


def test_wrong_repository_is_refused(remote_and_clone):
    _, clone = remote_and_clone
    with pytest.raises(cc.CorpusError, match="not o/AOP-Wiki-API"):
        cc.resolve_clone(clone, "o/AOP-Wiki-API")


def test_pinned_ref(remote_and_clone):
    _, clone = remote_and_clone
    state = cc.resolve_clone(clone, "o/AOP-Wiki-Queries", ref="HEAD")
    assert state.status == "pinned" and state.commit == _head(clone)


def test_parse_clones(tmp_path):
    cfg = tmp_path / "clones.json"
    cfg.write_text(json.dumps({"AOP-Wiki-API": "../api"}))
    clones = cc.parse_clones(cfg, ["sparql-mcp=/x/mcp"])
    assert clones["AOP-Wiki-API"] == tmp_path / "../api"
    assert clones["sparql-mcp"] == Path("/x/mcp")
    with pytest.raises(cc.CorpusError, match="unknown consumer"):
        cc.parse_clones(None, ["nope=/x"])


def test_consumer_code_failures_are_corpus_errors(tmp_path, monkeypatch):
    """A hung or silent consumer leaves that section unchecked; it must not abort the run."""
    with pytest.raises(cc.CorpusError, match="no JSON"):
        cc._run_in_tree("pass", tmp_path)

    def hang(*args, **kwargs):
        raise subprocess.TimeoutExpired(args[0], kwargs.get("timeout"))

    monkeypatch.setattr(cc.subprocess, "run", hang)
    with pytest.raises(cc.CorpusError, match="300 s"):
        cc._run_in_tree("pass", tmp_path)
    with pytest.raises(cc.CorpusError, match="timed out"):
        cc._git(tmp_path, "fetch")
