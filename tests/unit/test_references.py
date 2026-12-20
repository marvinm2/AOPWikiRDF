"""Cited publications from the AOP-Wiki reference sections (#115, #182)."""

import xml.etree.ElementTree as ET
from types import SimpleNamespace

import pytest
import rdflib

from aopwiki_rdf.parser.references import (
    build_reference_index, citation_text, clean_doi, extract_identifiers,
    load_pubmed_doi_table, split_entries)
from aopwiki_rdf.rdf.references import (
    append_reference_nodes, doi_iri, reference_block)

NS = 'http://www.aopkb.org/aop-xml'
AOPXML = '{' + NS + '}'


# --- splitting --------------------------------------------------------------

def test_split_entries_on_block_tags_and_keeps_links():
    markup = ('<p>Smith J. A paper. <a href="https://doi.org/10.1000/ABC1">link</a></p>'
              '<ul><li>Two&nbsp;&ldquo;quoted&rdquo;</li></ul>')
    entries = list(split_entries(markup))
    assert entries[0] == ('Smith J. A paper. link', ['https://doi.org/10.1000/ABC1'])
    assert entries[1] == ('Two \u201cquoted\u201d', [])


def test_inline_markup_inside_a_doi_does_not_split_it():
    (text, _), = split_entries('<p>doi: 10.1016/<i>j</i>.taap.2010.12.010</p>')
    assert extract_identifiers(text)[0] == ['10.1016/j.taap.2010.12.010']


def test_angle_brackets_in_old_wiley_dois_are_not_tags():
    markup = '<p>doi:10.1002/(SICI)1096-9926(199905)59:5&lt;311::AID-TERA4&gt;3.0.CO;2-X</p>'
    (text, _), = split_entries(markup)
    assert extract_identifiers(text)[0] == ['10.1002/(sici)1096-9926(199905)59:5<311::aid-tera4>3.0.co;2-x']


# --- DOI clean-up ------------------------------------------------------------

@pytest.mark.parametrize('raw, expected', [
    ('10.1093/toxsci/kfs119.', '10.1093/toxsci/kfs119'),
    ('10.1093/TOXSCI/KFS119', '10.1093/toxsci/kfs119'),
    ('10.1016/S0016-5085(98)70004-9', '10.1016/s0016-5085(98)70004-9'),
    ('10.1016/S0016-5085(98)70004-9)', '10.1016/s0016-5085(98)70004-9'),
    ('10.1371%2Fjournal.pone.0012345', '10.1371/journal.pone.0012345'),
    ('10.1371%252Fjournal.pone.0012345', '10.1371/journal.pone.0012345'),
    ('10.2165/00003088-199834050-00005/METRICS', '10.2165/00003088-199834050-00005'),
    ('10.3389/FCVM.2021.652761/XML/NLM', '10.3389/fcvm.2021.652761'),
    ('10.1101/2020.06.25.169946v1', '10.1101/2020.06.25.169946'),
    ('10.1002/cphy.c120020.Apoptosis', '10.1002/cphy.c120020'),
    ('10.1101/gad.947701.NSCLCs.', '10.1101/gad.947701'),
    ('10.1152/physrev.00017.2015.-It', '10.1152/physrev.00017.2015'),
    ('10.1002/ps.392Wang', '10.1002/ps.392'),
    ('10.1038/nature05541.PMID', '10.1038/nature05541'),
    ('10.1000/abc1\u2013123', '10.1000/abc1-123'),
])
def test_clean_doi(raw, expected):
    assert clean_doi(raw) == (expected, None)


@pytest.mark.parametrize('raw', ['10.1016/', '10.1016/j.', '10.1002/(SICI)1096-9926(199905'])
def test_cut_off_dois_are_dropped_not_guessed(raw):
    doi, reason = clean_doi(raw)
    assert doi is None and reason


def test_spaces_left_by_line_breaks_are_closed():
    text = 'Mol Cell Biol. doi:10.1128/MCB.25.13.5317- 5328.2005, and 10. 1038/nrm2008'
    assert extract_identifiers(text)[0] == ['10.1128/mcb.25.13.5317-5328.2005', '10.1038/nrm2008']


def test_cut_off_link_gives_way_to_full_doi_in_text():
    text = 'Perissi V. (2005). http://dx.doi.org/10.1038/ nrm1682.'
    dois, _, rejected = extract_identifiers(text, ['http://dx.doi.org/10.1038/'])
    assert dois == ['10.1038/nrm1682'] and rejected == []


def test_link_with_longer_doi_wins_over_cut_text():
    dois, _, _ = extract_identifiers('doi: 10.1000/abc1', ['https://doi.org/10.1000/abc1.def2'])
    assert dois == ['10.1000/abc1.def2']


def test_cut_link_does_not_win_over_whole_text_doi():
    dois, _, _ = extract_identifiers('doi: 10.1000/abc1.def2', ['https://doi.org/10.1000/abc1'])
    assert dois == ['10.1000/abc1.def2']


def test_link_ending_in_stray_h_gives_way_to_text():
    # 13 links on the 2026-12-14 export, e.g. ".../journal.pone.0200000h"
    text = 'PLOS ONE, Vol. 13/7, https://doi.org/10.1371/journal.pone.0200000.'
    dois, _, _ = extract_identifiers(text, ['https://doi.org/10.1371/journal.pone.0200000h'])
    assert dois == ['10.1371/journal.pone.0200000']


# --- PubMed IDs --------------------------------------------------------------

@pytest.mark.parametrize('text, pmid', [
    ('PubMed PMID: 21788198.', '21788198'),
    ('[PubMed: 9400016]', '9400016'),
    ('PMID:012345', '12345'),
    ('https://pubmed.ncbi.nlm.nih.gov/2410831/', '2410831'),
    ('http://www.ncbi.nlm.nih.gov/pubmed/22229125#', '22229125'),
])
def test_pmids(text, pmid):
    assert extract_identifiers(text)[1] == [pmid]


def test_erratum_notice_paper_is_not_cited():
    text = 'Smith J. Paper. Nature. 2001. doi:10.1000/a1. Erratum in: Nature. 2002. doi:10.1000/b2. PMID: 123'
    dois, pmids, _ = extract_identifiers(text)
    assert dois == ['10.1000/a1'] and pmids == ['123']


def test_pmcid_and_page_numbers_are_not_pmids():
    assert extract_identifiers('PMCID: PMC4567890. Pages 1234-1240.')[1] == []


# --- citation text -----------------------------------------------------------

def test_citation_text_needs_words_and_one_reference():
    assert citation_text('doi:10.1000/abc1') == ''
    full = '1. Smith J, Jones K. A long enough title about toxicology. J Tox. 2001. doi:10.1000/abc1'
    assert citation_text(full).startswith('Smith J')
    glued = full + ' Brown A, Green B. Another paper with a different title entirely. 2003.'
    assert citation_text(glued) == ''


# --- index -------------------------------------------------------------------

def _root(*records):
    body = ''.join(
        f'<{tag} id="{rid}"><references>{markup}</references></{tag}>'
        for tag, rid, markup in records)
    return ET.fromstring(f'<data xmlns="{NS}">{body}</data>')


def _entities(**records):
    return SimpleNamespace(
        aopdict={k: {'dc:identifier': v} for k, v in records.get('aop', {}).items()},
        kedict={k: {'dc:identifier': v} for k, v in records.get('ke', {}).items()},
        kerdict={k: {'dc:identifier': v} for k, v in records.get('ker', {}).items()})


CITE = 'Smith J, Jones K. A long enough title about thyroid toxicology in rats. J Tox. 2001'


def test_shared_node_and_merge_by_stated_pair():
    root = _root(
        ('aop', 'a1', f'&lt;p&gt;{CITE}. doi:10.1000/ABC1. PMID: 111&lt;/p&gt;'),
        ('key-event', 'k1', '&lt;p&gt;PMID: 111&lt;/p&gt;&lt;p&gt;doi: 10.1000/abc1.&lt;/p&gt;'),
        ('key-event-relationship', 'r1', '&lt;p&gt;PMID: 222&lt;/p&gt;'),
        ('key-event', 'not-kept', '&lt;p&gt;PMID: 333&lt;/p&gt;'))
    index = build_reference_index(
        root, AOPXML, _entities(aop={'a1': 'aop:1'}, ke={'k1': 'aop.events:1'}, ker={'r1': 'aop.relationships:1'}),
        pubmed_doi={})
    assert set(index.publications) == {'10.1000/abc1', 'pmid:222'}
    paper = index.publications['10.1000/abc1']
    assert paper.pmids == ['111'] and paper.citation.startswith('Smith J')
    assert index.citing == {'aop:1': ['10.1000/abc1'], 'aop.events:1': ['10.1000/abc1'],
                            'aop.relationships:1': ['pmid:222']}


def test_table_merges_pmid_only_citation_into_doi_node():
    root = _root(('aop', 'a1', '&lt;p&gt;PMID: 222&lt;/p&gt;&lt;p&gt;doi:10.1000/xyz9&lt;/p&gt;'))
    index = build_reference_index(root, AOPXML, _entities(aop={'a1': 'aop:1'}),
                                  pubmed_doi={'222': '10.1000/xyz9'})
    assert list(index.publications) == ['10.1000/xyz9']
    assert index.publications['10.1000/xyz9'].pmids == ['222']


def test_load_table(tmp_path):
    path = tmp_path / 't.tsv'
    path.write_text('# header\n1\t10.1000/A\n2\t\n', encoding='utf-8')
    assert load_pubmed_doi_table(path) == {'1': '10.1000/a'}
    assert load_pubmed_doi_table(tmp_path / 'missing.tsv') == {}


# --- Turtle ------------------------------------------------------------------

PREFIXES = ('@prefix aop: <https://identifiers.org/aop/> .\n'
            '@prefix aop.events: <https://identifiers.org/aop.events/> .\n'
            '@prefix aop.relationships: <https://identifiers.org/aop.relationships/> .\n'
            '@prefix dcterms: <http://purl.org/dc/terms/> .\n'
            '@prefix skos: <http://www.w3.org/2004/02/skos/core#> .\n'
            '@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .\n'
            '@prefix owl: <http://www.w3.org/2002/07/owl#> .\n'
            'aop:1 a owl:Thing .\n')


def test_doi_iri_encodes_what_an_iri_cannot_hold():
    assert doi_iri('10.1002/(sici)1-2:5<311::aid>3.0.co;2-x') == \
        '<https://doi.org/10.1002/(sici)1-2:5%3C311::aid%3E3.0.co;2-x>'


@pytest.mark.parametrize('labels', [False, True])
def test_block_parses_and_links(tmp_path, labels):
    root = _root(
        ('aop', 'a1', f'&lt;p&gt;{CITE}. doi:10.1000/ABC1. PMID: 111&lt;/p&gt;'),
        ('key-event', 'k1', '&lt;p&gt;PMID: 222&lt;/p&gt;&lt;p&gt;doi:10.1002/(SICI)1-2:5&amp;lt;3::AID&amp;gt;3.0.CO;2-X&lt;/p&gt;'))
    path = tmp_path / 'AOPWikiRDF.ttl'
    path.write_text(PREFIXES, encoding='utf-8')
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr('aopwiki_rdf.rdf.references.build_reference_index',
                   lambda *a: build_reference_index(*a, pubmed_doi={}))
        append_reference_nodes(str(path), root, AOPXML,
                               _entities(aop={'a1': 'aop:1'}, ke={'k1': 'aop.events:1'}), labels=labels)
    graph = rdflib.Graph().parse(path, format='turtle')
    DCT = rdflib.Namespace('http://purl.org/dc/terms/')
    BIBO = rdflib.Namespace('http://purl.org/ontology/bibo/')
    paper = rdflib.URIRef('https://doi.org/10.1000/abc1')
    assert (rdflib.URIRef('https://identifiers.org/aop/1'), DCT.references, paper) in graph
    assert (paper, BIBO.pmid, rdflib.Literal('111')) in graph
    assert (paper, rdflib.namespace.SKOS.exactMatch, rdflib.URIRef('https://identifiers.org/pubmed/111')) in graph
    assert (paper, DCT.bibliographicCitation, None) in graph
    assert (rdflib.URIRef('https://identifiers.org/aop.events/1'), DCT.references,
            rdflib.URIRef('https://identifiers.org/pubmed/222')) in graph
    assert len(set(graph.subjects(rdflib.RDF.type, BIBO.Document))) == 3


def test_empty_index_writes_only_prefixes():
    from aopwiki_rdf.parser.references import ReferenceIndex
    block = reference_block(ReferenceIndex({}, {}, {}))
    assert 'dcterms:references' not in block and '@prefix bibo:' in block


# --- off by default -----------------------------------------------------------

def test_flag_is_off_by_default_and_parsed():
    from aopwiki_rdf.config import PipelineConfig
    import run_conversion
    assert PipelineConfig().reference_nodes is False
    assert run_conversion.build_config([]).reference_nodes is False
    assert run_conversion.build_config(['--reference-nodes']).reference_nodes is True


def test_pipeline_hook_does_nothing_when_off(tmp_path):
    from aopwiki_rdf.config import PipelineConfig
    from aopwiki_rdf.rdf.references import append_if_enabled
    path = tmp_path / 'AOPWikiRDF.ttl'
    path.write_text(PREFIXES, encoding='utf-8')
    assert append_if_enabled(PipelineConfig(), {}, str(path), None) is None
    assert path.read_text(encoding='utf-8') == PREFIXES
