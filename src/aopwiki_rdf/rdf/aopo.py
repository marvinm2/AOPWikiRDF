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
OECD_STATUS = "AOPO:0000239"
WIKI_LICENSE = "AOPO:0000240"
SEX = "AOPO:0000241"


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
        self._load()

    def _load(self) -> None:
        with self.path.open(encoding="utf-8") as fh:
            rows = [line for line in fh if not line.startswith("#")]
        for row in csv.DictReader(rows, delimiter="\t"):
            self.terms[row["aopo_id"]] = row
            literal = row["aopwiki_literal"]
            if row["kind"] == "individual" and literal:
                key = (row["value_class"], literal.strip().casefold())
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

    def report_skipped(self) -> None:
        if not self.skipped:
            logger.info("AOPO value mapping: every literal resolved to an individual")
            return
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
            predicate = by_kind[row["kind"]]
            lines.append(
                f'{_curie(row["emitted_iri"])}\n'
                f'\t{predicate}\t{_curie(row["obo_purl"])} ;\n'
                f'\trdfs:label\t"{row["label"].replace("_", " ")}" .'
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
            lines.append(
                f'{_curie(row["emitted_iri"])}\n'
                f'\ta\t{_curie(self.terms[row["value_class"]]["obo_purl"])} ;\n'
                f'\trdfs:label\t"{row["label"]}" ;\n'
                f'\tdc:source\t"AOPO" ;\n'
                f'\towl:sameAs\t{_curie(NS_AOPO_TERM + aopo_id.split(":")[1])} .'
            )
        return "\n".join(lines) + "\n\n"
