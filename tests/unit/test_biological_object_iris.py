"""Biological objects never become a literal subject.

AOP-Wiki added an object with source MGI and the id "MGI:1098283 " on 2026-12-26.
MGI had no prefix, so the id was written as a string in subject position. rdflib
reads that; rapper and the weekly reload do not.
"""
import os

import pytest
from rdflib import Graph, Literal, URIRef

from aopwiki_rdf.parser.xml_parser import parse_aopwiki_xml
from aopwiki_rdf.rdf.writer import write_aop_rdf

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
FIXTURE = os.path.join(ROOT, 'tests', 'fixtures', 'sample_aopwiki.xml')
PATO_OBJECT = URIRef('http://purl.obolibrary.org/obo/PATO_0001241')


def _convert(tmp_path, source, source_id):
    """Convert the sample XML with object 300 given another source and id."""
    with open(FIXTURE, encoding='utf-8') as fh:
        xml = fh.read()
    old = ('<source>PR</source>\n    <name>tumor protein p53</name>\n'
           '    <source-id>PR:000003061</source-id>')
    assert xml.count(old) == 1
    xml = xml.replace(old, f'<source>{source}</source>\n    <name>PER1 Gene</name>\n'
                           f'    <source-id>{source_id}</source-id>')
    path = tmp_path / 'sample.xml'
    path.write_text(xml, encoding='utf-8')
    parsed = parse_aopwiki_xml(str(path))
    names = {'stressordict': 'strdict', 'chemicaldict': 'chedict', 'bpdict': 'bioprodict',
             'bodict': 'bioobjdict', 'badict': 'bioactdict'}
    entities = {names.get(k, k): v for k, v in vars(parsed).items()}
    for key in ('hgnclist', 'ncbigenelist', 'uniprotlist', 'listofcas', 'listofinchikey',
                'listofcomptox', 'listofchebi', 'listofchemspider', 'listofwikidata',
                'listofchembl', 'listofpubchem', 'listofdrugbank', 'listofkegg',
                'listoflipidmaps', 'listofhmdb'):
        entities.setdefault(key, [])
    out = tmp_path / 'AOPWikiRDF.ttl'
    write_aop_rdf(str(out), entities, os.path.join(ROOT, 'prefixes.csv'))
    return parsed.bodict, Graph().parse(str(out), format='turtle')


def test_mgi_id_with_trailing_space_becomes_an_iri(tmp_path):
    objects, graph = _convert(tmp_path, 'MGI', 'MGI:1098283 ')
    assert objects['300']['dc:identifier'] == 'mgi:1098283'
    assert (URIRef('https://identifiers.org/mgi/MGI:1098283'), None, PATO_OBJECT) in graph


@pytest.mark.parametrize('source, source_id', [('MGI', 'MGI:1098283 '), ('NEW', 'NEW:1')])
def test_no_literal_subject(tmp_path, source, source_id):
    _, graph = _convert(tmp_path, source, source_id)
    assert not [s for s in graph.subjects() if isinstance(s, Literal)]
