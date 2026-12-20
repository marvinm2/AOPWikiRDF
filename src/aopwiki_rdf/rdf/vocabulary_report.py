"""What an AOPO-only main file leaves out, as JSON (#176).

``--vocabulary aopo`` drops a literal that sits on an AOPO object property, because an
object property cannot hold one. The run logs how many; this report names them, so each
can be fixed in AOP-Wiki or accepted knowingly before the legacy layer goes. It lists

* ``lost_literals``: value, subject and property, for every dropped literal that the
  subject does not carry in another form. These values are in no AOPO-only file;
* ``dropped_but_kept_elsewhere``: counts of dropped literals that repeat a value the
  subject still has (the evidence summary on ``has_evidence``, the action strings);
* ``curies_written_as_iris``: strings such as ``"UBERON:0001255"`` written as the IRI;
* ``terms_not_in_the_ontology_yet``: AOPO terms the file uses that the registry marks as
  agreed but absent from ``aopo.owl``, with their triple counts. A switch to AOPO-only
  output would leave these as the only name for the data on them.
"""

from __future__ import annotations

import json
import logging

from rdflib import Graph, URIRef

from aopwiki_rdf.rdf.aopo import AopoRegistry

logger = logging.getLogger(__name__)

NOT_IN_ONTOLOGY = "not in aopo.owl yet"  # the registry's note on an agreed, unmerged term


def _names(reg: AopoRegistry) -> dict[str, str]:
    """PURL -> ``AOPO:0100063 has object``."""
    return {row["obo_purl"]: f"{aopo_id} {row['label']}" for aopo_id, row in reg.terms.items()}


def terms_not_in_ontology(g: Graph, reg: AopoRegistry) -> dict[str, int]:
    """AOPO terms used in ``g`` that the ontology does not define yet -> triples.

    A property is counted by the triples that use it, a class or value individual by
    the triples that point at it. The declarations of the terms themselves do not count.
    """
    counts = {}
    for aopo_id, row in reg.terms.items():
        if NOT_IN_ONTOLOGY not in (row.get("note") or ""):
            continue
        term = URIRef(row["obo_purl"])
        if row["kind"] in ("class", "individual"):
            used = sum(1 for _ in g.subject_predicates(term))
        else:
            used = sum(1 for _ in g.subject_objects(term))
        if used:
            counts[f"{aopo_id} {row['label']}"] = used
    return dict(sorted(counts.items()))


def build_report(g: Graph, reg: AopoRegistry, rewrite_report: dict) -> dict:
    """The JSON content, from the rewritten graph and ``rewrite_graph``'s own report."""
    names = _names(reg)
    lost = sorted(
        ({"subject": str(s), "property": names.get(str(p), str(p)), "value": str(o)}
         for s, p, o in rewrite_report["lost_literal_triples"]),
        key=lambda row: (row["property"], row["value"], row["subject"]),
    )
    lost_per_property: dict[str, int] = {}
    for row in lost:
        lost_per_property[row["property"]] = lost_per_property.get(row["property"], 0) + 1
    kept = {
        names.get(p, p): n - lost_per_property.get(names.get(p, p), 0)
        for p, n in sorted(rewrite_report["dropped_literals"].items())
    }
    return {
        "lost_literals": lost,
        "dropped_but_kept_elsewhere": {name: n for name, n in kept.items() if n},
        "curies_written_as_iris": {
            names.get(p, p): n for p, n in sorted(rewrite_report["curies_to_iris"].items())},
        "terms_not_in_the_ontology_yet": terms_not_in_ontology(g, reg),
    }


def write_report(path: str, g: Graph, reg: AopoRegistry, rewrite_report: dict) -> dict:
    """Write the report to ``path`` and log what it found; returns its content."""
    content = build_report(g, reg, rewrite_report)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(content, fh, indent=2, ensure_ascii=False)
        fh.write("\n")
    logger.info(
        "AOPO-only report: %d literal(s) in no AOPO form, %d term(s) not in the ontology yet -> %s",
        len(content["lost_literals"]), len(content["terms_not_in_the_ontology_yet"]), path)
    return content
