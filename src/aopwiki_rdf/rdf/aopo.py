"""AOP Ontology terms for the main RDF file (behind ``--aopo-terms``).

Everything here is driven by ``vocab/aopo-terms.tsv``, the registry generated from
the AOPO ontology (Ragingdemo/aopo) and the AOPO_terms term sheet. The registry is
the single place that pairs an AOPO identifier with

* ``emitted_iri`` -- the IRI this converter writes, and
* ``obo_purl``    -- the OBO PURL it is equivalent to.

So the eventual switch to OBO PURLs as the emitted form is a change to one column,
not a hunt through ``writer.py``; and the same file is what a validator needs in
order to overlay this dataset on the ontology.

Two things the registry encodes that matter when reading the code below:

* The AOPO value individuals live under ``http://purl.obolibrary.org/obo/aopo/value/``,
  which is the only IRI form the ontology declares for them. Their numeric
  ``AOPO:03000NN`` identifiers exist in the term sheet only, so each individual is
  written with an ``owl:sameAs`` to the numeric PURL as well.
* ``evidence_level`` and ``quantitative_understanding_level`` individuals carry the
  SAME ``rdfs:label`` in the ontology ("high", "moderate", ...), so a value lookup
  must be scoped by the value class, never by the label. ``value_iri`` takes the
  class identifier for exactly that reason.

Emission is purely additive. No existing triple is removed or changed, so a
consumer reading ``ncit:C25664`` or ``aopo:hasProcess`` keeps working.
"""

from __future__ import annotations

import csv
import logging
import pathlib
from collections import Counter

logger = logging.getLogger(__name__)

REGISTRY_PATH = (
    pathlib.Path(__file__).resolve().parents[3] / "vocab" / "aopo-terms.tsv"
)

NS_AOPO_TERM = "http://purl.obolibrary.org/obo/AOPO_"
NS_AOPO_VALUE = "http://purl.obolibrary.org/obo/aopo/value/"
NS_AOPO_LEGACY = "http://aopkb.org/aop_ontology#"

# COMPAT carve-out, same reasoning as GENES_PROVENANCE_ACTIVITIES in namespaces.py:
# prefixes.csv is iterated into unconditional sh:declare lines in the main file, so a
# new row there would change flag-off bytes. These two are declared inline instead,
# and only when the flag is on.
AOPO_PREFIX_LINES = (
    f"@prefix aopoterm: <{NS_AOPO_TERM}> .\n"
    f"@prefix aopov: <{NS_AOPO_VALUE}> .\n"
)

# Value classes whose individuals the writer resolves literals against.
EVIDENCE_LEVEL = "AOPO:0000235"
QU_LEVEL = "AOPO:0000236"
ADJACENCY = "AOPO:0000237"
BIO_ORG_LEVEL = "AOPO:0000238"
BIOLOGICAL_ACTION = "AOPO:0000229"
LIFE_STAGE = "AOPO:0000242"
OECD_STATUS = "AOPO:0000239"
WIKI_LICENSE = "AOPO:0000240"
SEX = "AOPO:0000241"

# The terms the writer emits, by AOPO identifier. writer.py refers to these names
# and resolves them through the registry, so no AOPO IRI is spelled out there and a
# change of emitted form stays a change to vocab/aopo-terms.tsv.
KEY_EVENT_COMPONENT = "AOPO:0000106"
APPLICABILITY_STATEMENT = "AOPO:0000231"
STRESSOR_ASSOCIATION = "AOPO:0000232"
HAS_EVIDENCE = "AOPO:0100027"
HAS_OECD_STATUS = "AOPO:0100058"
HAS_WIKI_LICENSE = "AOPO:0100059"
HAS_BIOLOGICAL_EVENT = "AOPO:0100061"
HAS_PROCESS = "AOPO:0100062"
HAS_OBJECT = "AOPO:0100063"
HAS_BIOLOGICAL_ORGANIZATION_LEVEL = "AOPO:0100065"
HAS_CELL_TERM = "AOPO:0100066"
HAS_ORGAN_TERM = "AOPO:0100067"
HAS_ADJACENCY = "AOPO:0100070"
HAS_QUANTITATIVE_UNDERSTANDING_LEVEL = "AOPO:0100071"
HAS_APPLICABILITY = "AOPO:0100068"
HAS_STRESSOR_ASSOCIATION = "AOPO:0100074"
ASSOCIATES_STRESSOR = "AOPO:0100079"
APPLIES_TO_TAXON = "AOPO:0100075"
APPLIES_TO_SEX = "AOPO:0100076"
HAS_ACTION = "AOPO:0100064"
APPLIES_TO_LIFE_STAGE = "AOPO:0100077"
QUANTITATIVE_CONSIDERATIONS = "AOPO:0200034"
QUANTITATIVE_UNDERSTANDING_DESCRIPTION = "AOPO:0200047"
WEIGHT_OF_EVIDENCE_SUMMARY = "AOPO:0200033"
REFERENCES = "AOPO:0200008"
USER_TERM = "AOPO:0200015"
EXPOSURE_CHARACTERIZATION = "AOPO:0200016"
WEIGHT_OF_EVIDENCE_VALUE = "AOPO:0200025"
DEVELOPMENT_STRATEGY = "AOPO:0200037"
POINT_OF_CONTACT = "AOPO:0200039"
COACH = "AOPO:0200041"
OECD_PROJECT = "AOPO:0200042"
HANDBOOK_VERSION = "AOPO:0200043"
APPLICABILITY_DESCRIPTION = "AOPO:0200035"

# Predicates whose declared range is a value class. The writer asks for the value
# through ``value_for``, which is the one place a literal can turn into an
# individual: writing the literal itself on any of these is the range violation.
VALUE_RANGE = {
    HAS_EVIDENCE: EVIDENCE_LEVEL,
    HAS_QUANTITATIVE_UNDERSTANDING_LEVEL: QU_LEVEL,
    HAS_ADJACENCY: ADJACENCY,
    HAS_BIOLOGICAL_ORGANIZATION_LEVEL: BIO_ORG_LEVEL,
    HAS_OECD_STATUS: OECD_STATUS,
    HAS_WIKI_LICENSE: WIKI_LICENSE,
    APPLIES_TO_SEX: SEX,
    HAS_ACTION: BIOLOGICAL_ACTION,
    APPLIES_TO_LIFE_STAGE: LIFE_STAGE,
}


def _curie(iri: str) -> str:
    """CURIE for an IRI in one of the three AOPO namespaces."""
    if iri.startswith(NS_AOPO_TERM):
        return "aopoterm:" + iri[len(NS_AOPO_TERM):]
    if iri.startswith(NS_AOPO_VALUE):
        return "aopov:" + iri[len(NS_AOPO_VALUE):]
    if iri.startswith(NS_AOPO_LEGACY):
        return "aopo:" + iri[len(NS_AOPO_LEGACY):]
    return f"<{iri}>"


class AopoRegistry:
    """The AOPO term registry, loaded once per run.

    ``skipped`` counts AOP-Wiki literals that no AOPO individual covers, per
    (value class, literal). They are reported at the end of the run and NOT
    written: putting a literal on a predicate whose range is a value class is
    the range violation this registry exists to avoid.
    """

    def __init__(self, path: pathlib.Path | str = REGISTRY_PATH):
        self.path = pathlib.Path(path)
        self.terms: dict[str, dict[str, str]] = {}
        self._values: dict[tuple[str, str], str] = {}
        self.skipped: Counter = Counter()
        self.literal_objects: Counter = Counter()
        self._load()

    def _load(self) -> None:
        with self.path.open(encoding="utf-8") as fh:
            rows = [line for line in fh if not line.startswith("#")]
        for row in csv.DictReader(rows, delimiter="\t"):
            self.terms[row["aopo_id"]] = row
            literal = row["aopwiki_literal"]
            if row["kind"] == "individual" and literal:
                # '|' separates the AOP-Wiki spellings one individual absorbs
                # ("Fetal|Foetal", "Adult|Adults"): data defects upstream, not
                # two stages.
                for spelling in literal.split("|"):
                    key = (row["value_class"], spelling.strip().casefold())
                    self._values[key] = _curie(row["emitted_iri"])
        logger.info(
            "AOPO registry: %d terms, %d value mappings from %s",
            len(self.terms),
            len(self._values),
            self.path.name,
        )

    # -- terms ------------------------------------------------------------
    def curie(self, aopo_id: str) -> str:
        """The CURIE this converter emits for an AOPO identifier."""
        return _curie(self.terms[aopo_id]["emitted_iri"])

    def label(self, aopo_id: str) -> str:
        return self.terms[aopo_id]["label"]

    def kind(self, aopo_id: str) -> str:
        """``class``, ``object_property``, ``data_property`` or ``individual``."""
        return self.terms[aopo_id]["kind"]

    def note_literal_object(self, aopo_id: str, count: int = 1) -> None:
        """Record objects dropped because the term is an object property.

        A handful of AOP-Wiki component and taxon values are names rather than
        IRIs. The legacy predicate keeps them; the AOPO object property cannot
        take them, so they are counted here and reported at the end of the run.
        """
        self.literal_objects[aopo_id] += count

    # -- values -----------------------------------------------------------
    def value_iri(self, value_class: str, literal: str | None) -> str | None:
        """CURIE of the individual of ``value_class`` that ``literal`` denotes.

        Returns None, and records the miss, when no individual covers it. The
        comparison is case-folded because the AOP-Wiki spellings ("Molecular",
        "Not Specified") differ in case from the ontology labels.
        """
        if not literal:
            return None
        cleaned = literal.strip().strip('"').strip()
        if not cleaned:
            return None
        found = self._values.get((value_class, cleaned.casefold()))
        if found is None:
            self.skipped[(value_class, cleaned)] += 1
        return found

    def value_for(self, aopo_id: str, literal: str | None) -> str | None:
        """CURIE of the individual that ``literal`` denotes on this predicate.

        The predicate's own declared range picks the value class, so the caller
        never has to know which of the two identically labelled sets ("high",
        "moderate", ...) it is in. None means the literal is unmapped: the
        caller writes nothing, and the miss is reported at the end of the run.
        """
        return self.value_iri(VALUE_RANGE[aopo_id], literal)

    def report_skipped(self) -> None:
        if not self.skipped:
            logger.info("AOPO value mapping: every literal resolved to an individual")
        for (value_class, literal), count in sorted(
            self.skipped.items(), key=lambda kv: -kv[1]
        ):
            logger.warning(
                "AOPO value mapping: no individual of %s (%s) for %r -- %d "
                "occurrence(s) left on the existing predicate only",
                value_class,
                self.label(value_class),
                literal,
                count,
            )
        for aopo_id, count in sorted(self.literal_objects.items(), key=lambda kv: -kv[1]):
            logger.warning(
                "AOPO object property %s (%s): %d object(s) are literals in the "
                "AOP-Wiki data and were left on the existing predicate only",
                aopo_id,
                self.label(aopo_id),
                count,
            )

    # -- blocks -----------------------------------------------------------
    def equivalence_block(self) -> str:
        """``owl:equivalentClass`` / ``owl:equivalentProperty`` to the OBO PURLs.

        One line per AOPO term this converter writes. This is what links the
        dataset's ``aopo:`` names to the ontology; without it the two are
        unrelated strings that merely look alike.
        """
        lines = [
            "# AOP Ontology terms. Every aopo: term this file uses is declared",
            "# equivalent to its OBO PURL in the AOP Ontology (AOPO). The AOPO",
            "# identifiers and labels come from vocab/aopo-terms.tsv; the PURLs are",
            "# pre-release and do not resolve yet.",
        ]
        by_kind = {"class": "owl:equivalentClass", "object_property": "owl:equivalentProperty",
                   "data_property": "owl:equivalentProperty"}
        for aopo_id, row in sorted(self.terms.items()):
            if row["kind"] == "individual" or not row["emitted_iri"]:
                continue
            if row["status"] == "held":
                # The IRI is reserved but nothing is written on it, so an
                # equivalence line would introduce a predicate that occurs
                # nowhere else in the file.
                continue
            predicate = by_kind[row["kind"]]
            lines.append(
                f'{_curie(row["emitted_iri"])}\n'
                f'\t{predicate}\t{_curie(row["obo_purl"])} ;\n'
                f'\trdfs:label\t"{row["label"].replace("_", " ")}" .'
            )
        return "\n".join(lines) + "\n\n"

    def mapping_block(self) -> str:
        """SKOS mappings from the borrowed IRIs to the AOPO terms for those fields.

        The 14 free-text predicates hold 10.1 MB of text, so the AOPO term is
        declared once against the IRI this converter borrowed rather than
        duplicating every literal. The relation is a SKOS mapping and not
        ``owl:equivalentProperty``, for two reasons: each borrowed IRI is a
        CLASS used as a predicate, and several do not denote the field at all
        (``nci:C68821`` is "Regulation", carrying known modulating factors).
        ``skos:closeMatch`` marks the ones that do denote it, ``relatedMatch``
        the rest.
        """
        lines = [
            "# AOP Ontology terms for the free-text fields this file writes on IRIs",
            "# borrowed from other vocabularies. Declared once, not duplicated onto",
            "# every literal. closeMatch: the borrowed term denotes the field;",
            "# relatedMatch: it does not, and only the AOPO term should be read as",
            "# naming what the literal holds.",
        ]
        for aopo_id, row in sorted(self.terms.items()):
            if not row["status"].startswith("mapping-") or not row["beside"]:
                continue
            predicate = ("skos:closeMatch" if row["status"] == "mapping-close"
                         else "skos:relatedMatch")
            lines.append(
                f'{row["beside"]}\n'
                f'\t{predicate}\t{_curie(row["obo_purl"])} ;\n'
                f'\trdfs:comment\t"carries the AOP-Wiki '
                f'{row["label"].replace("_", " ")} in this dataset" .'
            )
        return "\n".join(lines) + "\n\n"

    def value_individual_block(self) -> str:
        """Declare every AOPO value individual that occurs in the data."""
        lines = [
            "# AOPO value individuals. The aopov: IRIs are the form the ontology",
            "# declares; owl:sameAs carries the numeric AOPO identifier from the",
            "# term sheet, so either settles without a second migration.",
        ]
        for aopo_id, row in sorted(self.terms.items()):
            if row["kind"] != "individual" or not row["aopwiki_literal"]:
                continue
            xref = row.get("xref") or ""
            xref_line = ""
            if xref:
                strength, _, term = xref.partition(":")
                predicate = ("skos:closeMatch" if strength == "close"
                             else "skos:relatedMatch")
                xref_line = f'\t{predicate}\t{term.replace("PATO:", "pato:")} ;\n'
            lines.append(
                f'{_curie(row["emitted_iri"])}\n'
                f'\ta\t{_curie(self.terms[row["value_class"]]["obo_purl"])} ;\n'
                f'\trdfs:label\t"{row["label"]}" ;\n'
                f'{xref_line}'
                f'\tdc:source\t"AOPO" ;\n'
                f'\towl:sameAs\t{_curie(NS_AOPO_TERM + aopo_id.split(":")[1])} .'
            )
        return "\n".join(lines) + "\n\n"
