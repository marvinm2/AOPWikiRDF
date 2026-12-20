"""Write the main file's AOPO terms: the PURLs instead of, or beside, the ``aopo:`` names.

``--vocabulary`` chooses between the three forms the assertion layer can take.
``legacy`` is the output as it has always been and does not come here at all;
``aopo`` replaces every ``aopo:`` IRI by the AOPO term it stands for; ``both`` adds
the AOPO assertion beside the legacy one for the transition window (``mirror_graph``),
so that consumers can be ported one at a time. ``--obo-iris`` is the older spelling of
``aopo``.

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

from rdflib import BNode, Graph, Literal, Namespace, URIRef
from rdflib.namespace import OWL, RDF, RDFS, SH, XSD

from aopwiki_rdf.rdf.aopo import NS_AOPO_LEGACY, NS_AOPO_TERM, AopoRegistry
from aopwiki_rdf.rdf.vocabulary_report import write_report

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


class _Mapper:
    """The registry read as IRI tables, shared by the rewrite and the mirror.

    One instance answers three questions about an ``aopo:`` IRI: the AOPO term for
    it as a predicate, the AOPO term for it in an object position (where a name
    that is both a class and a predicate maps by position), and the CURIE to put
    in a comment that names it.
    """

    def __init__(self, reg: AopoRegistry) -> None:
        self.props, self.classes = legacy_maps(reg)
        self.kind_by_purl = {URIRef(r["obo_purl"]): r for r in reg.terms.values()}
        self.object_properties = {
            purl for purl, row in self.kind_by_purl.items()
            if row["kind"] == "object_property"
        }
        self.wording = {
            URIRef(r["obo_purl"]): {w.strip().casefold() for w in r["aopwiki_literal"].split("|")}
            for r in reg.terms.values() if r["kind"] == "individual" and r["aopwiki_literal"]
        }
        # in text a name is read as a property first (sh:name "aopo:CellTypeContext (..)")
        self.curie_of = {name: "AOPO:" + str(iri)[len(NS_AOPO_TERM):]
                         for table in (self.classes, self.props)
                         for name, iri in table.items()}

    def local(self, iri) -> str | None:
        """The local name of an ``aopo:`` IRI, or None for anything else."""
        if isinstance(iri, URIRef) and str(iri).startswith(NS_AOPO_LEGACY):
            return str(iri)[len(NS_AOPO_LEGACY):]
        return None

    def as_property(self, iri):
        name = self.local(iri)
        if name is None:
            return iri
        if name in self.props:
            return self.props[name]
        raise UnmappedLegacyIRI(f"aopo:{name} used as a predicate has no AOPO term")

    def as_object(self, predicate, iri):
        name = self.local(iri)
        if name is None:
            return iri
        first, second = ((self.classes, self.props) if predicate in CLASS_POSITION
                         else (self.props, self.classes))
        if name in first:
            return first[name]
        if name in second:
            return second[name]
        raise UnmappedLegacyIRI(f"aopo:{name} used as an object has no AOPO term")

    def obo_curie_iri(self, literal) -> URIRef | None:
        """``"UBERON:0001255"`` as the IRI it names; None if it is not a CURIE."""
        m = OBO_CURIE.match(str(literal).strip())
        return URIRef(f"{OBO}{m.group(1)}_{m.group(2)}") if m else None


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


def _declare_terms(out: Graph, kind_by_purl: dict, used) -> int:
    """Declare each AOPO term in ``used``: its OWL type, label and definition."""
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
    return declared


def rewrite_graph(g: Graph, reg: AopoRegistry, declare: bool = True,
                  text_predicates=TEXT_PREDICATES) -> tuple[Graph, dict]:
    """Return ``g`` on AOPO PURLs, and a report of what was dropped.

    ``declare=False`` leaves out the AOPO declarations (for a shapes graph).
    """
    mapper = _Mapper(reg)
    kind_by_purl, object_properties, wording, curie_of = (
        mapper.kind_by_purl, mapper.object_properties, mapper.wording, mapper.curie_of)
    local, as_property, as_object = mapper.local, mapper.as_property, mapper.as_object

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
            as_iri = mapper.obo_curie_iri(o2)
            if as_iri is not None:
                o2 = as_iri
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
    lost_triples: list[tuple] = []
    for s, p, o in literal_drops:
        dropped_literals[p] += 1
        if any(True for _ in out.predicates(s, o)):
            continue  # the same text is on the subject under another predicate
        text = str(o).strip().casefold()
        if any(text in wording.get(v, ()) for v in out.objects(s, p)):
            continue  # the subject carries the value individual for this wording
        lost_literals[(p, str(o))] += 1
        lost_triples.append((s, p, o))

    used = (set(out.predicates()) | set(out.objects(None, RDF.type))) if declare else set()
    declared = _declare_terms(out, kind_by_purl, used)

    # text that still names an old IRI, e.g. a comment written for the aopo: form
    stale_text = sum(1 for o in out.objects() if isinstance(o, Literal) and "aopo:" in str(o))

    report = {
        "dropped_declarations": dropped_declarations,
        "dropped_literals": {str(k): v for k, v in dropped_literals.items()},
        "curies_to_iris": dict(curies_to_iris),
        "lost_literals": {f"{k[0]} {k[1]!r}": v for k, v in lost_literals.items()},
        "lost_literal_triples": lost_triples,
        "declared_terms": declared,
        "literals_naming_aopo": stale_text,
    }
    return out, report


def mirror_graph(g: Graph, reg: AopoRegistry) -> tuple[Graph, dict]:
    """Return ``g`` with the AOPO assertion written beside every legacy one.

    The dual-emission window of T18 (``--vocabulary both``). Everything the file
    already says stays exactly as it is, and each triple that names an ``aopo:``
    term as its predicate or its object gains a second triple on the AOPO term.
    A consumer that queries the old names keeps working without a reasoner, and
    one written against the PURLs works on the same file.

    Three consequences of adding rather than replacing:

    * **Nothing is lost.** The ``aopo`` rewrite has to drop a literal sitting on
      what is an object property in AOPO (the weight-of-evidence summaries on
      ``has_evidence``, ``"NOCAS"``, the two ``"N/A"`` biological objects). Here
      the literal stays on its legacy predicate and only the mirror is skipped,
      which is what T10 requires. An OBO CURIE written as a string is still
      mirrored as the IRI it names.
    * **The declarations of the old names stay**, equivalence lines included, and
      every AOPO term the mirror introduces is declared beside them.
    * **The twins collapse.** ``aopo:hasAction`` and ``aopo:has_action`` are one
      AOPO property, so the second of the pair mirrors onto a triple that is
      already there; it is counted, not added twice.
    """
    mapper = _Mapper(reg)

    out = Graph()
    for prefix, ns in g.namespaces():
        out.bind(prefix, ns, replace=True)
    out.bind("AOPO", Namespace(NS_AOPO_TERM), replace=True)
    for triple in g:
        out.add(triple)

    mirrored: Counter = Counter()
    literals_on_legacy: Counter = Counter()
    curies_to_iris: Counter = Counter()
    collapsed = 0
    for s, p, o in g:
        if mapper.local(s) is not None:
            # a declaration of an old name: it already carries the equivalence
            # line to its AOPO term, so there is nothing to mirror.
            continue
        p2 = mapper.as_property(p)
        o2 = mapper.as_object(p, o)
        if p2 == p and o2 == o:
            continue
        if p2 in mapper.object_properties and isinstance(o2, Literal):
            as_iri = mapper.obo_curie_iri(o2)
            if as_iri is None:
                literals_on_legacy[str(p2)] += 1
                continue
            o2 = as_iri
            curies_to_iris[str(p2)] += 1
        if (s, p2, o2) in out:
            collapsed += 1
            continue
        out.add((s, p2, o2))
        mirrored[str(p2)] += 1

    # The service description declares one prefix per namespace in use; the
    # legacy declaration stays and AOPO gets its own beside it.
    prefix_declarations = 0
    for _, declaration in set(g.subject_objects(SH.declare)):
        namespace = g.value(declaration, SH.namespace)
        if namespace is None or str(namespace) != NS_AOPO_LEGACY:
            continue
        added = BNode()
        out.add((BNode(), SH.declare, added))
        out.add((added, SH.prefix, Literal("AOPO")))
        out.add((added, SH.namespace, Literal(NS_AOPO_TERM, datatype=XSD.anyURI)))
        prefix_declarations += 1

    declared = _declare_terms(
        out, mapper.kind_by_purl,
        set(out.predicates()) | set(out.objects(None, RDF.type)))

    report = {
        "mirrored_triples": sum(mirrored.values()),
        "mirrored_by_predicate": dict(mirrored),
        "collapsed_twins": collapsed,
        "literals_kept_on_legacy": {str(k): v for k, v in literals_on_legacy.items()},
        "curies_to_iris": dict(curies_to_iris),
        "declared_terms": declared,
        "prefix_declarations": prefix_declarations,
        "triples_before": len(g),
        "triples_after": len(out),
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


def rewrite_file(path: str, reg: AopoRegistry | None = None, mode: str = "aopo",
                 report_path: str | None = None) -> dict:
    """Rewrite a Turtle file in place; returns the report.

    ``mode="aopo"`` replaces the ``aopo:`` names by the AOPO PURLs; ``mode="both"``
    keeps them and writes the AOPO assertion beside each one. In ``aopo`` mode,
    ``report_path`` names a JSON file for what the output leaves out
    (``vocabulary_report``); ``both`` leaves nothing out and writes none.
    """
    reg = reg or AopoRegistry()
    g = Graph()
    g.parse(path, format="turtle")
    if mode == "both":
        out, report = mirror_graph(g, reg)
        out.serialize(path, format="turtle")
        logger.info(
            "Dual vocabulary: %d -> %d triples; %d AOPO assertion(s) beside the legacy ones, "
            "%d twin mirror(s) collapsed, %d AOPO term(s) declared",
            report["triples_before"], report["triples_after"], report["mirrored_triples"],
            report["collapsed_twins"], report["declared_terms"],
        )
        for predicate, count in report["literals_kept_on_legacy"].items():
            logger.info(
                "Dual vocabulary: %d literal(s) kept on the legacy predicate only, "
                "because %s is an object property", count, predicate)
        for predicate, count in report["curies_to_iris"].items():
            logger.warning("Dual vocabulary: %d CURIE string(s) mirrored as IRIs on %s",
                           count, predicate)
        return report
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
    if report_path:
        write_report(report_path, out, reg, report)
    return report


def main(argv=None) -> int:
    """``python -m aopwiki_rdf.rdf.obo_iris FILE...``: rewrite finished main files in place.

    The same step as ``--vocabulary aopo`` (or ``both``) at the end of a build, for a
    file built with ``--aopo-terms`` only (CI validates the weekly file this way
    against shapes-obo/).
    """
    import argparse

    parser = argparse.ArgumentParser(
        description="Rewrite AOPWikiRDF.ttl files in place onto the AOPO PURLs")
    parser.add_argument("files", nargs="+", help="main files built with --aopo-terms")
    parser.add_argument(
        "--vocabulary", choices=("aopo", "both"), default="aopo",
        help=("aopo (default): the AOPO PURLs replace the aopo: names. "
              "both: the AOPO assertion is written beside each legacy one."))
    parser.add_argument(
        "--report", default=None, metavar="JSON",
        help="With --vocabulary aopo and one file: where to write what the output leaves out.")
    args = parser.parse_args(argv)
    if args.report and (args.vocabulary != "aopo" or len(args.files) != 1):
        parser.error("--report goes with --vocabulary aopo and a single file")
    logging.basicConfig(level=logging.INFO, format="%(levelname)s - %(message)s")
    reg = AopoRegistry()
    for path in args.files:
        rewrite_file(path, reg, mode=args.vocabulary, report_path=args.report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
