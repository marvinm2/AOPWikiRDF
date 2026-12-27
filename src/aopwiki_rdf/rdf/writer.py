"""RDF/Turtle writer for AOP-Wiki data.

Extracted from pipeline.py — the ONLY module that builds RDF triples.
Mapping modules return plain data; this module converts to Turtle syntax.

The writer builds Turtle strings by concatenation (not rdflib Graph objects)
to preserve byte-identical output with the monolith.
"""

import datetime
import logging
import re

import pandas as pd

from aopwiki_rdf.rdf.namespaces import (
    get_main_prefixes, GENES_PREFIXES, GENES_PROVENANCE_PREFIX,
    GENES_PROVENANCE_ACTIVITIES, GENES_MINTED_PREDICATE_LABELS,
    VOID_PREFIXES, ENRICHED_PREFIXES, KEGG_DRUG_PREFIX,
)
from aopwiki_rdf.rdf import aopo
from aopwiki_rdf.rdf.void_hcls import VOID_HCLS_PREFIXES, write_release_description
from aopwiki_rdf.rdf.void_stats import partition_id
from aopwiki_rdf.rdf.xref_types import (
    COMPTOX_CLASS, INCHIKEY_CLASS, XREF_CLASS_COMMENTS, xref_type_clause)
from aopwiki_rdf.utils import clean_html_tags

logger = logging.getLogger(__name__)

# Publisher of the RDF dataset (dcterms:publisher in the VoID): Maastricht
# University's ROR id; the VoID labels it with the department.
PUBLISHER = 'https://ror.org/02jz4aj89'

# Map AOP-Wiki wiki-license codes to stable rights URIs for dcterms:license.
# BY-SA  → CC-BY-SA 4.0 (creativecommons.org canonical URI)
# ARR    → rightsstatements.org "In Copyright" — a machine-readable Resource
#          identifier used by Europeana/DPLA-class aggregators.
LICENCE_URI_MAP = {
    'BY-SA': '<https://creativecommons.org/licenses/by-sa/4.0/>',
    'ARR': '<https://rightsstatements.org/page/InC/1.0/>',
}

# ---------------------------------------------------------------------------
# D-06: curated rdfs:label text for the REUSED EXTERNAL ontology PREDICATES the
# main file asserts. Emitted ONLY inside the flag-gated block below — never via
# the unconditional typelabels.txt loop (Pitfall 2: growing that loop or those
# 28 rows would change flag-off bytes). The cheminf:* xref-type predicates and
# the edam:data_* identifier types are DELIBERATELY ABSENT here because
# typelabels.txt already labels them as class/identifier resources; re-emitting
# them would duplicate the rdfs:label triple. The audit in Task 2 is the
# authoritative "did we miss a predicate" check. Keys are the exact prefixed
# CURIEs the writer emits; the iteration order is insertion order so flag-on
# bytes stay deterministic.
EXTERNAL_PREDICATE_LABELS = {
    # Dublin Core elements + terms (descriptive predicates)
    'dc:identifier': 'identifier',
    'dc:title': 'title',
    'dc:source': 'source',
    'dc:description': 'description',
    'dc:creator': 'creator',
    'dcterms:abstract': 'abstract',
    'dcterms:alternative': 'alternative title',
    'dcterms:created': 'date created',
    'dcterms:modified': 'date modified',
    'dcterms:license': 'license',
    'dcterms:accessRights': 'access rights',
    'dcterms:isPartOf': 'is part of',
    # OWL / RDFS linking predicates
    'owl:sameAs': 'same as',
    'rdfs:seeAlso': 'see also',
    'rdfs:label': 'label',
    # FOAF
    'foaf:page': 'page',
    # EDAM operation: quantitative-considerations text on AOPs and
    # quantitative-understanding text on KERs (it was labelled 'gene functional
    # annotation' until 2026-11, which described neither use).
    'edam:operation_3799': 'quantitative understanding',
    # AOP Ontology relationship + structural predicates
    'aopo:has_key_event': 'has key event',
    'aopo:has_key_event_relationship': 'has key event relationship',
    'aopo:has_molecular_initiating_event': 'has molecular initiating event',
    'aopo:has_adverse_outcome': 'has adverse outcome',
    'aopo:has_upstream_key_event': 'has upstream key event',
    'aopo:has_downstream_key_event': 'has downstream key event',
    'aopo:has_chemical_entity': 'has chemical entity',
    'aopo:has_evidence': 'has evidence',
    'aopo:hasBiologicalEvent': 'has biological event',
    'aopo:hasObject': 'has object',
    'aopo:hasProcess': 'has process',
    'aopo:hasAction': 'has action',
    # Opaque ontology predicates. Their source labels ("Scale", "Rationale",
    # "Time", ...) say little about what AOP-Wiki RDF stores under them, so the
    # label names the AOP-Wiki XML field they carry (see xml_parser.py).
    # Applicability (AOP, KE, KER)
    'nci:C17469': 'evidence for taxonomic applicability',
    'aopo:LifeStageContext': 'life stage applicability',
    'pato:0000047': 'sex applicability',
    # AOP
    'nci:C25688': 'OECD or SAAOP status',
    'nci:C25217': 'overall assessment',
    'nci:C48192': 'key event essentiality',
    'aopo:AopContext': 'domain of applicability',
    'nci:C25725': 'potential applications',
    # Key event
    'nci:C25664': 'level of biological organisation',
    'mmo:0000000': 'measurement methodology',
    'go:0008150': 'biological process',
    'pato:0000001': 'biological event action',
    # Key event relationship: weight of evidence and quantitative understanding
    'nci:C80263': 'biological plausibility',
    'edam:data_2042': 'empirical support',
    'nci:C71478': 'uncertainties and inconsistencies',
    'nci:C103159': 'evidence collection strategy',
    'nci:C68821': 'known modulating factors',
    'edam:operation_3438': 'response-response relationship',
    'nci:C25207': 'time scale',
    'nci:C25343': 'known feedforward/feedback loops',
    # Chemical identifiers not covered by typelabels.txt
    'cheminf:000059': 'InChIKey',
    'cheminf:000568': 'CompTox (DTXSID) identifier',
    'skos:exactMatch': 'exact match',
}

# rdfs:comment text, flag-gated with the labels, for terms whose label alone
# does not say how AOP-Wiki RDF uses them: what they sit on, what their values
# look like, and IRIs used both as a class and as a predicate (those keep their
# single class label from typelabels.txt and are explained here instead).
EXTERNAL_TERM_COMMENTS = {
    'aopo:AdverseOutcomePathway': (
        'An AOP from the AOP-Wiki, IRI https://identifiers.org/aop/<n>. Links to its molecular initiating '
        'events (aopo:has_molecular_initiating_event), adverse outcomes (aopo:has_adverse_outcome), all of '
        'its key events including those MIEs and AOs (aopo:has_key_event), its key event relationships '
        '(aopo:has_key_event_relationship) and its stressors (nci:C54571).'
    ),
    'aopo:KeyEvent': (
        'A key event from the AOP-Wiki, IRI https://identifiers.org/aop.events/<n>; molecular initiating '
        'events and adverse outcomes are key events too. Linked to the AOPs it is part of by dcterms:isPartOf.'
    ),
    'aopo:KeyEventRelationship': (
        'A key event relationship from the AOP-Wiki, IRI https://identifiers.org/aop.relationships/<n>. It '
        'has no title of its own: it links aopo:has_upstream_key_event to aopo:has_downstream_key_event and '
        'carries the weight-of-evidence text (nci:C80263, edam:data_2042, nci:C71478).'
    ),
    'aopo:has_key_event': 'On an AOP: every key event of the AOP, including its MIEs and adverse outcomes.',
    'aopo:has_evidence': 'On an AOP: the weight-of-evidence summary (text).',
    'nci:C54571': (
        'Used both as the class of stressors (IRI https://identifiers.org/aop.stressor/<n>) and, on an AOP '
        'or key event, as the predicate linking to its stressors. A chemical stressor links to its chemical '
        'with aopo:has_chemical_entity.'
    ),
    'ncbitaxon:131567': (
        'Used as the predicate for taxonomic applicability on AOPs, key events and KERs, and as the class '
        'of the taxon nodes. Values are NCBITaxon IRIs, or plain strings for AOP-Wiki taxonomy terms whose '
        'source is not NCBI.'
    ),
    'edam:data_1025': (
        'On a key event or KER: a gene (HGNC IRI) found in its text by gene mapping, so text-mined rather '
        'than curated; :geneDetectedByNER and :geneDetectedByRegex record the method. Also the class of '
        'gene identifier nodes.'
    ),
    'pato:0001241': (
        'On a key event: the object of its biological event (a ChEBI, PR, GO or MeSH IRI). Also used as a class.'
    ),
    'go:0008150': (
        'On a key event: the biological process of its biological event (a GO or MeSH IRI). Also the class '
        'of those process nodes.'
    ),
    'pato:0000001': 'On a key event: the action of its biological event, such as increased or decreased.',
    'aopo:CellTypeContext': 'On a key event: the cell type it occurs in (a CL or UBERON IRI). Also used as a class.',
    'aopo:OrganContext': 'On a key event: the organ it occurs in (an UBERON IRI). Also used as a class.',
    'nci:C25664': (
        'On a key event: its level of biological organisation, a string: Molecular, Cellular, Tissue, '
        'Organ, Individual or Population.'
    ),
    'nci:C25688': (
        'On an AOP: its OECD status and its SAAOP status, both written to this one predicate, so the '
        'values mix the two vocabularies.'
    ),
    'edam:operation_3799': (
        'On an AOP: quantitative considerations (text). On a KER: quantitative understanding (text).'
    ),
    'pato:0000047': 'On an AOP, key event or KER: the sex it applies to, a string such as Male, Female, Mixed or Unspecific.',
}

# Classes typed owl:Class in the flag-gated block. SIB's sparql-llm (and similar
# tools) read rdfs:label / rdfs:comment only for owl:Class subjects. These are
# the rdf:type objects the main file uses; typelabels.txt rows are added at
# write time (minus the VoID terms and its stale GO IRI).
EXTRA_OWL_CLASSES = ('go:0008150',)
_TYPELABELS_NOT_CLASSES = (
    '<http://rdfs.org/ns/void#Dataset>',
    '<http://rdfs.org/ns/void#Linkset>',
    # Stale GO IRI form; the file types processes as go:0008150 (GO_0008150).
    '<http://purl.org/obo/owl/GO#0008150>',
)


def _external_predicate_label_block(emit_labels, known_prefixes=None, already_labelled=(),
                                    class_terms=(), extra_comments=()):
    """Return the flag-gated Turtle block of ``<predicate> rdfs:label "…" .`` rows.

    D-06: every reused external ontology predicate the main file asserts carries
    its own ``rdfs:label`` so a SPARQL consumer can resolve predicate names
    without an out-of-band vocabulary. Returns ``''`` when ``emit_labels`` is
    False so flag-off output is byte-identical (COMPAT-01); the block is emitted
    after the unconditional ``typelabels.txt`` loop and never touches it.

    ``known_prefixes`` is the set of prefix strings declared in the file's
    ``@prefix`` header (from prefixes.csv). A predicate-label row is emitted only
    when its CURIE prefix is declared, so the block can never reference an
    unbound prefix (production declares all of these; a minimal test prefix set
    simply emits fewer rows). When ``known_prefixes`` is None, all rows emit
    (back-compat for callers that do not pass the set).
    """
    if not emit_labels:
        return ''

    def declared(term):
        if term.startswith('<'):
            return True
        return known_prefixes is None or term.split(':', 1)[0] in known_prefixes

    skip = set(already_labelled)
    rows = ['\n\n# External predicate labels (flag-gated, D-06)']
    for predicate, label in EXTERNAL_PREDICATE_LABELS.items():
        if not declared(predicate) or predicate in skip:
            continue
        rows.append(predicate + '\trdfs:label\t"' + _turtle_escape(label) + '" .')
    for term, comment in list(EXTERNAL_TERM_COMMENTS.items()) + list(extra_comments):
        if declared(term):
            rows.append(term + '\trdfs:comment\t"' + _turtle_escape(comment) + '" .')
    for term in dict.fromkeys(class_terms):
        if declared(term):
            rows.append(term + '\ta\towl:Class .')
    return '\n'.join(rows)

# ---------------------------------------------------------------------------
# Helper functions (extracted from pipeline.py lines 1247-1278)
# ---------------------------------------------------------------------------


def _turtle_escape(value):
    """Escape a string for safe embedding inside a Turtle double-quoted literal.

    Minimal, value-only escaping (T-08-04): a stray ``"`` / ``\\`` / newline in a
    label string must not break Turtle syntax or inject extra triples. Backslash
    is escaped first so the escapes we add are not themselves re-escaped. Carriage
    returns and tabs are escaped too so a multi-line/whitespace name stays on one
    physical line inside the literal.
    """
    return (
        str(value)
        .replace('\\', '\\\\')
        .replace('"', '\\"')
        .replace('\n', '\\n')
        .replace('\r', '\\r')
        .replace('\t', '\\t')
    )


def _iri_label_clause(emit_labels, iri, label_map):
    """Return the gated ``;\\n\\trdfs:label\\t"<name>"`` clause string, or ``''``.

    Returns the empty string (so flag-off output is byte-identical, COMPAT-01)
    when ``emit_labels`` is False, when ``label_map`` is falsy, or when the IRI
    has no non-empty name in the map (D-02: an unmapped IRI is left unlabeled,
    never given an all-digit pseudo-label). The clause is spliced immediately
    before a block's terminal ``.`` so it co-locates with ``dc:source``.
    """
    if not emit_labels or not label_map:
        return ''
    name = label_map.get(iri)
    if not name:
        return ''
    return ' ;\n\trdfs:label\t"' + _turtle_escape(name) + '"'


def _component_label_clause(emit_labels, title_literal):
    """Return the gated label clause for a component IRI from its local dc:title.

    Component IRIs (taxonomy / go: / pato: / cell / organ) already carry a
    ``dc:title`` whose value is the human-readable name. D-04 fills the missing
    ``rdfs:label`` by mirroring that local title verbatim. ``title_literal`` is
    the exact string the block writes for ``dc:title`` and may be either an
    already-quoted literal (e.g. ``'"Mus musculus"'``) or a bare inner string
    (e.g. ``'Mus musculus'`` written by the block as ``... dc:title "<value>"``).
    The inner text is extracted (stripping one pair of surrounding quotes if
    present) and re-escaped so the emitted label is always a well-formed literal.
    Returns ``''`` when flag-off or the title is empty.
    """
    if not emit_labels:
        return ''
    if title_literal is None:
        return ''
    inner = str(title_literal)
    if len(inner) >= 2 and inner[0] == '"' and inner[-1] == '"':
        inner = inner[1:-1]
    if not inner:
        return ''
    return ' ;\n\trdfs:label\t"' + _turtle_escape(inner) + '"'


def _write_taxon_nodes(fh, taxdict, emit_labels):
    """Write one node per taxon IRI (used with ``normalise_taxa``, #145).

    Several AOP-Wiki taxonomy terms can share an NCBITaxon IRI (``rats``,
    ``rat`` and ``Rattus norvegicus`` are all ncbitaxon:10116, and so are
    normalised WCS terms). Each IRI gets one block: every distinct AOP-Wiki name
    as ``dc:title``, every distinct source as ``dc:source`` and, when labels
    are on, a single ``rdfs:label`` (the first NCBI-sourced name, else the first
    name). Terms that are still strings get no node, as before.
    """
    nodes = {}
    for entry in taxdict.values():
        identifier = entry.get('dc:identifier')
        if not identifier or '"' in identifier:
            continue
        node = nodes.setdefault(identifier, {'titles': [], 'sources': [], 'ncbi_name': None})
        title = (entry.get('dc:title') or '').strip()
        if title and title not in node['titles']:
            node['titles'].append(title)
        source = entry.get('dc:source')
        if source and source not in node['sources']:
            node['sources'].append(source)
        if source == 'NCBI' and title and node['ncbi_name'] is None:
            node['ncbi_name'] = title
    for identifier, node in nodes.items():
        fh.write(identifier + '\n\ta\tncbitaxon:131567 ;\n\tdc:identifier\t' + identifier)
        for title in node['titles']:
            fh.write(' ;\n\tdc:title\t"' + _turtle_escape(title) + '"')
        for source in node['sources']:
            fh.write(' ;\n\tdc:source\t"' + _turtle_escape(source) + '"')
        label = node['ncbi_name'] or (node['titles'][0] if node['titles'] else None)
        fh.write(_component_label_clause(emit_labels, label) + ' .\n\n')


def _taxon_values(applicability, normalise):
    """Object values for ncbitaxon:131567; de-duplicated when normalising (#145).

    Normalising can map two AOP-Wiki terms of one entity to the same IRI
    (NCBI "Homo sapiens" and WCS_9606 "human"); the IRI is then written once.
    Without the flag the list is returned unchanged.
    """
    values = [tax[2] for tax in applicability]
    return list(dict.fromkeys(values)) if normalise else values


_XSD_DATETIME = re.compile(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}')


# Per-AOP KER assessment (#152, behind ``ker_assessments``). Names follow the
# AOP Ontology draft terms key_event_relationship_assessment (AOPO:0000245),
# has_key_event_relationship_assessment (AOPO:0100069),
# assesses_key_event_relationship (AOPO:0100078), has_evidence (AOPO:0100027),
# has_quantitative_understanding_level (AOPO:0100071) and has_adjacency
# (AOPO:0100070); they stay in the aopo: namespace until those IDs are final.
KER_ASSESSMENT_CLASS = 'aopo:KeyEventRelationshipAssessment'
KER_ASSESSMENT_LINK = 'aopo:has_key_event_relationship_assessment'
KER_ASSESSMENT_KER = 'aopo:assesses_key_event_relationship'
# parser key -> predicate, in the order they are written
KER_ASSESSMENT_VALUES = {
    'aopo:has_evidence': 'aopo:has_evidence',
    'quantitative-understanding-value': 'aopo:has_quantitative_understanding_level',
    'adjacency': 'aopo:has_adjacency',
}
KER_ASSESSMENT_LABELS = {
    KER_ASSESSMENT_CLASS: 'key event relationship assessment',
    KER_ASSESSMENT_LINK: 'has key event relationship assessment',
    KER_ASSESSMENT_KER: 'assesses key event relationship',
    'aopo:has_quantitative_understanding_level': 'has quantitative understanding level',
    'aopo:has_adjacency': 'has adjacency',
}


def ker_assessment_iri(aop_identifier, ker_identifier):
    """IRI of the assessment of one KER within one AOP (#152).

    A hash IRI on the AOP, e.g. ``https://identifiers.org/aop/241#ker_1629``:
    one node per AOP-KER pair, and it resolves to the AOP's AOP-Wiki page.
    """
    return (f'<https://identifiers.org/aop/{aop_identifier.split(":")[1]}'
            f'#ker_{ker_identifier.split(":")[1]}>')


# The three assessment predicates are AOPO's own draft terms and their declared
# ranges are value classes, so under --aopo-terms each carries the value individual
# instead of the string (status value-uplift in the registry). Writing both doubled
# every value, so a query reading all three calls got eight rows per assessment. The
# individual carries the AOP-Wiki wording as skos:altLabel; a value without an
# individual keeps its string.
KER_ASSESSMENT_VALUE_TERMS = {
    'aopo:has_evidence': aopo.HAS_EVIDENCE,
    'aopo:has_quantitative_understanding_level': aopo.HAS_QUANTITATIVE_UNDERSTANDING_LEVEL,
    'aopo:has_adjacency': aopo.HAS_ADJACENCY,
}


def _ker_assessment_block(aop_identifier, entry, registry=None):
    """Turtle block for one AOP-KER assessment node; empty values are skipped."""
    lines = [
        ker_assessment_iri(aop_identifier, entry['dc:identifier']),
        f'\ta\t{KER_ASSESSMENT_CLASS} ;',
        f'\t{KER_ASSESSMENT_KER}\t{entry["dc:identifier"]} ;',
        f'\tdcterms:isPartOf\t{aop_identifier}',
    ]
    for key, predicate in KER_ASSESSMENT_VALUES.items():
        value = (entry.get(key) or '').strip()
        if value:
            individual = (registry.value_for(KER_ASSESSMENT_VALUE_TERMS[predicate], value)
                          if registry is not None else None)
            lines[-1] += ' ;'
            if individual:
                lines.append(f'\t{registry.curie(KER_ASSESSMENT_VALUE_TERMS[predicate])}\t{individual}')
            else:
                lines.append(f'\t{predicate}\t"{_turtle_escape(value)}"')
    return '\n'.join(lines) + ' .\n\n'


def _date_literal(value, typed, fallbacks=None):
    """Turtle literal for an XML-sourced creation/modification timestamp.

    Untyped (the default) gives the plain quoted string, byte-identical to the
    earlier output. Typed gives ``"..."^^xsd:dateTime`` when the value is
    ``YYYY-MM-DDThh:mm:ss`` and the plain string otherwise; each such fallback
    is appended to ``fallbacks`` so the run can report them.
    """
    if typed and _XSD_DATETIME.fullmatch(value):
        return '"' + value + '"^^xsd:dateTime'
    if typed and fallbacks is not None:
        fallbacks.append(value)
    return '"' + value + '"'


IDENTIFIER_FORMS = ("iri", "both", "curie")


def _identifier_object(curie, form="iri"):
    """The object(s) of ``dc:identifier`` on an AOP, KE or KER (#132).

    ``iri`` (default) writes the subject's own IRI as before; ``curie`` writes
    the literal CURIE (``"aop.events:10"``), as genes and proteins already have;
    ``both`` writes the two, for the transition window in which queries that
    join on the IRI form keep working.
    """
    if form == "iri":
        return curie
    literal = '"' + curie + '"'
    if form == "curie":
        return literal
    return curie + ', ' + literal


def bioevent_iri(ke_identifier, idx):
    """Absolute IRI of the idx-th biological event of a key event (#153).

    A hash IRI on the key event's identifiers.org IRI, e.g.
    ``https://identifiers.org/aop.events/756#bioevent_0``: stable, scoped to its
    key event, and it resolves to the key event's AOP-Wiki page. It used to be
    the relative ``<756_bioevent_0>``, which every consumer resolved against
    its own base.
    """
    return f'<https://identifiers.org/aop.events/{ke_identifier.split(":")[1]}#bioevent_{idx}>'


def _write_multivalue_triple(fh, predicate, values, quote=False, first=False):
    """Write multiple values for a single predicate."""
    if not values:
        return
    sep = '\n\t' if first else ' ;\n\t'
    formatted = [f'"{v}"' if quote else v for v in values]
    fh.write(f'{sep}{predicate}\t' + ', '.join(formatted))


def _write_aopo_value(fh, registry, aopo_id, literal):
    """Write an AOPO predicate with the value individual its literal denotes.

    ``registry`` is None when ``--aopo-terms`` is off, so every call site is a
    single line and flag-off output stays byte-identical. An unmapped literal
    writes nothing and is reported at the end of the run: the literal itself
    must never land on a predicate whose range is a value class.
    """
    if registry is None:
        return
    value = registry.value_for(aopo_id, literal)
    if value:
        fh.write(f' ;\n\t{registry.curie(aopo_id)}\t{value}')


def _node_slug(text):
    """Fragment-safe form of a value: ``Adult, reproductively mature`` -> ``adult-reproductively-mature``."""
    return re.sub(r'[^a-z0-9]+', '-', text.lower()).strip('-') or 'value'


def _rated_nodes(registry, entity, entries):
    """Link an entity to its rated statements: ``(node IRIs, Turtle blocks)``.

    ``entries`` are ``(slug, class id, predicate id, object, label, rating)``. The
    node IRI is a hash on the entity (``.../aop/1#sex_female``), so it stays the
    same between builds and resolves to the entity's AOP-Wiki page. Two AOP-Wiki
    terms of one entity can share a taxon IRI after normalisation ("human" and
    "Homo sapiens"); they are separate ratings, so the second gets a suffix.

    ``object`` is None when AOPO has nothing to point at (a prose life stage, a
    taxon that is a bare name). The node is written all the same: its rdfs:label is
    the AOP-Wiki value, so the rating keeps what it rates.
    """
    prefix, _, number = entity.partition(':')
    used, iris, blocks = set(), [], []
    for slug, class_id, predicate_id, obj, label, rating in entries:
        name, n = slug, 2
        while name in used:
            name, n = f'{slug}_{n}', n + 1
        used.add(name)
        iri = f'<https://identifiers.org/{prefix}/{number}#{name}>'
        lines = [f'{iri}\n\ta\t{registry.curie(class_id)}']
        if obj:
            lines.append(f'\t{registry.curie(predicate_id)}\t{obj}')
        if label:
            lines.append(f'\trdfs:label\t"{_turtle_escape(label)}"')
        rating = (rating or '').strip()
        if rating:
            # Every rating in the export has an individual. One that has none keeps
            # its string, so a new AOP-Wiki level is reported and not lost.
            level = registry.value_for(aopo.HAS_EVIDENCE, rating) or f'"{_turtle_escape(rating)}"'
            lines.append(f'\t{registry.curie(aopo.HAS_EVIDENCE)}\t{level}')
        iris.append(iri)
        blocks.append(' ;\n'.join(lines) + ' .\n\n')
    return iris, blocks


def _write_aopo_applicability(fh, registry, record, blocks):
    """Write one AOPO applicability statement per rated sex, life stage and taxon.

    AOP-Wiki rates each of them separately, and AOPO's ``applies_to_*`` properties
    have the statement as their domain, not the AOP, KE or KER.
    """
    if registry is None:
        return
    entries = []
    for key, kind, predicate in (('pato:0000047', 'sex', aopo.APPLIES_TO_SEX),
                                 ('aopo:LifeStageContext', 'life-stage', aopo.APPLIES_TO_LIFE_STAGE)):
        for rating, value in record.get(key, []):
            entries.append((f'{kind}_{_node_slug(value)}', aopo.APPLICABILITY_STATEMENT,
                            predicate, registry.value_for(predicate, value), value, rating))
    for _, rating, identifier, _, title in record.get('ncbitaxon:131567', []):
        is_name = identifier.lstrip().startswith('"')
        if is_name:
            registry.note_literal_object(aopo.APPLIES_TO_TAXON)
        local = identifier.strip('"<> ')
        slug = _node_slug(local if is_name else re.split(r'[:/_#]', local)[-1])
        entries.append((f'taxon_{slug}', aopo.APPLICABILITY_STATEMENT, aopo.APPLIES_TO_TAXON,
                        None if is_name else identifier, (title or local).strip().strip('"'), rating))
    iris, new_blocks = _rated_nodes(registry, record['dc:identifier'], entries)
    _write_multivalue_triple(fh, registry.curie(aopo.HAS_APPLICABILITY), iris)
    blocks.extend(new_blocks)


def _write_aopo_stressors(fh, registry, record, blocks):
    """Write one AOPO stressor association per rated stressor of an AOP or KE."""
    if registry is None:
        return
    entries = [
        (f'stressor_{entry["dc:identifier"].split(":")[1]}', aopo.STRESSOR_ASSOCIATION,
         aopo.ASSOCIATES_STRESSOR, entry['dc:identifier'], None, entry.get('aopo:has_evidence'))
        for entry in record.get('nci:C54571', {}).values()
    ]
    iris, new_blocks = _rated_nodes(registry, record['dc:identifier'], entries)
    _write_multivalue_triple(fh, registry.curie(aopo.HAS_STRESSOR_ASSOCIATION), iris)
    blocks.extend(new_blocks)


def _write_aopo_mirror(fh, registry, aopo_id, objects):
    """Write an AOPO predicate carrying the same object(s) as the term it sits beside.

    For the AOPO names that replace a borrowed IRI or a camelCase predicate
    without changing the object: the object is already an IRI or a literal of
    the right kind, so it is copied as it stands.
    """
    if registry is None or not objects:
        return
    if registry.kind(aopo_id) == 'object_property':
        # Some component and taxon values are names, not IRIs. An object
        # property cannot carry those, so they stay on the legacy predicate.
        kept = [o for o in objects if not o.lstrip().startswith('"')]
        if len(kept) != len(objects):
            registry.note_literal_object(aopo_id, len(objects) - len(kept))
        objects = kept
        if not objects:
            return
    fh.write(f' ;\n\t{registry.curie(aopo_id)}\t' + ', '.join(objects))


def _write_aopo_texts(fh, registry, record, terms):
    """Write fields that had no predicate at all. ``terms``: key -> AOPO id or CURIE.

    A CURIE is used where the other record types already have a predicate for the
    same field (dcterms:created, dc:source, nci:C68821), so one query covers all.
    """
    if registry is None:
        return
    for key, term in terms.items():
        values = record.get(key)
        if values:
            predicate = registry.curie(term) if term.startswith('AOPO:') else term
            values = [values] if isinstance(values, str) else values
            fh.write(f' ;\n\t{predicate}\t' + ', '.join(f'"{_turtle_escape(v)}"' for v in values))


def _aopo_object_line(registry, aopo_id, obj):
    """Indented Turtle line for an AOPO term inside a block, or None.

    None when the flag is off, or when the term is an object property and the
    AOP-Wiki value is a name rather than an IRI; the miss is counted either way.
    """
    if registry is None:
        return None
    if registry.kind(aopo_id) == 'object_property' and obj.lstrip().startswith('"'):
        registry.note_literal_object(aopo_id)
        return None
    return f'\t{registry.curie(aopo_id)}\t{obj}'


def _aopo_value_line(registry, aopo_id, literal):
    """Indented Turtle line for an AOPO term with a value individual, or None."""
    if registry is None:
        return None
    value = registry.value_for(aopo_id, literal)
    return f'\t{registry.curie(aopo_id)}\t{value}' if value else None


def _write_triple(fh, subject, predicate, obj, end_char=';'):
    """Write a single RDF triple."""
    fh.write(f'{subject}\t{predicate}\t{obj} {end_char}\n')


def _write_subject_start(fh, subject, rdf_type=None):
    """Start writing triples for a subject."""
    if rdf_type:
        fh.write(f'\n{subject}\ta\t{rdf_type}')
    else:
        fh.write(f'\n{subject}')


def _safe_write_description(fh, predicate, text):
    """Safely write description text, cleaning HTML tags."""
    if text and text.strip():
        cleaned_text = clean_html_tags(text.strip())
        if cleaned_text:
            fh.write(f' ;\n\t{predicate}\t"""' + cleaned_text + '"""')


def _safe_write_simple(fh, predicate, value, quote=True):
    """Safely write a simple property if value exists."""
    if value is not None and str(value).strip():
        formatted_value = f'"{value}"' if quote else str(value)
        fh.write(f' ;\n\t{predicate}\t{formatted_value}')


def _write_gene_block(fh, entity: dict, provenance: bool) -> None:
    """Write one KE/KER gene-association block to the genes RDF file.

    When ``provenance`` is False, emits the legacy single-predicate form::

        SUBJECT  edam:data_1025  hgnc:A,hgnc:B .

    When True (Phase B BERN2 enrichment active), emits the union under
    ``edam:data_1025`` plus per-method provenance predicates::

        SUBJECT  edam:data_1025        hgnc:A,hgnc:B,hgnc:C ;
                 :geneDetectedByRegex  hgnc:A,hgnc:B ;
                 :geneDetectedByNER    hgnc:B,hgnc:C .

    Provenance predicates are omitted when their gene list is empty
    (e.g. KERs always have an empty :geneDetectedByNER list).
    """
    subject = entity['dc:identifier']
    union = entity['edam:data_1025']

    if not provenance:
        fh.write(f'{subject}\tedam:data_1025\t' + ','.join(union) + ' .\n\n')
        return

    lines = [f'{subject}\tedam:data_1025\t' + ','.join(union)]
    regex_genes = entity.get('_genes_regex', [])
    ner_genes = entity.get('_genes_ner', [])
    if regex_genes:
        lines.append('\t:geneDetectedByRegex\t' + ','.join(regex_genes))
    if ner_genes:
        lines.append('\t:geneDetectedByNER\t' + ','.join(ner_genes))
    fh.write(' ;\n'.join(lines) + ' .\n\n')


# ---------------------------------------------------------------------------
# Main RDF file writer (pipeline.py lines 1280-1812)
# ---------------------------------------------------------------------------


def write_aop_rdf(filepath, entities, prefix_csv_path, config=None):
    """Write AOPWikiRDF.ttl from entity dictionaries.

    Parameters
    ----------
    filepath : str
        Output file path (full path including filename).
    entities : dict
        Dict with keys: 'aopdict', 'kedict', 'kerdict', 'strdict',
        'chedict', 'taxdict', 'celldict', 'organdict', 'bioobjdict',
        'bioprodict', 'bioactdict', 'prodict',
        'hgnclist', 'ncbigenelist', 'uniprotlist',
        plus chemical identifier lists: 'listofcas', 'listofchebi', etc.
        Optional 'symbol_lookup' for gene rdfs:label generation.
    prefix_csv_path : str
        Path to prefixes.csv.
    config : PipelineConfig, optional
        Pipeline configuration. When None, only owl:sameAs is emitted.
        When config.emit_legacy_predicates is True, both skos:exactMatch
        and owl:sameAs are emitted.
    """
    # Unpack entities
    aopdict = entities['aopdict']
    kedict = entities['kedict']
    kerdict = entities['kerdict']
    strdict = entities['strdict']
    chedict = entities['chedict']
    taxdict = entities['taxdict']
    bioobjdict = entities['bioobjdict']
    bioprodict = entities['bioprodict']
    bioactdict = entities['bioactdict']
    prodict = entities['prodict']
    hgnclist = entities.get('hgnclist', [])
    ncbigenelist = entities.get('ncbigenelist', [])
    uniprotlist = entities.get('uniprotlist', [])

    # Chemical identifier lists
    listofcas = entities.get('listofcas', [])
    listofinchikey = entities.get('listofinchikey', [])
    listofcomptox = entities.get('listofcomptox', [])
    listofchebi = entities.get('listofchebi', [])
    listofchemspider = entities.get('listofchemspider', [])
    listofwikidata = entities.get('listofwikidata', [])
    listofchembl = entities.get('listofchembl', [])
    listofpubchem = entities.get('listofpubchem', [])
    listofdrugbank = entities.get('listofdrugbank', [])
    listofkegg = entities.get('listofkegg', [])
    listoflipidmaps = entities.get('listoflipidmaps', [])
    listofhmdb = entities.get('listofhmdb', [])

    # Phase 8: external-IRI labelling. When enable_iri_labels is on, splice a
    # single untagged rdfs:label (co-located with dc:source) onto every external
    # numeric-identifier IRI (chemical xrefs, CAS/InChIKey/CompTox, gene xrefs)
    # and every component IRI. Null-safe (config is None in tests). Flag-off
    # leaves output byte-identical (COMPAT-01) because the clause helpers return
    # '' when emit_labels is False. The label maps (xref-IRI -> name) are threaded
    # in by the pipeline (Plan 08-01); absent in unit tests, defaulting to {}.
    emit_labels = bool(config and getattr(config, 'enable_iri_labels', False))
    # Typed dates (#143): xsd:dateTime for the XML timestamps. Off -> plain
    # literals, byte-identical. Values that do not parse are collected here.
    typed_dates = bool(config and getattr(config, 'typed_dates', False))
    date_fallbacks = []
    # Taxon normalisation (#145): one node per taxon IRI. Off -> unchanged loop.
    normalise_taxa = bool(config and getattr(config, 'normalise_taxa', False))
    # Per-AOP KER assessments (#152). Off -> no node, no link, byte-identical.
    ker_assessments = bool(config and getattr(config, 'ker_assessments', False))
    ker_assessment_blocks = []
    # Classes on the InChIKey and CompTox nodes (#133). Off -> no type clause.
    type_xref_nodes = bool(config and getattr(config, 'type_xref_nodes', False))
    # AOP Ontology terms (#TBD, behind ``aopo_terms``). The registry is loaded
    # once and passed to the write helpers; it is None when the flag is off, and
    # every AOPO call site then writes nothing, so output stays byte-identical.
    aopo_reg = aopo.AopoRegistry() if bool(
        config and getattr(config, 'aopo_terms', False)) else None
    aopo_node_blocks = []
    chem_label_by_iri = entities.get('chem_label_by_iri', {})
    gene_label_by_iri = entities.get('gene_label_by_iri', {})
    # Graded cross-references (#168). Off -> unchanged output.
    xref_tiers = bool(config and getattr(config, 'xref_tiers', False))
    # dc:identifier on AOPs, KEs and KERs as IRI, literal CURIE, or both (#132).
    identifier_form = (getattr(config, 'dc_identifier', 'iri') if config else 'iri') or 'iri'

    logger.info(f"Writing main RDF file: {filepath}")

    with open(filepath, 'w', encoding='utf-8') as g:
        # --- Prefixes ---
        rdf_prefixes = get_main_prefixes(prefix_csv_path)
        g.write(rdf_prefixes + "\n")
        if xref_tiers:
            # Inline, not prefixes.csv, for the same reason as the AOPO prefix below.
            g.write(KEGG_DRUG_PREFIX)
        if aopo_reg is not None:
            # Inline, not prefixes.csv: that file is iterated into unconditional
            # sh:declare lines, so a row there would change flag-off bytes.
            g.write(aopo.AOPO_PREFIX_LINES)

        # SHACL declarations
        prefixes = pd.read_csv(prefix_csv_path)
        g.write('\n')
        for _, row in prefixes.iterrows():
            prefix = row['prefix']
            uri = row['uri']
            g.write(f'[] sh:declare [ sh:prefix "{prefix}" ; sh:namespace "{uri}"^^xsd:anyURI ] .\n')

        # --- AOP triples ---
        for aop in aopdict:
            g.write(
                aopdict[aop]['dc:identifier'] +
                '\n\ta\taopo:AdverseOutcomePathway ;' +
                '\n\tdc:identifier\t' + _identifier_object(aopdict[aop]['dc:identifier'], identifier_form) +
                ' ;\n\trdfs:label\t' + aopdict[aop]['rdfs:label'] +
                ' ;\n\trdfs:seeAlso\t' + aopdict[aop]['foaf:page'] +
                ' ;\n\tfoaf:page\t' + aopdict[aop]['foaf:page'] +
                ' ;\n\tdc:title\t' + aopdict[aop]['dc:title'] +
                ' ;\n\tdcterms:alternative\t"' + aopdict[aop]['dcterms:alternative'] + '"' +
                ' ;\n\tdc:source\t"' + aopdict[aop]['dc:source'] + '"' +
                ' ;\n\tdcterms:created\t' + _date_literal(aopdict[aop]['dcterms:created'], typed_dates, date_fallbacks) +
                ' ;\n\tdcterms:modified\t' + _date_literal(aopdict[aop]['dcterms:modified'], typed_dates, date_fallbacks)
            )

            if 'dc:description' in aopdict[aop] and aopdict[aop]['dc:description']:
                _write_multivalue_triple(g, 'dc:description', aopdict[aop]['dc:description'], quote=False)

            for predicate in [
                    'nci:C25217', 'nci:C48192', 'aopo:AopContext', 'aopo:has_evidence',
                    'edam:operation_3799', 'nci:C25725', 'dc:creator',
                    'dcterms:accessRights', 'dcterms:abstract'
                ]:
                    if predicate in aopdict[aop]:
                        g.write(f' ;\n\t{predicate}\t' + aopdict[aop][predicate])

            if 'oecd-status' in aopdict[aop]:
                g.write(' ;\n\tnci:C25688\t' + aopdict[aop]['oecd-status'])
            if 'saaop-status' in aopdict[aop]:
                g.write(' ;\n\tnci:C25688\t' + aopdict[aop]['saaop-status'])
            # Only the OECD status: nci:C25688 carries both vocabularies, and the
            # AOPO term is has_oecd_status. The SAAOP status keeps nci:C25688
            # alone until it has a term of its own (it occurs zero times today).
            if 'oecd-status' in aopdict[aop]:
                _write_aopo_value(g, aopo_reg, aopo.HAS_OECD_STATUS, aopdict[aop]['oecd-status'])

            if '_wiki_license' in aopdict[aop]:
                licence_uri = LICENCE_URI_MAP.get(aopdict[aop]['_wiki_license'])
                if licence_uri:
                    g.write(f' ;\n\tdcterms:license\t{licence_uri}')
                # Independent of LICENCE_URI_MAP, which has no URI for "Open for
                # adoption": the AOPO individual covers all three wiki values.
                _write_aopo_value(g, aopo_reg, aopo.HAS_WIKI_LICENSE,
                                  aopdict[aop]['_wiki_license'])

            _write_multivalue_triple(g, 'aopo:has_key_event', [aopdict[aop]['aopo:has_key_event'][ke]['dc:identifier'] for ke in aopdict[aop].get('aopo:has_key_event', {})])
            _write_multivalue_triple(g, 'aopo:has_key_event_relationship', [aopdict[aop]['aopo:has_key_event_relationship'][ker]['dc:identifier'] for ker in aopdict[aop].get('aopo:has_key_event_relationship', {})])
            if ker_assessments:
                aop_kers = aopdict[aop].get('aopo:has_key_event_relationship', {}).values()
                _write_multivalue_triple(g, KER_ASSESSMENT_LINK, [
                    ker_assessment_iri(aopdict[aop]['dc:identifier'], entry['dc:identifier']) for entry in aop_kers])
                ker_assessment_blocks.extend(
                    _ker_assessment_block(aopdict[aop]['dc:identifier'], entry, aopo_reg)
                    for entry in aop_kers)
            _write_multivalue_triple(g, 'aopo:has_molecular_initiating_event', [aopdict[aop]['aopo:has_molecular_initiating_event'][mie]['dc:identifier'] for mie in aopdict[aop].get('aopo:has_molecular_initiating_event', {})])
            _write_multivalue_triple(g, 'aopo:has_adverse_outcome', [aopdict[aop]['aopo:has_adverse_outcome'][ao]['dc:identifier'] for ao in aopdict[aop].get('aopo:has_adverse_outcome', {})])
            _write_multivalue_triple(g, 'nci:C54571', [aopdict[aop]['nci:C54571'][s]['dc:identifier'] for s in aopdict[aop].get('nci:C54571', {})])

            if 'edam:operation_3799' in aopdict[aop]:
                # edam:operation_3799 carries the AOP's quantitative considerations
                # here and the KER's quantitative understanding description below.
                # One predicate-level mapping cannot say which, so these two are
                # written out rather than mapped (see aopo.mapping_block).
                _write_aopo_mirror(g, aopo_reg, aopo.QUANTITATIVE_CONSIDERATIONS,
                                   [aopdict[aop]['edam:operation_3799']])
            if 'aopo:has_evidence' in aopdict[aop]:
                # The AOP's weight-of-evidence summary is free text on
                # aopo:has_evidence -- the predicate the KER assessments carry an
                # evidence level on, and whose range is the evidence_level value
                # class. It gets its own term so the two fields are separable,
                # AND it stays where it was: no AOP-Wiki value leaves the file,
                # even though that leaves aopo:has_evidence holding both a string
                # and an individual (invalid against AOPO, accepted for now).
                _write_aopo_mirror(g, aopo_reg, aopo.WEIGHT_OF_EVIDENCE_SUMMARY,
                                   [aopdict[aop]['aopo:has_evidence']])
            if 'aopo:AopContext' in aopdict[aop]:
                _write_aopo_mirror(g, aopo_reg, aopo.APPLICABILITY_DESCRIPTION,
                                   [aopdict[aop]['aopo:AopContext']])
            if 'pato:0000047' in aopdict[aop]:
                _write_multivalue_triple(g, 'pato:0000047', [sex[1] for sex in aopdict[aop]['pato:0000047']], quote=True)
            if 'aopo:LifeStageContext' in aopdict[aop]:
                _write_multivalue_triple(g, 'aopo:LifeStageContext', [stage[1] for stage in aopdict[aop]['aopo:LifeStageContext']], quote=True)
            if 'ncbitaxon:131567' in aopdict[aop]:
                _write_multivalue_triple(g, 'ncbitaxon:131567', _taxon_values(aopdict[aop]['ncbitaxon:131567'], normalise_taxa))
            _write_aopo_texts(g, aopo_reg, aopdict[aop], {
                '_references': aopo.REFERENCES, '_development_strategy': aopo.DEVELOPMENT_STRATEGY,
                '_point_of_contact': aopo.POINT_OF_CONTACT, '_coaches': aopo.COACH,
                '_oecd_project': aopo.OECD_PROJECT, '_handbook_version': aopo.HANDBOOK_VERSION,
                '_known_modulating_factors': 'nci:C68821'})
            _write_aopo_applicability(g, aopo_reg, aopdict[aop], aopo_node_blocks)
            _write_aopo_stressors(g, aopo_reg, aopdict[aop], aopo_node_blocks)

            g.write(' .\n\n')

        logger.info("Section completed")

        # --- KE triples ---
        cterm = {}
        oterm = {}
        bioevent_triples = []

        for ke in kedict:
            g.write(
                kedict[ke]['dc:identifier'] +
                '\n\ta\taopo:KeyEvent ;' +
                '\n\tdc:identifier\t' + _identifier_object(kedict[ke]['dc:identifier'], identifier_form) +
                ' ;\n\trdfs:label\t' + kedict[ke]['rdfs:label'] +
                ' ;\n\tfoaf:page\t' + kedict[ke]['foaf:page'] +
                ' ;\n\trdfs:seeAlso\t' + kedict[ke]['foaf:page'] +
                ' ;\n\tdc:title\t' + kedict[ke]['dc:title'] +
                ' ;\n\tdcterms:alternative\t"' + kedict[ke]['dcterms:alternative'] + '"' +
                ' ;\n\tdc:source\t"' + kedict[ke]['dc:source'] + '"'
            )

            if 'dc:description' in kedict[ke]:
                g.write(' ;\n\tdc:description\t' + kedict[ke]['dc:description'])

            # nci:C17469 = evidence-supporting-taxonomic-applicability
            # (Plan 09-03 coverage gap-fix, XML-02; also emitted on KER).
            # Conditional + additive: KE stays byte-identical when the XML
            # omits the element.
            for predicate in ['mmo:0000000', 'nci:C25664', 'nci:C17469']:
                if predicate in kedict[ke]:
                    g.write(f' ;\n\t{predicate}\t' + kedict[ke][predicate])
            if 'nci:C25664' in kedict[ke]:
                _write_aopo_value(g, aopo_reg, aopo.HAS_BIOLOGICAL_ORGANIZATION_LEVEL,
                                  kedict[ke]['nci:C25664'])

            if 'pato:0000047' in kedict[ke]:
                _write_multivalue_triple(g, 'pato:0000047', [sex[1] for sex in kedict[ke]['pato:0000047']], quote=True)
            if 'aopo:LifeStageContext' in kedict[ke]:
                _write_multivalue_triple(g, 'aopo:LifeStageContext', [stage[1] for stage in kedict[ke]['aopo:LifeStageContext']], quote=True)
            if 'ncbitaxon:131567' in kedict[ke]:
                _write_multivalue_triple(g, 'ncbitaxon:131567', _taxon_values(kedict[ke]['ncbitaxon:131567'], normalise_taxa))
            if aopo_reg is not None:
                for key, predicate in (('_created', 'dcterms:created'), ('_modified', 'dcterms:modified')):
                    if key in kedict[ke]:
                        g.write(f' ;\n\t{predicate}\t' + _date_literal(kedict[ke][key], typed_dates, date_fallbacks))
            _write_aopo_texts(g, aopo_reg, kedict[ke], {'_references': aopo.REFERENCES})
            _write_aopo_applicability(g, aopo_reg, kedict[ke], aopo_node_blocks)
            _write_aopo_stressors(g, aopo_reg, kedict[ke], aopo_node_blocks)
            if 'nci:C54571' in kedict[ke]:
                _write_multivalue_triple(g, 'nci:C54571', [kedict[ke]['nci:C54571'][s]['dc:identifier'] for s in kedict[ke]['nci:C54571']])

            if 'aopo:CellTypeContext' in kedict[ke]:
                cell_id = kedict[ke]['aopo:CellTypeContext']['dc:identifier'][0]
                g.write(' ;\n\taopo:CellTypeContext\t' + cell_id)
                _write_aopo_mirror(g, aopo_reg, aopo.HAS_CELL_TERM, [cell_id])
                if cell_id not in cterm:
                    cterm[cell_id] = {
                        'dc:source': kedict[ke]['aopo:CellTypeContext']['dc:source'],
                        'dc:title': kedict[ke]['aopo:CellTypeContext']['dc:title']
                    }

            if 'aopo:OrganContext' in kedict[ke]:
                organ_id = kedict[ke]['aopo:OrganContext']['dc:identifier'][0]
                g.write(' ;\n\taopo:OrganContext\t' + organ_id)
                _write_aopo_mirror(g, aopo_reg, aopo.HAS_ORGAN_TERM, [organ_id])
                if organ_id not in oterm:
                    oterm[organ_id] = {
                        'dc:source': kedict[ke]['aopo:OrganContext']['dc:source'],
                        'dc:title': kedict[ke]['aopo:OrganContext']['dc:title']
                    }

            if 'biological-events' in kedict[ke]:
                bioevent_uris = []
                for idx, be in enumerate(kedict[ke]['biological-events']):
                    be_uri = bioevent_iri(kedict[ke]["dc:identifier"], idx)
                    bioevent_uris.append(be_uri)

                    # The AOPO class is key_event_component (AOPO:0000106); it is
                    # asserted as a second type, so aopo:BiologicalEvent stays.
                    types = 'aopo:BiologicalEvent'
                    if aopo_reg is not None:
                        types += f', {aopo_reg.curie(aopo.KEY_EVENT_COMPONENT)}'
                    triples = [f'{be_uri} a {types}']
                    if 'process' in be:
                        triples.append(f'\taopo:hasProcess\t{be["process"]}')
                        line = _aopo_object_line(aopo_reg, aopo.HAS_PROCESS, be['process'])
                        if line:
                            triples.append(line)
                    if 'object' in be:
                        triples.append(f'\taopo:hasObject\t{be["object"]}')
                        line = _aopo_object_line(aopo_reg, aopo.HAS_OBJECT, be['object'])
                        if line:
                            triples.append(line)
                    if 'action' in be:
                        triples.append(f'\taopo:hasAction\t{be["action"]}')
                        line = _aopo_value_line(aopo_reg, aopo.HAS_ACTION, be['action'])
                        if line:
                            triples.append(line)
                    bioevent_triples.append(' ;\n'.join(triples) + ' .\n\n')

                _write_multivalue_triple(g, 'aopo:hasBiologicalEvent', bioevent_uris)
                _write_aopo_mirror(g, aopo_reg, aopo.HAS_BIOLOGICAL_EVENT, bioevent_uris)

            if 'biological-event' in kedict[ke]:
                for p in ['go:0008150', 'pato:0000001', 'pato:0001241']:
                    values = sorted(set(kedict[ke]['biological-event'].get(p, [])))
                    _write_multivalue_triple(g, p, values)

            aop_links = [
                aopdict[aop]['dc:identifier']
                for aop in aopdict
                if ke in aopdict[aop]['aopo:has_key_event']
            ]
            _write_multivalue_triple(g, 'dcterms:isPartOf', aop_links)

            g.write(' .\n\n')

        logger.info("Section completed")

        # Write biological events
        for triple_block in bioevent_triples:
            g.write(triple_block)

        # --- KER triples ---
        for ker in kerdict:
            g.write(
                kerdict[ker]['dc:identifier'] +
                '\n\ta\taopo:KeyEventRelationship ;' +
                '\n\tdc:identifier\t' + _identifier_object(kerdict[ker]['dc:identifier'], identifier_form) +
                ' ;\n\trdfs:label\t' + kerdict[ker]['rdfs:label'] +
                ' ;\n\tfoaf:page\t' + kerdict[ker]['foaf:page'] +
                ' ;\n\trdfs:seeAlso\t' + kerdict[ker]['foaf:page'] +
                ' ;\n\tdcterms:created\t' + _date_literal(kerdict[ker]['dcterms:created'], typed_dates, date_fallbacks) +
                ' ;\n\tdcterms:modified\t' + _date_literal(kerdict[ker]['dcterms:modified'], typed_dates, date_fallbacks) +
                ' ;\n\taopo:has_upstream_key_event\t' + kerdict[ker]['aopo:has_upstream_key_event']['dc:identifier'] +
                ' ;\n\taopo:has_downstream_key_event\t' + kerdict[ker]['aopo:has_downstream_key_event']['dc:identifier']
            )

            if 'dc:description' in kerdict[ker]:
                g.write(' ;\n\tdc:description\t' + kerdict[ker]['dc:description'])

            # nci:C80263/edam:data_2042/nci:C71478 = WoE (biological-plausibility,
            # emperical-support-linkage, uncertainties-or-inconsistencies).
            # The remaining predicates are the Plan 09-03 coverage gap-fixes
            # (XML-02): evidence-collection-strategy (nci:C103159),
            # known-modulating-factors (nci:C68821),
            # evidence-supporting-taxonomic-applicability (nci:C17469),
            # quantitative-understanding/description (edam:operation_3799),
            # response-response-relationship (edam:operation_3438),
            # time-scale (nci:C25207), feedforward-feedback-loops (nci:C25343).
            # All conditional + additive (the KER stays byte-identical when the
            # XML omits the element).
            for predicate in ['nci:C80263', 'edam:data_2042', 'nci:C71478',
                              'nci:C103159', 'nci:C68821', 'nci:C17469',
                              'edam:operation_3799', 'edam:operation_3438',
                              'nci:C25207', 'nci:C25343']:
                if predicate in kerdict[ker]:
                    value = kerdict[ker][predicate].replace("\\", "")
                    g.write(f' ;\n\t{predicate}\t{value}')

            if 'edam:operation_3799' in kerdict[ker]:
                _write_aopo_mirror(g, aopo_reg, aopo.QUANTITATIVE_UNDERSTANDING_DESCRIPTION,
                                   [kerdict[ker]['edam:operation_3799']])
            if 'pato:0000047' in kerdict[ker]:
                _write_multivalue_triple(g, 'pato:0000047', [sex[1] for sex in kerdict[ker]['pato:0000047']], quote=True)
            if 'aopo:LifeStageContext' in kerdict[ker]:
                _write_multivalue_triple(g, 'aopo:LifeStageContext', [stage[1] for stage in kerdict[ker]['aopo:LifeStageContext']], quote=True)
            if 'ncbitaxon:131567' in kerdict[ker]:
                _write_multivalue_triple(g, 'ncbitaxon:131567', _taxon_values(kerdict[ker]['ncbitaxon:131567'], normalise_taxa))
            _write_aopo_texts(g, aopo_reg, kerdict[ker], {
                '_references': aopo.REFERENCES, '_source': 'dc:source',
                '_weight_of_evidence_value': aopo.WEIGHT_OF_EVIDENCE_VALUE})
            _write_aopo_applicability(g, aopo_reg, kerdict[ker], aopo_node_blocks)

            aop_links = [
                aopdict[aop]['dc:identifier']
                for aop in aopdict
                if ker in aopdict[aop]['aopo:has_key_event_relationship']
            ]
            _write_multivalue_triple(g, 'dcterms:isPartOf', aop_links)

            g.write(' .\n\n')

        logger.info("Section completed")

        # --- AOPO applicability statements and stressor associations ---
        g.write(''.join(aopo_node_blocks))

        # --- Per-AOP KER assessments (#152) ---
        for block in ker_assessment_blocks:
            g.write(block)
        if ker_assessments:
            logger.info(f"KER assessments: {len(ker_assessment_blocks)} AOP-KER nodes written")

        # --- Taxonomy triples ---
        if normalise_taxa:
            _write_taxon_nodes(g, taxdict, emit_labels)
        for tax in ([] if normalise_taxa else taxdict):
            if 'dc:identifier' in taxdict[tax]:
                if '"' not in taxdict[tax]['dc:identifier']:
                    g.write(taxdict[tax]['dc:identifier'] + '\n\ta\tncbitaxon:131567 ;\n\tdc:identifier\t' + taxdict[tax]['dc:identifier'] + ' ;\n\tdc:title\t"' + taxdict[tax]['dc:title'])
                    if taxdict[tax]['dc:source'] is not None:
                        g.write('" ;\n\tdc:source\t"' + taxdict[tax]['dc:source'])
                    # Close the open literal, splice the gated rdfs:label (D-04,
                    # mirroring the local dc:title), then the terminal '.'.
                    g.write('"' + _component_label_clause(emit_labels, taxdict[tax]['dc:title']) + ' .\n\n')
        logger.info("Section completed")

        # --- Stressor triples ---
        for stressor in strdict:
            g.write(
                strdict[stressor]['dc:identifier'] +
                '\n\ta\tnci:C54571 ;' +
                '\n\tdc:identifier\t' + strdict[stressor]['dc:identifier'] +
                ' ;\n\trdfs:label\t' + strdict[stressor]['rdfs:label'] +
                ' ;\n\tfoaf:page\t' + strdict[stressor]['foaf:page'] +
                ' ;\n\tdc:title\t' + strdict[stressor]['dc:title'] +
                ' ;\n\tdcterms:created\t' + _date_literal(strdict[stressor]['dcterms:created'], typed_dates, date_fallbacks) +
                ' ;\n\tdcterms:modified\t' + _date_literal(strdict[stressor]['dcterms:modified'], typed_dates, date_fallbacks)
            )

            if 'dc:description' in strdict[stressor]:
                g.write(' ;\n\tdc:description\t' + strdict[stressor]['dc:description'])
            _write_aopo_texts(g, aopo_reg, strdict[stressor], {
                '_exposure_characterization': aopo.EXPOSURE_CHARACTERIZATION, '_user_terms': aopo.USER_TERM})

            _write_multivalue_triple(g, 'aopo:has_chemical_entity', [chedict[chem]['dc:identifier'] for chem in strdict[stressor].get('linktochemical', [])])

            ke_ids = [
                kedict[ke]['dc:identifier']
                for ke in kedict
                if 'nci:C54571' in kedict[ke] and stressor in kedict[ke]['nci:C54571']
            ]

            aop_ids = set()
            for ke_id in ke_ids:
                for ke in kedict:
                    if kedict[ke]['dc:identifier'] == ke_id:
                        for aop in aopdict:
                            if ke in aopdict[aop]['aopo:has_key_event']:
                                aop_ids.add(aopdict[aop]['dc:identifier'])

            for aop in aopdict:
                if stressor in aopdict[aop].get('nci:C54571', {}):
                    aop_ids.add(aopdict[aop]['dc:identifier'])

            # sorted() for byte-stable output: aop_ids is a set (hash-seed-randomized
            # iteration), so emit a deterministically ordered, de-duplicated union.
            _write_multivalue_triple(g, 'dcterms:isPartOf', sorted(set(ke_ids) | aop_ids))

            g.write(' .\n\n')

        logger.info("Section completed")

        # --- Biological Process triples ---
        for pro in bioprodict:
            if pro is not None:
                g.write(bioprodict[pro]['dc:identifier'] + '\ta\tgo:0008150 ;\n\tdc:identifier\t' + bioprodict[pro]['dc:identifier'] + ' ;\n\tdc:title\t' + bioprodict[pro]['dc:title'] + ' ;\n\tdc:source\t' + bioprodict[pro]['dc:source'] + _component_label_clause(emit_labels, bioprodict[pro]['dc:title']) + ' . \n\n')
        logger.info("Section completed")

        # --- Biological Object triples ---
        for obj in bioobjdict:
            if obj is not None and "N/A" not in bioobjdict[obj]['dc:identifier'] and 'TAIR' not in bioobjdict[obj]['dc:identifier']:
                if bioobjdict[obj]['dc:identifier'].startswith('"'):
                    # A source without a prefix leaves a string, and a literal
                    # subject is not Turtle (rdflib accepts it, rapper does not).
                    logger.warning(
                        "Biological object %s has no IRI (source %s); no node written",
                        bioobjdict[obj]['dc:identifier'], bioobjdict[obj]['dc:source'])
                    continue
                g.write(bioobjdict[obj]['dc:identifier'] + '\ta\tpato:0001241 ;\n\tdc:identifier\t' + bioobjdict[obj]['dc:identifier'] + ' ;\n\tdc:title\t' + bioobjdict[obj]['dc:title'] + ' ;\n\tdc:source\t' + bioobjdict[obj]['dc:source'] + _component_label_clause(emit_labels, bioobjdict[obj]['dc:title']))
                g.write('. \n\n')
        logger.info("Section completed")

        # --- Biological Action triples ---
        for act in bioactdict:
            if act is not None:
                if '"' not in bioactdict[act]['dc:identifier']:
                    g.write(bioactdict[act]['dc:identifier'] + '\ta\tpato:0000001 ;\n\tdc:identifier\t' + bioactdict[act]['dc:identifier'] + ' ;\n\tdc:title\t' + bioactdict[act]['dc:title'] + ' ;\n\tdc:source\t' + bioactdict[act]['dc:source'] + _component_label_clause(emit_labels, bioactdict[act]['dc:title']) + ' . \n\n')
        logger.info("Section completed")

        # --- Cell term triples ---
        for item in cterm:
            if '"' not in item:
                g.write(item + '\ta\taopo:CellTypeContext ;\n\tdc:identifier\t' + item + ' ;\n\tdc:title\t' + cterm[item]['dc:title'] + ' ;\n\tdc:source\t' + cterm[item]['dc:source'] + _component_label_clause(emit_labels, cterm[item]['dc:title']) + ' .\n\n')
        logger.info("Section completed")

        # --- Organ term triples ---
        for item in oterm:
            if '"' not in item:
                g.write(item + '\ta\taopo:OrganContext ;\n\tdc:identifier\t' + item + ' ;\n\tdc:title\t' + oterm[item]['dc:title'] + ' ;\n\tdc:source\t' + oterm[item]['dc:source'] + _component_label_clause(emit_labels, oterm[item]['dc:title']) + ' .\n\n')
        logger.info("Section completed")

        # --- Chemical triples ---
        for che in chedict:
            che_data = chedict[che]
            if 'dc:identifier' not in che_data or '"' in che_data['dc:identifier']:
                continue

            g.write(f"{che_data['dc:identifier']}\n\tdc:identifier\t{che_data['dc:identifier']}")

            if 'cheminf:000446' in che_data:
                # Under xref_tiers the node stands for the chemical only: it keeps
                # the CAS number as a literal but is no longer also typed as the
                # number (CHEMINF_000446, an information content entity), which
                # is inconsistent with CHEMINF_000000 under BFO (#168).
                if xref_tiers:
                    g.write(' ;\n\ta\tcheminf:000000')
                else:
                    g.write(' ;\n\ta\tcheminf:000000, cheminf:000446')
                g.write(f' ;\n\tcheminf:000446\t{che_data["cheminf:000446"]}')

            if che_data.get('cheminf:000059') != 'inchikey:None':
                g.write(f' ;\n\tcheminf:000059\t{che_data["cheminf:000059"]}')

            if 'dc:title' in che_data:
                g.write(f' ;\n\tdc:title\t{che_data["dc:title"]}')

            if 'cheminf:000568' in che_data:
                g.write(f' ;\n\tcheminf:000568\t{che_data["cheminf:000568"]}')

            if 'dcterms:alternative' in che_data:
                _write_multivalue_triple(g, 'dcterms:alternative', che_data['dcterms:alternative'], quote=True)

            part_of_stressors = [
                strdict[stressor]['dc:identifier']
                for stressor in strdict
                if 'aopo:has_chemical_entity' in strdict[stressor]
                and che in strdict[stressor]['linktochemical']
            ]
            _write_multivalue_triple(g, 'dcterms:isPartOf', part_of_stressors)

            g.write(' .\n\n')

        logger.info("Section completed")

        # --- Mapped Chemical identifiers ---
        # Each chemical-xref block ends `dc:source\t"<DB>".\n\n`. When the flag
        # is on, splice a single rdfs:label (looked up by the loop-variable IRI in
        # chem_label_by_iri) before the terminal '.', co-located with dc:source.
        # Flag-off (clause == '') keeps the exact existing bytes (COMPAT-01).
        n = 0
        for cas in listofcas:
            g.write(cas + '\tdc:source\t"CAS"' + _iri_label_clause(emit_labels, cas, chem_label_by_iri) + '.\n\n')
            n += 1
        logger.debug(f"Counter: {n}")
        for inchikey in listofinchikey:
            g.write(inchikey + xref_type_clause(type_xref_nodes and inchikey != 'inchikey:None', INCHIKEY_CLASS) + '\tdc:source\t"InChIKey"' + _iri_label_clause(emit_labels, inchikey, chem_label_by_iri) + '.\n\n')
            n += 1
        logger.debug(f"Counter: {n}")

        for comptox in listofcomptox:
            g.write(comptox + xref_type_clause(type_xref_nodes, COMPTOX_CLASS) + '\tdc:source\t"CompTox"' + _iri_label_clause(emit_labels, comptox, chem_label_by_iri) + '.\n\n')
            n += 1
        logger.debug(f"Counter: {n}")

        for chebi in listofchebi:
            g.write(chebi + '\ta\tcheminf:000407 ;\n\tcheminf:000407\t"' + chebi[6:] + '";\n\tdc:identifier\t"' + chebi + '";\n\tdc:source\t"ChEBI"' + _iri_label_clause(emit_labels, chebi, chem_label_by_iri) + '.\n\n')
            n += 1
        logger.debug(f"Counter: {n}")
        for chemspider in listofchemspider:
            g.write(chemspider + '\ta\tcheminf:000405 ;\n\tcheminf:000405\t"' + chemspider[11:] + '";\n\tdc:identifier\t"' + chemspider + '";\n\tdc:source\t"ChemSpider"' + _iri_label_clause(emit_labels, chemspider, chem_label_by_iri) + '.\n\n')
            n += 1
        logger.debug(f"Counter: {n}")
        for wd in listofwikidata:
            g.write(wd + '\ta\tcheminf:000567 ;\n\tcheminf:000567\t"' + wd[9:] + '";\n\tdc:identifier\t"' + wd + '";\n\tdc:source\t"Wikidata"' + _iri_label_clause(emit_labels, wd, chem_label_by_iri) + '.\n\n')
            n += 1
        logger.debug(f"Counter: {n}")
        for chembl in listofchembl:
            g.write(chembl + '\ta\tcheminf:000412 ;\n\tcheminf:000412\t"' + chembl[16:] + '";\n\tdc:identifier\t"' + chembl + '";\n\tdc:source\t"ChEMBL"' + _iri_label_clause(emit_labels, chembl, chem_label_by_iri) + '.\n\n')
            n += 1
        logger.debug(f"Counter: {n}")
        for pubchem in listofpubchem:
            g.write(pubchem + '\ta\tcheminf:000140 ;\n\tcheminf:000140\t"' + pubchem[17:] + '";\n\tdc:identifier\t"' + pubchem + '";\n\tdc:source\t"PubChem"' + _iri_label_clause(emit_labels, pubchem, chem_label_by_iri) + '.\n\n')
            n += 1
        logger.debug(f"Counter: {n}")
        for drugbank in listofdrugbank:
            g.write(drugbank + '\ta\tcheminf:000406 ;\n\tcheminf:000406\t"' + drugbank[9:] + '";\n\tdc:identifier\t"' + drugbank + '";\n\tdc:source\t"DrugBank"' + _iri_label_clause(emit_labels, drugbank, chem_label_by_iri) + '.\n\n')
            n += 1
        logger.debug(f"Counter: {n}")
        for kegg in listofkegg:
            g.write(kegg + '\ta\tcheminf:000409 ;\n\tcheminf:000409\t"' + kegg.split(':', 1)[1] + '";\n\tdc:identifier\t"' + kegg + '";\n\tdc:source\t"KEGG"' + _iri_label_clause(emit_labels, kegg, chem_label_by_iri) + '.\n\n')
            n += 1
        logger.debug(f"Counter: {n}")
        for lipidmaps in listoflipidmaps:
            g.write(lipidmaps + '\ta\tcheminf:000564 ;\n\tcheminf:000564\t"' + lipidmaps[10:] + '";\n\tdc:identifier\t"' + lipidmaps + '";\n\tdc:source\t"LIPID MAPS"' + _iri_label_clause(emit_labels, lipidmaps, chem_label_by_iri) + '.\n\n')
            n += 1
        logger.debug(f"Counter: {n}")
        for hmdb in listofhmdb:
            g.write(hmdb + '\ta\tcheminf:000408 ;\n\tcheminf:000408\t"' + hmdb[5:] + '";\n\tdc:identifier\t"' + hmdb + '";\n\tdc:source\t"HMDB"' + _iri_label_clause(emit_labels, hmdb, chem_label_by_iri) + '.\n\n')
            n += 1
        logger.debug(f"Counter: {n}")
        logger.info("Section completed")

        # --- Mapped Gene identifiers ---
        symbol_lookup = entities.get('symbol_lookup', {})
        for hgnc in hgnclist:
            numeric_id = hgnc[5:]
            symbol = symbol_lookup.get(numeric_id, numeric_id)
            g.write(hgnc + '\ta\tedam:data_2298, edam:data_1025')
            g.write(f' ;\n\trdfs:label\t"{symbol}"')
            g.write(' ;\n\tedam:data_2298\t"' + numeric_id + '"')
            g.write(' ;\n\tdc:identifier\t"' + hgnc + '"')
            g.write(' ;\n\tdc:source\t"HGNC".\n\n')

        for entrez in ncbigenelist:
            g.write(entrez + '\ta\tedam:data_1027, edam:data_1025 ;\n\tedam:data_1027\t"' + entrez[9:] + '";\n\tdc:identifier\t"' + entrez + '";\n\tdc:source\t"Entrez Gene"' + _iri_label_clause(emit_labels, entrez, gene_label_by_iri) + '.\n\n')

        for uniprot in uniprotlist:
            g.write(uniprot + '\ta\tedam:data_2291, edam:data_1025 ;\n\trdfs:seeAlso <http://purl.uniprot.org/uniprot/' + uniprot[8:] + '>;' + ('' if xref_tiers else '\n\towl:sameAs <http://purl.uniprot.org/uniprot/' + uniprot[8:] + '>;') + '\n\tedam:data_2291\t"' + uniprot[8:] + '";\n\tdc:identifier\t"' + uniprot + '";\n\tdc:source\t"UniProt"' + _iri_label_clause(emit_labels, uniprot, gene_label_by_iri) + '.\n\n')

        logger.info("Section completed")

        # --- Class labels ---
        filepath_dir = str(filepath).rsplit('/', 1)[0] + '/' if '/' in str(filepath) else ''
        typelabels_path = filepath_dir + 'typelabels.txt'
        typelabel_rows = []
        try:
            df = pd.read_csv(typelabels_path)
            typelabel_rows = [(r['URI'], r['description']) for _, r in df.iterrows()]
            for row, index in df.iterrows():
                g.write('\n\n' + index['URI'] + '\trdfs:label\t"' + index['label'])
                if index['description'] != '-':
                    g.write('";\n\tdc:description\t"""' + index['description'] + '""".')
                else:
                    g.write('".')
        except FileNotFoundError:
            logger.warning(f"typelabels.txt not found at {typelabels_path}, skipping class labels")

        # --- External predicate labels (D-06, flag-gated) ---
        # A NEW block (NOT an extension of the unconditional typelabels loop --
        # Pitfall 2) emitting rdfs:label rows for the reused external ontology
        # PREDICATES the file asserts. URIs already labeled by typelabels.txt
        # (the cheminf:* / edam:data_* identifier types) are intentionally
        # excluded from EXTERNAL_PREDICATE_LABELS to avoid duplicate triples.
        # '' when flag-off -> byte-identical output (COMPAT-01). Rows are gated
        # on declared prefixes so the block never references an unbound prefix.
        # Terms already labelled in this file (typelabels.txt rows, GO/PATO
        # component nodes) keep that single label; the block only adds a comment.
        if emit_labels:
            namespaces = dict(zip(prefixes['prefix'].astype(str), prefixes['uri'].astype(str)))

            def _expand(term):
                if not isinstance(term, str):
                    return None
                if term.startswith('<'):
                    return term
                prefix, _, local = term.partition(':')
                return '<' + namespaces[prefix] + local + '>' if prefix in namespaces else term

            labelled = {iri for iri, _ in typelabel_rows}
            for component_dict in (bioprodict, bioobjdict, bioactdict):
                labelled.update(_expand(v.get('dc:identifier')) for v in component_dict.values())
            already_labelled = [t for t in EXTERNAL_PREDICATE_LABELS if _expand(t) in labelled]
            commented = {_expand(t) for t in EXTERNAL_TERM_COMMENTS}
            class_terms = [iri for iri, _ in typelabel_rows if iri not in _TYPELABELS_NOT_CLASSES]
            class_terms += list(EXTRA_OWL_CLASSES)
            extra_comments = [
                (iri, desc) for iri, desc in typelabel_rows
                if iri not in _TYPELABELS_NOT_CLASSES and isinstance(desc, str) and desc != '-'
                and iri not in commented
            ]
            if type_xref_nodes:
                class_terms += [INCHIKEY_CLASS, COMPTOX_CLASS]
                extra_comments += XREF_CLASS_COMMENTS
            g.write(_external_predicate_label_block(
                emit_labels, set(prefixes['prefix'].astype(str)),
                already_labelled=already_labelled, class_terms=class_terms,
                extra_comments=extra_comments,
            ))
            if emit_labels and ker_assessments:
                g.write('\n' + '\n'.join(
                    f'{term}\trdfs:label\t"{label}" .' for term, label in KER_ASSESSMENT_LABELS.items()))
                g.write(f'\n{KER_ASSESSMENT_CLASS}\ta\towl:Class .')

        # --- AOP Ontology: equivalence to the OBO PURLs, and the value
        # individuals. Without the first block the dataset's aopo: names and the
        # ontology's terms are unrelated strings that merely look alike.
        if aopo_reg is not None:
            g.write('\n' + aopo_reg.equivalence_block(
                labelled={iri.strip('<>') for iri, _ in typelabel_rows}))
            g.write(aopo_reg.value_individual_block())
            g.write(aopo_reg.mapping_block())

    if aopo_reg is not None:
        aopo_reg.report_skipped()
    if typed_dates:
        if date_fallbacks:
            logger.warning(
                f"Typed dates: {len(date_fallbacks)} created/modified values are not "
                f"YYYY-MM-DDThh:mm:ss and stay plain literals, e.g. {date_fallbacks[:3]}"
            )
        else:
            logger.info("Typed dates: every created/modified value written as xsd:dateTime")
    logger.info("AOP-Wiki RDF conversion completed successfully!")
    logger.info("=== Conversion Summary ===")
    logger.info(f"Total AOPs processed: {len(aopdict)}")
    logger.info(f"Total Key Events processed: {len(kedict)}")
    logger.info(f"Total KERs processed: {len(kerdict)}")
    logger.info(f"Total Chemicals processed: {len(chedict)}")
    logger.info(f"RDF file created: {filepath}")


# ---------------------------------------------------------------------------
# Enriched RDF file writer (cross-reference triples)
# ---------------------------------------------------------------------------


def write_enriched_rdf(filepath, enrichment_data, config=None):
    """Write AOPWikiRDF-Enriched.ttl with cross-reference triples.

    This file links AOP-Wiki chemicals (CAS) and Protein Ontology terms to
    external identifiers from BridgeDb and promapping.txt.

    Parameters
    ----------
    filepath : str
        Output file path (full path including filename).
    enrichment_data : dict
        Dict with keys: 'chedict', 'bioobjdict', 'prodict', and under
        ``config.xref_tiers`` 'chem_links' and 'pro_links'
        (``{subject: [xref_tiers.Link]}``).
    config : PipelineConfig, optional
        Pipeline configuration. When None, only owl:sameAs is emitted.
        When config.emit_legacy_predicates is True, both skos:exactMatch
        and owl:sameAs are emitted. Under config.xref_tiers the links are
        skos:exactMatch / skos:closeMatch per pair, and
        emit_legacy_predicates adds the legacy skos:exactMatch on one-to-one
        closeMatch pairs.
    """
    chedict = enrichment_data['chedict']
    bioobjdict = enrichment_data['bioobjdict']
    prodict = enrichment_data['prodict']
    xref_tiers = bool(config and getattr(config, 'xref_tiers', False))
    legacy_on = bool(config and config.emit_legacy_predicates)

    logger.info(f"Writing enriched RDF file: {filepath}")

    with open(filepath, 'w', encoding='utf-8') as g:
        # Header comment and prefixes
        g.write(f"# Generated: {datetime.date.today()}\n")
        g.write("# Load alongside AOPWikiRDF.ttl for full cross-reference capability\n")
        g.write(ENRICHED_PREFIXES + (KEGG_DRUG_PREFIX if xref_tiers else '') + '\n')

        # --- Chemical cross-reference triples ---
        chem_count = 0
        chem_links = enrichment_data.get('chem_links') or {}
        for che in chedict:
            che_data = chedict[che]
            if 'dc:identifier' not in che_data or '"' in che_data['dc:identifier']:
                continue

            if xref_tiers:
                if _write_tiered_links(g, che_data['dc:identifier'],
                                       chem_links.get(che_data['dc:identifier'], []),
                                       legacy_on):
                    chem_count += 1
                continue

            cheminf_keys = [
                'cheminf:000407', 'cheminf:000405', 'cheminf:000567', 'cheminf:000412',
                'cheminf:000140', 'cheminf:000406', 'cheminf:000408', 'cheminf:000409', 'cheminf:000564'
            ]
            exact_matches = []
            for key in cheminf_keys:
                exact_matches.extend(che_data.get(key, []))

            if not exact_matches:
                continue

            g.write(f"\n{che_data['dc:identifier']}")
            if config and config.emit_legacy_predicates:
                _write_multivalue_triple(g, 'skos:exactMatch', exact_matches, first=True)
                _write_multivalue_triple(g, 'owl:sameAs', exact_matches)
            else:
                _write_multivalue_triple(g, 'owl:sameAs', exact_matches, first=True)
            g.write(' .\n\n')
            chem_count += 1

        logger.info(f"Chemical cross-references written: {chem_count}")

        # --- Protein ontology cross-reference triples ---
        pro_count = 0
        pro_links = enrichment_data.get('pro_links') or {}
        for obj in bioobjdict:
            if obj is None:
                continue
            if "N/A" in bioobjdict[obj]['dc:identifier'] or 'TAIR' in bioobjdict[obj]['dc:identifier']:
                continue
            if bioobjdict[obj]['dc:identifier'] in prodict:
                if xref_tiers:
                    if _write_tiered_links(g, bioobjdict[obj]['dc:identifier'],
                                           pro_links.get(bioobjdict[obj]['dc:identifier'], []),
                                           legacy_on):
                        pro_count += 1
                    continue
                identifiers = ','.join(prodict[bioobjdict[obj]['dc:identifier']])
                g.write(f"\n{bioobjdict[obj]['dc:identifier']}")
                if config and config.emit_legacy_predicates:
                    g.write('\n\tskos:exactMatch\t' + identifiers)
                    g.write(' ;\n\towl:sameAs\t' + identifiers)
                else:
                    g.write('\n\towl:sameAs\t' + identifiers)
                g.write(' .\n\n')
                pro_count += 1

        logger.info(f"Protein ontology cross-references written: {pro_count}")

    logger.info(f"Enriched RDF file created: {filepath}")


def _tiered_clause(links, legacy_on):
    """The ``skos:exactMatch`` / ``skos:closeMatch`` part of a block (#168).

    Returns ``''`` when there is nothing to write, else
    ``skos:exactMatch\t<objects> ;\n\tskos:closeMatch\t<objects>`` (either part
    may be absent) without leading or trailing separators.
    """
    from aopwiki_rdf.mapping.xref_tiers import split_links

    exact, close = split_links(links, legacy_on)
    parts = []
    if exact:
        parts.append('skos:exactMatch\t' + ', '.join(exact))
    if close:
        parts.append('skos:closeMatch\t' + ', '.join(close))
    return ' ;\n\t'.join(parts)


def _write_tiered_links(g, subject, links, legacy_on):
    """Write one subject block of tiered links; False when there are none."""
    clause = _tiered_clause(links, legacy_on)
    if not clause:
        return False
    g.write(f"\n{subject}\n\t{clause} .\n\n")
    return True


# ---------------------------------------------------------------------------
# Genes RDF file writer (pipeline.py lines 2159-2234)
# ---------------------------------------------------------------------------


def write_genes_rdf(filepath, gene_data, config=None):
    """Write AOPWikiRDF-Genes.ttl from gene mapping results.

    Parameters
    ----------
    filepath : str
        Output file path.
    gene_data : dict
        Dict with keys: 'kedict', 'kerdict', 'hgnclist',
        'geneiddict', 'listofentrez', 'listofensembl', 'listofuniprot'.
        Optional 'symbol_lookup' for gene rdfs:label generation.
    config : PipelineConfig, optional
        Pipeline configuration. When None, only owl:sameAs is emitted.
    """
    kedict = gene_data['kedict']
    kerdict = gene_data['kerdict']
    hgnclist = gene_data['hgnclist']
    geneiddict = gene_data['geneiddict']
    listofentrez = gene_data['listofentrez']
    listofensembl = gene_data['listofensembl']
    listofuniprot = gene_data['listofuniprot']

    logger.info(f"Writing genes RDF file: {filepath}")

    # Phase B: when BERN2 enrichment is active, gene blocks carry
    # per-method provenance predicates and the header needs the base
    # ':' prefix. When the flag is off the output is byte-identical to
    # the pre-Phase-B genes file.
    genes_provenance = bool(config and getattr(config, 'enable_bern2', False))

    # Phase 8: external-IRI labelling for the genes file's own gene xrefs
    # (Pitfall 3 — this writer emits Entrez/Ensembl/UniProt separately from the
    # main writer and MUST be patched too). Null-safe; flag-off output is
    # byte-identical. gene_label_by_iri (xref-IRI -> HGNC symbol) is threaded by
    # the pipeline (Plan 08-01); absent in unit tests, defaulting to {}.
    emit_labels = bool(config and getattr(config, 'enable_iri_labels', False))
    gene_label_by_iri = gene_data.get('gene_label_by_iri', {})
    # Graded cross-references (#168): gene_links is {hgnc: [xref_tiers.Link]}.
    xref_tiers = bool(config and getattr(config, 'xref_tiers', False))
    legacy_on = bool(config and config.emit_legacy_predicates)
    gene_links = gene_data.get('gene_links') or {}

    with open(filepath, 'w', encoding='utf-8') as g:
        if genes_provenance:
            g.write(GENES_PROVENANCE_PREFIX)
        g.write(GENES_PREFIXES + '\n')
        if genes_provenance:
            # PROV-O activity layer + primacy flag + 0.70 confidence policy.
            # Gated identically to the prefix above so flag-off output stays
            # byte-identical to production-rdf-backup/ (COMPAT-01). Emitted
            # after GENES_PREFIXES so rdfs: (used by the activity labels) is
            # already declared.
            g.write(GENES_PROVENANCE_ACTIVITIES)
            # D-06: rdfs:label for the minted ':' PREDICATES, DOUBLE-gated on
            # genes_provenance (already true here) AND emit_labels so the
            # labels-off-but-bern2-on production run stays byte-identical.
            if emit_labels:
                g.write(GENES_MINTED_PREDICATE_LABELS)

        # KE gene mappings
        n = 0
        for ke in kedict:
            if 'edam:data_1025' in kedict[ke]:
                n += 1
                _write_gene_block(g, kedict[ke], genes_provenance)
        logger.info(f"Key Event gene mapping output: {n} events with mapped genes")

        # KER gene mappings
        n = 0
        for ker in kerdict:
            if 'edam:data_1025' in kerdict[ker]:
                n += 1
                _write_gene_block(g, kerdict[ker], genes_provenance)
        logger.info(f"Key Event Relationship gene mapping output: {n} relationships with mapped genes")

        # Gene identifier triples
        symbol_lookup = gene_data.get('symbol_lookup', {})
        for hgnc in hgnclist:
            numeric_id = hgnc[5:]
            symbol = symbol_lookup.get(numeric_id, numeric_id)
            g.write(hgnc + '\ta\tedam:data_2298, edam:data_1025')
            g.write(f' ;\n\trdfs:label\t"{symbol}"')
            g.write(' ;\n\tedam:data_2298\t"' + numeric_id + '"')
            g.write(' ;\n\tdc:identifier\t"' + hgnc + '"')
            g.write(' ;\n\tdc:source\t"HGNC"')
            if xref_tiers:
                clause = _tiered_clause(gene_links.get(hgnc, []), legacy_on)
                if clause:
                    g.write(' ;\n\t' + clause)
            elif not geneiddict[hgnc] == []:
                xrefs = ','.join(geneiddict[hgnc])
                if config and config.emit_legacy_predicates:
                    g.write(' ;\n\tskos:exactMatch\t' + xrefs)
                g.write(' ;\n\towl:sameAs\t' + xrefs)
            g.write('.\n\n')
        logger.info(f"{len(hgnclist)} HGNC triples written")

        for entrez in listofentrez:
            g.write(entrez + '\ta\tedam:data_1027, edam:data_1025 ;\n\tedam:data_1027\t"' + entrez[9:] + '";\n\tdc:identifier\t"' + entrez + '";\n\tdc:source\t"Entrez Gene"' + _iri_label_clause(emit_labels, entrez, gene_label_by_iri) + '.\n\n')
        logger.info(f"{len(listofentrez)} Entrez gene triples written")

        for ensembl in listofensembl:
            g.write(ensembl + '\ta\tedam:data_1033, edam:data_1025 ;\n\tedam:data_1033\t"' + ensembl[8:] + '";\n\tdc:identifier\t"' + ensembl + '";\n\tdc:source\t"Ensembl"' + _iri_label_clause(emit_labels, ensembl, gene_label_by_iri) + '.\n\n')
        logger.info(f"{len(listofensembl)} Ensembl triples written")

        for uniprot in listofuniprot:
            g.write(uniprot + '\ta\tedam:data_2291, edam:data_1025 ;\n\tedam:data_2291\t"' + uniprot[8:] + '";\n\tdc:identifier\t"' + uniprot + '";\n\tdc:source\t"UniProt"' + _iri_label_clause(emit_labels, uniprot, gene_label_by_iri) + '.\n\n')
        logger.info(f"{len(listofuniprot)} UniProt triples written")

    logger.info("AOP-Wiki RDF Genes file created successfully")


# ---------------------------------------------------------------------------
# VoID RDF file writer (pipeline.py lines 2237-2330)
# ---------------------------------------------------------------------------


def write_void_rdf(filepath, metadata):
    """Write AOPWikiRDF-Void.ttl and ServiceDescription.ttl.

    Parameters
    ----------
    filepath : str
        Output file path for VoID TTL.
    metadata : dict
        Dict with keys: 'aopwikixmlfilename', 'date', 'datetime_obj',
        'HGNCmodificationTime', 'PromodificationTime',
        'service_desc_filepath'.
        Optional: 'triple_counts' dict with 'main', 'enriched', 'genes' keys,
        'bridgedb_url' string, 'void_stats' (see void_stats.compute_void_stats),
        'data_graph', 'void_graph' and 'service_description_graph' IRIs for
        the ServiceDescription, 'release_description' (see
        void_hcls.release_description).
    """
    aopwikixmlfilename = metadata['aopwikixmlfilename']
    x = metadata['datetime_obj']
    y = metadata['date']
    HGNCmodificationTime = metadata['HGNCmodificationTime']
    PromodificationTime = metadata['PromodificationTime']
    service_desc_filepath = metadata.get('service_desc_filepath')
    triple_counts = metadata.get('triple_counts', {})
    bridgedb_url = metadata.get('bridgedb_url', 'https://webservice.bridgedb.org/Human/')
    # SPARQL endpoint + RDF dump location advertised in the VoID. Overridable so
    # the same writer can describe other deployments (e.g. the multi-version
    # endpoint); defaults describe the production single-snapshot service.
    # No trailing slash: it must equal the endpoint URL registries hold
    # (YummyData reads dcterms:publisher only from the dataset whose
    # void:sparqlEndpoint matches its registered URL exactly).
    sparql_endpoint = metadata.get('sparql_endpoint', 'https://aopwiki.rdf.bigcat-bioinformatics.org/sparql')
    data_dump_base = metadata.get('data_dump_base', 'https://raw.githubusercontent.com/marvinm2/AOPWikiRDF/master/data')
    # Both may be None -- the corresponding triple is then omitted rather than
    # emitted with a placeholder value.
    dataset_version = metadata.get('dataset_version')
    source_commit = metadata.get('source_commit_url')
    void_stats = metadata.get('void_stats')
    # HCLS levels and run provenance (issues #122, #123); None leaves them out.
    release = metadata.get('release_description')
    data_graph = metadata.get('data_graph', 'http://aopwiki.org/')
    void_graph = metadata.get('void_graph', 'http://aopwiki.org/void')
    sd_graph = metadata.get('service_description_graph', 'http://aopwiki.org/servicedescription')

    logger.info(f"Writing VoID RDF file: {filepath}")

    with open(filepath, 'w', encoding='utf-8') as g:
        g.write(VOID_PREFIXES)
        if release:
            g.write(VOID_HCLS_PREFIXES)

        # --- Parent dataset ---
        g.write('\n\n:AOPWikiRDF\ta\tvoid:Dataset, dcat:Dataset')
        g.write(' ;\n\tdc:description\t"AOP-Wiki RDF -- complete dataset"')
        g.write(' ;\n\tdcterms:license\t<https://creativecommons.org/licenses/by-sa/4.0/>')
        g.write(' ;\n\tdcterms:publisher\t<' + PUBLISHER + '>')
        g.write(' ;\n\tvoid:sparqlEndpoint\t<' + sparql_endpoint + '>')
        g.write(' ;\n\tvoid:dataDump\t<' + data_dump_base + '/AOPWikiRDF.ttl>, <' + data_dump_base + '/AOPWikiRDF-Enriched.ttl>, <' + data_dump_base + '/AOPWikiRDF-Genes.ttl>')
        g.write(' ;\n\tdcat:accrualPeriodicity\tfreq:weekly')
        g.write(' ;\n\tvoid:subset\t:AOPWikiRDF.ttl, :AOPWikiRDF-Enriched.ttl, :AOPWikiRDF-Genes.ttl')
        g.write(' ;\n\tvoid:exampleResource\taop:1, aop.events:1, aop.relationships:1, cas:83-79-4, aop.stressor:1')
        g.write(' ;\n\tpav:createdOn\t"' + y + '"^^xsd:date')
        # Calendar dataset version, DERIVED from the AOP-Wiki XML export this
        # run consumed (aop-wiki-xml-2026-08-01 -> "2026.08.01"). Previously a
        # hard-coded "1.3" that tracked a GSD milestone label and went six years
        # stale, colliding with an unrelated 2020 git tag of the same name.
        # Omitted entirely when the version cannot be derived -- see
        # provenance.derive_dataset_version. Bare literal, no xsd: datatype tag.
        if dataset_version:
            g.write(' ;\n\tpav:version\t"' + dataset_version + '"')
        g.write(' ;\n\tfoaf:homepage\t<https://aopwiki.org>')
        g.write(' ;\n\tpav:createdBy\t<https://zenodo.org/badge/latestdoi/146466058>')
        # Software identity: the exact commit that generated this release. Lets
        # a consumer pin a release from the endpoint alone, without matching
        # void:triples counts. Distinct from pav:version, which versions the
        # DATA; this versions the CODE.
        if source_commit:
            g.write(' ;\n\tpav:createdWith\t<' + source_commit + '>')
        if void_stats:
            _write_void_summary(g, void_stats)
        g.write(' .\n')

        g.write('\n<' + PUBLISHER + '>\ta\tfoaf:Organization')
        g.write(' ;\n\tfoaf:name\t"Department of Translational Genomics, Maastricht University"')
        g.write(' .\n')

        # --- Pure source subset ---
        g.write('\n:AOPWikiRDF.ttl\ta\tvoid:Dataset')
        g.write(' ;\n\tdc:description\t"AOP-Wiki source-derived triples"')
        if triple_counts.get('main', 0) > 0:
            g.write(f' ;\n\tvoid:triples\t{triple_counts["main"]}')
        g.write(' ;\n\tdcterms:license\t<https://creativecommons.org/licenses/by-sa/4.0/>')
        g.write(' ;\n\tpav:createdOn\t"' + y + '"^^xsd:date')
        g.write(' ;\n\tpav:createdWith\t"' + str(aopwikixmlfilename) + '", :Promapping')
        g.write(' ;\n\tfoaf:homepage\t<https://aopwiki.org>')
        g.write(' ;\n\tdcat:accrualPeriodicity\tfreq:weekly')
        # The subsets' own files are described in the release description; these
        # URLs point at the XML source (and 404), so they give way to it (#122).
        if not release:
            g.write(' ;\n\tdcat:downloadURL\t<https://aopwiki.org/downloads/' + str(aopwikixmlfilename) + '>')
        g.write(' .\n')

        # --- Enriched subset ---
        g.write('\n:AOPWikiRDF-Enriched.ttl\ta\tvoid:Dataset')
        g.write(' ;\n\tdc:description\t"Chemical and protein cross-reference enrichment triples"')
        if triple_counts.get('enriched', 0) > 0:
            g.write(f' ;\n\tvoid:triples\t{triple_counts["enriched"]}')
        g.write(' ;\n\tdcterms:license\t<https://creativecommons.org/licenses/by-sa/4.0/>')
        g.write(' ;\n\tpav:importedFrom\t<' + bridgedb_url + '>')
        g.write(' ;\n\tpav:createdOn\t"' + y + '"^^xsd:date')
        g.write(' .\n')

        # --- Genes subset ---
        g.write('\n:AOPWikiRDF-Genes.ttl\ta\tvoid:Dataset')
        g.write(' ;\n\tdc:description\t"Gene mapping enrichment triples"')
        if triple_counts.get('genes', 0) > 0:
            g.write(f' ;\n\tvoid:triples\t{triple_counts["genes"]}')
        g.write(' ;\n\tdcterms:license\t<https://creativecommons.org/licenses/by-sa/4.0/>')
        g.write(' ;\n\tpav:createdOn\t"' + y + '"^^xsd:date')
        g.write(' ;\n\tpav:createdWith\t"' + str(aopwikixmlfilename) + '", :HGNCgenes')
        g.write(' ;\n\tfoaf:homepage\t<https://aopwiki.org>')
        g.write(' ;\n\tdcat:accrualPeriodicity\tfreq:weekly')
        if not release:
            g.write(' ;\n\tdcat:downloadURL\t<https://aopwiki.org/downloads/' + str(aopwikixmlfilename) + '>, <https://www.genenames.org/download/custom/>')
        g.write(' .\n')

        # --- HGNC linkset ---
        g.write('\n:HGNCgenes.txt\ta\tvoid:Dataset, void:Linkset')
        g.write(' ;\n\tdc:description\t"HGNC approved symbols and names for genes"')
        g.write(' ;\n\tdcat:downloadURL\t<https://www.genenames.org/download/custom/>')
        g.write(' ;\n\tpav:importedOn\t' + _imported_on_literal(HGNCmodificationTime))
        g.write(' .\n')

        # --- Promapping linkset ---
        g.write('\n<https://proconsortium.org/download/current/promapping.txt>\ta\tvoid:Dataset, void:Linkset')
        g.write(' ;\n\tdc:description\t"PRotein ontology mappings to protein database identifiers"')
        g.write(' ;\n\tdcat:downloadURL\t<https://proconsortium.org/download/current/promapping.txt>')
        g.write(' ;\n\tpav:importedOn\t' + _imported_on_literal(PromodificationTime))
        g.write(' .\n')

        if release:
            write_release_description(g, {**release, 'publisher': PUBLISHER})

        # --- Class / property partitions (issue #121) ---
        if void_stats:
            _write_void_partitions(g, void_stats)
            _write_void_linksets(g, void_stats)

    logger.info("VoID file created successfully")

    # Generate ServiceDescription.ttl
    if service_desc_filepath:
        logger.info(f"Writing ServiceDescription.ttl file: {service_desc_filepath}")

        service_desc_content = _service_description(
            sparql_endpoint, data_graph, void_graph, sd_graph, x)

        with open(service_desc_filepath, 'w', encoding='utf-8') as f:
            f.write(service_desc_content)
        logger.info("ServiceDescription.ttl file created successfully")


def _imported_on_literal(value):
    """Render an import timestamp: typed xsd:dateTime when ISO, else a string."""
    try:
        datetime.datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return '"' + str(value) + '"'
    return '"' + value + '"^^xsd:dateTime'


def _write_void_summary(g, stats):
    """Append dataset-level counts and partition links to the open :AOPWikiRDF block.

    One predicate-object pair per line, so that a run which adds partitions
    only adds lines (the COMPAT gate compares predicate lines as sets).

    No void:triples here: the three file subsets already carry theirs, and
    consumers that sum void:triples over every void:Dataset (YummyData's
    data_entry) would otherwise count the dataset twice.
    """
    g.write(f' ;\n\tvoid:entities\t{stats["entities"]}')
    g.write(f' ;\n\tvoid:classes\t{stats["classes"]}')
    g.write(f' ;\n\tvoid:properties\t{stats["properties"]}')
    g.write(f' ;\n\tvoid:distinctSubjects\t{stats["distinct_subjects"]}')
    g.write(f' ;\n\tvoid:distinctObjects\t{stats["distinct_objects"]}')
    for ns in stats["vocabularies"]:
        g.write(f' ;\n\tvoid:vocabulary\t<{ns}>')
    for cp in stats["class_partitions"]:
        g.write(f' ;\n\tvoid:classPartition\t:void-cp-{partition_id(cp["class"])}')
    for pp in stats["property_partitions"]:
        g.write(f' ;\n\tvoid:propertyPartition\t:void-p-{partition_id(pp["property"])}')


def _write_void_partitions(g, stats):
    """Write the nested void-generator partition tree as separate subject blocks.

    Partitions are deliberately not typed void:Dataset (the type is implied by
    the range of void:classPartition / void:propertyPartition). YummyData sums
    void:triples over every subject typed void:Dataset, so typed partitions
    inflated its triple count about sixfold.
    """
    for cp in stats["class_partitions"]:
        c = cp["class"]
        g.write(f'\n:void-cp-{partition_id(c)}\tvoid:class\t<{c}>')
        g.write(f' ;\n\tvoid:entities\t{cp["entities"]}')
        for pp in cp["properties"]:
            g.write(f' ;\n\tvoid:propertyPartition\t:void-pp-{partition_id(c, pp["property"])}')
        g.write(' .\n')

        for pp in cp["properties"]:
            p = pp["property"]
            g.write(f'\n:void-pp-{partition_id(c, p)}\tvoid:property\t<{p}>')
            g.write(f' ;\n\tvoid:triples\t{pp["triples"]}')
            for oc, _ in pp["object_classes"]:
                g.write(f' ;\n\tvoid:classPartition\t:void-ocp-{partition_id(c, p, oc)}')
            for dt, _ in pp["datatypes"]:
                g.write(f' ;\n\tvoid-ext:datatypePartition\t:void-dtp-{partition_id(c, p, "datatype", dt)}')
            g.write(' .\n')

            for oc, n in pp["object_classes"]:
                g.write(f'\n:void-ocp-{partition_id(c, p, oc)}\tvoid:class\t<{oc}>')
                g.write(f' ;\n\tvoid:triples\t{n} .\n')
            for dt, n in pp["datatypes"]:
                g.write(f'\n:void-dtp-{partition_id(c, p, "datatype", dt)}\tvoid-ext:datatype\t<{dt}>')
                g.write(f' ;\n\tvoid:triples\t{n} .\n')

    for pp in stats["property_partitions"]:
        p = pp["property"]
        g.write(f'\n:void-p-{partition_id(p)}\tvoid:property\t<{p}>')
        g.write(f' ;\n\tvoid:triples\t{pp["triples"]}')
        g.write(f' ;\n\tvoid:distinctSubjects\t{pp["distinct_subjects"]}')
        g.write(f' ;\n\tvoid:distinctObjects\t{pp["distinct_objects"]} .\n')


def _write_void_linksets(g, stats):
    """Write one void:Linkset per external target dataset and linking property.

    Typed void:Linkset only, not also void:Dataset, for the same reason as the
    partitions: their void:triples must stay out of YummyData's data_entry sum.
    """
    for ls in stats.get("linksets", []):
        t, p = ls["target"], ls["property"]
        g.write(f'\n:void-ls-{partition_id(t, p)}\ta\tvoid:Linkset')
        g.write(' ;\n\tvoid:subjectsTarget\t:AOPWikiRDF')
        g.write(f' ;\n\tvoid:objectsTarget\t<{t}>')
        g.write(f' ;\n\tvoid:linkPredicate\t<{p}>')
        g.write(f' ;\n\tvoid:triples\t{ls["triples"]} .\n')


def _service_description(sparql_endpoint, data_graph, void_graph, sd_graph, modified):
    """Build ServiceDescription.ttl, linking the data graph to its VoID dataset (issue #124)."""
    return f"""@prefix : <https://aopwiki.rdf.bigcat-bioinformatics.org/> .
@prefix sd: <http://www.w3.org/ns/sparql-service-description#> .
@prefix dcterms: <http://purl.org/dc/terms/> .
@prefix void: <http://rdfs.org/ns/void#> .
@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .

<{sparql_endpoint}>\ta\tsd:Service ;
\tsd:endpoint\t<{sparql_endpoint}> ;
\tsd:supportedLanguage\tsd:SPARQL11Query ;
\tsd:resultFormat\t<http://www.w3.org/ns/formats/SPARQL_Results_XML>, <http://www.w3.org/ns/formats/SPARQL_Results_JSON>, <http://www.w3.org/ns/formats/SPARQL_Results_CSV>, <http://www.w3.org/ns/formats/SPARQL_Results_TSV>, <http://www.w3.org/ns/formats/RDF_XML>, <http://www.w3.org/ns/formats/Turtle>, <http://www.w3.org/ns/formats/N-Triples>, <http://www.w3.org/ns/formats/RDF_JSON>, <http://www.w3.org/ns/formats/JSON-LD> ;
\tsd:feature\tsd:DereferencesURIs, sd:UnionDefaultGraph, sd:BasicFederatedQuery ;
\tsd:defaultDataset\t:ServiceDataset ;
\tdcterms:title\t"AOP-Wiki SPARQL Endpoint" ;
\tdcterms:description\t"SPARQL endpoint for querying Adverse Outcome Pathway data" .

:ServiceDataset\ta\tsd:Dataset ;
\tsd:defaultGraph\t<{data_graph}> ;
\tsd:namedGraph\t:DataNamedGraph ;
\tsd:namedGraph\t:VoidNamedGraph ;
\tsd:namedGraph\t:ServiceDescriptionNamedGraph ;
\tdcterms:title\t"AOP-Wiki RDF Dataset" ;
\tdcterms:description\t"Adverse Outcome Pathway data in RDF format" ;
\tdcterms:modified\t"{modified.isoformat()}"^^xsd:dateTime .

:DataNamedGraph\ta\tsd:NamedGraph ;
\tsd:name\t<{data_graph}> ;
\tsd:graph\t:AOPWikiRDF .

:VoidNamedGraph\ta\tsd:NamedGraph ;
\tsd:name\t<{void_graph}> .

:ServiceDescriptionNamedGraph\ta\tsd:NamedGraph ;
\tsd:name\t<{sd_graph}> .

:AOPWikiRDF\ta\tsd:Graph, void:Dataset .
"""
