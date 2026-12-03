"""Per-AOP KER assessments (#152).

AOP-Wiki rates a KER's weight of evidence, quantitative understanding and
adjacency per AOP. With ``ker_assessments`` each AOP-KER pair gets its own
node, so a KER rated High in one AOP and Low in another keeps both calls.
"""
import os
import tempfile

from rdflib import Graph, Literal, Namespace, URIRef
from rdflib.namespace import RDF, RDFS, DCTERMS

from aopwiki_rdf.config import PipelineConfig
from aopwiki_rdf.rdf.writer import ker_assessment_iri, write_aop_rdf
from run_conversion import build_config

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
AOPO = Namespace('http://aopkb.org/aop_ontology#')
AOP1 = URIRef('https://identifiers.org/aop/1')
AOP2 = URIRef('https://identifiers.org/aop/2')
KER10 = URIRef('https://identifiers.org/aop.relationships/10')
NODE1 = URIRef('https://identifiers.org/aop/1#ker_10')
NODE2 = URIRef('https://identifiers.org/aop/2#ker_10')


def _aop(n, evidence, qu, adjacency):
    return {
        'dc:identifier': f'aop:{n}', 'rdfs:label': f'"AOP {n}"',
        'foaf:page': f'<https://identifiers.org/aop/{n}>', 'dc:title': f'"AOP {n}"',
        'dcterms:alternative': f'AOP {n}', 'dc:source': 'AOP-Wiki',
        'dcterms:created': '2020-01-01T00:00:00', 'dcterms:modified': '2020-01-01T00:00:00',
        'aopo:has_key_event': {},
        'aopo:has_key_event_relationship': {
            '10': {'dc:identifier': 'aop.relationships:10', 'aopo:has_evidence': evidence,
                   'quantitative-understanding-value': qu, 'adjacency': adjacency},
        },
    }


def _entities():
    entities = {
        'kedict': {}, 'kerdict': {}, 'strdict': {}, 'taxdict': {},
        'bioprodict': {}, 'bioactdict': {}, 'bioobjdict': {}, 'prodict': {}, 'chedict': {},
        'hgnclist': [], 'ncbigenelist': [], 'uniprotlist': [],
        'listofcas': [], 'listofinchikey': [], 'listofcomptox': [],
        'listofchebi': [], 'listofchemspider': [], 'listofwikidata': [],
        'listofchembl': [], 'listofpubchem': [], 'listofdrugbank': [],
        'listofkegg': [], 'listoflipidmaps': [], 'listofhmdb': [],
    }
    # The same KER, rated differently in two AOPs; AOP 2 has no QU call.
    entities['aopdict'] = {
        '1': _aop(1, 'High', 'Moderate', 'adjacent'),
        '2': _aop(2, 'Low', None, 'non-adjacent'),
    }
    return entities


def _graph(**flags):
    out = os.path.join(tempfile.mkdtemp(), 'AOPWikiRDF.ttl')
    write_aop_rdf(out, _entities(), os.path.join(ROOT, 'prefixes.csv'), config=PipelineConfig(**flags))
    g = Graph()
    g.parse(out, format='turtle')
    return g, open(out, encoding='utf-8').read()


def test_iri_is_a_hash_iri_on_the_aop():
    assert ker_assessment_iri('aop:241', 'aop.relationships:1629') == '<https://identifiers.org/aop/241#ker_1629>'


def test_flag_off_writes_nothing_new():
    g, text = _graph()
    assert 'KeyEventRelationshipAssessment' not in text
    assert 'has_key_event_relationship_assessment' not in text
    assert '#ker_' not in text
    # the existing AOP -> KER link is still there
    assert (AOP1, AOPO.has_key_event_relationship, KER10) in g


def test_one_node_per_aop_ker_pair_keeps_both_calls():
    g, _ = _graph(ker_assessments=True)
    assert set(g.subjects(RDF.type, AOPO.KeyEventRelationshipAssessment)) == {NODE1, NODE2}
    assert (AOP1, AOPO.has_key_event_relationship_assessment, NODE1) in g
    assert (AOP2, AOPO.has_key_event_relationship_assessment, NODE2) in g
    for node, aop in ((NODE1, AOP1), (NODE2, AOP2)):
        assert (node, AOPO.assesses_key_event_relationship, KER10) in g
        assert (node, DCTERMS.isPartOf, aop) in g
    assert set(g.objects(NODE1, AOPO.has_evidence)) == {Literal('High')}
    assert set(g.objects(NODE2, AOPO.has_evidence)) == {Literal('Low')}
    assert set(g.objects(NODE1, AOPO.has_quantitative_understanding_level)) == {Literal('Moderate')}
    assert set(g.objects(NODE1, AOPO.has_adjacency)) == {Literal('adjacent')}
    assert set(g.objects(NODE2, AOPO.has_adjacency)) == {Literal('non-adjacent')}
    # a missing call is left out, not written as an empty string
    assert set(g.objects(NODE2, AOPO.has_quantitative_understanding_level)) == set()
    # the existing AOP -> KER link is kept
    assert (AOP1, AOPO.has_key_event_relationship, KER10) in g


def test_terms_get_labels_with_iri_labels_on():
    g, _ = _graph(ker_assessments=True, enable_iri_labels=True)
    assert (AOPO.KeyEventRelationshipAssessment, RDFS.label, Literal('key event relationship assessment')) in g
    assert (AOPO.has_adjacency, RDFS.label, Literal('has adjacency')) in g


def test_cli_flag():
    assert build_config(['--ker-assessments']).ker_assessments is True
    assert build_config([]).ker_assessments is False
