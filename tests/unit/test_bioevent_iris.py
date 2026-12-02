"""Biological events get absolute IRIs (#153).

They used to be written as the relative <756_bioevent_0>, so every consumer
resolved them against its own base and got a different identifier.
"""
import os
import tempfile

from rdflib import Graph, URIRef

from aopwiki_rdf.rdf.writer import bioevent_iri, write_aop_rdf

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
AOPO = 'http://aopkb.org/aop_ontology#'


def _entities():
    entities = {
        'aopdict': {}, 'kerdict': {}, 'strdict': {}, 'taxdict': {},
        'bioprodict': {}, 'bioactdict': {}, 'bioobjdict': {}, 'prodict': {}, 'chedict': {},
        'hgnclist': [], 'ncbigenelist': [], 'uniprotlist': [],
        'listofcas': [], 'listofinchikey': [], 'listofcomptox': [],
        'listofchebi': [], 'listofchemspider': [], 'listofwikidata': [],
        'listofchembl': [], 'listofpubchem': [], 'listofdrugbank': [],
        'listofkegg': [], 'listoflipidmaps': [], 'listofhmdb': [],
    }
    entities['kedict'] = {
        'ke-2266': {
            'dc:identifier': 'aop.events:2266',
            'rdfs:label': '"KE 2266"',
            'foaf:page': '<https://identifiers.org/aop.events/2266>',
            'dc:title': '"Test key event"',
            'dcterms:alternative': 'Test KE',
            'dc:source': 'AOP-Wiki',
            'biological-events': [
                {'process': 'go:0008150'},
                {'process': 'go:0009987', 'action': 'pato:0001241'},
            ],
        }
    }
    return entities


def _write():
    tmp = tempfile.mkdtemp()
    out = os.path.join(tmp, 'AOPWikiRDF.ttl')
    write_aop_rdf(out, _entities(), os.path.join(ROOT, 'prefixes.csv'))
    return out


def test_helper_builds_hash_iri_on_the_key_event():
    assert bioevent_iri('aop.events:756', 0) == '<https://identifiers.org/aop.events/756#bioevent_0>'
    assert bioevent_iri('aop.events:2266', 1) == '<https://identifiers.org/aop.events/2266#bioevent_1>'


def test_no_relative_bioevent_iri_in_the_output():
    with open(_write(), encoding='utf-8') as fh:
        text = fh.read()
    assert '<2266_bioevent_' not in text
    assert '<https://identifiers.org/aop.events/2266#bioevent_0>' in text
    assert '<https://identifiers.org/aop.events/2266#bioevent_1>' in text


def test_same_iris_whatever_base_the_reader_uses():
    path = _write()
    found = []
    for base in ('https://a.example/', 'file:///somewhere/else/'):
        g = Graph()
        g.parse(path, format='turtle', publicID=base)
        found.append(sorted(str(o) for o in g.objects(None, URIRef(AOPO + 'hasBiologicalEvent'))))
    assert found[0] == found[1] == [
        'https://identifiers.org/aop.events/2266#bioevent_0',
        'https://identifiers.org/aop.events/2266#bioevent_1',
    ]


def test_components_keep_their_own_process():
    g = Graph()
    g.parse(_write(), format='turtle')
    be1 = URIRef('https://identifiers.org/aop.events/2266#bioevent_1')
    assert (be1, URIRef(AOPO + 'hasProcess'), URIRef('http://purl.obolibrary.org/obo/GO_0009987')) in g
    assert (be1, URIRef('http://www.w3.org/1999/02/22-rdf-syntax-ns#type'), URIRef(AOPO + 'BiologicalEvent')) in g
