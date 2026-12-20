#!/usr/bin/env python3
"""Build vocab/aopo-terms.tsv, the AOPO term registry the converter emits from (#178).

The registry pairs every AOPO term with the IRI the converter writes for it. Two kinds
of column:

* refreshed from the ontology on every run: ``kind``, ``label``, ``definition``
  (IAO:0000115) and, for a value individual, the class it instantiates. Read from
  ``aopo.owl`` of InSilicoVida-Research-Lab/aopo at a PINNED commit, never a branch,
  until the ``AOPO_`` PURLs resolve.
* curated here, by AOPO id: ``emitted_iri``, ``legacy_alias``, ``value_class``,
  ``aopwiki_literal``, ``beside``, ``status``, ``note``, ``xref`` (the tables below).

The run fails (exit 1, nothing written) when a term the converter emits is missing
from the ontology or deprecated there. Terms curated as PENDING_* are exempt from the
"missing" check while the ontology lacks them. A changed label or definition is
reported, not treated as an error, because it is what a refresh is for.

Usage:
    python3 scripts/build_aopo_registry.py                  # re-run at the pinned commit
    python3 scripts/build_aopo_registry.py --ref main       # resolve a branch/tag to a commit
    python3 scripts/build_aopo_registry.py --owl aopo.owl --commit <sha>   # offline
    python3 scripts/build_aopo_registry.py --check          # exit 2 when the file would change

Moved here from the AOPO project notes (notes/data/build_aopo_registry.py); the
curated tables are unchanged.
"""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import re
import subprocess
import sys
import urllib.request

import rdflib
from rdflib.namespace import OWL, RDF, RDFS, SKOS

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
REGISTRY = REPO_ROOT / "vocab" / "aopo-terms.tsv"
UPSTREAM = "InSilicoVida-Research-Lab/aopo"
RAW_URL = "https://raw.githubusercontent.com/{repo}/{commit}/aopo.owl"
COMMIT_API = "https://api.github.com/repos/{repo}/commits/{ref}"
DEFINITION = rdflib.URIRef("http://purl.obolibrary.org/obo/IAO_0000115")
OBO = "http://purl.obolibrary.org/obo/"
AOPO_TERM = OBO + "AOPO_"
LEGACY = "http://aopkb.org/aop_ontology#"
SHA = re.compile(r"[0-9a-f]{40}")

# Used only when the registry carries no commit header yet (the file as of cddd14c).
DEFAULT_COMMIT = "cddd14c39f9f9423490259af720d1cc3783f2c49"

# A row the converter writes something for: its emitted IRI, its OBO PURL in a SKOS
# mapping, or a value individual's declaration.
EMITTED_STATUSES = {"live", "new", "value-uplift", "mapping-close", "mapping-related"}

RDF_RELEASE = "2026.12.05"

KINDS = {
    OWL.Class: "class",
    OWL.ObjectProperty: "object_property",
    OWL.DatatypeProperty: "data_property",
    OWL.NamedIndividual: "individual",
}

# readable key for each value individual in aopo.owl
VALUE_NAMES = {
    "AOPO:0300001": "adjacent",
    "AOPO:0300002": "all_rights_reserved",
    "AOPO:0300003": "asexual",
    "AOPO:0300004": "biosphere",
    "AOPO:0300005": "by_sa",
    "AOPO:0300006": "cellular",
    "AOPO:0300007": "communities",
    "AOPO:0300008": "ecosystem",
    "AOPO:0300009": "esca_approved",
    "AOPO:0300010": "female",
    "AOPO:0300011": "hermaphrodite",
    "AOPO:0300012": "high",
    "AOPO:0300013": "individual",
    "AOPO:0300014": "low",
    "AOPO:0300015": "male",
    "AOPO:0300016": "mixed",
    "AOPO:0300017": "moderate",
    "AOPO:0300018": "molecular",
    "AOPO:0300019": "nonadjacent",
    "AOPO:0300020": "not_specified",
    "AOPO:0300021": "open_for_adoption",
    "AOPO:0300022": "organ",
    "AOPO:0300023": "organ_system",
    "AOPO:0300024": "organelle",
    "AOPO:0300025": "population",
    "AOPO:0300026": "qu_high",
    "AOPO:0300027": "qu_low",
    "AOPO:0300028": "qu_moderate",
    "AOPO:0300029": "qu_not_specified",
    "AOPO:0300030": "species",
    "AOPO:0300031": "third_gender",
    "AOPO:0300032": "tissue",
    "AOPO:0300033": "under_development",
    "AOPO:0300034": "under_review",
    "AOPO:0300035": "unspecific",
    "AOPO:0300036": "wpha_wnt_endorsed",
}

# --- curated: the AOP-Wiki literal each value individual replaces ---
# Read from the live endpoint at release 2026.12.05 on 2026-12-08. A value with no
# literal here does not occur in the data (it is in the XSD enumeration only).
VALUE_LITERALS = {
    # evidence level, on aopo:has_evidence of a KeyEventRelationshipAssessment
    "high": "High",
    "moderate": "Moderate",
    "low": "Low",
    "not_specified": "Not Specified",
    # quantitative understanding level, on aopo:has_quantitative_understanding_level
    "qu_high": "High",
    "qu_moderate": "Moderate",
    "qu_low": "Low",
    "qu_not_specified": "Not Specified",
    # adjacency
    "adjacent": "adjacent",
    "nonadjacent": "non-adjacent",
    # biological organisation level, on nci:C25664 of a KeyEvent
    "molecular": "Molecular",
    "cellular": "Cellular",
    "tissue": "Tissue",
    "organ": "Organ",
    "individual": "Individual",
    "population": "Population",
    # OECD status, on nci:C25688 of an AOP
    "under_development": "Under Development",
    "under_review": "Under Review",
    "wpha_wnt_endorsed": "WPHA/WNT Endorsed",
    # wiki licence, from the XML status/wiki-license element
    "by_sa": "BY-SA",
    "all_rights_reserved": "All rights reserved",
    "open_for_adoption": "Open for adoption",
    # sex, on pato:0000047
    "female": "Female",
    "male": "Male",
    "mixed": "Mixed",
    "hermaphrodite": "Hermaphrodite",
    "unspecific": "Unspecific",
}

# --- curated: terms agreed at the hackathon but NOT YET in aopo.owl ---
# Each fills a declared range that the ontology leaves empty, or a field that has no
# term at all. The identifiers continue the ontology's blocks (0300001-0300036 and
# 0200001-0200045 are taken) and are PROPOSED: reserve them in the AOPO_terms sheet
# before anything depends on them, because OBO identifiers cannot be renumbered.
# xref strength is recorded per value: "close" where the external term denotes the
# same thing, "related" where it does not quite.
#
# The 11 biological actions are AOP-Wiki's own closed list (source WIKI, ids 1-11).
# 'increased' and 'decreased' get relatedMatch, not closeMatch: PATO:0102003 and
# PATO:0102004 carry the usage note (uPheno call 2026-06-12) that they are only to be
# used to define pre-coordinated terms, which is not what an annotation value is.
# 'functional change' and 'morphological change' have no PATO equivalent at all --
# PATO has the attributes (PATO:0001509 functionality, PATO:0000051 morphology) but no
# "altered"/"changed" quality, checked in OLS4 on 2026-12-08.
PENDING_ACTIONS = [
    # (AOPO id, local name, label, AOP-Wiki literal, xref)
    ("AOPO:0300037", "increased", "increased", "increased", "related:PATO:0102003"),
    ("AOPO:0300038", "decreased", "decreased", "decreased", "related:PATO:0102004"),
    ("AOPO:0300039", "abnormal", "abnormal", "abnormal", "close:PATO:0000460"),
    ("AOPO:0300040", "occurrence", "occurrence", "occurrence", "close:PATO:0000057"),
    ("AOPO:0300041", "disrupted", "disrupted", "disrupted", "close:PATO:0001507"),
    ("AOPO:0300042", "functional_change", "functional change", "functional change", ""),
    ("AOPO:0300043", "morphological_change", "morphological change", "morphological change", ""),
    ("AOPO:0300044", "pathological", "pathological", "pathological", "close:PATO:0001869"),
    ("AOPO:0300045", "delayed", "delayed", "delayed", "close:PATO:0000502"),
    ("AOPO:0300046", "arrested", "arrested", "arrested", "close:PATO:0000297"),
    ("AOPO:0300047", "premature", "premature", "premature", "close:PATO:0000694"),
]

# The 12 life stages that are genuine stages or cover-alls, out of the 30 distinct
# values in the export. They cover 1,432 of the 1,685 uses. Two individuals absorb a
# spelling and a plural duplicate ("Foetal"/"Fetal", "Adult"/"Adults") -- both are
# data defects to report to the AOP-Wiki team, not two stages. Deliberately left out,
# and reported by the run instead: the 10 US EPA human age bands and intervals
# ("Birth to < 1 month", "Nursing Child", "Conception to < Fetal", ...), which are
# human-specific and appear on records that also list non-human species; and the 6
# values that are prose rather than stages ("During brain development", "Development",
# "before or during gonadal sex differentiation", ...).
PENDING_LIFE_STAGES = [
    ("AOPO:0300048", "all_life_stages", "all life stages", "All life stages", ""),
    ("AOPO:0300049", "life_stage_not_otherwise_specified",
     "life stage not otherwise specified", "Not Otherwise Specified", ""),
    ("AOPO:0300050", "adult", "adult", "Adult|Adults", ""),
    ("AOPO:0300051", "adult_reproductively_mature", "adult, reproductively mature",
     "Adult, reproductively mature", ""),
    ("AOPO:0300052", "juvenile", "juvenile", "Juvenile", ""),
    ("AOPO:0300053", "embryo", "embryo", "Embryo", ""),
    ("AOPO:0300054", "fetal", "fetal", "Fetal|Foetal", ""),
    ("AOPO:0300055", "larvae", "larvae", "Larvae", ""),
    ("AOPO:0300056", "pregnancy", "pregnancy", "Pregnancy", ""),
    ("AOPO:0300057", "old_age", "old age", "Old Age", ""),
    ("AOPO:0300058", "perinatal", "perinatal", "Perinatal", ""),
    ("AOPO:0300059", "prepubertal", "prepubertal", "Prepubertal", ""),
]

# Two fields the converter writes that AOPO has no term for. The second breaks a real
# ambiguity: edam:operation_3799 carries the AOP's quantitative considerations AND the
# KER's quantitative understanding description, so one predicate-level mapping cannot
# say which is which.
PENDING_PROPERTIES = [
    ("AOPO:0200046", "overall_assessment_description",
     "The free-text description of the overall assessment of an adverse outcome pathway."),
    ("AOPO:0200047", "quantitative_understanding_description",
     "The free-text description of the quantitative understanding of a key event relationship."),
    # T18 (2026-12-09): home for aopo:LifeStageContext under --obo-iris; 253 of its uses
    # have no life stage individual. Not yet proposed upstream.
    ("AOPO:0200048", "life_stage_description",
     "The free-text life stage, as entered in the knowledge base, to which an adverse outcome "
     "pathway, key event or key event relationship applies."),
]

# --- curated: legacy aopo: names with no AOPO term of their own (T18, 2026-12-09) ---
# Under --obo-iris these names are written as the AOPO term given here. A name used both
# as a predicate and as a class is listed under both, and the converter picks by position.
LEGACY_ALIASES = {
    "AOPO:0100061": "hasBiologicalEvent",
    "AOPO:0100062": "hasProcess",
    "AOPO:0100063": "hasObject",
    "AOPO:0100064": "hasAction",
    "AOPO:0100066": "CellTypeContext",
    "AOPO:0100067": "OrganContext",
    "AOPO:0200035": "AopContext",
    "AOPO:0200048": "LifeStageContext",
    "AOPO:0000106": "BiologicalEvent",
    "AOPO:0000243": "CellTypeContext",
    "AOPO:0000244": "OrganContext",
}

PENDING_VALUE_CLASS = {
    "action": "AOPO:0000229",
    "life_stage": "AOPO:0000242",
}

# --- curated: how the converter's borrowed IRIs relate to the AOPO terms ---
# Decision 2026-12-08: the AOPO term for a free-text field is declared ONCE against the
# IRI the converter borrowed for it, rather than duplicating the literal -- the 14
# free-text predicates hold 10.1 MB of text, and a second copy would grow the file by
# 44% without adding information.
#
# The relation is a SKOS mapping, NOT owl:equivalentProperty. Every one of these IRIs
# is a CLASS used as a predicate, so an equivalence to an AOPO data property would be a
# type error; and the labels (checked in OLS4, 2026-12-08) show five of the ten NCIt
# terms do not mean the field at all: C48192 is "Importance Weight", C25725 "Intent",
# C68821 "Regulation", C17469 "Taxonomy", C25343 "Mechanism".
# close   = the external term denotes the same concept as the field
# related = it is in the area but does not denote the field
BORROWED_MAPPINGS = {
    "AOPO:0200046": ("nci:C25217", "close"),      # Assessment
    "AOPO:0200032": ("nci:C48192", "related"),    # Importance Weight
    "AOPO:0200038": ("nci:C25725", "related"),    # Intent
    "AOPO:0200026": ("nci:C80263", "close"),      # Rationale
    "AOPO:0200028": ("nci:C71478", "close"),      # Uncertainty
    "AOPO:0200023": ("nci:C103159", "close"),     # Data Collection
    "AOPO:0200024": ("nci:C68821", "related"),    # Regulation
    "AOPO:0200018": ("nci:C17469", "related"),    # Taxonomy
    "AOPO:0200030": ("nci:C25207", "close"),      # Time
    "AOPO:0200031": ("nci:C25343", "related"),    # Mechanism
    "AOPO:0200027": ("edam:data_2042", "close"),  # Evidence
    "AOPO:0200029": ("edam:operation_3438", "related"),  # Calculation
    "AOPO:0200017": ("mmo:0000000", "close"),     # measurement method
}

# --- curated: what the converter emits, and what each term sits beside ---
# AOPO id -> (emitted legacy local name, predicate/class it is additive to, status)
# The "beside" CURIE is spelled as the converter writes it (prefixes.csv), not as the
# ontology would: nci: not ncit:, pato:0000047 not obo:PATO_0000047.
# status: live   = already written by the converter before this registry
#         new    = written under --aopo-terms
#         held   = not written yet; see the reason column
EMISSION = {
    # already live
    "AOPO:0000062": ("AdverseOutcomePathway", "", "live"),
    "AOPO:0000105": ("KeyEvent", "", "live"),
    "AOPO:0000107": ("KeyEventRelationship", "", "live"),
    "AOPO:0000245": ("KeyEventRelationshipAssessment", "", "live"),
    "AOPO:0100031": ("has_key_event", "", "live"),
    "AOPO:0100032": ("has_key_event_relationship", "", "live"),
    "AOPO:0100069": ("has_key_event_relationship_assessment", "", "live"),
    "AOPO:0100007": ("has_adverse_outcome", "", "live"),
    "AOPO:0100036": ("has_molecular_initiating_event", "", "live"),
    "AOPO:0000026": ("has_downstream_key_event", "", "live"),
    "AOPO:0000048": ("has_upstream_key_event", "", "live"),
    "AOPO:0100021": ("has_chemical_entity", "", "live"),
    "AOPO:0100078": ("assesses_key_event_relationship", "", "live"),
    # live as strings; on a KER assessment --aopo-terms writes the value individual
    # instead (2026-12-08, T15). The individual carries the string as skos:altLabel.
    "AOPO:0100027": ("has_evidence", "", "value-uplift"),
    "AOPO:0100070": ("has_adjacency", "", "value-uplift"),
    "AOPO:0100071": ("has_quantitative_understanding_level", "", "value-uplift"),
    # new, additive beside a borrowed IRI or a camelCase name
    "AOPO:0000106": ("KeyEventComponent", "aopo:BiologicalEvent", "new"),
    "AOPO:0100058": ("has_oecd_status", "nci:C25688", "new"),
    "AOPO:0100059": ("has_wiki_license", "dcterms:license", "new"),
    "AOPO:0100061": ("has_biological_event", "aopo:hasBiologicalEvent", "new"),
    "AOPO:0100062": ("has_process", "aopo:hasProcess", "new"),
    "AOPO:0100063": ("has_object", "aopo:hasObject", "new"),
    "AOPO:0100065": ("has_biological_organization_level", "nci:C25664", "new"),
    "AOPO:0100066": ("has_cell_term", "aopo:CellTypeContext", "new"),
    "AOPO:0100067": ("has_organ_term", "aopo:OrganContext", "new"),
    # the rated nodes: one per entity-and-value, one per AOP-and-stressor. AOPO gives
    # applies_to_* the domain applicability_statement, so those three go on the node
    # and not on the AOP, KE or KER (2026-12-08, T11)
    "AOPO:0000231": ("ApplicabilityStatement", "", "new"),
    "AOPO:0000232": ("StressorAssociation", "", "new"),
    "AOPO:0100068": ("has_applicability", "", "new"),
    "AOPO:0100074": ("has_stressor_association", "nci:C54571", "new"),
    "AOPO:0100079": ("associates_stressor", "", "new"),
    "AOPO:0100075": ("applies_to_taxon", "ncbitaxon:131567", "new"),
    "AOPO:0100076": ("applies_to_sex", "pato:0000047", "new"),
    "AOPO:0200035": ("applicability_description", "aopo:AopContext", "new"),
    # Not a free-text uplift for its own sake: the converter writes the AOP's
    # weight-of-evidence summary on aopo:has_evidence, the same predicate the KER
    # assessments carry an evidence level on. has_evidence (AOPO:0100027) has a
    # value class for its range, so without a term of its own for the summary the
    # value uplift would leave one predicate holding 3,300 individuals and 219
    # free-text strings.
    "AOPO:0200033": ("weight_of_evidence_summary", "aopo:has_evidence", "new"),
    # unheld 2026-12-08: their ranges are populated by PENDING_ACTIONS and
    # PENDING_LIFE_STAGES above
    "AOPO:0100064": ("has_action", "aopo:hasAction", "new"),
    "AOPO:0100077": ("applies_to_life_stage", "aopo:LifeStageContext", "new"),
    # fields the converter did not write under any predicate (2026-12-08, T12)
    "AOPO:0200008": ("references", "", "new"),
    "AOPO:0200015": ("user_term", "", "new"),
    "AOPO:0200016": ("exposure_characterization", "", "new"),
    "AOPO:0200025": ("weight_of_evidence_value", "", "new"),
    "AOPO:0200037": ("development_strategy", "", "new"),
    "AOPO:0200039": ("point_of_contact", "", "new"),
    "AOPO:0200041": ("coach", "", "new"),
    "AOPO:0200042": ("oecd_project", "", "new"),
    "AOPO:0200043": ("handbook_version", "", "new"),
    # The two sides of the edam:operation_3799 overload, written out rather than
    # mapped, because the mapping would be ambiguous
    "AOPO:0200034": ("quantitative_considerations", "edam:operation_3799", "new"),
    "AOPO:0200047": ("quantitative_understanding_description", "edam:operation_3799", "new"),
}

HELD_REASON = {}

COLUMNS = [
    "aopo_id",
    "kind",
    "label",
    "local_name",
    "emitted_iri",
    "obo_purl",
    "value_class",
    "aopwiki_literal",
    "beside",
    "status",
    "note",
    "xref",
    "definition",
    "legacy_alias",
]


HEADER_KEYS = ("ontology_iri", "ontology_version_iri", "ontology_version_info",
               "ontology_commit", "ontology_source")
# Header lines that move with every upstream commit; a change to only these is not
# worth a pull request (aopo commits that touch docs or CI leave aopo.owl alone).
VOLATILE_KEYS = ("ontology_commit", "ontology_source")
CHANGE_COLUMNS = ("kind", "label", "definition", "value_class")


def curie(iri: str) -> str:
    if iri.startswith(AOPO_TERM):
        return "AOPO:" + iri[len(AOPO_TERM):]
    return iri


def one_line(value) -> str:
    """A definition as one TSV-safe line ('' when there is none)."""
    return " ".join(str(value).split()) if value else ""


# -- source -----------------------------------------------------------------
def _get(url: str, headers: dict | None = None) -> bytes:
    request = urllib.request.Request(
        url, headers={"User-Agent": "aopwikirdf-registry", **(headers or {})})
    with urllib.request.urlopen(request, timeout=60) as response:  # noqa: S310 (fixed hosts)
        return response.read()


def resolve_commit(ref: str, repo: str = UPSTREAM) -> str:
    """The full commit SHA a branch, tag or short SHA points at.

    Branches and tags go through ``git ls-remote`` (no API rate limit); a short SHA
    needs the GitHub API, authenticated with ``GITHUB_TOKEN`` when it is set.
    """
    if SHA.fullmatch(ref):
        return ref
    try:
        listing = subprocess.run(
            ["git", "ls-remote", f"https://github.com/{repo}.git",
             f"refs/heads/{ref}", f"refs/tags/{ref}", f"refs/tags/{ref}^{{}}"],
            capture_output=True, text=True, timeout=60, check=True).stdout
    except (OSError, subprocess.SubprocessError):
        listing = ""
    found = dict(reversed(line.split("\t")) for line in listing.splitlines() if "\t" in line)
    for name in (f"refs/tags/{ref}^{{}}", f"refs/tags/{ref}", f"refs/heads/{ref}"):
        if name in found:
            return found[name]
    headers = {"Accept": "application/vnd.github+json"}
    if os.environ.get("GITHUB_TOKEN"):
        headers["Authorization"] = f"Bearer {os.environ['GITHUB_TOKEN']}"
    sha = json.loads(_get(COMMIT_API.format(repo=repo, ref=ref), headers)).get("sha", "")
    if not SHA.fullmatch(sha):
        raise SystemExit(f"cannot resolve {ref!r} in {repo} to a commit")
    return sha


def load_ontology(source) -> rdflib.Graph:
    g = rdflib.Graph()
    if isinstance(source, bytes):
        g.parse(data=source, format="xml")
    else:
        g.parse(str(source))
    return g


def ontology_meta(g: rdflib.Graph) -> dict:
    """Ontology IRI, version IRI and versionInfo of the owl:Ontology header."""
    meta = {"ontology_iri": "", "ontology_version_iri": "", "ontology_version_info": ""}
    for onto in g.subjects(RDF.type, OWL.Ontology):
        # one line each: a newline from upstream would end the header early
        meta["ontology_iri"] = one_line(onto)
        meta["ontology_version_iri"] = one_line(g.value(onto, OWL.versionIRI))
        meta["ontology_version_info"] = one_line(g.value(onto, OWL.versionInfo))
        break
    return meta


def ontology_terms(g: rdflib.Graph) -> dict:
    """Every AOPO term in the ontology, by CURIE, in first-seen order."""
    terms = {}
    for subject, _, kind_iri in g.triples((None, RDF.type, None)):
        kind = KINDS.get(kind_iri)
        iri = str(subject)
        if kind is None or not iri.startswith(AOPO_TERM):
            continue
        ident = curie(iri)
        if ident in terms:
            continue
        label = g.value(subject, RDFS.label)
        value_class = ""
        if kind == "individual":
            for klass in g.objects(subject, RDF.type):
                if str(klass).startswith(AOPO_TERM):
                    value_class = curie(str(klass))
        terms[ident] = {
            "iri": iri,
            "kind": kind,
            "label": one_line(label),
            "definition": one_line(g.value(subject, DEFINITION)),
            "deprecated": str(g.value(subject, OWL.deprecated) or "").lower() == "true",
            "value_class": value_class,
            "alt_labels": sorted(str(v) for v in g.objects(subject, SKOS.altLabel)),
        }
    return terms


# -- rows -------------------------------------------------------------------
def pending_ids() -> set:
    return ({p[0] for p in PENDING_ACTIONS} | {p[0] for p in PENDING_LIFE_STAGES}
            | {p[0] for p in PENDING_PROPERTIES})


def build_rows(terms: dict) -> tuple[list, list, list]:
    """Registry rows plus (errors, notes). Errors block the write."""
    errors, notes = [], []
    rows = []
    for ident, term in terms.items():
        kind, iri, label = term["kind"], term["iri"], term["label"]
        local = (VALUE_NAMES.get(ident, "") if kind == "individual"
                 else label.replace(" ", "_").lower())
        literal = note = beside = ""
        if kind == "individual":
            if not local and ident not in pending_ids():
                notes.append(f"no VALUE_NAMES entry for {ident} ({label})")
            literal = VALUE_LITERALS.get(local, "")
            emitted = iri
            status = "new" if literal else "unused"
            if not literal:
                note = "in the XSD enumeration, absent from the data"
        else:
            emitted_local, beside, status = EMISSION.get(ident, ("", "", "not_emitted"))
            emitted = LEGACY + emitted_local if emitted_local else ""
            note = HELD_REASON.get(ident, "")
        rows.append({
            "aopo_id": ident, "kind": kind, "label": label, "local_name": local,
            "emitted_iri": emitted, "obo_purl": iri, "value_class": term["value_class"],
            "aopwiki_literal": literal, "beside": beside, "status": status, "note": note,
            "xref": "", "definition": term["definition"],
        })
    by_id = {r["aopo_id"]: r for r in rows}

    # terms agreed at the hackathon; the ontology's own entry wins once it has one
    for pending, slot in ((PENDING_ACTIONS, "action"), (PENDING_LIFE_STAGES, "life_stage")):
        for ident, local, label, literal, xref in pending:
            purl = AOPO_TERM + ident.split(":")[1]
            if ident in by_id:
                row = by_id[ident]
                row.update(local_name=local, aopwiki_literal=literal, xref=xref,
                           value_class=row["value_class"] or PENDING_VALUE_CLASS[slot],
                           status="new", note="")
                notes.append(f"{ident} ({label}) is in aopo.owl now: drop it from PENDING_*")
                continue
            row = {
                "aopo_id": ident, "kind": "individual", "label": label, "local_name": local,
                "emitted_iri": purl, "obo_purl": purl,
                "value_class": PENDING_VALUE_CLASS[slot], "aopwiki_literal": literal,
                "beside": "", "status": "proposed",
                "note": "agreed 2026-12-08; not in aopo.owl yet", "xref": xref,
                "definition": "",
            }
            rows.append(row)
            by_id[ident] = row
    for ident, local, definition in PENDING_PROPERTIES:
        if ident in by_id:
            notes.append(f"{ident} ({local}) is in aopo.owl now: drop it from PENDING_PROPERTIES")
            continue
        emitted_local, beside, status = EMISSION.get(ident, ("", "", "not_emitted"))
        row = {
            "aopo_id": ident, "kind": "data_property", "label": local, "local_name": local,
            "emitted_iri": LEGACY + emitted_local if emitted_local else "",
            "obo_purl": AOPO_TERM + ident.split(":")[1], "value_class": "",
            "aopwiki_literal": "", "beside": beside,
            "status": status if emitted_local else "proposed",
            "note": "agreed 2026-12-08; not in aopo.owl yet", "xref": "",
            "definition": definition,
        }
        rows.append(row)
        by_id[ident] = row

    # the borrowed IRIs each free-text term is mapped to, instead of duplicating 10.1 MB
    for ident, (borrowed, strength) in BORROWED_MAPPINGS.items():
        row = by_id.get(ident)
        if row is None:
            errors.append(f"BORROWED_MAPPINGS names {ident}, which is not in the ontology")
            continue
        if row["status"] not in ("not_emitted", "proposed"):
            notes.append(f"{ident} is {row['status']}, not mappable")
            continue
        row["beside"] = borrowed
        row["status"] = f"mapping-{strength}"

    for row in rows:
        row["legacy_alias"] = LEGACY_ALIASES.get(row["aopo_id"], "")
    unknown = sorted(set(LEGACY_ALIASES) - set(by_id))
    if unknown:
        notes.append(f"LEGACY_ALIASES names ids not in the registry: {unknown}")

    rows.sort(key=lambda r: (0, r["aopo_id"]) if r["aopo_id"].startswith("AOPO:")
              else (1, r["aopo_id"]))

    # the checks that block a refresh
    for ident in sorted(set(EMISSION) - set(by_id)):
        errors.append(f"{ident} ({EMISSION[ident][0]}) is emitted but missing from aopo.owl")
    exempt = pending_ids()
    for row in rows:
        ident = row["aopo_id"]
        if not is_emitted(row):
            continue
        if ident not in terms and ident not in exempt:
            errors.append(f"{ident} ({row['label']}) is emitted but missing from aopo.owl")
        elif ident in terms and terms[ident]["deprecated"]:
            errors.append(f"{ident} ({row['label']}) is emitted but deprecated in aopo.owl")
        if ident in terms and terms[ident]["alt_labels"] and row["aopwiki_literal"]:
            wording = sorted(v.strip() for v in row["aopwiki_literal"].split("|"))
            if wording != terms[ident]["alt_labels"]:
                notes.append(f"{ident}: aopo.owl skos:altLabel {terms[ident]['alt_labels']} "
                             f"differs from the curated AOP-Wiki wording {wording} (kept)")
    return rows, errors, notes


def is_emitted(row: dict) -> bool:
    if row["kind"] == "individual":
        return bool(row["aopwiki_literal"])
    return row["status"] in EMITTED_STATUSES and bool(row["emitted_iri"] or row["beside"])


# -- file -------------------------------------------------------------------
def render(rows: list, meta: dict) -> str:
    commit = meta["ontology_commit"]
    lines = [
        "# AOPO term registry. Generated by scripts/build_aopo_registry.py -- do not hand-edit.",
        f"# ontology: {UPSTREAM} @ {commit[:7]}, aopo.owl (not yet registered)",
        f"# aopwiki_literal: live endpoint, AOP-Wiki RDF release {RDF_RELEASE}",
    ]
    lines += [f"# {key}: {meta[key]}" for key in HEADER_KEYS]
    lines.append("\t".join(COLUMNS))
    lines += ["\t".join(row[c] for c in COLUMNS) for row in rows]
    return "\n".join(lines) + "\n"


def read_registry(path) -> tuple[dict, dict]:
    """(header key/values, rows by AOPO id) of an existing registry file."""
    path = pathlib.Path(path)
    header, body = {}, []
    if not path.exists():
        return header, {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("# ") and ": " in line:
            key, _, value = line[2:].partition(": ")
            header[key.strip()] = value.strip()
        elif not line.startswith("#"):
            body.append(line)
    if not body:
        return header, {}
    cols = body[0].split("\t")
    rows = {}
    for line in body[1:]:
        row = dict(zip(cols, line.split("\t")))
        rows[row["aopo_id"]] = row
    return header, rows


def compare(old: dict, new_rows: list) -> list:
    """Changed labels, definitions, kinds and added/removed terms, as report lines."""
    new = {r["aopo_id"]: r for r in new_rows}
    lines = []
    for ident in sorted(set(new) - set(old)):
        lines.append(f"added {ident} ({new[ident]['label']}, {new[ident]['status']})")
    for ident in sorted(set(old) - set(new)):
        lines.append(f"removed {ident} ({old[ident].get('label', '')})")
    for ident in sorted(set(old) & set(new)):
        for col in (*CHANGE_COLUMNS, "status", "emitted_iri", "local_name"):
            before, after = old[ident].get(col, ""), new[ident][col]
            if before != after:
                lines.append(f"{ident} {col}: {before!r} -> {after!r}")
    return lines


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("-o", "--out", default=str(REGISTRY))
    ap.add_argument("--ref", help="aopo commit, tag or branch (resolved to a commit); "
                                  "default: the commit in the current registry header")
    ap.add_argument("--owl", help="read this aopo.owl instead of fetching it (needs --commit)")
    ap.add_argument("--commit", help="the aopo commit --owl was taken from")
    ap.add_argument("--check", action="store_true",
                    help="write nothing; exit 2 when the registry would change")
    ap.add_argument("--report", help="also write the change report (Markdown) here")
    args = ap.parse_args(argv)

    out = pathlib.Path(args.out)
    old_header, old_rows = read_registry(out)
    if args.owl:
        if not args.commit:
            ap.error("--owl needs --commit, so the header records where it came from")
        commit = resolve_commit(args.commit)
        g = load_ontology(pathlib.Path(args.owl))
    else:
        commit = resolve_commit(args.ref or old_header.get("ontology_commit") or DEFAULT_COMMIT)
        g = load_ontology(_get(RAW_URL.format(repo=UPSTREAM, commit=commit)))

    meta = ontology_meta(g)
    meta["ontology_commit"] = commit
    meta["ontology_source"] = RAW_URL.format(repo=UPSTREAM, commit=commit)
    rows, errors, notes = build_rows(ontology_terms(g))
    changes = compare(old_rows, rows)
    for key in HEADER_KEYS:
        if key not in VOLATILE_KEYS and old_header.get(key, "") != meta[key]:
            changes.insert(0, f"header {key}: {old_header.get(key, '')!r} -> {meta[key]!r}")

    for line in notes:
        print(f"note: {line}", file=sys.stderr)
    for line in changes:
        print(f"change: {line}", file=sys.stderr)
    for line in errors:
        print(f"ERROR: {line}", file=sys.stderr)
    text = render(rows, meta)
    if args.report:
        pathlib.Path(args.report).write_text(report_markdown(meta, changes, notes, errors),
                                             encoding="utf-8")
    _github_output(changed=bool(changes), failed=bool(errors))
    if errors:
        print(f"{len(errors)} emitted term(s) missing or deprecated; {out} not written",
              file=sys.stderr)
        return 1
    current = out.read_text(encoding="utf-8") if out.exists() else ""
    if args.check:
        return 2 if text != current else 0
    out.write_text(text, encoding="utf-8")
    print(f"{out}: {len(rows)} terms from {UPSTREAM}@{commit[:7]} "
          f"({meta['ontology_version_info']}), {len(changes)} change(s)", file=sys.stderr)
    return 0


def report_markdown(meta: dict, changes: list, notes: list, errors: list) -> str:
    lines = [f"AOPO registry refresh from `{UPSTREAM}@{meta['ontology_commit'][:7]}` "
             f"(version {meta['ontology_version_info'] or 'unknown'}).", ""]
    for title, items in (("Errors", errors), ("Changes", changes), ("Notes", notes)):
        if items:
            lines += [f"### {title}", ""] + [f"- {item}" for item in items] + [""]
    if not (changes or errors):
        lines.append("No change to the registry rows or the ontology version.")
    return "\n".join(lines) + "\n"


def _github_output(**values) -> None:
    """Expose results to a GitHub Actions step (no-op elsewhere)."""
    target = os.environ.get("GITHUB_OUTPUT")
    if target:
        with open(target, "a", encoding="utf-8") as fh:
            for key, value in values.items():
                fh.write(f"{key}={'true' if value else 'false'}\n")


if __name__ == "__main__":
    raise SystemExit(main())
