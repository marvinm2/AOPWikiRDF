"""Classes on the InChIKey and CompTox nodes (#133, ``--type-xref-nodes``)."""
from rdflib import BNode, Literal, Namespace, URIRef
from rdflib.namespace import RDF, RDFS

from aopwiki_rdf.rdf.xref_types import xref_type_clause
from run_conversion import build_config
from tests.unit import test_ker_assessments as base

CHEMINF = Namespace('http://semanticscience.org/resource/CHEMINF_')
INCHIKEY = URIRef('https://identifiers.org/inchikey/XLYOFNOQVPJJNP-UHFFFAOYSA-N')
COMPTOX = URIRef('https://identifiers.org/comptox/DTXSID6026296')


def _graph(monkeypatch, **flags):
    entities = base._entities()
    entities['listofinchikey'] = ['inchikey:XLYOFNOQVPJJNP-UHFFFAOYSA-N']
    entities['listofcomptox'] = ['comptox:DTXSID6026296']
    monkeypatch.setattr(base, '_entities', lambda: entities)
    return base._graph(**flags)


def test_flag_off_leaves_the_nodes_untyped(monkeypatch):
    g, _ = _graph(monkeypatch)
    assert (INCHIKEY, RDF.type, None) not in g
    assert (COMPTOX, RDF.type, None) not in g
    assert (INCHIKEY, URIRef('http://purl.org/dc/elements/1.1/source'), Literal('InChIKey')) in g


def test_flag_on_types_both_nodes(monkeypatch):
    g, _ = _graph(monkeypatch, type_xref_nodes=True)
    assert (INCHIKEY, RDF.type, CHEMINF['000059']) in g
    assert (COMPTOX, RDF.type, CHEMINF['000568']) in g


def test_flag_on_only_adds_triples(monkeypatch):
    off, _ = _graph(monkeypatch)
    on, _ = _graph(monkeypatch, type_xref_nodes=True)
    def ground(g):  # the SHACL prefix declarations are blank nodes, minted anew each run
        return {t for t in g if not any(isinstance(x, BNode) for x in t)}
    assert ground(off) <= ground(on)
    assert ground(on) - ground(off) == {
        (INCHIKEY, RDF.type, CHEMINF['000059']), (COMPTOX, RDF.type, CHEMINF['000568'])}
    assert len(on) - len(off) == 2


def test_classes_get_comments_with_iri_labels_on(monkeypatch):
    g, _ = _graph(monkeypatch, type_xref_nodes=True, enable_iri_labels=True)
    assert any(True for _ in g.objects(CHEMINF['000059'], RDFS.comment))
    assert any(True for _ in g.objects(CHEMINF['000568'], RDFS.comment))


def test_clause():
    assert xref_type_clause(False, 'cheminf:000059') == ''
    assert xref_type_clause(True, 'cheminf:000059') == '\ta\tcheminf:000059 ;\n'


def test_cli_flag():
    assert build_config(['--type-xref-nodes']).type_xref_nodes is True
    assert build_config([]).type_xref_nodes is False


def test_placeholder_for_a_missing_inchikey_is_not_typed(monkeypatch):
    # A chemical without an InChIKey yields the node inchikey:None (written before #133).
    entities = base._entities()
    entities['listofinchikey'] = ['inchikey:XLYOFNOQVPJJNP-UHFFFAOYSA-N', 'inchikey:None']
    entities['listofcomptox'] = []
    monkeypatch.setattr(base, '_entities', lambda: entities)
    g, _ = base._graph(type_xref_nodes=True)
    assert (URIRef('https://identifiers.org/inchikey/None'), RDF.type, None) not in g
    assert (INCHIKEY, RDF.type, CHEMINF['000059']) in g
