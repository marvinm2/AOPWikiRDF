"""Taxon normalisation and the taxonomy reference count (#145)."""

import json
import os
import shutil
import types

from rdflib import Graph, Literal, URIRef
from rdflib.namespace import DC, RDFS

from aopwiki_rdf.parser.taxonomy import classify, ncbi_taxid, normalise_taxa, taxonomy_report
from aopwiki_rdf.rdf.writer import write_aop_rdf
from run_conversion import build_config

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TAXON = URIRef('http://purl.bioontology.org/ontology/NCBITAXON/131567')
HUMAN = URIRef('http://purl.bioontology.org/ontology/NCBITAXON/9606')
ZEBRAFISH = URIRef('http://purl.bioontology.org/ontology/NCBITAXON/7955')
INSECTA = URIRef('http://purl.bioontology.org/ontology/NCBITAXON/50557')
AOP1 = URIRef('https://identifiers.org/aop/1')
BROWSER = 'https://www.ncbi.nlm.nih.gov/Taxonomy/Browser/wwwtax.cgi?command=show&mode=node&id=50557&lvl='


def _taxdict():
    # As parsed by xml_parser: NCBI terms are IRIs, everything else is quoted.
    return {
        't-hs': {'dc:source': 'NCBI', 'dc:title': 'Homo sapiens', 'dc:identifier': 'ncbitaxon:9606'},
        't-human': {'dc:source': 'common toxicological species', 'dc:title': 'human', 'dc:identifier': '"WCS_9606"'},
        't-zf': {'dc:source': 'common ecological species', 'dc:title': 'zebrafish', 'dc:identifier': '"WCS_7955"'},
        't-ins': {'dc:source': BROWSER, 'dc:title': 'Insecta', 'dc:identifier': '"50557"'},
        't-wu': {'dc:source': 'ApacheUser', 'dc:title': 'all species', 'dc:identifier': '"WikiUser_22"'},
        't-odd': {'dc:source': 'something else', 'dc:title': 'odd', 'dc:identifier': '"X1"'},
    }


def _appl(taxdict, *tax_ids):
    return [[t, 'High', taxdict[t]['dc:identifier'], taxdict[t]['dc:source'], taxdict[t]['dc:title']] for t in tax_ids]


def _parsed():
    taxdict = _taxdict()
    return types.SimpleNamespace(
        taxdict=taxdict,
        aopdict={'1': {'ncbitaxon:131567': _appl(taxdict, 't-hs', 't-human', 't-zf', 't-wu')}},
        kedict={'1': {'ncbitaxon:131567': _appl(taxdict, 't-ins', 't-wu')}},
        kerdict={'1': {'ncbitaxon:131567': _appl(taxdict, 't-odd')}},
    )


def test_ncbi_taxid_from_wcs_and_browser_urls():
    assert ncbi_taxid('common ecological species', 'WCS_7955') == '7955'
    assert ncbi_taxid(BROWSER, '50557') == '50557'
    # The taxid is in the URL even when the source-id field says something else.
    assert ncbi_taxid(BROWSER.replace('50557', '8504'), 'NCBI') == '8504'
    assert ncbi_taxid('ApacheUser', 'WikiUser_22') is None
    assert ncbi_taxid('something else', 'WCS_12a') is None


def test_classify_before_normalisation():
    kinds = {k: classify(v) for k, v in _taxdict().items()}
    assert kinds == {'t-hs': 'ncbi', 't-human': 'ncbi_resolvable', 't-zf': 'ncbi_resolvable',
                     't-ins': 'ncbi_resolvable', 't-wu': 'wiki_user', 't-odd': 'other'}


def test_normalise_rewrites_terms_and_entity_references():
    parsed = _parsed()
    assert normalise_taxa(parsed) == 3
    assert parsed.taxdict['t-human']['dc:identifier'] == 'ncbitaxon:9606'
    assert parsed.taxdict['t-human']['_normalised_from'] == 'WCS_9606'
    assert parsed.taxdict['t-ins']['dc:identifier'] == 'ncbitaxon:50557'
    # User-created terms stay strings, but carry their name instead of the bare id (#149).
    assert parsed.taxdict['t-wu']['dc:identifier'] == '"all species"'
    assert parsed.taxdict['t-wu']['_wiki_user_id'] == 'WikiUser_22'
    assert parsed.taxdict['t-odd']['dc:identifier'] == '"X1"'
    assert [a[2] for a in parsed.aopdict['1']['ncbitaxon:131567']] == [
        'ncbitaxon:9606', 'ncbitaxon:9606', 'ncbitaxon:7955', '"all species"']
    assert [a[2] for a in parsed.kedict['1']['ncbitaxon:131567']] == ['ncbitaxon:50557', '"all species"']


def test_user_created_term_names_are_escaped():
    parsed = _parsed()
    parsed.taxdict['t-wu']['dc:title'] = ' the "big" ones '
    normalise_taxa(parsed)
    assert parsed.taxdict['t-wu']['dc:identifier'] == '"the \\"big\\" ones"'


def test_report_counts_references_by_kind_and_lists_wiki_users(tmp_path):
    parsed = _parsed()
    before = taxonomy_report(parsed)
    assert before['total'] == {'ncbi': 1, 'normalised': 0, 'ncbi_resolvable': 3, 'wiki_user': 2, 'other': 1}
    normalise_taxa(parsed)
    path = tmp_path / 'taxonomy-report.json'
    after = taxonomy_report(parsed, report_path=str(path))
    assert after['total'] == {'ncbi': 1, 'normalised': 3, 'ncbi_resolvable': 0, 'wiki_user': 2, 'other': 1}
    assert after['references']['key_event'] == {'ncbi': 0, 'normalised': 1, 'ncbi_resolvable': 0, 'wiki_user': 1, 'other': 0}
    assert after['wiki_user_terms'] == [{'taxonomy_id': 't-wu', 'source_id': 'WikiUser_22', 'name': 'all species', 'uses': 2}]
    assert json.loads(path.read_text()) == after


def _entities(parsed):
    lists = {k: [] for k in (
        'hgnclist', 'ncbigenelist', 'uniprotlist', 'listofcas', 'listofinchikey', 'listofcomptox', 'listofchebi',
        'listofchemspider', 'listofwikidata', 'listofchembl', 'listofpubchem', 'listofdrugbank', 'listofkegg',
        'listoflipidmaps', 'listofhmdb')}
    aop = {
        'dc:identifier': 'aop:1', 'rdfs:label': '"AOP 1"', 'foaf:page': '<https://aopwiki.org/aops/1>',
        'dc:title': '"Test AOP"', 'dcterms:alternative': 'Short', 'dc:source': 'AOPWiki',
        'dcterms:created': '2016-11-29T18:41:50', 'dcterms:modified': '2024-01-01T09:30:00',
        'aopo:has_key_event': {}, 'aopo:has_key_event_relationship': {},
        'ncbitaxon:131567': parsed.aopdict['1']['ncbitaxon:131567'],
    }
    return {
        'aopdict': {'1': aop}, 'kedict': {}, 'kerdict': {}, 'strdict': {}, 'taxdict': parsed.taxdict,
        'bioactdict': {}, 'bioobjdict': {}, 'prodict': {}, 'chedict': {}, 'bioprodict': {},
        'symbol_lookup': {}, 'chem_label_by_iri': {}, 'gene_label_by_iri': {}, **lists,
    }


def _write(tmp_path, name, normalise, labels=True, config=True):
    parsed = _parsed()
    if normalise:
        normalise_taxa(parsed)
    shutil.copy(os.path.join(PROJECT_ROOT, 'data', 'typelabels.txt'), tmp_path / 'typelabels.txt')
    cfg = types.SimpleNamespace(normalise_taxa=normalise, enable_iri_labels=labels,
                                emit_legacy_predicates=False, enable_bern2=False) if config else None
    out = tmp_path / name
    write_aop_rdf(str(out), _entities(parsed), os.path.join(PROJECT_ROOT, 'prefixes.csv'), config=cfg)
    return out


def _graph(path):
    graph = Graph()
    graph.parse(str(path), format='turtle')
    return graph


def test_normalised_output_has_iris_and_one_node_per_taxon(tmp_path):
    path = _write(tmp_path, 'on.ttl', normalise=True)
    graph = _graph(path)
    assert set(graph.objects(AOP1, TAXON)) == {HUMAN, ZEBRAFISH, Literal('all species')}
    assert sorted(str(t) for t in graph.objects(HUMAN, DC.title)) == ['Homo sapiens', 'human']
    assert list(graph.objects(HUMAN, RDFS.label)) == [Literal('Homo sapiens')]
    assert list(graph.objects(ZEBRAFISH, RDFS.label)) == [Literal('zebrafish')]
    assert list(graph.objects(INSECTA, DC.source)) == [Literal(BROWSER)]
    text = path.read_text()
    assert text.count('ncbitaxon:9606\n\ta\tncbitaxon:131567') == 1
    assert 'ncbitaxon:9606, ncbitaxon:9606' not in text


def test_flag_off_output_is_unchanged(tmp_path):
    off = _write(tmp_path, 'off.ttl', normalise=False, labels=False).read_bytes()
    default = _write(tmp_path, 'default.ttl', normalise=False, config=False).read_bytes()
    assert off == default
    assert b'"WCS_9606"' in off


def test_cli_flag():
    assert build_config(['--normalise-taxa']).normalise_taxa is True
    assert build_config([]).normalise_taxa is False


# ---- life stages (#154) ----

from aopwiki_rdf.parser.taxonomy import is_human_age_band, life_stage_report  # noqa: E402


def _stages(*names):
    return [['High', n] for n in names]


def _parsed_life_stages():
    taxdict = _taxdict()
    taxdict['t-mouse'] = {'dc:source': 'NCBI', 'dc:title': 'Mus musculus', 'dc:identifier': 'ncbitaxon:10090'}
    return types.SimpleNamespace(
        taxdict=taxdict,
        aopdict={
            # human age band, human + mouse: flagged
            'a1': {'dc:identifier': 'aop:1', 'aopo:LifeStageContext': _stages('1 to < 3 months', 'Adult'),
                   'ncbitaxon:131567': _appl(taxdict, 't-hs', 't-mouse')},
            # human age band, human only (two spellings of human): not flagged
            'a2': {'dc:identifier': 'aop:2', 'aopo:LifeStageContext': _stages('Birth to < 1 month'),
                   'ncbitaxon:131567': _appl(taxdict, 't-hs', 't-human')},
            # cross-species stage with zebrafish: not a human age band
            'a3': {'dc:identifier': 'aop:3', 'aopo:LifeStageContext': _stages('Adult', 'Juvenile'),
                   'ncbitaxon:131567': _appl(taxdict, 't-zf')},
        },
        kedict={
            # human age band with only an unresolved group ("all species"): not flagged
            'k1': {'dc:identifier': 'aop.events:1', 'aopo:LifeStageContext': _stages('Nursing Child'),
                   'ncbitaxon:131567': _appl(taxdict, 't-wu')},
        },
        kerdict={
            # human age band with zebrafish (WCS taxid) and an unresolved group: flagged
            'r1': {'dc:identifier': 'aop.relationships:1', 'aopo:LifeStageContext': _stages('Prepubertal'),
                   'ncbitaxon:131567': _appl(taxdict, 't-zf', 't-wu')},
        },
    )


def test_human_age_bands_are_recognised():
    for stage in ('Birth to < 1 month', '1 to < 3 months', '6 to < 11 years', '1 to < 2 years',
                  'Nursing Child', 'Prepubertal'):
        assert is_human_age_band(stage), stage
    for stage in ('Adult', 'Juvenile', 'Embryo', 'Larvae', 'During development and at adulthood', '', None):
        assert not is_human_age_band(stage), stage


def test_life_stage_values_are_counted_per_record_kind():
    report = life_stage_report(_parsed_life_stages())
    by_stage = {v['stage']: v for v in report['values']}
    assert by_stage['Adult'] == {'stage': 'Adult', 'human_age_band': False, 'total': 2,
                                 'aop': 2, 'key_event': 0, 'ker': 0}
    assert by_stage['Prepubertal']['ker'] == 1 and by_stage['Prepubertal']['human_age_band']
    assert report['values'][0]['stage'] == 'Adult'   # most used first
    assert report['records_with_a_human_age_band'] == 4


def test_only_records_with_a_specific_non_human_species_are_flagged():
    flagged = life_stage_report(_parsed_life_stages())['human_age_band_records']
    assert [(r['kind'], r['id']) for r in flagged] == [('aop', 'aop:1'), ('ker', 'aop.relationships:1')]
    assert flagged[0]['non_human_taxa'] == ['Mus musculus (ncbitaxon:10090)']
    assert flagged[0]['human_age_bands'] == ['1 to < 3 months']
    assert flagged[1]['non_human_taxa'] == ['zebrafish (ncbitaxon:7955)']
    assert flagged[1]['unresolved_taxa'] == ['all species']


def test_flagging_survives_taxon_normalisation():
    parsed = _parsed_life_stages()
    normalise_taxa(parsed)
    flagged = life_stage_report(parsed)['human_age_band_records']
    assert [(r['kind'], r['id']) for r in flagged] == [('aop', 'aop:1'), ('ker', 'aop.relationships:1')]


def test_taxonomy_report_includes_the_life_stage_section(tmp_path):
    path = tmp_path / 'taxonomy-report.json'
    taxonomy_report(_parsed_life_stages(), report_path=str(path))
    data = json.loads(path.read_text())
    assert len(data['life_stages']['human_age_band_records']) == 2
    assert set(data) >= {'references', 'total', 'wiki_user_terms', 'life_stages'}
