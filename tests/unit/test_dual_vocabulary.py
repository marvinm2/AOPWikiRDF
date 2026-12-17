"""--vocabulary both: the AOPO assertion beside the legacy one (T18, amended)."""

import pytest
from rdflib import BNode, Graph, Literal, Namespace, URIRef
from rdflib.namespace import OWL, RDF, RDFS, SH, XSD

from aopwiki_rdf.rdf import aopo, obo_iris
from run_conversion import build_config

from tests.unit.test_aopo_terms import AOP1, BIOEVENT, KE1, _graph

OLD = Namespace('http://aopkb.org/aop_ontology#')
AOPO = Namespace('http://purl.obolibrary.org/obo/AOPO_')
DEFINITION = URIRef('http://purl.obolibrary.org/obo/IAO_0000115')


@pytest.fixture(scope='module')
def source():
    g, _ = _graph(aopo_terms=True)
    return g


@pytest.fixture(scope='module')
def mirrored(source):
    return obo_iris.mirror_graph(source, aopo.AopoRegistry())


def test_nothing_the_file_said_is_taken_away(source, mirrored):
    """The point of the window: a consumer on the aopo: names keeps working."""
    g, _ = mirrored
    missing = [t for t in source if t not in g]
    assert missing == []


def test_the_aopo_assertion_is_written_beside_the_legacy_one(mirrored):
    g, _ = mirrored
    assert (AOP1, OLD.has_key_event, KE1) in g
    assert (AOP1, AOPO['0100031'], KE1) in g
    assert (AOP1, RDF.type, OLD.AdverseOutcomePathway) in g
    assert (AOP1, RDF.type, AOPO['0000062']) in g


def test_a_literal_on_an_object_property_stays_on_the_legacy_predicate(mirrored):
    """No AOPO object property may carry a literal, so only the mirror is skipped."""
    g, report = mirrored
    summary = Literal('Moderate overall, see the KER table.')
    assert (AOP1, OLD.has_evidence, summary) in g
    assert not [o for o in g.objects(AOP1, AOPO['0100027']) if isinstance(o, Literal)]
    assert report['literals_kept_on_legacy'][str(AOPO['0100027'])] == 1


def test_the_camelcase_twins_mirror_onto_one_triple(mirrored):
    g, report = mirrored
    assert (KE1, OLD.hasBiologicalEvent, BIOEVENT) in g
    assert (KE1, OLD.has_biological_event, BIOEVENT) in g
    assert list(g.objects(KE1, AOPO['0100061'])) == [BIOEVENT]
    assert report['collapsed_twins'] >= 1


def test_the_legacy_declarations_and_their_equivalences_stay(mirrored):
    g, _ = mirrored
    assert (OLD.has_key_event, OWL.equivalentProperty, AOPO['0100031']) in g
    assert (OLD.AdverseOutcomePathway, OWL.equivalentClass, AOPO['0000062']) in g


def test_every_aopo_term_the_mirror_introduces_is_declared(mirrored):
    g, report = mirrored
    reg = aopo.AopoRegistry()
    assert (AOPO['0100031'], RDF.type, OWL.ObjectProperty) in g
    assert (AOPO['0000062'], RDF.type, OWL.Class) in g
    assert str(g.value(AOPO['0100031'], RDFS.label)) == 'has key event'
    assert str(g.value(AOPO['0100031'], DEFINITION)) == reg.terms['AOPO:0100031']['definition']
    assert report['declared_terms'] > 0


def test_the_aopo_prefix_is_declared_beside_the_legacy_one():
    g = Graph()
    declaration = BNode()
    g.add((BNode(), SH.declare, declaration))
    g.add((declaration, SH.prefix, Literal('aopo')))
    g.add((declaration, SH.namespace, Literal(str(OLD), datatype=XSD.anyURI)))
    out, report = obo_iris.mirror_graph(g, aopo.AopoRegistry())
    declared = {str(out.value(d, SH.prefix)): str(out.value(d, SH.namespace))
                for d in out.objects(None, SH.declare)}
    assert declared == {'aopo': str(OLD), 'AOPO': str(AOPO)}
    assert report['prefix_declarations'] == 1


def test_an_obo_curie_string_is_mirrored_as_an_iri():
    g = Graph()
    ke = URIRef('https://identifiers.org/aop.events/9')
    g.add((ke, OLD.CellTypeContext, Literal('UBERON:0001255')))
    out, report = obo_iris.mirror_graph(g, aopo.AopoRegistry())
    assert (ke, OLD.CellTypeContext, Literal('UBERON:0001255')) in out
    assert (ke, AOPO['0100066'], URIRef('http://purl.obolibrary.org/obo/UBERON_0001255')) in out
    assert report['curies_to_iris'] == {str(AOPO['0100066']): 1}


def test_a_name_with_no_aopo_term_stops_the_run():
    """The guard that keeps a new legacy name from shipping unmapped."""
    g = Graph()
    g.add((URIRef('https://identifiers.org/aop/1'), OLD.not_a_term, Literal('x')))
    with pytest.raises(obo_iris.UnmappedLegacyIRI):
        obo_iris.mirror_graph(g, aopo.AopoRegistry())


def test_the_cli_flag_and_its_guards():
    assert build_config([]).vocabulary == 'legacy'
    assert build_config(['--aopo-terms', '--vocabulary', 'both']).vocabulary == 'both'
    assert build_config(['--aopo-terms', '--vocabulary', 'aopo']).obo_iris is True
    # --obo-iris is the older spelling of --vocabulary aopo
    assert build_config(['--aopo-terms', '--obo-iris']).vocabulary == 'aopo'
    with pytest.raises(SystemExit):
        build_config(['--vocabulary', 'both'])            # needs --aopo-terms
    with pytest.raises(SystemExit):
        build_config(['--aopo-terms', '--vocabulary', 'both', '--obo-iris'])


def test_module_cli_writes_both_vocabularies_in_place(tmp_path):
    path = tmp_path / 'AOPWikiRDF.ttl'
    aop = URIRef('https://identifiers.org/aop/1')
    ke = URIRef('https://identifiers.org/aop.events/2')
    g = Graph()
    g.add((aop, RDF.type, OLD.AdverseOutcomePathway))
    g.add((aop, OLD.has_key_event, ke))
    g.serialize(path, format='turtle')
    assert obo_iris.main([str(path), '--vocabulary', 'both']) == 0
    out = Graph().parse(path, format='turtle')
    assert (aop, RDF.type, OLD.AdverseOutcomePathway) in out
    assert (aop, RDF.type, AOPO['0000062']) in out
    assert (aop, OLD.has_key_event, ke) in out
    assert (aop, AOPO['0100031'], ke) in out
