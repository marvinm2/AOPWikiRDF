"""AOP Ontology terms in the main RDF file (``--aopo-terms``).

The converter writes AOPO's own names in ``http://aopkb.org/aop_ontology#`` and
declares each of them equivalent to its OBO PURL; categorical values become the
AOPO value individuals instead of strings. Everything is driven by
``vocab/aopo-terms.tsv``, so these tests exercise the registry as well as the
writer: a term that moves in the TSV moves here too.
"""
import os
import tempfile

from rdflib import Graph, Literal, Namespace, URIRef
from rdflib.namespace import DCTERMS, OWL, RDF, RDFS

from aopwiki_rdf.config import PipelineConfig
from aopwiki_rdf.parser.xml_parser import _plain_text
from aopwiki_rdf.rdf import aopo
from aopwiki_rdf.rdf.writer import write_aop_rdf
from run_conversion import build_config

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
AOPO = Namespace('http://aopkb.org/aop_ontology#')
AOPOTERM = Namespace('http://purl.obolibrary.org/obo/AOPO_')


class _Values:
    """Value individuals by their readable registry name: ``AOPOV.high``."""

    def __init__(self):
        self._iris = {r['local_name']: URIRef(r['emitted_iri'])
                      for r in aopo.AopoRegistry().terms.values() if r['kind'] == 'individual'}

    def __getattr__(self, name):
        return self._iris[name]


AOPOV = _Values()
NCI = Namespace('http://ncicb.nci.nih.gov/xml/owl/EVS/Thesaurus.owl#')
PATO = Namespace('http://purl.obolibrary.org/obo/PATO_')
NCBITAXON = Namespace('http://purl.bioontology.org/ontology/NCBITAXON/')
SKOS = Namespace('http://www.w3.org/2004/02/skos/core#')
EDAM = Namespace('http://edamontology.org/')
MMO = Namespace('http://purl.obolibrary.org/obo/MMO_')
AOP1 = URIRef('https://identifiers.org/aop/1')
KE1 = URIRef('https://identifiers.org/aop.events/1')
NODE1 = URIRef('https://identifiers.org/aop/1#ker_10')
BIOEVENT = URIRef('https://identifiers.org/aop.events/1#bioevent_0')
CL = '<http://purl.obolibrary.org/obo/CL_0000182>'
UBERON = '<http://purl.obolibrary.org/obo/UBERON_0002107>'
GO = '<http://purl.obolibrary.org/obo/GO_0006915>'


def _entities():
    return {
        'aopdict': {
            '1': {
                'dc:identifier': 'aop:1', 'rdfs:label': '"AOP 1"',
                'foaf:page': '<https://identifiers.org/aop/1>', 'dc:title': '"AOP 1"',
                'dcterms:alternative': 'AOP 1', 'dc:source': 'AOP-Wiki',
                'dcterms:created': '2020-01-01T00:00:00',
                'dcterms:modified': '2020-01-01T00:00:00',
                'oecd-status': '"Under Development"',
                'saaop-status': '"Included in OECD Work Plan"',
                '_wiki_license': 'Open for adoption',
                'aopo:has_evidence': '"""Moderate overall, see the KER table."""',
                'aopo:AopContext': '"""Mammals, adult."""',
                'edam:operation_3799': '"""Dose-response modelled for the MIE."""',
                # one stage, its plural duplicate, and one of the values left out
                'aopo:LifeStageContext': [['High', 'Adult'], ['Low', 'Adults'],
                                          ['High', 'During brain development']],
                'pato:0000047': [['High', 'Female'], ['Low', 'Male']],
                # [taxonomy-id, evidence, dc:identifier, dc:source, dc:title]:
                # one taxon resolves to an NCBITaxon IRI, one is a bare name.
                'ncbitaxon:131567': [
                    ['9606', 'High', '<http://purl.obolibrary.org/obo/NCBITaxon_9606>',
                     'NCBI', 'Homo sapiens'],
                    ['WCS_1', 'Low', '"Daphnia magna"', 'AOP-Wiki', 'Daphnia magna'],
                ],
                'nci:C54571': {'s1': {'dc:identifier': 'aop.stressor:7',
                                      'aopo:has_evidence': 'Moderate'}},
                'aopo:has_key_event': {'1': {'dc:identifier': 'aop.events:1'}},
                'aopo:has_key_event_relationship': {
                    '10': {'dc:identifier': 'aop.relationships:10',
                           'aopo:has_evidence': 'High',
                           'quantitative-understanding-value': 'High',
                           'adjacency': 'adjacent'},
                },
            },
        },
        'kedict': {
            '1': {
                'dc:identifier': 'aop.events:1', 'rdfs:label': '"KE 1"',
                'foaf:page': '<https://identifiers.org/aop.events/1>', 'dc:title': '"KE 1"',
                'dcterms:alternative': 'KE 1', 'dc:source': 'AOP-Wiki',
                'nci:C25664': '"""Cellular"""',
                'pato:0000047': [['High', 'Unspecific']],
                'aopo:CellTypeContext': {'dc:identifier': [CL], 'dc:source': '"CL"',
                                         'dc:title': '"hepatocyte"'},
                'aopo:OrganContext': {'dc:identifier': [UBERON], 'dc:source': '"UBERON"',
                                      'dc:title': '"liver"'},
                'biological-events': [{'process': GO, 'object': '"an unmapped object"',
                                       'action': '"increased"'}],
            },
        },
        'kerdict': {}, 'strdict': {}, 'taxdict': {}, 'chedict': {},
        'bioprodict': {}, 'bioactdict': {}, 'bioobjdict': {}, 'prodict': {},
        'hgnclist': [], 'ncbigenelist': [], 'uniprotlist': [],
        'listofcas': [], 'listofinchikey': [], 'listofcomptox': [],
        'listofchebi': [], 'listofchemspider': [], 'listofwikidata': [],
        'listofchembl': [], 'listofpubchem': [], 'listofdrugbank': [],
        'listofkegg': [], 'listoflipidmaps': [], 'listofhmdb': [],
    }


def _graph(entities=None, **flags):
    out = os.path.join(tempfile.mkdtemp(), 'AOPWikiRDF.ttl')
    write_aop_rdf(out, entities or _entities(), os.path.join(ROOT, 'prefixes.csv'),
                  config=PipelineConfig(**flags))
    g = Graph()
    g.parse(out, format='turtle')
    return g, open(out, encoding='utf-8').read()


def _node(entity, name):
    return URIRef(f'{entity}#{name}')


# --- the registry ------------------------------------------------------------

def test_registry_scopes_a_value_lookup_by_its_predicate():
    """'High' means two different individuals; the predicate picks which."""
    reg = aopo.AopoRegistry()
    assert reg.value_for(aopo.HAS_EVIDENCE, 'High') == 'AOPO:0300012'
    assert reg.value_for(aopo.HAS_QUANTITATIVE_UNDERSTANDING_LEVEL, 'High') == 'AOPO:0300026'


def test_registry_records_an_unmapped_literal_instead_of_writing_it():
    reg = aopo.AopoRegistry()
    assert reg.value_for(aopo.HAS_OECD_STATUS, 'Included in OECD Work Plan') is None
    assert reg.skipped[(aopo.OECD_STATUS, 'Included in OECD Work Plan')] == 1


def test_registry_holds_no_term_back_now_the_ranges_are_populated():
    """has_action and applies_to_life_stage were held until 2026-12-08."""
    reg = aopo.AopoRegistry()
    block = reg.equivalence_block()
    assert 'aopo:has_oecd_status' in block
    assert 'aopo:has_action' in block
    assert 'aopo:applies_to_life_stage' in block
    assert [i for i, r in reg.terms.items() if r['status'] == 'held'] == []


def test_registry_absorbs_the_aop_wiki_spelling_duplicates():
    """One stage written two ways is one individual, not two."""
    reg = aopo.AopoRegistry()
    assert (reg.value_for(aopo.APPLIES_TO_LIFE_STAGE, 'Fetal')
            == reg.value_for(aopo.APPLIES_TO_LIFE_STAGE, 'Foetal') == 'AOPO:0300054')
    assert (reg.value_for(aopo.APPLIES_TO_LIFE_STAGE, 'Adult')
            == reg.value_for(aopo.APPLIES_TO_LIFE_STAGE, 'Adults') == 'AOPO:0300050')


# --- flag off ----------------------------------------------------------------

def test_flag_off_writes_nothing_new():
    g, text = _graph(ker_assessments=True)
    for absent in ('AOPO:', 'has_oecd_status', 'has_wiki_license',
                   'applies_to_sex', 'weight_of_evidence_summary', 'KeyEventComponent'):
        assert absent not in text, absent
    # the borrowed IRIs and the free text are what the file carries on its own
    assert (AOP1, NCI['C25688'], Literal('Under Development')) in g
    assert set(g.objects(AOP1, AOPO.has_evidence)) == {
        Literal('Moderate overall, see the KER table.')}


# --- flag on: additive beside the borrowed and camelCase names ---------------

def test_borrowed_iris_and_camelcase_names_are_kept():
    g, _ = _graph(aopo_terms=True)
    assert (AOP1, NCI['C25688'], Literal('Under Development')) in g
    assert (AOP1, PATO['0000047'], Literal('Female')) in g
    assert (KE1, NCI['C25664'], Literal('Cellular')) in g
    assert (KE1, AOPO.CellTypeContext, URIRef(CL[1:-1])) in g
    assert (BIOEVENT, RDF.type, AOPO.BiologicalEvent) in g
    assert (BIOEVENT, AOPO.hasProcess, URIRef(GO[1:-1])) in g


def test_categorical_values_become_value_individuals():
    g, _ = _graph(aopo_terms=True)
    assert (AOP1, AOPO.has_oecd_status, AOPOV.under_development) in g
    assert (AOP1, AOPO.has_wiki_license, AOPOV.open_for_adoption) in g
    assert (KE1, AOPO.has_biological_organization_level, AOPOV.cellular) in g
    assert (_node(KE1, 'sex_unspecific'), AOPO.applies_to_sex, AOPOV.unspecific) in g


def test_value_individuals_are_declared_with_their_class_and_aop_wiki_wording():
    g, _ = _graph(aopo_terms=True)
    assert (AOPOV.under_development, RDF.type, AOPOTERM['0000239']) in g
    assert (AOPOV.under_development, RDFS.label, Literal('under development')) in g
    assert AOPOV.under_development == AOPOTERM['0300033']
    assert (AOPOV.under_development, SKOS.altLabel, Literal('Under Development')) in g
    assert (AOPOV.high, SKOS.altLabel, Literal('High')) in g
    assert set(g.objects(AOPOV.fetal, SKOS.altLabel)) == {Literal('Fetal'), Literal('Foetal')}


def test_every_emitted_term_is_equivalent_to_its_obo_purl():
    g, _ = _graph(aopo_terms=True)
    assert (AOPO.has_oecd_status, OWL.equivalentProperty, AOPOTERM['0100058']) in g
    assert (AOPO.KeyEvent, OWL.equivalentClass, AOPOTERM['0000105']) in g
    assert (AOPO.has_action, OWL.equivalentProperty, AOPOTERM['0100064']) in g
    # a term the converter does not write gets no equivalence line
    assert (AOPO.has_synonym, OWL.equivalentProperty, AOPOTERM['0200001']) not in g


def test_emitted_terms_are_typed_and_defined_from_the_ontology():
    g, _ = _graph(aopo_terms=True)
    definition = URIRef('http://purl.obolibrary.org/obo/IAO_0000115')
    assert (AOPO.has_adjacency, RDF.type, OWL.ObjectProperty) in g
    assert (AOPO.weight_of_evidence_summary, RDF.type, OWL.DatatypeProperty) in g
    assert (AOPO.KeyEvent, RDF.type, OWL.Class) in g
    assert g.value(AOPO.has_adjacency, definition) is not None
    # the definition is copied from aopo.owl, not written here
    reg = aopo.AopoRegistry()
    assert str(g.value(AOPO.has_adjacency, definition)) == reg.terms['AOPO:0100070']['definition']
    # object properties that still carry literals are not typed
    assert (AOPO.has_evidence, RDF.type, OWL.ObjectProperty) not in g
    assert (AOPO.has_chemical_entity, RDF.type, OWL.ObjectProperty) not in g
    # no definition in the ontology: the line is left out, not written empty
    assert reg.terms['AOPO:0100075']['definition'] == ''
    assert g.value(AOPO.applies_to_taxon, definition) is None


def test_an_unmapped_status_is_left_on_the_borrowed_iri_alone():
    """The SAAOP status shares nci:C25688 but is not an OECD status."""
    g, _ = _graph(aopo_terms=True)
    assert (AOP1, NCI['C25688'], Literal('Included in OECD Work Plan')) in g
    assert set(g.objects(AOP1, AOPO.has_oecd_status)) == {AOPOV.under_development}


# --- flag on: the mis-ranged uses the registry exists to prevent -------------

def test_ker_assessments_carry_one_value_per_call():
    """The individual replaces the string: both would give 2 x 2 x 2 rows per node."""
    g, _ = _graph(aopo_terms=True, ker_assessments=True)
    assert set(g.objects(NODE1, AOPO.has_evidence)) == {AOPOV.high}
    assert set(g.objects(NODE1, AOPO.has_quantitative_understanding_level)) == {AOPOV.qu_high}
    assert set(g.objects(NODE1, AOPO.has_adjacency)) == {AOPOV.adjacent}
    # the categorical fields on their borrowed IRIs are untouched either way
    assert (AOP1, NCI['C25688'], Literal('Under Development')) in g
    assert (KE1, NCI['C25664'], Literal('Cellular')) in g


def test_a_ker_call_without_an_individual_keeps_its_string():
    from aopwiki_rdf.rdf.writer import _ker_assessment_block
    entry = {'dc:identifier': 'aop.relationships:1', 'aopo:has_evidence': 'Very High'}
    block = _ker_assessment_block('aop:1', entry, aopo.AopoRegistry())
    assert 'aopo:has_evidence\t"Very High"' in block


def test_the_aop_evidence_summary_gets_its_own_term_and_keeps_the_old_one():
    g, _ = _graph(aopo_terms=True, ker_assessments=True)
    summary = Literal('Moderate overall, see the KER table.')
    assert (AOP1, AOPO.weight_of_evidence_summary, summary) in g
    assert (AOP1, AOPO.has_evidence, summary) in g


def test_a_name_where_an_iri_belongs_stays_on_the_legacy_predicate():
    """Some taxon and component values are names; an object property cannot take them."""
    g, _ = _graph(aopo_terms=True)
    assert set(g.objects(None, AOPO.applies_to_taxon)) == {
        URIRef('http://purl.obolibrary.org/obo/NCBITaxon_9606')}
    assert (AOP1, NCBITAXON['131567'], Literal('Daphnia magna')) in g
    assert set(g.objects(BIOEVENT, AOPO.has_object)) == set()
    assert (BIOEVENT, AOPO.hasObject, Literal('an unmapped object')) in g


def test_the_eleven_biological_actions_are_individuals_with_pato_xrefs():
    g, _ = _graph(aopo_terms=True)
    assert (BIOEVENT, AOPO.has_action, AOPOV.increased) in g
    assert (BIOEVENT, AOPO.hasAction, Literal('increased')) in g
    # PATO:0102003 carries the uPheno note that it is for pre-coordination only,
    # so 'increased' is a relatedMatch; 'abnormal' is a closeMatch.
    assert (AOPOV.increased, SKOS.relatedMatch, PATO['0102003']) in g
    assert (AOPOV.abnormal, SKOS.closeMatch, PATO['0000460']) in g
    # no PATO term denotes a change rather than the attribute that changed
    assert set(g.objects(AOPOV.morphological_change, SKOS.closeMatch)) == set()


def test_life_stages_cover_the_clean_values_and_report_the_rest():
    g, _ = _graph(aopo_terms=True)
    # "Adult" and "Adults" are one individual; the prose value gets none
    assert set(g.objects(None, AOPO.applies_to_life_stage)) == {AOPOV.adult}
    assert set(g.objects(AOP1, AOPO.LifeStageContext)) == {
        Literal('Adult'), Literal('Adults'), Literal('During brain development')}


# --- flag on: fields that had no predicate ------------------------------------

def _with_texts():
    entities = _entities()
    entities['aopdict']['1'].update({
        '_references': 'Smith "J" 2020 (https://doi.org/10.1/x)', '_oecd_project': '1.23',
        '_point_of_contact': 'A. Person', '_coaches': ['B. Person', 'C. Person'],
        '_handbook_version': '2.6', '_development_strategy': 'Literature search.',
        '_known_modulating_factors': 'Diet.'})
    entities['kedict']['1'].update({'_references': 'Jones 2019', '_created': '2016-11-29T18:41:23',
                                    '_modified': '2017-09-16T10:14:15'})
    return entities


def test_unwritten_fields_are_written_with_the_flag():
    g, _ = _graph(_with_texts(), aopo_terms=True)
    assert (AOP1, AOPO.references, Literal('Smith "J" 2020 (https://doi.org/10.1/x)')) in g
    assert (AOP1, AOPO.oecd_project, Literal('1.23')) in g
    assert (AOP1, AOPO.point_of_contact, Literal('A. Person')) in g
    assert set(g.objects(AOP1, AOPO.coach)) == {Literal('B. Person'), Literal('C. Person')}
    assert (AOP1, AOPO.handbook_version, Literal('2.6')) in g
    assert (AOP1, AOPO.development_strategy, Literal('Literature search.')) in g
    # the predicate the KERs already use for this field
    assert (AOP1, NCI['C68821'], Literal('Diet.')) in g
    assert (KE1, AOPO.references, Literal('Jones 2019')) in g
    assert (KE1, DCTERMS.created, Literal('2016-11-29T18:41:23')) in g
    assert (KE1, DCTERMS.modified, Literal('2017-09-16T10:14:15')) in g


def test_unwritten_fields_stay_out_without_the_flag():
    _, with_texts = _graph(_with_texts())
    _, without = _graph()
    assert with_texts == without


def test_reference_links_survive_the_tag_stripping():
    text = ('<p>Smith 2020 <a class="x" href="https://doi.org/10.1/a?b&amp;c">doi</a>, '
            '<a href="https://e.org/1">https://e.org/1</a>, <a href="#top">up</a></p>')
    assert _plain_text(text, keep_links=True) == (
        'Smith 2020 doi (https://doi.org/10.1/a?b&amp;c), https://e.org/1, up')
    assert _plain_text(text) == 'Smith 2020 doi, https://e.org/1, up'
    assert _plain_text('<ul><li></li></ul>') is None


# --- flag on: rated applicability and stressors -------------------------------

def _ratings(g):
    return {str(node).split('#')[1]: set(g.objects(node, AOPO.has_evidence))
            for node in g.objects(AOP1, AOPO.has_applicability)}


def test_each_applicability_rating_gets_its_own_statement():
    g, _ = _graph(aopo_terms=True)
    assert _ratings(g) == {
        'sex_female': {AOPOV.high}, 'sex_male': {AOPOV.low},
        'life-stage_adult': {AOPOV.high}, 'life-stage_adults': {AOPOV.low},
        'life-stage_during-brain-development': {AOPOV.high},
        'taxon_9606': {AOPOV.high}, 'taxon_daphnia-magna': {AOPOV.low},
    }
    female = _node(AOP1, 'sex_female')
    assert (female, RDF.type, AOPO.ApplicabilityStatement) in g
    assert (female, AOPO.applies_to_sex, AOPOV.female) in g


def test_applies_to_is_written_on_the_statement_only():
    """AOPO's domain for applies_to_* is the statement, not the AOP, KE or KER."""
    g, _ = _graph(aopo_terms=True)
    for predicate in (AOPO.applies_to_sex, AOPO.applies_to_life_stage, AOPO.applies_to_taxon):
        subjects = set(g.subjects(predicate, None))
        assert subjects
        assert all((s, RDF.type, AOPO.ApplicabilityStatement) in g for s in subjects)


def test_a_rating_keeps_its_value_when_aopo_has_no_object_for_it():
    g, _ = _graph(aopo_terms=True)
    for name, value in (('life-stage_during-brain-development', 'During brain development'),
                        ('taxon_daphnia-magna', 'Daphnia magna')):
        node = _node(AOP1, name)
        assert (node, RDFS.label, Literal(value)) in g
        assert (node, AOPO.applies_to_life_stage, None) not in g
        assert (node, AOPO.applies_to_taxon, None) not in g


def test_two_terms_for_one_taxon_keep_both_ratings():
    """After normalisation "human" and "Homo sapiens" share an IRI but not a rating."""
    entities = _entities()
    entities['aopdict']['1']['ncbitaxon:131567'] = [
        ['t1', 'High', 'ncbitaxon:9606', 'NCBI', 'Homo sapiens'],
        ['t2', 'Low', 'ncbitaxon:9606', 'WCS', 'human'],
    ]
    g, _ = _graph(entities, aopo_terms=True)
    for name, label, level in (('taxon_9606', 'Homo sapiens', AOPOV.high),
                               ('taxon_9606_2', 'human', AOPOV.low)):
        node = _node(AOP1, name)
        assert (node, RDFS.label, Literal(label)) in g
        assert (node, AOPO.applies_to_taxon, NCBITAXON['9606']) in g
        assert set(g.objects(node, AOPO.has_evidence)) == {level}


def test_an_unknown_rating_is_kept_as_a_string():
    entities = _entities()
    entities['aopdict']['1']['pato:0000047'] = [['Very "High"', 'Female']]
    g, _ = _graph(entities, aopo_terms=True)
    assert set(g.objects(_node(AOP1, 'sex_female'), AOPO.has_evidence)) == {Literal('Very "High"')}


def test_a_stressor_rating_goes_on_a_stressor_association():
    g, _ = _graph(aopo_terms=True)
    node = _node(AOP1, 'stressor_7')
    stressor = URIRef('https://identifiers.org/aop.stressor/7')
    assert (AOP1, AOPO.has_stressor_association, node) in g
    assert (node, RDF.type, AOPO.StressorAssociation) in g
    assert (node, AOPO.associates_stressor, stressor) in g
    assert (node, AOPO.has_evidence, AOPOV.moderate) in g
    assert (AOP1, NCI['C54571'], stressor) in g


def test_the_overloaded_edam_predicate_is_split_by_subject():
    """edam:operation_3799 carries two different fields; a mapping cannot say which."""
    g, _ = _graph(aopo_terms=True)
    text = Literal('Dose-response modelled for the MIE.')
    assert (AOP1, AOPO.quantitative_considerations, text) in g
    assert (AOP1, EDAM['operation_3799'], text) in g
    assert set(g.subjects(SKOS.closeMatch, AOPOTERM['0200034'])) == set()


def test_free_text_fields_are_mapped_once_not_duplicated():
    g, text = _graph(aopo_terms=True)
    # the borrowed IRI is the subject of a graded SKOS mapping, and no literal moves
    assert (MMO['0000000'], SKOS.closeMatch, AOPOTERM['0200017']) in g
    assert (NCI['C68821'], SKOS.relatedMatch, AOPOTERM['0200024']) in g
    # owl:equivalentProperty is never asserted for them: they are classes
    assert (MMO['0000000'], OWL.equivalentProperty, AOPOTERM['0200017']) not in g


# --- the rest ----------------------------------------------------------------

def test_biological_events_get_the_aopo_class_as_a_second_type():
    g, _ = _graph(aopo_terms=True)
    assert set(g.objects(BIOEVENT, RDF.type)) == {AOPO.BiologicalEvent, AOPO.KeyEventComponent}
    assert (KE1, AOPO.has_biological_event, BIOEVENT) in g
    assert (KE1, AOPO.hasBiologicalEvent, BIOEVENT) in g


def test_free_text_applicability_keeps_its_literal():
    g, _ = _graph(aopo_terms=True)
    assert (AOP1, AOPO.applicability_description, Literal('Mammals, adult.')) in g
    assert (AOP1, AOPO.AopContext, Literal('Mammals, adult.')) in g


def test_cli_flag():
    assert build_config(['--aopo-terms']).aopo_terms is True
    assert build_config([]).aopo_terms is False
