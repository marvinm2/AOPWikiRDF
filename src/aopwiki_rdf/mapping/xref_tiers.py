"""Graded SKOS cross-reference links (#168, behind ``--xref-tiers``).

The cross-references used to be written as ``owl:sameAs`` and ``skos:exactMatch``
on every pair. Both are transitive, and on release 2026.12.09 they closed into
3,218 identity components that merged a gene with all its proteins, different
genes, different species and different chemicals. This module decides, per pair,
which of two SKOS tiers it gets:

``skos:exactMatch``
    only where a source confirms a same-scope one-to-one link: gene to NCBI Gene
    and Ensembl (BridgeDb, kept as is), a PRO ``exact`` row, and a chemical
    target whose structure has the same InChIKey as the AOP-Wiki chemical
    (compared without the standard/non-standard flag).
``skos:closeMatch``
    every other pair: gene to UniProt (after the reviewed-entry filter below),
    PRO ``is_a`` rows, and the remaining chemical targets.

During the transition window a ``closeMatch`` pair may also carry the legacy
``skos:exactMatch`` (``Link.legacy``), but only when the pair is one-to-one
within the target namespace, so the legacy triples no longer equate
stereoisomers, ions or sibling proteins. Writing them is the writer's call
(``config.emit_legacy_predicates``).

Network lookups (UniProt reviewed entries, UniChem, Wikidata) degrade: a failed
download falls back to the previous local copy, a failed InChIKey lookup keeps
the cached answer or, without one, leaves the pair at ``closeMatch``. None of
them fails the build.
"""

from __future__ import annotations

import csv
import datetime
import json
import logging
import os
import re
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import requests

logger = logging.getLogger(__name__)

EXACT = "skos:exactMatch"
CLOSE = "skos:closeMatch"

USER_AGENT = "AOPWikiRDF-converter (https://github.com/marvinm2/AOPWikiRDF)"

UNIPROT_REVIEWED_URL = (
    "https://rest.uniprot.org/uniprotkb/stream"
    "?query=organism_id:9606+AND+reviewed:true"
    "&fields=accession,xref_hgnc,gene_primary&format=tsv"
)
UNIPROT_REVIEWED_FILENAME = "uniprot-human-reviewed-hgnc.tsv"

UNICHEM_URL = "https://www.ebi.ac.uk/unichem/api/v1/compounds"
WDQS_URL = "https://query.wikidata.org/sparql"

# The chedict keys that hold BridgeDb chemical targets, in writing order.
CHEMICAL_TARGET_KEYS = (
    "cheminf:000407", "cheminf:000405", "cheminf:000567", "cheminf:000412",
    "cheminf:000140", "cheminf:000406", "cheminf:000408", "cheminf:000409",
    "cheminf:000564",
)

# UniChem source id -> how the converter writes that database's identifiers.
_UNICHEM_SOURCES = {
    1: lambda i: f"chembl.compound:{i}",
    2: lambda i: f"drugbank:{i}",
    6: lambda i: (f"kegg.drug:{i}" if i.startswith("D") else f"kegg.compound:{i}"),
    7: lambda i: f"chebi:{i.split('CHEBI:')[-1]}",
    18: lambda i: f"hmdb:{normalise_hmdb(i)}",
    22: lambda i: f"pubchem.compound:{i}",
    33: lambda i: f"lipidmaps:{i}",
}

_INCHIKEY_RE = re.compile(r"^[A-Z]{14}-[A-Z]{10}-[A-Z]$")


@dataclass(frozen=True)
class Link:
    """One cross-reference from a subject to ``target`` under ``predicate``.

    ``legacy`` marks a ``closeMatch`` pair that is one-to-one within its
    namespace and may also carry the legacy ``skos:exactMatch`` during the
    transition window.
    """

    target: str
    predicate: str
    legacy: bool = False


def namespace(curie: str) -> str:
    """The prefix of a CURIE (``'chebi:15377'`` -> ``'chebi'``)."""
    return curie.split(":", 1)[0]


def split_links(links, legacy_on: bool):
    """Split links into the objects of ``skos:exactMatch`` and ``skos:closeMatch``.

    A legacy pair is written under both predicates when ``legacy_on`` is True,
    which SKOS S46 allows because ``exactMatch`` is a sub-property of
    ``closeMatch``.
    """
    exact, close = [], []
    for link in links:
        if link.predicate == EXACT:
            exact.append(link.target)
        else:
            close.append(link.target)
            if legacy_on and link.legacy:
                exact.append(link.target)
    return exact, close


def _one_to_one(pairs):
    """Pairs (subject, target) that are 1:1 within the target's namespace.

    A pair qualifies when the subject has no other target in that namespace and
    the target belongs to no other subject.
    """
    per_subject_ns = defaultdict(set)
    per_target = defaultdict(set)
    for subject, target in pairs:
        per_subject_ns[(subject, namespace(target))].add(target)
        per_target[target].add(subject)
    return {
        (s, t) for s, t in pairs
        if len(per_subject_ns[(s, namespace(t))]) == 1 and len(per_target[t]) == 1
    }


# ---------------------------------------------------------------------------
# Genes: UniProt filter and tiers
# ---------------------------------------------------------------------------


def download_uniprot_reviewed(data_dir, url=UNIPROT_REVIEWED_URL, timeout=120,
                              max_retries=3):
    """Download the human reviewed UniProt entries with their HGNC ids.

    Returns the path of the file to use: the fresh download, or the previous
    copy in ``data_dir`` when the download fails, or None when neither exists.
    """
    from aopwiki_rdf.mapping.protein_ontology import fetch_to_file

    dest = Path(data_dir) / UNIPROT_REVIEWED_FILENAME
    last_exc = None
    for attempt in range(1, max(1, max_retries) + 1):
        try:
            fetch_to_file(url, dest, timeout)
            with open(dest, encoding="utf-8") as fh:
                header = fh.readline()
            if not header.startswith("Entry"):
                raise OSError(f"unexpected UniProt header: {header[:80]!r}")
            logger.info("Downloaded UniProt human reviewed entries to %s", dest)
            return dest
        except Exception as exc:  # noqa: BLE001 -- network errors are heterogeneous
            last_exc = exc
            logger.warning("UniProt download attempt %d/%d failed: %s",
                           attempt, max(1, max_retries), exc)
            if attempt < max(1, max_retries):
                time.sleep(2 * attempt)
    if dest.is_file() and dest.stat().st_size > 0:
        logger.error("UniProt download failed (%s); using the previous copy %s",
                     last_exc, dest)
        return dest
    logger.error("UniProt download failed (%s) and no previous copy exists", last_exc)
    return None


def load_uniprot_reviewed(path):
    """Parse the UniProt TSV into ``(acc_to_hgnc, hgnc_to_acc)``.

    HGNC ids are numeric strings (``'1100'``). An entry can name several HGNC
    ids (``HGNC:4762;HGNC:4763;``) and a gene several entries.
    """
    acc_to_hgnc = defaultdict(set)
    hgnc_to_acc = defaultdict(list)
    with open(path, encoding="utf-8") as fh:
        reader = csv.reader(fh, delimiter="\t")
        next(reader, None)
        for row in reader:
            if len(row) < 2 or not row[0]:
                continue
            acc = row[0].strip()
            for hgnc in row[1].split(";"):
                hgnc = hgnc.strip()
                if not hgnc.startswith("HGNC:"):
                    continue
                numeric = hgnc[5:]
                acc_to_hgnc[acc].add(numeric)
                if acc not in hgnc_to_acc[numeric]:
                    hgnc_to_acc[numeric].append(acc)
    return dict(acc_to_hgnc), {k: sorted(v) for k, v in hgnc_to_acc.items()}


def filter_gene_uniprot(geneiddict, acc_to_hgnc, hgnc_to_acc):
    """Keep only the BridgeDb UniProt accessions that are the gene's own product.

    An accession stays when it is a human Swiss-Prot entry whose UniProt HGNC
    cross-reference is this gene. A gene left with none gets UniProt's own
    reviewed entries for its HGNC id. NCBI Gene and Ensembl links are untouched.

    Returns ``(geneiddict, listofuniprot, stats)``; the input is not modified.
    """
    out = {}
    listofuniprot = []
    stats = {"genes": 0, "uniprot_before": 0, "uniprot_after": 0, "filled": [],
             "genes_without_uniprot": []}
    for gene, xrefs in geneiddict.items():
        stats["genes"] += 1
        numeric = gene[5:] if gene.startswith("hgnc:") else gene
        others = [x for x in xrefs if not x.startswith("uniprot:")]
        before = [x for x in xrefs if x.startswith("uniprot:")]
        stats["uniprot_before"] += len(before)
        kept = [x for x in before if numeric in acc_to_hgnc.get(x[8:], ())]
        if not kept and hgnc_to_acc.get(numeric):
            kept = ["uniprot:" + a for a in hgnc_to_acc[numeric]]
            stats["filled"].append(gene)
        if not kept:
            stats["genes_without_uniprot"].append(gene)
        stats["uniprot_after"] += len(kept)
        out[gene] = others + kept
        for x in kept:
            if x not in listofuniprot:
                listofuniprot.append(x)
    logger.info(
        "UniProt filter: %d -> %d gene-protein links for %d genes; %d genes filled "
        "from UniProt, %d without a reviewed entry",
        stats["uniprot_before"], stats["uniprot_after"], stats["genes"],
        len(stats["filled"]), len(stats["genes_without_uniprot"]),
    )
    return out, listofuniprot, stats


def tier_gene_links(geneiddict):
    """Gene -> NCBI Gene / Ensembl: exactMatch. Gene -> UniProt: closeMatch."""
    uniprot_pairs = [(g, x) for g, xs in geneiddict.items() for x in xs
                     if x.startswith("uniprot:")]
    one_to_one = _one_to_one(uniprot_pairs)
    links = {}
    for gene, xrefs in geneiddict.items():
        links[gene] = [
            Link(x, CLOSE, (gene, x) in one_to_one) if x.startswith("uniprot:")
            else Link(x, EXACT)
            for x in xrefs
        ]
    return links


# ---------------------------------------------------------------------------
# Protein Ontology
# ---------------------------------------------------------------------------


def tier_pr_links(prodict, match_types):
    """PR -> identifier from column 3 of promapping.txt.

    ``exact`` -> exactMatch; anything else (``is_a``) -> closeMatch.
    ``match_types`` is ``{pr_id: {identifier: 'exact' | 'is_a'}}``; a pair with
    no recorded type is treated as ``is_a``.
    """
    close_pairs = [(pr, x) for pr, xs in prodict.items() for x in xs
                   if match_types.get(pr, {}).get(x) != "exact"]
    one_to_one = _one_to_one(close_pairs)
    links = {}
    for pr, xrefs in prodict.items():
        seen = []
        out = []
        for x in xrefs:
            if x in seen:
                continue
            seen.append(x)
            if match_types.get(pr, {}).get(x) == "exact":
                out.append(Link(x, EXACT))
            else:
                out.append(Link(x, CLOSE, (pr, x) in one_to_one))
        links[pr] = out
    return links


# ---------------------------------------------------------------------------
# Chemicals: target clean-up, InChIKey check, tiers
# ---------------------------------------------------------------------------


def normalise_hmdb(identifier: str) -> str:
    """HMDB ids to the current 7-digit form (``HMDB00123`` -> ``HMDB0000123``)."""
    m = re.fullmatch(r"HMDB(\d+)", identifier)
    if not m or len(m.group(1)) >= 7:
        return identifier
    return "HMDB" + m.group(1).zfill(7)


def _clean_target(curie: str) -> str:
    if curie.startswith("hmdb:"):
        return "hmdb:" + normalise_hmdb(curie[5:])
    if curie.startswith("kegg.compound:D"):
        return "kegg.drug:" + curie[len("kegg.compound:"):]
    return curie


def load_exclusions(path):
    """Read ``vocab/xref-exclusions.tsv``: ``cas``, ``target``, ``reason``.

    Returns ``{cas_curie: {target_curie: reason}}``. A missing file means no
    exclusions.
    """
    out = defaultdict(dict)
    path = Path(path)
    if not path.is_file():
        logger.warning("No cross-reference exclusion list at %s", path)
        return {}
    with open(path, encoding="utf-8") as fh:
        for row in csv.DictReader((line for line in fh if not line.startswith("#")),
                                  delimiter="\t"):
            if row.get("cas") and row.get("target"):
                out[row["cas"].strip()][row["target"].strip()] = (row.get("reason") or "").strip()
    return dict(out)


def clean_chemical_targets(chem_result, exclusions):
    """Normalise and de-duplicate the BridgeDb chemical targets in place.

    HMDB ids go to the 7-digit form, KEGG D-numbers move to ``kegg.drug:``,
    repeated targets are dropped and the confirmed BridgeDb errors in
    ``exclusions`` are removed. The ``listof*`` lists in ``chem_result`` are
    rebuilt from what is left. Returns the list of excluded pairs.
    """
    from aopwiki_rdf.mapping.chemical_mapper import _DB_KEY_TO_LIST

    chedict = chem_result["chedict"]
    excluded = []
    lists = {name: [] for name in _DB_KEY_TO_LIST.values()}
    for che in chedict.values():
        cas = che.get("dc:identifier", "")
        drop = exclusions.get(cas, {})
        for key in CHEMICAL_TARGET_KEYS:
            if key not in che:
                continue
            kept = []
            for target in che[key]:
                target = _clean_target(target)
                if target in drop:
                    pair = {"cas": cas, "target": target, "reason": drop[target]}
                    if pair not in excluded:  # BridgeDb can return a target twice
                        excluded.append(pair)
                    continue
                if target not in kept:
                    kept.append(target)
            if kept:
                che[key] = kept
                list_name = _DB_KEY_TO_LIST[key]
                for target in kept:
                    if target not in lists[list_name]:
                        lists[list_name].append(target)
            else:
                del che[key]
    chem_result.update(lists)
    if excluded:
        logger.info("Excluded %d known-wrong BridgeDb chemical pairs", len(excluded))
    return excluded


def flag_insensitive_inchikey(key: str | None) -> str | None:
    """The standard form of an InChIKey, ignoring the standard/non-standard flag.

    Accepts ``'inchikey:XXXX'`` or a bare key. The flag is the 9th character of
    the second block (``S`` standard, ``N`` non-standard); it is set to ``S`` so a
    non-standard AOP-Wiki key matches the standard key of the same structure.
    Returns None for anything that is not an InChIKey.
    """
    if not key:
        return None
    key = key.split(":", 1)[1] if key.startswith("inchikey:") else key
    key = key.strip().strip('"').upper()
    if not _INCHIKEY_RE.match(key):
        return None
    first, second, third = key.split("-")
    return f"{first}-{second[:8]}S{second[9]}-{third}"


class InchikeyCache:
    """JSON cache of InChIKey lookups, so a failed lookup keeps the last answer."""

    def __init__(self, path, max_age_days=28):
        self.path = Path(path)
        self.max_age = datetime.timedelta(days=max_age_days)
        self.data = {"unichem": {}, "wikidata": {}}
        if self.path.is_file():
            try:
                loaded = json.loads(self.path.read_text(encoding="utf-8"))
                for section in self.data:
                    self.data[section].update(loaded.get(section, {}))
            except (OSError, ValueError) as exc:
                logger.warning("Ignoring unreadable InChIKey cache %s: %s", self.path, exc)

    def get(self, section, key):
        entry = self.data[section].get(key)
        return entry["value"] if entry else None

    def fresh(self, section, key, today):
        entry = self.data[section].get(key)
        if not entry:
            return False
        try:
            fetched = datetime.date.fromisoformat(entry["fetched"])
        except (KeyError, ValueError):
            return False
        return today - fetched <= self.max_age

    def put(self, section, key, value, today):
        self.data[section][key] = {"value": value, "fetched": today.isoformat()}

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, indent=1, sort_keys=True) + "\n",
                       encoding="utf-8")
        os.replace(tmp, self.path)


def _unichem_lookup(inchikey, timeout, attempts=3):
    """Identifiers UniChem lists for one standard InChIKey (or None on failure).

    UniChem answers an unknown key with 200 and an empty list, which is cached
    as such. Under load it times out on some requests, so each lookup is tried
    ``attempts`` times with a growing pause.
    """
    body = None
    for attempt in range(1, attempts + 1):
        try:
            response = requests.post(
                UNICHEM_URL,
                json={"type": "inchikey", "compound": inchikey},
                headers={"Accept": "application/json", "User-Agent": USER_AGENT},
                timeout=timeout,
            )
            response.raise_for_status()
            body = response.json()
            break
        except (requests.RequestException, ValueError) as exc:
            logger.debug("UniChem lookup %d/%d failed for %s: %s",
                         attempt, attempts, inchikey, exc)
            if attempt < attempts:
                time.sleep(3 * attempt)
    if body is None:
        return None
    ids = set()
    for compound in body.get("compounds", []) or []:
        for source in compound.get("sources", []) or []:
            make = _UNICHEM_SOURCES.get(source.get("id"))
            if make and source.get("compoundId"):
                ids.add(make(str(source["compoundId"])))
    return sorted(ids)


def _wikidata_lookup(qids, timeout):
    """``{qid: [inchikeys]}`` from Wikidata P235 for a batch, or None on failure."""
    values = " ".join(f"wd:{q}" for q in qids)
    query = (
        "PREFIX wd: <http://www.wikidata.org/entity/>\n"
        "PREFIX wdt: <http://www.wikidata.org/prop/direct/>\n"
        f"SELECT ?item ?key WHERE {{ VALUES ?item {{ {values} }} ?item wdt:P235 ?key }}"
    )
    try:
        response = requests.post(
            WDQS_URL, data={"query": query},
            headers={"Accept": "application/sparql-results+json", "User-Agent": USER_AGENT},
            timeout=timeout,
        )
        response.raise_for_status()
        rows = response.json()["results"]["bindings"]
    except (requests.RequestException, ValueError, KeyError) as exc:
        logger.warning("Wikidata InChIKey batch failed: %s", exc)
        return None
    out = {q: [] for q in qids}
    for row in rows:
        qid = row["item"]["value"].rsplit("/", 1)[-1]
        out.setdefault(qid, []).append(row["key"]["value"])
    return out


def lookup_structure_ids(chedict, cache_path, timeout=30, workers=4, today=None,
                         offline=False):
    """Fetch, per AOP-Wiki InChIKey, the target ids that share that structure.

    Returns ``(verified_by_key, wikidata_keys, stats)``:
    ``verified_by_key`` maps a flag-insensitive InChIKey to the target CURIEs
    UniChem lists for it; ``wikidata_keys`` maps a ``wikidata:Q..`` CURIE to its
    flag-insensitive P235 InChIKeys. Cached answers younger than the cache's max
    age are reused; with ``offline`` only the cache is read.
    """
    today = today or datetime.date.today()
    cache = InchikeyCache(cache_path)
    keys = sorted({k for che in chedict.values()
                   if (k := flag_insensitive_inchikey(che.get("cheminf:000059")))})
    # Only well-formed item ids go into the SPARQL text.
    qids = sorted({q for che in chedict.values()
                   for t in che.get("cheminf:000567", []) if t.startswith("wikidata:")
                   if re.fullmatch(r"Q[0-9]+", q := t.split(":", 1)[1])})

    stats = {"inchikeys": len(keys), "unichem_fetched": 0, "unichem_failed": 0,
             "wikidata_items": len(qids), "wikidata_failed_batches": 0}

    todo = [] if offline else [k for k in keys if not cache.fresh("unichem", k, today)]
    if todo:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for key, ids in zip(todo, pool.map(lambda k: _unichem_lookup(k, timeout), todo)):
                if ids is None:
                    stats["unichem_failed"] += 1
                else:
                    cache.put("unichem", key, ids, today)
                    stats["unichem_fetched"] += 1

    qtodo = [] if offline else [q for q in qids if not cache.fresh("wikidata", q, today)]
    for i in range(0, len(qtodo), 200):
        batch = qtodo[i:i + 200]
        result = _wikidata_lookup(batch, timeout)
        if result is None:
            stats["wikidata_failed_batches"] += 1
            continue
        for qid in batch:
            cache.put("wikidata", qid, sorted(result.get(qid, [])), today)

    if not offline:
        cache.save()

    verified_by_key = {k: set(cache.get("unichem", k) or []) for k in keys}
    wikidata_keys = {}
    for qid in qids:
        values = cache.get("wikidata", qid) or []
        wikidata_keys["wikidata:" + qid] = {
            k for v in values if (k := flag_insensitive_inchikey(v))}
    if stats["unichem_failed"] or stats["wikidata_failed_batches"]:
        logger.error(
            "InChIKey lookups incomplete: %d UniChem lookups and %d Wikidata batches "
            "failed; those pairs keep their cached tier or stay closeMatch",
            stats["unichem_failed"], stats["wikidata_failed_batches"],
        )
    logger.info("InChIKey lookups: %d keys (%d fetched now), %d Wikidata items",
                len(keys), stats["unichem_fetched"], len(qids))
    return verified_by_key, wikidata_keys, stats


def tier_chemical_links(chedict, verified_by_key, wikidata_keys):
    """CAS -> X: exactMatch on InChIKey identity, closeMatch otherwise.

    Returns ``{cas_curie: [Link]}`` for chemicals with at least one target.
    """
    pairs = []
    per_cas = {}
    for che in chedict.values():
        cas = che.get("dc:identifier", "")
        if not cas or '"' in cas:
            continue
        targets = []
        for key in CHEMICAL_TARGET_KEYS:
            for t in che.get(key, []):
                if t not in targets:
                    targets.append(t)
        if not targets:
            continue
        per_cas[cas] = (flag_insensitive_inchikey(che.get("cheminf:000059")), targets)
        pairs.extend((cas, t) for t in targets)

    one_to_one = _one_to_one(pairs)
    links = {}
    for cas, (key, targets) in per_cas.items():
        same = verified_by_key.get(key, set()) if key else set()
        out = []
        for t in targets:
            verified = key is not None and (
                t in same or key in wikidata_keys.get(t, ()))
            out.append(Link(t, EXACT) if verified
                       else Link(t, CLOSE, (cas, t) in one_to_one))
        links[cas] = out
    return links


def count_links(links_by_subject):
    """``{predicate: n, 'legacy': n}`` over ``{subject: [Link]}``."""
    counts = defaultdict(int)
    for links in links_by_subject.values():
        for link in links:
            counts[link.predicate] += 1
            if link.legacy:
                counts["legacy"] += 1
    return dict(counts)


# ---------------------------------------------------------------------------
# Pipeline entry points
# ---------------------------------------------------------------------------

XREF_EXCLUSIONS_PATH = Path(__file__).resolve().parents[3] / "vocab" / "xref-exclusions.tsv"


def apply_to_chemicals(config, chem_result):
    """Clean the BridgeDb chemical targets and tier them; returns ``(links, report)``.

    Mutates ``chem_result`` (the ``chedict`` targets and the ``listof*`` lists).
    """
    excluded = clean_chemical_targets(chem_result, load_exclusions(XREF_EXCLUSIONS_PATH))
    verified_by_key, wikidata_keys, lookup_stats = lookup_structure_ids(
        chem_result["chedict"], cache_path=config.xref_cache_path,
        timeout=config.request_timeout, offline=config.xref_cache_only,
    )
    links = tier_chemical_links(chem_result["chedict"], verified_by_key, wikidata_keys)
    return links, {"links": count_links(links), "excluded": excluded,
                   "lookups": lookup_stats}


def apply_to_genes(config, xref_result):
    """Filter gene -> UniProt to reviewed own products and tier the links.

    Mutates ``xref_result`` (``geneiddict``, ``listofuniprot``) and returns
    ``(links, report)``. Without the UniProt file (download failed and no
    previous copy) the BridgeDb accessions stay unfiltered and an error is logged.
    """
    report = {}
    path = download_uniprot_reviewed(
        config.data_dir, url=config.uniprot_reviewed_url,
        timeout=max(config.request_timeout, 120), max_retries=config.max_retries,
    )
    if path is not None:
        acc_to_hgnc, hgnc_to_acc = load_uniprot_reviewed(path)
        geneiddict, listofuniprot, stats = filter_gene_uniprot(
            xref_result["geneiddict"], acc_to_hgnc, hgnc_to_acc)
        xref_result["geneiddict"] = geneiddict
        xref_result["listofuniprot"] = listofuniprot
        report["uniprot_filter"] = stats
    else:
        logger.error("UniProt filter skipped: gene -> UniProt links are unfiltered")
        report["uniprot_filter"] = {"skipped": True}
    links = tier_gene_links(xref_result["geneiddict"])
    report["links"] = count_links(links)
    return links, report


def write_report(report, path):
    """Write the tier counts, exclusions and lookup coverage as JSON."""
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=1, sort_keys=True, default=sorted)
        fh.write("\n")
