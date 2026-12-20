"""What an AOPO-only main file leaves out (#176): ``aopo-only-report.json``."""
import json

import pytest
from rdflib import Graph, Literal

from aopwiki_rdf.rdf import aopo, obo_iris
from aopwiki_rdf.rdf.vocabulary_report import build_report
from tests.unit.test_aopo_terms import AOP1, BIOEVENT, _graph


@pytest.fixture(scope='module')
def report():
    g, _ = _graph(aopo_terms=True)
    reg = aopo.AopoRegistry()
    out, rewrite_report = obo_iris.rewrite_graph(g, reg)
    return out, build_report(out, reg, rewrite_report)


def test_a_literal_with_no_other_form_is_named(report):
    out, content = report
    rows = [r for r in content['lost_literals'] if r['subject'] == str(BIOEVENT)]
    assert rows == [{'subject': str(BIOEVENT), 'property': 'AOPO:0100063 has object',
                     'value': 'an unmapped object'}]
    assert not any(o == Literal('an unmapped object') for o in out.objects(BIOEVENT, None))


def test_a_literal_kept_in_another_form_is_only_counted(report):
    _, content = report
    assert not any(r['subject'] == str(AOP1) and 'has evidence' in r['property']
                   for r in content['lost_literals'])
    assert any('has evidence' in name for name in content['dropped_but_kept_elsewhere'])


def test_terms_not_in_the_ontology_are_counted(report):
    _, content = report
    assert content['terms_not_in_the_ontology_yet'].get('AOPO:0200048 life_stage_description', 0) >= 1


def test_rewrite_file_writes_the_report(tmp_path):
    g, _ = _graph(aopo_terms=True)
    ttl = tmp_path / 'AOPWikiRDF.ttl'
    g.serialize(ttl, format='turtle')
    path = tmp_path / 'aopo-only-report.json'
    obo_iris.rewrite_file(str(ttl), mode='aopo', report_path=str(path))
    content = json.loads(path.read_text())
    assert set(content) == {'lost_literals', 'dropped_but_kept_elsewhere',
                            'curies_written_as_iris', 'terms_not_in_the_ontology_yet'}
    Graph().parse(ttl, format='turtle')  # the rewritten file still parses


def test_both_mode_writes_no_report(tmp_path):
    g, _ = _graph(aopo_terms=True)
    ttl = tmp_path / 'AOPWikiRDF.ttl'
    g.serialize(ttl, format='turtle')
    path = tmp_path / 'aopo-only-report.json'
    obo_iris.rewrite_file(str(ttl), mode='both', report_path=str(path))
    assert not path.exists()


def test_module_cli_report_needs_aopo_and_one_file(tmp_path):
    with pytest.raises(SystemExit):
        obo_iris.main(['--vocabulary', 'both', '--report', str(tmp_path / 'r.json'), 'a.ttl'])
