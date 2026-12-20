# Consumer gate

Before the published vocabulary changes (`--vocabulary both` to `--vocabulary aopo`, #174),
every service that queries AOP-Wiki RDF has to keep working. The consumer gate runs the
SPARQL queries of each consumer against two local loads of the same XML, a baseline and a
candidate, and lists the queries that stop answering. It is
`scripts/preflight_downstream.py` with `--clones` (#177).

## Consumers

| Consumer | Queries read |
|---|---|
| AOP-Wiki-Queries | the `sh:select`/`sh:ask` of every example `.ttl`; deprecated examples and examples for another endpoint are left out |
| AOP-Wiki-API | every `queries/**/*.rq`, rendered with the API's own loader: once with the required parameters, then once per optional filter and per flag; `compat/` templates with the compat registry's defaults |
| AOP-Wiki-RDF-dashboard | `static/data/methodology_notes.json`, plus every query the plots send, captured by running the dashboard's `scripts/build_query_store.py` against the baseline |
| molAOP-builder | every SPARQL string in `scripts/` and `src/` (WikiPathways queries left out) |
| molAOP-analyser | every SPARQL string in `services/` |
| sparql-mcp | the `aopwiki` profile's lookup templates, its version query and the queries its schema card sends; its examples are the AOP-Wiki-Queries corpus |
| AOP-Wiki-Snorql-UI | the `sparql:`/`query:` strings in `config.js` |

Python query strings with placeholders are filled with example IDs (AOP 37, KE 18, ...).
A placeholder without an example value is listed under the consumer's notes, not dropped
silently. The API, sparql-mcp and dashboard loaders run that repository's own code, so only
point them at clones you trust.

## Clones and staleness

The queries are read from local clones, never from their working trees: each consumer is
read with `git archive` at a commit of its remote default branch. Before that the gate asks
the remote (`git ls-remote`) where that branch is:

- `--clone-check fetch` (default): if the clone's `origin/<branch>` is behind, it is
  fetched (this only updates the remote-tracking ref; nothing is checked out). Status
  `current`.
- `--clone-check check`: nothing is fetched; a clone that is behind is `stale`.
- `--clone-check offline`: the remote is not asked; status `unverified`.

The report records repository, branch, commit and commit date for each consumer. A stale or
unverified clone cannot pass. `--ref NAME=REF` reads a consumer at another ref, for example
the branch that ports it (status `pinned`).

Clone paths come from a JSON file, `{"<consumer>": "<path>"}`, with paths relative to that
file. Copy `scripts/consumer-clones.example.json` to `consumer-clones.json` in the repository
root (ignored by git) and adjust it, or give single paths with `--clone NAME=PATH`.

## A run

```bash
XML=aop-wiki-xml-2026-12-14
FLAGS="--enable-bern2 --bern2-cache-only --enable-iri-labels --typed-dates --normalise-taxa --ker-assessments --aopo-terms"
python run_conversion.py --xml-file $XML --output-dir /tmp/gate/both $FLAGS --vocabulary both
python run_conversion.py --xml-file $XML --output-dir /tmp/gate/aopo $FLAGS --vocabulary aopo

# Two stores in the production layout, two in the dashboard's versioned-graph layout.
scripts/gate_store.sh up gate-both /tmp/gate/both 18901
scripts/gate_store.sh up gate-aopo /tmp/gate/aopo 18902
scripts/gate_store.sh up gate-both-v /tmp/gate/both 18903 2026-12-14
scripts/gate_store.sh up gate-aopo-v /tmp/gate/aopo 18904 2026-12-14

python scripts/preflight_downstream.py --clones consumer-clones.json \
  --flags-off-dir /tmp/gate/both \
  --baseline-endpoint http://localhost:18901/sparql --candidate-endpoint http://localhost:18902/sparql \
  --baseline-versioned-endpoint http://localhost:18903/sparql \
  --candidate-versioned-endpoint http://localhost:18904/sparql --version 2026-12-14 \
  --baseline-label "vocabulary both" --candidate-label "vocabulary aopo" \
  --report-path consumer-gate-report.md --json-path consumer-gate-report.json

for s in gate-both gate-aopo gate-both-v gate-aopo-v; do scripts/gate_store.sh down $s; done
```

`gate_store.sh` binds each store to 127.0.0.1 only and `down` removes only containers it
started itself (they carry a label). The stores use the production loader,
`deploy/aopwiki-snorql/load.sh`.

The exit code is 0 only when every consumer passes.

## Reading the report

One row per consumer, then one section per consumer with its queries grouped by verdict:

- **DROPS TO 0**: rows on the baseline, none on the candidate. A one-row result holding
  only zeros or empty cells (a `COUNT` over nothing) counts as 0 rows.
- **NEW ERROR**: answered on the baseline, fails on the candidate.
- **LESS**: still answers, but with fewer rows, a column that lost all its values, or a
  smaller count. Not a failure, but worth a look: an `OPTIONAL` or `UNION` branch can go
  silent without the query failing.
- **NOT EXERCISED**: no rows on the baseline either, so the run says nothing about it.
  Often a sign that an example ID no longer exists.
- **BASELINE ERROR / ERROR ON BOTH**: the query fails already on the baseline.

The `aopo: terms` column lists the legacy terms a query uses: the port's to-do list. A
consumer passes when its clone is current, all its queries could be read, and none of them
drops to 0 or starts failing.
