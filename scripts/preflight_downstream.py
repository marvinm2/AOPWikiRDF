#!/usr/bin/env python3
"""
Downstream SPARQL pre-flight harness (plan 12-02, D-04 / D-05).

Loads the curated downstream query corpora (the AOPWikiSNORQL ``*.rq`` library and
the AOP-Wiki-RDF-dashboard ``methodology_notes.json`` entries) and runs each query
against TWO local Virtuoso loads:

  * a baseline load of the current committed (pre-flip) ``data/*.ttl`` corpus, and
  * a load of the flags-on TTLs (BERN2-primary + IRI labels).

Each query is classified against the D-05 bar:
  * errored against flags-on data                                  -> FAIL
  * returned >=1 row pre-flip but 0 rows post-flip (row regression) -> FAIL
  * rising / equal counts (additive enrichment) and 0->0            -> PASS

A Markdown evidence report is emitted and the process exits nonzero on any breach,
so the report can gate / be linked in the Wave 2 flip PR.

The sibling corpora (``../AOPWikiSNORQL`` and
``../AOPWikiRDF-multiEndpoint/AOP-Wiki-RDF-dashboard``) are read STRICTLY READ-ONLY;
nothing is ever written into them.

No external SPARQL client library is used (none exists in this repo); SPARQL is
executed with the already-present ``requests`` dependency.

Consumer gate (#177)
--------------------
With ``--clones``/``--clone`` the corpus is every current consumer instead: the seven
repositories in ``consumer_corpora.CONSUMERS``, each read at a recorded commit that is
checked against its remote. The report then has one section per consumer, with its
failing queries as a to-do list. See docs/consumer-gate.md for a full run.
"""

import argparse
import concurrent.futures
import json
import re
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path

import requests

# --------------------------------------------------------------------------- #
# Defaults (corpus roots point at the adjacent sibling repos; D-04)
# --------------------------------------------------------------------------- #
DEFAULT_SNORQL_ROOT = "../AOPWikiSNORQL"
DEFAULT_METHODOLOGY_NOTES = (
    "../AOPWikiRDF-multiEndpoint/AOP-Wiki-RDF-dashboard/"
    "static/data/methodology_notes.json"
)
DEFAULT_FLAGS_OFF_DIR = "data"
DEFAULT_FLAGS_ON_DIR = "/tmp/flagson"
DEFAULT_ENDPOINT = "http://localhost:8890/sparql/"
DEFAULT_REPORT_PATH = "preflight-downstream-report.md"
DEFAULT_WORKERS = 5
DEFAULT_TIMEOUT = 60


# --------------------------------------------------------------------------- #
# PURE helpers (Task 1 — network-free, fixture-testable)
# --------------------------------------------------------------------------- #

def _parse_param_defaults(lines):
    """Map param name -> declared default from ``# param: name|type|default|label`` headers."""
    defaults = {}
    for line in lines:
        stripped = line.strip()
        if not stripped.startswith("#"):
            continue
        # tolerate "#param:" and "# param:"
        body = stripped.lstrip("#").strip()
        if not body.lower().startswith("param:"):
            continue
        spec = body[len("param:"):].strip()
        parts = spec.split("|")
        if len(parts) >= 3:
            name = parts[0].strip()
            default = parts[2].strip()
            if name:
                defaults[name] = default
    return defaults


def _strip_header_comments(text):
    """Drop every line whose first non-whitespace char is ``#`` (the .rq metadata header)."""
    kept = [ln for ln in text.splitlines() if not ln.lstrip().startswith("#")]
    return "\n".join(kept).strip()


def _substitute_mustache(query, defaults):
    """Replace each ``{{name}}`` placeholder with the param's declared default."""
    for name, default in defaults.items():
        query = query.replace("{{" + name + "}}", default)
    return query


_PREFIX_DECL_RE = re.compile(r"^@prefix\s+([^:\s]*):\s*<([^>]+)>\s*\.", re.MULTILINE)
_QUERY_PREFIX_RE = re.compile(r"\bPREFIX\s+([^:\s]*):", re.IGNORECASE)


def load_prefix_block(ttl_dir):
    """Derive SPARQL ``PREFIX`` lines from the ``@prefix`` headers of TTLs in ``ttl_dir``.

    The downstream ``.rq`` / methodology queries are NOT self-contained: the live
    SNORQL UI and the dashboard inject the dataset's namespace prefixes at runtime.
    To execute them faithfully here we replay the SAME prefixes that the data
    declares, sourced directly from the generated TTLs so query prefixed-names
    resolve to exactly the IRIs present in the loaded graph.

    Returns a list of ``"PREFIX name: <iri>"`` strings, de-duplicated by prefix
    name (first declaration wins). Read-only.
    """
    ttl_dir = Path(ttl_dir)
    seen = {}
    order = []
    for path in sorted(ttl_dir.glob("*.ttl")):
        text = path.read_text(encoding="utf-8")
        for name, iri in _PREFIX_DECL_RE.findall(text):
            if name not in seen:
                seen[name] = iri
                order.append(name)
    return [f"PREFIX {name}: <{seen[name]}>" for name in order]


def apply_prefixes(query, prefix_lines):
    """Prepend ``prefix_lines`` to ``query``, skipping any prefix it already declares.

    Mirrors how SNORQL/the dashboard render a query with the standard namespace
    block in front. A query that declares its own ``PREFIX foo:`` keeps it; only
    the missing prefixes are added, so no duplicate declaration is emitted.
    Prefix names are case-sensitive: ``aopo:`` and ``AOPO:`` are two namespaces here.
    """
    if not prefix_lines:
        return query
    declared = set(_QUERY_PREFIX_RE.findall(query))
    to_add = [ln for ln in prefix_lines
              if ln.split()[1].rstrip(":") not in declared]
    if not to_add:
        return query
    return "\n".join(to_add) + "\n" + query


_GRAPH_URI_TOKEN = "__GRAPH_URI__"


def substitute_graph_uri(query, graph_iri):
    """Replace the dashboard's ``__GRAPH_URI__`` placeholder with ``<graph_iri>``.

    The AOP-Wiki dashboard parameterizes its per-version queries with a
    ``GRAPH __GRAPH_URI__ { ... }`` token and substitutes the concrete versioned
    graph IRI at runtime. The pre-flight loads everything into a single graph, so
    we substitute that graph's IRI (angle-bracketed) the same way; queries without
    the token are returned unchanged.
    """
    if _GRAPH_URI_TOKEN not in query:
        return query
    return query.replace(_GRAPH_URI_TOKEN, f"<{graph_iri}>")


def load_rq_corpus(root):
    """Discover ``*.rq`` files under ``root`` (read-only) and return query records.

    Each record is ``{source, name, query}`` with the ``# ...`` header comments
    stripped from the body and any ``{{param}}`` Mustache placeholders replaced by
    the matching ``# param:`` header's declared default.
    """
    root = Path(root)
    records = []
    for path in sorted(root.rglob("*.rq")):
        raw = path.read_text(encoding="utf-8")
        lines = raw.splitlines()
        defaults = _parse_param_defaults(lines)
        body = _strip_header_comments(raw)
        body = _substitute_mustache(body, defaults)
        records.append({
            "source": "SNORQL",
            "name": path.stem,
            "query": body,
        })
    return records


def load_json_corpus(path):
    """Load ``methodology_notes.json`` (read-only) and return one record per query.

    The dashboard's methodology notes come in two shapes:

      * single-query entries carry ``entry["sparql"]`` (one query), and
      * multi-query entries carry ``entry["queries"]`` — a list of
        ``{"caption": ..., "query": ...}`` sub-queries.

    Both shapes are emitted so the full downstream corpus is covered (D-04). A
    multi-query entry yields one record per sub-query, named
    ``"<entry>::<caption>"`` (falling back to a positional index). Entries with
    neither a ``sparql`` nor a usable ``queries`` payload are skipped.
    """
    path = Path(path)
    with open(path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    records = []
    for name, entry in data.items():
        if not isinstance(entry, dict):
            continue

        query = entry.get("sparql")
        if query:
            records.append({
                "source": "methodology_notes",
                "name": name,
                "query": query,
            })

        queries = entry.get("queries")
        if isinstance(queries, list):
            for idx, sub in enumerate(queries):
                if not isinstance(sub, dict):
                    continue
                sub_query = sub.get("query")
                if not sub_query:
                    continue
                caption = sub.get("caption") or f"q{idx}"
                records.append({
                    "source": "methodology_notes",
                    "name": f"{name}::{caption}",
                    "query": sub_query,
                })
    return records


def classify(pre_count, post_count, errored):
    """Apply the D-05 pass/fail bar.

    FAIL when the query errored against flags-on data, OR when it returned at least
    one row pre-flip but zero rows post-flip (no-row-regression bar). Otherwise PASS
    — rising counts (additive enrichment), equal counts, and 0->0 are all expected.
    """
    if errored:
        return "FAIL"
    if pre_count >= 1 and post_count == 0:
        return "FAIL"
    return "PASS"


def save_report(records, path):
    """Write a Markdown PASS/FAIL evidence table mirroring the save_*_report idiom.

    Each record is ``{source, name, pre_count, post_count, status, errored}``.
    """
    path = Path(path)
    total = len(records)
    fails = [r for r in records if r.get("status") == "FAIL"]
    n_fail = len(fails)
    n_pass = total - n_fail
    n_flip = sum(1 for r in records if r.get("flip_regression"))

    with open(path, "w", encoding="utf-8") as f:
        f.write("# Downstream SPARQL Pre-flight Report\n\n")
        f.write(f"**Generated**: {time.strftime('%Y-%m-%d %H:%M:%S UTC')}\n\n")
        f.write(f"**Total queries**: {total}\n\n")
        f.write(f"**PASS**: {n_pass}\n\n")
        f.write(f"**FAIL (D-05 literal)**: {n_fail}\n\n")
        f.write(f"**Flip-attributable regressions**: {n_flip}\n\n")
        f.write(f"**Result**: {'PASS' if n_fail == 0 else 'FAIL'} "
                f"(D-05 bar: no error, no >=1-row-to-0-row regression)\n\n")
        f.write(f"**Flip verdict**: {'SAFE' if n_flip == 0 else 'REGRESSION'} "
                f"— flip-attributable regressions are failures (error or >=1->0 row "
                f"drop) present on flags-on but NOT on the flags-off baseline. "
                f"D-05-literal FAILs that fail identically on both loads are "
                f"environmental (federation privileges, external SERVICE endpoints, "
                f"heavy-query timeouts), not caused by the flip.\n\n")

        if fails:
            f.write("## Failures\n\n")
            f.write("| Source | Name | Pre | Post | Errored(on) | Errored(off) | Flip-attributable |\n")
            f.write("|---|---|---|---|---|---|---|\n")
            for r in fails:
                f.write(
                    f"| {r.get('source', '')} | {r.get('name', '')} "
                    f"| {r.get('pre_count', '')} | {r.get('post_count', '')} "
                    f"| {r.get('errored', '')} | {r.get('errored_pre', '')} "
                    f"| {r.get('flip_regression', '')} |\n"
                )
            f.write("\n")

        f.write("## All Queries\n\n")
        f.write("| Status | Source | Name | Pre | Post | Errored |\n")
        f.write("|---|---|---|---|---|---|\n")
        for r in sorted(records, key=lambda x: (x.get("status", ""),
                                                x.get("source", ""),
                                                x.get("name", ""))):
            f.write(
                f"| {r.get('status', '')} | {r.get('source', '')} "
                f"| {r.get('name', '')} | {r.get('pre_count', '')} "
                f"| {r.get('post_count', '')} | {r.get('errored', '')} |\n"
            )
        f.write("\n")


# --------------------------------------------------------------------------- #
# Network / Docker-facing layer (Task 2 — wired here, run operationally by a human)
# --------------------------------------------------------------------------- #

def run_query(endpoint, query, timeout=DEFAULT_TIMEOUT):
    """Execute a SPARQL query against a local Virtuoso endpoint.

    Returns ``(row_count, errored)``. On any HTTP/parse error, returns
    ``(0, True)`` so the classifier flags it. Uses raw ``requests`` (no external
    SPARQL client) with ``Accept: application/sparql-results+json``.
    """
    try:
        resp = requests.post(
            endpoint,
            data={"query": query},
            headers={"Accept": "application/sparql-results+json"},
            timeout=timeout,
        )
        resp.raise_for_status()
        bindings = resp.json()["results"]["bindings"]
        return len(bindings), False
    except (requests.exceptions.RequestException, ValueError, KeyError):
        return 0, True


def run_corpus(records, endpoint, workers=DEFAULT_WORKERS, timeout=DEFAULT_TIMEOUT):
    """Run every record's query against ``endpoint`` concurrently.

    Returns a dict keyed by ``(source, name)`` -> ``(row_count, errored)``.
    """
    results = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as executor:
        future_to_key = {
            executor.submit(run_query, endpoint, rec["query"], timeout):
                (rec["source"], rec["name"])
            for rec in records
        }
        for future in concurrent.futures.as_completed(future_to_key):
            key = future_to_key[future]
            try:
                results[key] = future.result()
            except Exception:  # noqa: BLE001 — defensive; treat as errored
                results[key] = (0, True)
    return results


# --------------------------------------------------------------------------- #
# Consumer gate (#177)
# --------------------------------------------------------------------------- #

# Verdicts that mean the candidate breaks the query.
BREAKING = ("DROPS TO 0", "NEW ERROR")


@dataclass
class QueryResult:
    """One query on one endpoint, reduced to what the gate compares."""

    rows: int = 0                  # rows that carry a value, see summarise_bindings()
    values: dict = field(default_factory=dict)   # column -> number of rows with a value
    numbers: dict = field(default_factory=dict)  # column -> value, for a one-row result
    error: str = ""


def _has_value(term):
    """False for an unbound or empty cell and for a numeric zero."""
    value = (term or {}).get("value", "")
    if value == "":
        return False
    if (term.get("datatype") or "").startswith("http://www.w3.org/2001/XMLSchema#"):
        try:
            return float(value) != 0
        except ValueError:
            pass
    return True


def summarise_bindings(bindings):
    """Reduce SPARQL JSON bindings to a ``QueryResult``.

    An aggregate without GROUP BY always returns one row, so ``COUNT`` over nothing is
    "1 row" holding 0. Such a row (every cell unbound, empty or zero) counts as no row;
    otherwise a count query could never drop to 0.
    """
    values = {}
    for row in bindings:
        for column, term in row.items():
            values[column] = values.get(column, 0) + _has_value(term)
    rows = len(bindings)
    numbers = {}
    if rows == 1:
        if not any(values.values()):
            rows = 0
        for column, term in bindings[0].items():
            if "XMLSchema#" in (term.get("datatype") or ""):
                try:
                    numbers[column] = float(term["value"])
                except ValueError:
                    pass
    return QueryResult(rows, values, numbers)


def query_endpoint(endpoint, query, timeout=DEFAULT_TIMEOUT, attempts=2):
    """Run ``query`` (SELECT or ASK) and return a ``QueryResult``; errors are retried once."""
    result = QueryResult(error="not run")
    for _ in range(attempts):
        try:
            resp = requests.post(endpoint, data={"query": query}, timeout=timeout,
                                 headers={"Accept": "application/sparql-results+json"})
            if resp.status_code != 200:
                first_line = (resp.text.strip().splitlines() or [""])[0]
                result = QueryResult(error=f"HTTP {resp.status_code}: {first_line[:160]}")
                continue
            if resp.headers.get("X-SQL-State") == "S1TAT":  # partial result, sent with a 200
                result = QueryResult(error="partial result: endpoint time limit")
                continue
            data = resp.json()
            if "boolean" in data:
                return QueryResult(rows=int(bool(data["boolean"])))
            return summarise_bindings(data["results"]["bindings"])
        except (requests.exceptions.RequestException, ValueError, KeyError) as exc:
            result = QueryResult(error=type(exc).__name__)
    return result


def compare_results(pre, post):
    """``(verdict, detail)`` for one query, baseline against candidate.

    DROPS TO 0 and NEW ERROR break the query. LESS means it still answers but with fewer
    rows, a column that lost all its values, or a smaller count: look at it, because a
    UNION or OPTIONAL branch can go silent without the query failing. NOT EXERCISED and
    ERROR ON BOTH say nothing about the candidate.
    """
    if pre.error:
        return ("ERROR ON BOTH" if post.error else "BASELINE ERROR"), pre.error
    if post.error:
        return "NEW ERROR", post.error
    if pre.rows == 0:
        return "NOT EXERCISED", "no rows on the baseline"
    if post.rows == 0:
        return "DROPS TO 0", ""
    detail = []
    if post.rows < pre.rows:
        detail.append("fewer rows")
    lost = [c for c, n in pre.values.items() if n and not post.values.get(c)]
    if lost:
        detail.append("empty now: " + ", ".join(f"?{c}" for c in sorted(lost)))
    lower = [f"?{c} {pre.numbers[c]:g} to {post.numbers[c]:g}" for c in sorted(pre.numbers)
             if c not in lost and c in post.numbers and post.numbers[c] < pre.numbers[c]]
    if lower:
        detail.append("lower: " + ", ".join(lower))
    return ("LESS", "; ".join(detail)) if detail else ("OK", "")


_LEGACY_TERM = re.compile(r"(?:\baopo:|http://aopkb\.org/aop_ontology#)([A-Za-z_]\w*)")


def legacy_terms(query):
    """Local names of the ``aopo:`` terms a query uses."""
    return sorted(set(_LEGACY_TERM.findall(query)))


def _cell(text):
    return str(text).replace("|", "\\|").replace("\n", " ")


def write_gate_report(sections, path, meta):
    """Write the Markdown report: a summary table, then one section per consumer.

    ``sections``: ``{name, clone (CloneState or None), problem, notes, results}`` with
    results ``{name, verdict, detail, pre, post, terms}``.
    """
    with open(path, "w", encoding="utf-8") as f:
        f.write("# Consumer gate report\n\n")
        f.write(f"Generated {time.strftime('%Y-%m-%d %H:%M UTC', time.gmtime())}. ")
        f.write(f"Baseline: {meta['baseline']}. Candidate: {meta['candidate']}.\n\n")
        f.write("A consumer passes when its clone is current, all its queries could be read, "
                "and no query drops to 0 rows or starts failing on the candidate. A one-row "
                "result holding only zeros or empty cells counts as 0 rows.\n\n")
        f.write("| Consumer | Commit | Clone | Queries | Drop to 0 | New error | Less | "
                "Not exercised | Baseline error | Verdict |\n")
        f.write("|---|---|---|---:|---:|---:|---:|---:|---:|---|\n")
        for s in sections:
            count = _verdict_counts(s)
            clone = s["clone"]
            f.write(f"| {s['name']} | {clone.commit[:8] + ' (' + clone.date + ')' if clone else '-'} "
                    f"| {clone.status if clone else 'missing'} | {len(s['results'])} "
                    f"| {count('DROPS TO 0')} | {count('NEW ERROR')} | {count('LESS')} "
                    f"| {count('NOT EXERCISED')} | {count('BASELINE ERROR', 'ERROR ON BOTH')} "
                    f"| {section_verdict(s)} |\n")
        for s in sections:
            f.write(f"\n## {s['name']}\n\n")
            clone = s["clone"]
            if clone:
                f.write(f"{clone.repo} `{clone.ref}` at `{clone.commit}` ({clone.date}), "
                        f"{clone.status}{': ' + clone.detail if clone.detail else ''}.\n\n")
            if s["problem"]:
                f.write(f"Not checked: {s['problem']}\n\n")
            for title, verdicts in (
                    ("Broken on the candidate", BREAKING),
                    ("Still answers, with less", ("LESS",)),
                    ("Says nothing about the candidate",
                     ("NOT EXERCISED", "BASELINE ERROR", "ERROR ON BOTH"))):
                rows = [r for r in s["results"] if r["verdict"] in verdicts]
                if not rows:
                    continue
                f.write(f"### {title} ({len(rows)})\n\n")
                f.write("| Query | Verdict | Baseline | Candidate | Detail | aopo: terms |\n")
                f.write("|---|---|---:|---:|---|---|\n")
                for r in sorted(rows, key=lambda r: (r["verdict"], r["name"])):
                    f.write(f"| {_cell(r['name'])} | {r['verdict']} | {r['pre']} | {r['post']} "
                            f"| {_cell(r['detail'])} | {', '.join(r['terms'])} |\n")
                f.write("\n")
            if s["notes"]:
                f.write(f"### Notes ({len(s['notes'])})\n\n")
                f.writelines(f"- {note}\n" for note in s["notes"])


def _verdict_counts(section):
    return lambda *verdicts: sum(r["verdict"] in verdicts for r in section["results"])


def section_verdict(section):
    """PASS, FAIL (a query breaks) or NOT VERIFIED (missing, unreadable or stale clone)."""
    if _verdict_counts(section)(*BREAKING):
        return "FAIL"
    clone = section["clone"]
    if section["problem"] or not section["results"] or not (clone and clone.verified):
        return "NOT VERIFIED"
    return "PASS"


def run_consumer_gate(args):
    """Run every configured consumer's queries on both endpoints. Returns the exit code."""
    import consumer_corpora as cc

    clones = cc.parse_clones(args.clones, args.clone)
    refs = cc.parse_pairs(args.ref)
    cc.check_names(refs)
    names = args.consumers.split(",") if args.consumers else list(cc.CONSUMERS)
    cc.check_names(names)
    prefix_lines = load_prefix_block(args.flags_off_dir)
    sections = []
    with tempfile.TemporaryDirectory(prefix="consumer-gate-") as tmp:
        for name in names:
            consumer = cc.CONSUMERS[name]
            section = {"name": name, "clone": None, "problem": "", "notes": [], "results": []}
            sections.append(section)
            endpoints = (args.flags_off_endpoint, args.flags_on_endpoint)
            workdir = Path(tmp) / name
            try:
                if name not in clones:
                    raise cc.CorpusError("no clone configured")
                clone = cc.resolve_clone(clones[name], consumer.repo, args.clone_check, refs.get(name))
                section["clone"] = clone
                if consumer.versioned:
                    endpoints = (args.baseline_versioned_endpoint, args.candidate_versioned_endpoint)
                    if not all(endpoints) or not args.version:
                        raise cc.CorpusError("needs --baseline-versioned-endpoint, "
                                             "--candidate-versioned-endpoint and --version")
                tree = cc.export_tree(clones[name], clone.commit, workdir / "tree", consumer.subpaths)
                context = cc.LoadContext(args.version, endpoints[0], workdir)
                records, section["notes"] = consumer.load(tree, context)
            except (cc.CorpusError, OSError, ValueError) as exc:
                section["problem"] = str(exc)
                print(f"{name}: not checked, {exc}")
                continue
            for rec in records:
                rec["query"] = apply_prefixes(rec["query"], prefix_lines)

            def run_all(endpoint, queries=tuple(r["query"] for r in records)):
                with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
                    return list(pool.map(lambda q: query_endpoint(endpoint, q, args.timeout), queries))

            pre, post = run_all(endpoints[0]), run_all(endpoints[1])
            for rec, a, b in zip(records, pre, post):
                verdict, detail = compare_results(a, b)
                section["results"].append({
                    "name": rec["name"], "verdict": verdict, "detail": detail,
                    "pre": "error" if a.error else a.rows, "post": "error" if b.error else b.rows,
                    "terms": legacy_terms(rec["query"]), "query": rec["query"]})
            count = _verdict_counts(section)
            print(f"{name} @ {clone.commit[:8]} ({clone.status}): {len(records)} queries, "
                  f"{count('DROPS TO 0')} drop to 0, {count('NEW ERROR')} new errors, "
                  f"{count('LESS')} less, {count('NOT EXERCISED')} not exercised")

    write_gate_report(sections, args.report_path,
                      {"baseline": args.baseline_label, "candidate": args.candidate_label})
    if args.json_path:
        Path(args.json_path).write_text(json.dumps(
            [{**s, "clone": vars(s["clone"]) if s["clone"] else None,
              "verdict": section_verdict(s)} for s in sections], indent=1), encoding="utf-8")
    verdicts = [section_verdict(s) for s in sections]
    print(f"Report written to {args.report_path}: " + ", ".join(
        f"{verdicts.count(v)} {v}" for v in ("PASS", "FAIL", "NOT VERIFIED")))
    return 0 if all(v == "PASS" for v in verdicts) else 1


def main(argv=None):
    """CLI entry point. Returns 0 only when every query passes the D-05 bar.

    Runs the combined corpus twice — once against the flags-off (baseline,
    pre-flip) Virtuoso load for ``pre_count`` and once against the flags-on load
    for ``post_count`` — then classifies, writes the Markdown report, and exits
    nonzero on any FAIL.

    NOTE: this entry point assumes the caller has already loaded the two TTL sets
    into Virtuoso (or points ``--flags-off-endpoint`` / ``--flags-on-endpoint`` at
    two running instances). It executes SPARQL but does not itself start Docker.
    """
    parser = argparse.ArgumentParser(
        description="Downstream SPARQL pre-flight harness (D-04/D-05): run the "
                    "curated ~90-query corpus against flags-off and flags-on "
                    "local Virtuoso loads and flag any error or row regression."
    )
    parser.add_argument("--flags-off-dir", default=DEFAULT_FLAGS_OFF_DIR,
                        help="Directory with the committed (pre-flip) TTLs for the "
                             "baseline load (default: data).")
    parser.add_argument("--flags-on-dir", default=DEFAULT_FLAGS_ON_DIR,
                        help="Directory with the LOCAL flags-on TTLs (BERN2-primary "
                             "+ IRI labels; NOT committed). Default: /tmp/flagson.")
    parser.add_argument("--snorql-root", default=DEFAULT_SNORQL_ROOT,
                        help="Read-only root of the AOPWikiSNORQL .rq library "
                             "(default: ../AOPWikiSNORQL).")
    parser.add_argument("--methodology-notes", default=DEFAULT_METHODOLOGY_NOTES,
                        help="Read-only path to the dashboard methodology_notes.json.")
    parser.add_argument("--graph-uri", default="http://aopwiki.org/",
                        help="Graph IRI substituted for the dashboard's "
                             "__GRAPH_URI__ placeholder (default: http://aopwiki.org/).")
    parser.add_argument("--flags-off-endpoint", "--baseline-endpoint", default=DEFAULT_ENDPOINT,
                        help="SPARQL endpoint for the baseline (flags-off) load.")
    parser.add_argument("--flags-on-endpoint", "--candidate-endpoint", default=DEFAULT_ENDPOINT,
                        help="SPARQL endpoint for the flags-on load.")
    parser.add_argument("--report-path", default=DEFAULT_REPORT_PATH,
                        help=f"Markdown evidence report path "
                             f"(default: {DEFAULT_REPORT_PATH}).")
    parser.add_argument("--workers", type=int, default=DEFAULT_WORKERS,
                        help=f"Concurrent SPARQL workers (default: {DEFAULT_WORKERS}).")
    parser.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT,
                        help=f"Per-query HTTP timeout in seconds "
                             f"(default: {DEFAULT_TIMEOUT}).")
    gate = parser.add_argument_group(
        "consumer gate (#177)", "Giving --clones or --clone runs every current consumer "
        "instead of the two corpora above. See docs/consumer-gate.md.")
    gate.add_argument("--clones", metavar="FILE",
                      help="JSON file mapping consumer name to the path of its clone.")
    gate.add_argument("--clone", action="append", default=[], metavar="NAME=PATH",
                      help="One clone path; repeatable, wins over --clones.")
    gate.add_argument("--ref", action="append", default=[], metavar="NAME=REF",
                      help="Read a consumer at this ref instead of its remote default "
                           "branch, e.g. the branch that ports it.")
    gate.add_argument("--consumers", default="", metavar="A,B",
                      help="Only these consumers (default: all).")
    gate.add_argument("--clone-check", choices=("fetch", "check", "offline"), default="fetch",
                      help="fetch (default): update origin/<branch> when the remote moved. "
                           "check: compare only, a clone that is behind is 'stale'. offline: "
                           "do not ask the remote; clones are 'unverified'. Stale and "
                           "unverified clones cannot pass.")
    gate.add_argument("--version", default="", metavar="YYYY-MM-DD",
                      help="Date of the versioned graph the dashboard's queries read.")
    gate.add_argument("--baseline-versioned-endpoint", default="",
                      help="Endpoint with the baseline in http://aopwiki.org/graph/<version>.")
    gate.add_argument("--candidate-versioned-endpoint", default="",
                      help="Endpoint with the candidate in http://aopwiki.org/graph/<version>.")
    gate.add_argument("--baseline-label", default="baseline", help="How the report names it.")
    gate.add_argument("--candidate-label", default="candidate", help="How the report names it.")
    gate.add_argument("--json-path", default="", help="Also write the results, with the "
                                                       "query texts, as JSON.")
    args = parser.parse_args(argv)
    if args.clones or args.clone:
        return run_consumer_gate(args)

    # Load both corpora (read-only).
    records = load_rq_corpus(args.snorql_root)
    records.extend(load_json_corpus(args.methodology_notes))
    print(f"Loaded {len(records)} downstream queries "
          f"({sum(1 for r in records if r['source'] == 'SNORQL')} .rq + "
          f"{sum(1 for r in records if r['source'] == 'methodology_notes')} "
          f"methodology_notes).")

    # Inject the dataset namespace prefixes the SNORQL UI / dashboard add at
    # runtime (the corpus queries are not self-contained). Sourced from the
    # flags-on TTLs, falling back to flags-off; identical prefix set in both.
    prefix_lines = load_prefix_block(args.flags_on_dir) \
        or load_prefix_block(args.flags_off_dir)
    print(f"Injecting {len(prefix_lines)} dataset prefixes into each query.")
    for rec in records:
        q = substitute_graph_uri(rec["query"], args.graph_uri)
        rec["query"] = apply_prefixes(q, prefix_lines)

    # Baseline (pre-flip) pass.
    print(f"Running baseline corpus against {args.flags_off_endpoint} ...")
    pre = run_corpus(records, args.flags_off_endpoint,
                     workers=args.workers, timeout=args.timeout)

    # Flags-on (post-flip) pass.
    print(f"Running flags-on corpus against {args.flags_on_endpoint} ...")
    post = run_corpus(records, args.flags_on_endpoint,
                      workers=args.workers, timeout=args.timeout)

    # Classify.
    report_records = []
    for rec in records:
        key = (rec["source"], rec["name"])
        pre_count, pre_err = pre.get(key, (0, True))
        post_count, post_err = post.get(key, (0, True))
        status = classify(pre_count, post_count, post_err)
        # Flip-attributable = a failure the flags-on flip INTRODUCED: an error that
        # appears only on flags-on, or a >=1->0 row drop absent from the flags-off
        # baseline. A query that fails identically on both loads is environmental
        # (federation privileges, external SERVICE endpoints, heavy-query timeouts)
        # and is NOT caused by the flip.
        flip_regression = (
            (post_err and not pre_err)
            or (not post_err and not pre_err and pre_count >= 1 and post_count == 0)
        )
        report_records.append({
            "source": rec["source"],
            "name": rec["name"],
            "pre_count": pre_count,
            "post_count": post_count,
            "errored": post_err,
            "errored_pre": pre_err,
            "flip_regression": flip_regression,
            "status": status,
        })

    save_report(report_records, args.report_path)
    n_fail = sum(1 for r in report_records if r["status"] == "FAIL")
    print(f"Report written to {args.report_path}: "
          f"{len(report_records) - n_fail} PASS, {n_fail} FAIL.")

    return 1 if n_fail else 0


if __name__ == "__main__":
    sys.exit(main())
