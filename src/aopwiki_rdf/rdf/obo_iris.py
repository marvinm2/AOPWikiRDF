"""Write the main file on the AOPO OBO PURLs instead of ``aopo:`` names (``--obo-iris``).

With ``--aopo-terms`` the main file keeps the readable ``http://aopkb.org/aop_ontology#``
names and declares each one equivalent to its OBO PURL. ``--obo-iris`` goes one step
further: once the file is written, every ``aopo:`` IRI is replaced by the AOPO term it
stands for (``aopo:has_key_event`` becomes ``AOPO:0100031``), so the old namespace does
not occur in the output at all.

The rewrite works on the finished graph rather than in the writer, because the parser
uses the ``aopo:`` names as dictionary keys and the writer writes those keys out as
predicates: a change there would have to find every one of them, and a missed one
would leak an old IRI. Here one table, ``vocab/aopo-terms.tsv``, decides every IRI:

* ``emitted_iri`` gives the readable name each AOPO term had so far;
* ``legacy_alias`` gives the older names that have no AOPO term of their own (the
  camelCase predicates, the classes used as predicates). A name used both as a
  predicate and as a class (``CellTypeContext``) maps by position.

Three further rules:

* The declaration triples of the old names (labels, comments, the equivalence lines)
  are dropped, and every AOPO class and property the file uses is declared afresh from
  the registry: its OWL type, label and, where the ontology has one, its definition.
* A literal on an AOPO object property is dropped and counted. The two cases in the
  data are the AOP weight-of-evidence summary on ``has_evidence``, which is also on
  ``weight_of_evidence_summary``, and ``"NOCAS"`` on ``has_chemical_entity``. The
  camelCase ``aopo:hasAction`` strings go too: the same subject carries the action as a
  value individual whose ``skos:altLabel`` is that wording. A literal kept in neither
  way is reported as lost. An OBO CURIE written as a string (``"UBERON:0001255"``) is
  turned into its IRI instead of dropped.
* ``rdfs:comment`` text that names an old IRI is rewritten to the AOPO CURIE.
* Duplicates collapse: ``aopo:hasAction`` and ``aopo:has_action`` carried the same
  object, so they become one triple.

An ``aopo:`` IRI that neither column covers stops the run, rather than going out under
the old namespace.
"""

from __future__ import annotations

import logging
import re
from collections import Counter

from rdflib import Graph, Literal, Namespace, URIRef
from rdflib.namespace import OWL, RDF, RDFS, SH, XSD

from aopwiki_rdf.rdf.aopo import NS_AOPO_LEGACY, NS_AOPO_TERM, AopoRegistry

logger = logging.getLogger(__name__)

DEFINITION = URIRef("http://purl.obolibrary.org/obo/IAO_0000115")
OBO = "http://purl.obolibrary.org/obo/"

# A literal on an object property that is an OBO CURIE (a data-entry slip upstream,
# e.g. "UBERON:0001255" in a cell-term slot) is written as the IRI it names.
OBO_CURIE = re.compile(r"^(UBERON|CL|GO|CHEBI|PR|PATO|NCBITaxon):(\d+)$")
AOPO_NAME_IN_TEXT = re.compile(r"\baopo:([A-Za-z_][\w]*)")

# Predicates whose object is a class, so a legacy name there maps through the
# class side of the table.
CLASS_POSITION = {RDF.type, RDFS.subClassOf, OWL.equivalentClass, SH.targetClass, SH["class"]}

# Literals whose text may name an old IRI and is rewritten to the AOPO CURIE.
TEXT_PREDICATES = {RDFS.comment}
SHAPE_TEXT_PREDICATES = {RDFS.comment, SH.name, SH.description, SH.message}

# Property shapes whose path does not map by name alone, keyed by (target class, path)
# in the old names. On an AOP, aopo:has_evidence held the weight-of-evidence summary,
# which --obo-iris keeps on weight_of_evidence_summary only.
SHAPE_PATH_OVERRIDES = {
    ("AdverseOutcomePathway", "has_evidence"): "AOPO:0200033",
}

OWL_TYPE = {
    "class": OWL.Class,
    "object_property": OWL.ObjectProperty,
    "data_property": OWL.DatatypeProperty,
}


class UnmappedLegacyIRI(ValueError):
    """An ``aopo:`` IRI that the registry gives no AOPO term for."""


def legacy_maps(reg: AopoRegistry) -> tuple[dict[str, URIRef], dict[str, URIRef]]:
    """Legacy local name -> AOPO PURL, once for properties and once for classes."""
    props: dict[str, URIRef] = {}
    classes: dict[str, URIRef] = {}
    for row in reg.terms.values():
        if row["kind"] == "individual":
            continue
        target = classes if row["kind"] == "class" else props
        names = []
        if row["emitted_iri"].startswith(NS_AOPO_LEGACY):
            names.append(row["emitted_iri"][len(NS_AOPO_LEGACY):])
        names += [n for n in (row.get("legacy_alias") or "").split("|") if n]
        for name in names:
            if name in target and target[name] != URIRef(row["obo_purl"]):
                raise ValueError(f"aopo:{name} maps to two AOPO terms")
            target[name] = URIRef(row["obo_purl"])
    return props, classes


def rewrite_graph(g: Graph, reg: AopoRegistry, declare: bool = True,
                  text_predicates=TEXT_PREDICATES) -> tuple[Graph, dict]:
    """Return ``g`` on AOPO PURLs, and a report of what was dropped.

    ``declare=False`` leaves out the AOPO declarations (for a shapes graph).
    """
    props, classes = legacy_maps(reg)
    kind_by_purl = {URIRef(r["obo_purl"]): r for r in reg.terms.values()}
    object_properties = {p for p, r in kind_by_purl.items() if r["kind"] == "object_property"}
    wording = {
        URIRef(r["obo_purl"]): {w.strip().casefold() for w in r["aopwiki_literal"].split("|")}
        for r in reg.terms.values() if r["kind"] == "individual" and r["aopwiki_literal"]
    }
    # in text a name is read as a property first (sh:name "aopo:CellTypeContext (..)")
    curie_of = {name: "AOPO:" + str(iri)[len(NS_AOPO_TERM):]
                for table in reversed(legacy_maps(reg)) for name, iri in table.items()}

    def local(iri) -> str | None:
        if isinstance(iri, URIRef) and str(iri).startswith(NS_AOPO_LEGACY):
            return str(iri)[len(NS_AOPO_LEGACY):]
        return None

    def as_property(iri):
        name = local(iri)
        if name is None:
            return iri
        if name in props:
            return props[name]
        raise UnmappedLegacyIRI(f"aopo:{name} used as a predicate has no AOPO term")

    def as_object(predicate, iri):
        name = local(iri)
        if name is None:
            return iri
        first, second = (classes, props) if predicate in CLASS_POSITION else (props, classes)
        if name in first:
            return first[name]
        if name in second:
            return second[name]
        raise UnmappedLegacyIRI(f"aopo:{name} used as an object has no AOPO term")

    out = Graph()
    for prefix, ns in g.namespaces():
        if str(ns) != NS_AOPO_LEGACY:
            out.bind(prefix, ns, replace=True)
    out.bind("AOPO", Namespace(NS_AOPO_TERM), replace=True)

    dropped_declarations = 0
    literal_drops: list[tuple] = []
    curies_to_iris: Counter = Counter()
    for s, p, o in g:
        if local(s) is not None:
            # declaration of an old name: replaced by the AOPO declarations below
            dropped_declarations += 1
            continue
        if p == SH.namespace and isinstance(o, Literal) and str(o) == NS_AOPO_LEGACY:
            o = Literal(NS_AOPO_TERM, datatype=XSD.anyURI)
        elif p == SH.prefix and isinstance(o, Literal) and str(o) == "aopo":
            o = Literal("AOPO")
        p2 = as_property(p)
        o2 = as_object(p, o)
        if p2 in object_properties and isinstance(o2, Literal):
            m = OBO_CURIE.match(str(o2).strip())
            if m:
                o2 = URIRef(f"{OBO}{m.group(1)}_{m.group(2)}")
                curies_to_iris[str(p2)] += 1
            else:
                literal_drops.append((s, p2, o2))
                continue
        elif p2 in text_predicates and isinstance(o2, Literal) and "aopo:" in str(o2):
            o2 = Literal(AOPO_NAME_IN_TEXT.sub(
                lambda m: curie_of.get(m.group(1), m.group(0)), str(o2)), lang=o2.language)
        out.add((s, p2, o2))

    # a dropped literal counts as lost when the subject has it under no other predicate
    dropped_literals: Counter = Counter()
    lost_literals: Counter = Counter()
    for s, p, o in literal_drops:
        dropped_literals[p] += 1
        if any(True for _ in out.predicates(s, o)):
            continue  # the same text is on the subject under another predicate
        text = str(o).strip().casefold()
        if any(text in wording.get(v, ()) for v in out.objects(s, p)):
            continue  # the subject carries the value individual for this wording
        lost_literals[(p, str(o))] += 1

    used = (set(out.predicates()) | set(out.objects(None, RDF.type))) if declare else set()
    declared = 0
    for term in sorted(used):
        row = kind_by_purl.get(term)
        if row is None or row["kind"] == "individual":
            continue
        out.add((term, RDF.type, OWL_TYPE[row["kind"]]))
        out.add((term, RDFS.label, Literal(row["label"].replace("_", " "))))
        if row.get("definition"):
            out.add((term, DEFINITION, Literal(row["definition"])))
        declared += 1

    # text that still names an old IRI, e.g. a comment written for the aopo: form
    stale_text = sum(1 for o in out.objects() if isinstance(o, Literal) and "aopo:" in str(o))

    report = {
        "dropped_declarations": dropped_declarations,
        "dropped_literals": {str(k): v for k, v in dropped_literals.items()},
        "curies_to_iris": dict(curies_to_iris),
        "lost_literals": {f"{k[0]} {k[1]!r}": v for k, v in lost_literals.items()},
        "declared_terms": declared,
        "literals_naming_aopo": stale_text,
    }
    return out, report


def rewrite_shapes(g: Graph, reg: AopoRegistry) -> Graph:
    """Port a SHACL shapes graph written for the ``aopo:`` names to the AOPO PURLs."""
    work = Graph()
    for prefix, ns in g.namespaces():
        work.bind(prefix, ns, replace=True)
    for triple in g:
        work.add(triple)
    for shape, target in g.subject_objects(SH.targetClass):
        target_name = str(target)[len(NS_AOPO_LEGACY):] if str(target).startswith(NS_AOPO_LEGACY) else None
        for prop in g.objects(shape, SH.property):
            path = g.value(prop, SH.path)
            if path is None or not str(path).startswith(NS_AOPO_LEGACY):
                continue
            path_name = str(path)[len(NS_AOPO_LEGACY):]
            override = SHAPE_PATH_OVERRIDES.get((target_name, path_name))
            if override is None:
                continue
            purl = URIRef(NS_AOPO_TERM + override.split(":")[1])
            work.remove((prop, SH.path, path))
            work.add((prop, SH.path, purl))
            for name in list(work.objects(prop, SH.name)):
                work.remove((prop, SH.name, name))
                work.add((prop, SH.name, Literal(str(name).replace("aopo:" + path_name, override))))
    out, _ = rewrite_graph(work, reg, declare=False, text_predicates=SHAPE_TEXT_PREDICATES)
    return out


def rewrite_file(path: str, reg: AopoRegistry | None = None) -> dict:
    """Rewrite a Turtle file in place onto the AOPO PURLs; returns the report."""
    reg = reg or AopoRegistry()
    g = Graph()
    g.parse(path, format="turtle")
    out, report = rewrite_graph(g, reg)
    out.serialize(path, format="turtle")
    logger.info(
        "OBO IRIs: %d -> %d triples; %d old declarations replaced by %d AOPO declarations",
        len(g), len(out), report["dropped_declarations"], report["declared_terms"],
    )
    for predicate, count in report["dropped_literals"].items():
        logger.warning("OBO IRIs: dropped %d literal(s) on object property %s", count, predicate)
    for predicate, count in report["curies_to_iris"].items():
        logger.warning("OBO IRIs: %d CURIE string(s) on %s written as IRIs", count, predicate)
    for what, count in report["lost_literals"].items():
        logger.warning("OBO IRIs: literal not kept elsewhere on its subject (%d x): %s", count, what)
    if report["literals_naming_aopo"]:
        logger.warning("OBO IRIs: %d literal(s) still mention 'aopo:'", report["literals_naming_aopo"])
    return report


def main(argv=None) -> int:
    """``python -m aopwiki_rdf.rdf.obo_iris FILE...``: rewrite finished main files in place.

    The same step as ``--obo-iris`` at the end of a build, for a file built with
    ``--aopo-terms`` only (CI validates the weekly file this way against shapes-obo/).
    """
    import argparse

    parser = argparse.ArgumentParser(description="Rewrite AOPWikiRDF.ttl files in place onto the AOPO PURLs")
    parser.add_argument("files", nargs="+", help="main files built with --aopo-terms")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s - %(message)s")
    reg = AopoRegistry()
    for path in args.files:
        rewrite_file(path, reg)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
