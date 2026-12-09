"""--obo-iris: the main file on AOPO OBO PURLs, with no aopo: IRI left (T18)."""

import pytest
from rdflib import Graph, Literal, Namespace, URIRef
from rdflib.namespace import OWL, RDF, RDFS

from aopwiki_rdf.rdf import aopo, obo_iris
from run_conversion import build_config

from tests.unit.test_aopo_terms import AOP1, BIOEVENT, KE1, _graph

OLD = Namespace('http://aopkb.org/aop_ontology#')
AOPO = Namespace('http://purl.obolibrary.org/obo/AOPO_')
DEFINITION = URIRef('http://purl.obolibrary.org/obo/IAO_0000115')


@pytest.fixture(scope='module')
def rewritten():
    g, _ = _graph(aopo_terms=True)
    return obo_iris.rewrite_graph(g, aopo.AopoRegistry())


def test_no_old_iri_is_left(rewritten):
    g, _ = rewritten
    for triple in g:
        for term in triple:
            assert not (isinstance(term, URIRef) and str(term).startswith(str(OLD))), triple


def test_readable_names_become_their_purls(rewritten):
    g, _ = rewritten
    assert (AOP1, AOPO['0100031'], KE1) in g          # has_key_event
    assert (AOP1, RDF.type, AOPO['0000062']) in g     # AdverseOutcomePathway


def test_camelcase_twins_collapse_into_one_triple(rewritten):
    g, _ = rewritten
    assert (KE1, AOPO['0100061'], BIOEVENT) in g      # hasBiologicalEvent + has_biological_event
    assert set(g.objects(BIOEVENT, RDF.type)) == {AOPO['0000106']}


def test_legacy_free_text_lands_on_its_data_property(rewritten):
    g, _ = rewritten
    assert (AOP1, AOPO['0200035'], Literal('Mammals, adult.')) in g          # AopContext
    assert (AOP1, AOPO['0200048'], Literal('During brain development')) in g  # LifeStageContext


def test_object_properties_carry_no_literal(rewritten):
    g, report = rewritten
    has_evidence = AOPO['0100027']
    assert not [o for o in g.objects(AOP1, has_evidence) if isinstance(o, Literal)]
    # the summary is kept on weight_of_evidence_summary, so nothing is lost
    assert (AOP1, AOPO['0200033'], Literal('Moderate overall, see the KER table.')) in g
    assert not any(k.startswith(str(has_evidence)) for k in report['lost_literals'])


def test_terms_are_declared_from_the_registry(rewritten):
    g, _ = rewritten
    reg = aopo.AopoRegistry()
    assert (AOPO['0100031'], RDF.type, OWL.ObjectProperty) in g
    assert (AOPO['0200035'], RDF.type, OWL.DatatypeProperty) in g
    assert (AOPO['0000062'], RDF.type, OWL.Class) in g
    assert str(g.value(AOPO['0100031'], RDFS.label)) == 'has key event'
    assert str(g.value(AOPO['0100031'], DEFINITION)) == reg.terms['AOPO:0100031']['definition']
    assert not list(g.objects(None, OWL.equivalentProperty))


def test_an_obo_curie_string_becomes_an_iri():
    g = Graph()
    ke = URIRef('https://identifiers.org/aop.events/9')
    g.add((ke, OLD.CellTypeContext, Literal('UBERON:0001255')))
    g.add((ke, OLD.hasObject, Literal('N/A')))
    out, report = obo_iris.rewrite_graph(g, aopo.AopoRegistry())
    assert (ke, AOPO['0100066'], URIRef('http://purl.obolibrary.org/obo/UBERON_0001255')) in out
    assert report['lost_literals'] == {f"{AOPO['0100063']} 'N/A'": 1}


def test_a_name_with_no_aopo_term_stops_the_run():
    g = Graph()
    g.add((URIRef('https://identifiers.org/aop/1'), OLD.not_a_term, Literal('x')))
    with pytest.raises(obo_iris.UnmappedLegacyIRI):
        obo_iris.rewrite_graph(g, aopo.AopoRegistry())


def test_cli_flag_needs_aopo_terms():
    assert build_config(['--aopo-terms', '--obo-iris']).obo_iris is True
    assert build_config([]).obo_iris is False
    with pytest.raises(SystemExit):
        build_config(['--obo-iris'])


def test_module_cli_rewrites_a_file_in_place(tmp_path):
    path = tmp_path / 'AOPWikiRDF.ttl'
    aop = URIRef('https://identifiers.org/aop/1')
    g = Graph()
    g.add((aop, RDF.type, OLD.AdverseOutcomePathway))
    g.add((aop, OLD.has_key_event, URIRef('https://identifiers.org/aop.events/2')))
    g.serialize(path, format='turtle')
    assert obo_iris.main([str(path)]) == 0
    out = Graph().parse(path, format='turtle')
    assert (aop, RDF.type, AOPO['0000062']) in out
    assert (aop, AOPO['0100031'], URIRef('https://identifiers.org/aop.events/2')) in out
