"""shapes-obo/: the SHACL shapes ported to the AOPO PURLs for --obo-iris builds (T18)."""

import pathlib

import pytest
from rdflib import Graph, Literal, Namespace, URIRef
from rdflib.compare import isomorphic
from rdflib.namespace import OWL, RDF, SH

from aopwiki_rdf.rdf import aopo, obo_iris

OLD = Namespace('http://aopkb.org/aop_ontology#')
AOPO = Namespace('http://purl.obolibrary.org/obo/AOPO_')
BASE = pathlib.Path(__file__).resolve().parents[2]
SHAPE_FILES = sorted((BASE / 'shapes').glob('*.ttl'))


@pytest.fixture(scope='module')
def reg():
    return aopo.AopoRegistry()


@pytest.fixture(scope='module')
def ported(reg):
    return {f.name: obo_iris.rewrite_shapes(Graph().parse(f, format='turtle'), reg)
            for f in SHAPE_FILES}


def _property_shape(g, path):
    shapes = list(g.subjects(SH.path, path))
    assert len(shapes) == 1, (path, shapes)
    return shapes[0]


def test_every_shape_file_is_ported():
    assert SHAPE_FILES
    assert sorted(f.name for f in (BASE / 'shapes-obo').glob('*.ttl')) == [f.name for f in SHAPE_FILES]


def test_no_old_iri_or_name_is_left(ported):
    for name, g in ported.items():
        for triple in g:
            for term in triple:
                assert not (isinstance(term, URIRef) and str(term).startswith(str(OLD))), (name, triple)
                assert not (isinstance(term, Literal) and 'aopo:' in str(term)), (name, triple)


def test_same_number_of_triples_and_no_declarations(ported):
    for f in SHAPE_FILES:
        g = ported[f.name]
        assert len(g) == len(Graph().parse(f, format='turtle')), f.name
        assert not list(g.subjects(RDF.type, OWL.ObjectProperty)), f.name
        assert not list(g.subjects(RDF.type, OWL.DatatypeProperty)), f.name


def test_target_classes_and_paths_become_purls(ported):
    aop, ker = ported['aop-shape.ttl'], ported['ker-shape.ttl']
    assert AOPO['0000062'] in set(aop.objects(None, SH.targetClass))     # AdverseOutcomePathway
    assert AOPO['0000107'] in set(ker.objects(None, SH.targetClass))     # KeyEventRelationship
    _property_shape(aop, AOPO['0100031'])                                # has_key_event
    _property_shape(ker, AOPO['0000026'])                                # has_downstream_key_event
    _property_shape(ker, AOPO['0000048'])                                # has_upstream_key_event


def test_constraints_are_kept(ported):
    ker = ported['ker-shape.ttl']
    prop = _property_shape(ker, AOPO['0000026'])
    assert ker.value(prop, SH.severity) == SH.Violation
    assert ker.value(prop, SH.minCount).toPython() == 1


def test_aop_evidence_summary_moves_to_weight_of_evidence_summary(ported):
    aop = ported['aop-shape.ttl']
    prop = _property_shape(aop, AOPO['0200033'])
    assert str(aop.value(prop, SH.name)).startswith('AOPO:0200033 ')
    assert not list(aop.subjects(SH.path, AOPO['0100027']))              # has_evidence


def test_the_override_applies_only_to_the_aop_shape(reg):
    g = Graph()
    shape, prop = URIRef('urn:test:KEShape'), URIRef('urn:test:KEShape-evidence')
    g.add((shape, RDF.type, SH.NodeShape))
    g.add((shape, SH.targetClass, OLD.KeyEvent))
    g.add((shape, SH.property, prop))
    g.add((prop, SH.path, OLD.has_evidence))
    g.add((prop, SH.name, Literal('aopo:has_evidence (1%)')))
    out = obo_iris.rewrite_shapes(g, reg)
    assert (prop, SH.path, AOPO['0100027']) in out
    assert (prop, SH.name, Literal('AOPO:0100027 (1%)')) in out


def test_a_punned_name_in_text_reads_as_the_property(ported):
    ke = ported['key-event-shape.ttl']
    prop = _property_shape(ke, AOPO['0100066'])                          # CellTypeContext, predicate
    assert str(ke.value(prop, SH.name)).startswith('AOPO:0100066 ')     # not the class 0000243


def test_shapes_obo_is_current(ported):
    """shapes-obo/ must be regenerated after shapes/ or vocab/aopo-terms.tsv changes."""
    for f in SHAPE_FILES:
        committed = Graph().parse(BASE / 'shapes-obo' / f.name, format='turtle')
        assert isomorphic(committed, ported[f.name]), (
            f'shapes-obo/{f.name} is stale: run PYTHONPATH=src python3 scripts/generate_obo_shapes.py')
