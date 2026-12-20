#!/usr/bin/env python3
"""The SPARQL queries of every AOP-Wiki RDF consumer, read from local clones (#177).

``preflight_downstream.py --clones ...`` runs them against two endpoints. This module
only collects them:

1. ``resolve_clone`` pins each clone to a commit of its remote default branch. It
   compares that commit with the remote, so a stale clone is reported, never used
   silently. The working tree is never read: files come from ``git archive <commit>``.
2. One loader per consumer turns the archived files into records
   ``{source, name, query}`` plus notes on every query it could not extract.

Nothing is checked out, pulled or written in a clone, apart from ``git fetch`` updating
its remote-tracking refs (``--clone-check check`` avoids that too).

The AOP-Wiki-API, sparql-mcp and dashboard loaders import or run that repository's own
code, so the rendered queries are the ones it sends. Point them at trusted clones only.
"""

from __future__ import annotations

import ast
import gzip
import io
import itertools
import json
import os
import re
import subprocess
import sys
import tarfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

DATA_GRAPH = "http://aopwiki.org/"
VOID_GRAPH = "http://aopwiki.org/void"
VERSION_GRAPH_PREFIX = "http://aopwiki.org/graph/"


class CorpusError(RuntimeError):
    """A clone or its queries could not be read."""


# --------------------------------------------------------------------------- #
# Clones: which commit, and is it the current one?
# --------------------------------------------------------------------------- #

@dataclass
class CloneState:
    """The commit a consumer's queries were read from."""

    repo: str
    ref: str
    commit: str
    date: str
    status: str  # current | stale | unverified | pinned
    detail: str = ""

    @property
    def verified(self) -> bool:
        return self.status in ("current", "pinned")


def _git(path: Path, *args: str, binary: bool = False, timeout: int = 120):
    # Never prompt for credentials: an unreachable remote has to fail, not hang.
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
    try:
        proc = subprocess.run(["git", "-C", str(path), *args], capture_output=True,
                              timeout=timeout, env=env)
    except subprocess.TimeoutExpired:
        raise CorpusError(f"git {args[0]} timed out after {timeout} s") from None
    if proc.returncode:
        lines = proc.stderr.decode("utf-8", "replace").strip().splitlines()
        raise CorpusError(f"git {args[0]} failed: {lines[-1] if lines else proc.returncode}")
    return proc.stdout if binary else proc.stdout.decode("utf-8").strip()


def _repo_name(url: str) -> str:
    return re.sub(r"\.git$", "", url.rstrip("/")).replace("\\", "/").rsplit("/", 1)[-1]


def resolve_clone(path, repo: str, mode: str = "fetch", ref: str | None = None) -> CloneState:
    """Pin the clone at ``path`` to a commit and say whether that commit is current.

    ``mode``: ``fetch`` (default) updates ``origin/<default branch>`` when the remote has
    moved; ``check`` only asks the remote and reports ``stale``; ``offline`` does not ask
    and reports ``unverified``. ``ref`` pins any ref, e.g. a consumer's port branch.
    """
    path = Path(path).expanduser()
    if not path.is_dir():
        raise CorpusError(f"no clone of {repo} at the configured path")
    # A folder name says nothing: one local "AOPWikiSNORQL" is a clone of AOP-Wiki-Queries.
    found = _repo_name(_git(path, "remote", "get-url", "origin"))
    if found.lower() != repo.rsplit("/", 1)[-1].lower():
        raise CorpusError(f"configured path is a clone of {found}, not {repo}")

    def state(commit_ref: str, label: str, status: str, detail: str = "") -> CloneState:
        commit = _git(path, "rev-parse", "--verify", f"{commit_ref}^{{commit}}")
        date = _git(path, "show", "-s", "--format=%cs", commit)
        return CloneState(repo, label, commit, date, status, detail)

    if ref:
        return state(ref, ref, "pinned", "ref given on the command line")

    branch = remote_sha = None
    problem = "remote not asked (offline)"
    if mode != "offline":
        try:
            out = _git(path, "ls-remote", "--symref", "origin", "HEAD")
            branch = re.search(r"^ref: refs/heads/(\S+)\s+HEAD$", out, re.M).group(1)
            remote_sha = re.search(r"^([0-9a-f]{40,64})\s+HEAD$", out, re.M).group(1)
        except (CorpusError, AttributeError, subprocess.TimeoutExpired) as exc:
            problem = f"remote not reachable ({str(exc) or type(exc).__name__})"
    if branch is None:
        for candidate in ("main", "master"):
            try:
                return state(f"refs/remotes/origin/{candidate}", candidate, "unverified", problem)
            except CorpusError:
                continue
        raise CorpusError(f"{repo}: no origin/main or origin/master in the clone")

    tracking = f"refs/remotes/origin/{branch}"
    try:
        local_sha = _git(path, "rev-parse", "--verify", tracking)
    except CorpusError:
        local_sha = None
    if local_sha != remote_sha and mode == "fetch":
        _git(path, "fetch", "--quiet", "origin", f"+refs/heads/{branch}:{tracking}", timeout=600)
        # Read the commit the remote named, even if a push landed in between.
        return state(remote_sha, branch, "current", "clone was behind, fetched")
    if local_sha is None:
        raise CorpusError(f"{repo}: origin/{branch} was never fetched")
    if local_sha != remote_sha:
        return state(tracking, branch, "stale", f"remote is at {remote_sha[:8]}")
    return state(tracking, branch, "current")


def export_tree(path, commit: str, dest: Path, subpaths: tuple[str, ...] = ()) -> Path:
    """Unpack ``commit`` (optionally only ``subpaths``) into ``dest``."""
    dest.mkdir(parents=True, exist_ok=True)
    data = _git(Path(path).expanduser(), "archive", "--format=tar", commit, "--", *subpaths,
                binary=True, timeout=600)
    with tarfile.open(fileobj=io.BytesIO(data)) as tar:
        tar.extractall(dest, filter="data")
    return dest


# --------------------------------------------------------------------------- #
# Generic extraction: queries written as Python strings
# --------------------------------------------------------------------------- #

_IS_QUERY = re.compile(r"\b(?:SELECT|ASK|CONSTRUCT|DESCRIBE)\b[\s\S]*\{[\s\S]*\?\w", re.I)
_OTHER_ENDPOINT = re.compile(r"wikipathways", re.I)
_HOLE = "\x00"


@dataclass
class PyQuery:
    """A query literal in a Python file; ``parts`` alternates text and expressions."""

    file: str
    line: int
    function: str
    parts: list[tuple[str, str]]  # ("text", literal) or ("expr", source of the placeholder)

    @property
    def site(self) -> str:
        return f"{self.file}:{self.line} {self.function}".strip()

    def holes(self) -> list[str]:
        return list(dict.fromkeys(v for kind, v in self.parts if kind == "expr"))

    def render(self, values: dict[str, str]) -> str:
        return "".join(v if kind == "text" else values[v] for kind, v in self.parts)

    def pattern(self) -> re.Pattern:
        return re.compile("".join(re.escape(v) if kind == "text" else r"[\s\S]*?"
                                  for kind, v in self.parts))


def python_queries(source: str, file: str) -> list[PyQuery]:
    """Every SPARQL string (plain or f-string) in Python ``source``, docstrings excluded."""
    tree = ast.parse(source)
    skip: set[int] = set()
    owner: dict[int, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Module)):
            if node.body and isinstance(node.body[0], ast.Expr):
                skip.add(id(node.body[0].value))
            if not isinstance(node, (ast.ClassDef, ast.Module)):
                for child in ast.walk(node):  # outer functions first, so the inner name wins
                    owner[id(child)] = node.name
        if isinstance(node, ast.JoinedStr):
            skip.update(id(c) for c in ast.walk(node) if c is not node)
    found = []
    for node in ast.walk(tree):
        if id(node) in skip:
            continue
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            parts = [("text", node.value)]
        elif isinstance(node, ast.JoinedStr):
            parts = [("text", v.value) if isinstance(v, ast.Constant) else ("expr", ast.unparse(v.value))
                     for v in node.values]
        else:
            continue
        if _IS_QUERY.search("".join(v if kind == "text" else _HOLE for kind, v in parts)):
            found.append(PyQuery(file, node.lineno, owner.get(id(node), ""), parts))
    return sorted(found, key=lambda q: q.line)


def load_python_corpus(root: Path, globs: tuple[str, ...], source: str,
                       bindings: dict[str, tuple[str, ...]]) -> tuple[list[dict], list[str]]:
    """Queries in the Python files under ``root`` matching ``globs``.

    ``bindings`` gives example values for f-string placeholders, by their source text; a
    placeholder with several values yields one record per value. Queries with a
    placeholder that has no value are listed in the notes instead of being dropped.
    """
    records, notes, other = [], [], 0
    for path in sorted({p for g in globs for p in root.glob(g)}):
        for q in python_queries(path.read_text(encoding="utf-8"), path.relative_to(root).as_posix()):
            text = "".join(v for kind, v in q.parts if kind == "text")
            if _OTHER_ENDPOINT.search(text) and not re.search(r"\bSERVICE\b", text):
                other += 1
                continue
            holes = q.holes()
            missing = [h for h in holes if h not in bindings]
            if missing:
                notes.append(f"not run, no example value for {', '.join(missing)}: {q.site}")
                continue
            for combo in itertools.product(*(bindings[h] for h in holes)):
                suffix = f" [{', '.join(combo)}]" if len(holes) and any(len(bindings[h]) > 1 for h in holes) else ""
                records.append({"source": source, "name": q.site + suffix,
                                "query": q.render(dict(zip(holes, combo)))})
    if other:
        notes.append(f"{other} queries for the WikiPathways endpoint left out")
    return records, notes


# --------------------------------------------------------------------------- #
# Loaders, one per consumer
# --------------------------------------------------------------------------- #

@dataclass
class LoadContext:
    """What the loaders need besides the files."""

    version: str = ""             # date of the versioned graph (dashboard)
    versioned_endpoint: str = ""  # baseline endpoint holding that graph
    workdir: Path = field(default_factory=Path)


def load_example_ttls(root: Path, _ctx: LoadContext) -> tuple[list[dict], list[str]]:
    """AOP-Wiki-Queries: the query of every ``sh:SPARQLExecutable`` example."""
    from rdflib import Graph, Namespace, URIRef
    from rdflib.namespace import DCTERMS, OWL
    sh = Namespace("http://www.w3.org/ns/shacl#")
    target = URIRef("https://schema.org/target")
    records, notes = [], []
    for path in sorted(root.rglob("*.ttl")):
        graph = Graph().parse(path, format="turtle")
        for form in (sh.select, sh.ask, sh.construct, sh.describe):
            for example, query in graph.subject_objects(form):
                ident = graph.value(example, DCTERMS.identifier) or path.stem
                endpoint = str(graph.value(example, target) or "")
                if str(graph.value(example, OWL.deprecated)).lower() in ("true", "1"):
                    notes.append(f"deprecated example left out: {ident}")
                elif endpoint and "aopwiki" not in endpoint:
                    notes.append(f"example for another endpoint left out: {ident}")
                else:
                    records.append({"source": "AOP-Wiki-Queries", "name": f"{ident} {path.stem}",
                                    "query": str(query)})
    return records, notes


_JS_STRING = r"(?:'(?:\\.|[^'\\\n])*'|\"(?:\\.|[^\"\\\n])*\")"
_JS_QUERY = re.compile(rf"\b(sparql|query)\s*:\s*({_JS_STRING}(?:\s*\+\s*{_JS_STRING})*)")


def load_snorql_config(root: Path, _ctx: LoadContext) -> tuple[list[dict], list[str]]:
    """AOP-Wiki-Snorql-UI: the ``sparql:`` / ``query:`` strings in ``config.js``."""
    text = (root / "config.js").read_text(encoding="utf-8")
    records = []
    for match in _JS_QUERY.finditer(text):
        # The escapes used here (\n, \", \\) mean the same in JS and Python.
        query = "".join(ast.literal_eval(s) for s in re.findall(_JS_STRING, match.group(2)))
        if _IS_QUERY.search(query):
            block = re.findall(r"([\w.]+)\s*:\s*\{", text[:match.start()])
            records.append({"source": "AOP-Wiki-Snorql-UI", "name": block[-1] if block else "query",
                            "query": query})
    return records, []


# Example IDs. They only have to exist: a query that finds nothing on the baseline is
# reported as "not exercised", so an ID that disappears from AOP-Wiki shows up there.
_IDS = "https://identifiers.org/"

_BUILDER_BINDINGS = {
    "aop_label": ("AOP 37",),
    "ke_number": ("18",),
    "ke_id": ("KE 18",),
    # scripts/capture_source_versions.py asks for the newest AOP, then the newest KE
    "type_iri": ("http://aopkb.org/aop_ontology#AdverseOutcomePathway",
                 "http://aopkb.org/aop_ontology#KeyEvent"),
}
_ANALYSER_BINDINGS = {"values_clause": (f"<{_IDS}aop/37> <{_IDS}aop/3>",)}


def load_builder(root: Path, _ctx: LoadContext):
    """molAOP-builder: every AOP-Wiki query string in ``scripts/`` and ``src/``."""
    return load_python_corpus(root, ("scripts/**/*.py", "src/**/*.py"), "molAOP-builder", _BUILDER_BINDINGS)


def load_analyser(root: Path, _ctx: LoadContext):
    """molAOP-analyser: every AOP-Wiki query string in ``services/``."""
    return load_python_corpus(root, ("services/**/*.py",), "molAOP-analyser", _ANALYSER_BINDINGS)


def _run_in_tree(code: str, root: Path, *args: str) -> dict:
    """Run ``code`` with the archived tree importable; it prints one JSON object."""
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    try:
        proc = subprocess.run([sys.executable, "-c", code, str(root), *args], capture_output=True,
                              text=True, cwd=root, env=env, timeout=300)
    except subprocess.TimeoutExpired:
        raise CorpusError("its own code did not finish within 300 s") from None
    if proc.returncode:
        raise CorpusError("its own code did not run: " + (proc.stderr.strip().splitlines() or ["?"])[-1])
    lines = proc.stdout.strip().splitlines()
    try:
        return json.loads(lines[-1])
    except (IndexError, ValueError):
        raise CorpusError("its own code printed no JSON result") from None


# Renders each template with AOP-Wiki-API's own loader: once with its required
# parameters, then once per optional parameter and per flag, because those switch extra
# patterns on. compat/ templates take the defaults of the API's compat registry.
_API_CODE = r'''
import json, sys
sys.path.insert(0, sys.argv[1])
from pathlib import Path
from app import vocab
from app.compat import registry
from app.sparql.loader import QueryLoader
from app.sparql.terms import Int, Iri, IriList, Lit, LitList
IDS = "https://identifiers.org/"
OBO = "http://purl.obolibrary.org/obo/"
SAMPLES = {
    "aop": IDS + "aop/37", "aops": [IDS + "aop/37", IDS + "aop/3"], "aop_number": 37,
    "ke": IDS + "aop.events/227", "kes": [IDS + "aop.events/227", IDS + "aop.events/18"],
    "mie": IDS + "aop.events/18", "ao": IDS + "aop.events/341",
    "upstream": IDS + "aop.events/227", "downstream": IDS + "aop.events/1170",
    "ker": IDS + "aop.relationships/1229", "kers": [IDS + "aop.relationships/1229"],
    "stressor": IDS + "aop.stressor/11", "stressors": [IDS + "aop.stressor/11"],
    "chemical": IDS + "cas/83-79-4", "chemicals": [IDS + "cas/83-79-4"], "chebi": "16605",
    "inchikey": IDS + "inchikey/JUVIOZPCNVVQFO-HBGVWJBISA-N",
    "xrefs": [IDS + "chebi/CHEBI:28201", IDS + "wikidata/Q412388"],
    "gene": IDS + "hgnc/348", "symbol": "AHR", "text": "fibrosis", "q": "liver",
    "level": "Molecular", "status": "WPHA/WNT Endorsed", "modified_since": "2020-01-01",
    "taxon": "http://purl.bioontology.org/ontology/NCBITAXON/10116",
    "organ": OBO + "UBERON_0002107", "cell_type": OBO + "CL_0000182",
    "dataset": "https://aopwiki.rdf.bigcat-bioinformatics.org/AOPWikiRDF",
    "limit": 50, "offset": 0,
}
BY_TEMPLATE = {
    "chemicals/": {"q": "rotenone"}, "stressors/": {"q": "phthalate"}, "genes/": {"q": "ppar"},
    "key_events/mies": {"ke": IDS + "aop.events/341"},
    "key_events/adverse_outcomes": {"ke": IDS + "aop.events/18"},
    "key_events/upstream": {"kes": [IDS + "aop.events/1170"]},
}
TYPES = {"aop/37": "AOP_TYPE", "aop.events/18": "KEY_EVENT_TYPE", "aop.relationships/1229": "KER_TYPE",
         "aop.stressor/11": "STRESSOR_TYPE", "cas/83-79-4": "CHEMICAL_TYPE"}
MAKE = {"int": Int, "literal": Lit, "iri": Iri, "iri_list": lambda v: IriList(tuple(map(Iri, v))),
        "literal_list": lambda v: LitList(tuple(map(Lit, v)))}
loader = QueryLoader(Path(sys.argv[1]) / "queries", sys.argv[2], sys.argv[3])
records, notes, done = [], [], set()

def add(name, label, flags=(), **terms):
    records.append([name + label, loader.render(name, flags, **terms)])
    done.add(name)

for query in registry.QUERIES.values():
    terms = {}
    for param in query.params:
        terms.update(registry.parse(param, param.default)[0])
    add(query.template, "", **terms)
for entity, attr in TYPES.items():
    add("meta/exists", " " + entity.split("/")[0], entity=Iri(IDS + entity), type=getattr(vocab, attr))
for name in loader.names():
    if name in done:
        continue
    template = loader.get(name)
    values = dict(SAMPLES)
    for prefix, override in BY_TEMPLATE.items():
        if name.startswith(prefix):
            values.update(override)
    terms, missing = {}, []
    for spec in template.params.values():
        if spec.name in values:
            terms[spec.name] = MAKE[spec.type](values[spec.name])
        else:
            missing.append(spec.name)
    required = {n: terms[n] for n, s in template.params.items() if not s.optional and n in terms}
    if any(not template.params[n].optional for n in missing):
        notes.append(f"not run, no example value for {', '.join(missing)}: {name}")
        continue
    notes += [f"filter not run, no example value: {name} {n}" for n in missing]
    add(name, "", **required)
    for n, spec in template.params.items():
        if spec.optional and n in terms:
            add(name, f" +{n}", **required, **{n: terms[n]})
    for flag in sorted(template.flags):
        add(name, f" +{flag}", (flag,), **required)
print(json.dumps({"records": records, "notes": notes}))
'''

# Renders the aopwiki profile's lookup templates, and records the queries its schema card
# sends by building the card against an endpoint that only writes them down.
_MCP_CODE = r'''
import asyncio, json, sys
sys.path.insert(0, sys.argv[1] + "/src")
from sparql_mcp.profiles.aopwiki import PROFILE
TERMS = {"aop": ["AOP 37", "liver fibrosis"], "key_event": ["KE 18", "hyperplasia"],
         "ker": ["KER 1229", "hyperplasia"], "stressor": ["Stressor 11", "83-79-4", "rotenone"],
         "gene": ["AHR", "HGNC 348"]}
records, notes = [["release version", PROFILE.version_query]], []
for resolver in PROFILE.resolvers:
    if resolver.kind not in TERMS:
        notes.append(f"not run, no example term for lookup {resolver.kind}")
    for term in TERMS.get(resolver.kind, []):
        records.append([f"lookup {resolver.kind}: {term}", PROFILE.resolve_query(resolver.kind, term)])
try:
    from sparql_mcp.catalog import Catalog
except ImportError as exc:
    notes.append(f"schema card queries not run, catalog does not import here: {exc}")
else:
    class Result:
        rows = []
    class Recorder:
        sent = []
        async def query(self, query, **_):
            self.sent.append(query)
            return Result()
    recorder = Recorder()
    asyncio.run(Catalog(PROFILE, recorder).card())
    known = {q for _, q in records}
    records += [[f"schema card {i}", q] for i, q in enumerate(recorder.sent, 1) if q not in known]
notes.append("the example queries it serves are the AOP-Wiki-Queries corpus")
print(json.dumps({"records": records, "notes": notes}))
'''


def _as_records(source: str, out: dict) -> tuple[list[dict], list[str]]:
    return [{"source": source, "name": n, "query": q} for n, q in out["records"]], out["notes"]


def load_api(root: Path, _ctx: LoadContext):
    """AOP-Wiki-API: every ``queries/**/*.rq`` template, filters and flags included."""
    return _as_records("AOP-Wiki-API", _run_in_tree(_API_CODE, root, DATA_GRAPH, VOID_GRAPH))


def load_mcp(root: Path, _ctx: LoadContext):
    """sparql-mcp: the aopwiki profile's lookup templates, version and card queries."""
    return _as_records("sparql-mcp", _run_in_tree(_MCP_CODE, root))


def load_dashboard(root: Path, ctx: LoadContext) -> tuple[list[dict], list[str]]:
    """AOP-Wiki-RDF-dashboard: the methodology notes and the queries the plots send.

    The plots compose their queries at run time. The dashboard's own
    ``scripts/build_query_store.py`` runs every plot and stores each query with its
    result, so it is run once against the baseline and its store is read back. Query
    strings in ``plots/*.py`` that no stored query matches are listed in the notes.
    """
    from preflight_downstream import load_json_corpus, substitute_graph_uri
    source = "AOP-Wiki-RDF-dashboard"
    graph = VERSION_GRAPH_PREFIX + ctx.version
    records = [{"source": source, "name": f"note {r['name']}",
                "query": substitute_graph_uri(r["query"], graph)}
               for r in load_json_corpus(root / "static/data/methodology_notes.json")]

    store = ctx.workdir / "dashboard-query-store"
    env = {**os.environ, "SPARQL_ENDPOINT": ctx.versioned_endpoint, "PYTHONDONTWRITEBYTECODE": "1",
           "QUERY_STORE_DIR": ""}
    try:
        proc = subprocess.run([sys.executable, "scripts/build_query_store.py", "--store", str(store),
                               "--versions", ctx.version, "--no-prune"],
                              capture_output=True, text=True, cwd=root, env=env, timeout=3600)
    except subprocess.TimeoutExpired:
        raise CorpusError("plot queries not captured, build_query_store.py ran over 3600 s") from None
    manifest = store / "manifest.json"
    if not manifest.is_file():
        raise CorpusError("plot queries not captured, build_query_store.py failed: "
                          + (proc.stderr.strip().splitlines() or ["?"])[-1])
    notes = [f"plot with a failed query on the baseline: {name}"
             for name in json.loads(manifest.read_text())["stats"]["failed"]]

    captured = []
    for path in sorted((store / "results").rglob("*.json.gz")):
        with gzip.open(path, "rt", encoding="utf-8") as fh:
            captured.append(json.load(fh)["query"])
    sites = [(q, q.pattern()) for p in sorted((root / "plots").glob("*.py"))
             for q in python_queries(p.read_text(encoding="utf-8"), p.name)]
    # The most literal template that matches names the query.
    sites.sort(key=lambda s: -sum(len(v) for kind, v in s[0].parts if kind == "text"))
    seen, reached, sent = {}, set(), []
    for query in sorted(captured):
        matches = [q.site for q, pattern in sites if pattern.search(query)]
        reached.update(matches)
        sent.append((matches[0] if matches else "plot query", query))
    for name, query in sorted(sent):
        seen[name] = seen.get(name, 0) + 1
        records.append({"source": source, "name": f"plot {name}" + (f" #{seen[name]}" if seen[name] > 1 else ""),
                        "query": query})
    notes += [f"query string not reached by any plot run: {q.site}"
              for q, _ in sorted(sites, key=lambda s: (s[0].file, s[0].line)) if q.site not in reached]
    return records, notes


# --------------------------------------------------------------------------- #
# The consumers
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class Consumer:
    name: str
    repo: str
    load: Callable[[Path, LoadContext], tuple[list[dict], list[str]]]
    subpaths: tuple[str, ...] = ()
    versioned: bool = False  # reads http://aopwiki.org/graph/<date>, not http://aopwiki.org/


CONSUMERS = {c.name: c for c in (
    Consumer("AOP-Wiki-Queries", "marvinm2/AOP-Wiki-Queries", load_example_ttls),
    Consumer("AOP-Wiki-API", "marvinm2/AOP-Wiki-API", load_api, ("app", "queries")),
    Consumer("AOP-Wiki-RDF-dashboard", "marvinm2/AOP-Wiki-RDF-dashboard", load_dashboard, versioned=True),
    Consumer("molAOP-builder", "marvinm2/molAOP-builder", load_builder, ("scripts", "src")),
    Consumer("molAOP-analyser", "marvinm2/molAOP-analyser", load_analyser, ("services",)),
    Consumer("sparql-mcp", "marvinm2/sparql-mcp", load_mcp, ("src",)),
    Consumer("AOP-Wiki-Snorql-UI", "marvinm2/AOP-Wiki-Snorql-UI", load_snorql_config, ("config.js",)),
)}


def parse_clones(config, pairs: list[str]) -> dict[str, Path]:
    """Clone paths from a JSON file (``{"<consumer>": "<path>"}``) and ``NAME=PATH`` pairs.

    Relative paths in the file are relative to that file. Pairs win over the file.
    """
    clones: dict[str, Path] = {}
    if config:
        config = Path(config)
        for name, path in json.loads(config.read_text(encoding="utf-8")).items():
            clones[name] = config.resolve().parent / Path(path).expanduser()
    for name, path in parse_pairs(pairs).items():
        clones[name] = Path(path).expanduser()
    check_names(clones)
    return clones


def parse_pairs(pairs: list[str]) -> dict[str, str]:
    out = {}
    for pair in pairs or []:
        name, sep, value = pair.partition("=")
        if not sep or not value:
            raise CorpusError(f"expected NAME=VALUE, got {pair!r}")
        out[name] = value
    return out


def check_names(names) -> None:
    unknown = sorted(set(names) - set(CONSUMERS))
    if unknown:
        raise CorpusError(f"unknown consumer {', '.join(unknown)}; known: {', '.join(CONSUMERS)}")
