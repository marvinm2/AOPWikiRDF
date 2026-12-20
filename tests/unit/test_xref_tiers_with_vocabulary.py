"""--xref-tiers (#168) together with master's --vocabulary both (#118/#171)
and the BERN2 cache-only switch (#180): the flags combine, and the AOPO
mirror leaves the graded SKOS cross-references alone."""

import re
import shlex
from pathlib import Path

import pytest
from rdflib import Graph, URIRef
from rdflib.namespace import OWL, SKOS

from aopwiki_rdf.rdf import aopo, obo_iris
from run_conversion import build_config

from tests.unit.test_aopo_terms import _graph

BASE = Path(__file__).resolve().parents[2]
WORKFLOWS = ['rdfgeneration.yml', 'test-python-conversion.yml']


def _production_argv(workflow):
    text = (BASE / '.github' / 'workflows' / workflow).read_text()
    line = next(l for l in text.splitlines()
                if re.match(r'\s*python run_conversion\.py ', l))
    argv = shlex.split(line.strip())[2:]
    return [a for a in argv if not a.startswith('$')]


@pytest.mark.parametrize('workflow', WORKFLOWS)
def test_the_build_flags_combine(workflow):
    config = build_config(_production_argv(workflow))
    assert config.xref_tiers
    assert config.vocabulary == 'both'
    assert config.aopo_terms
    assert config.emit_legacy_predicates  # transition window still open


def test_the_two_workflows_build_with_the_same_flags():
    argvs = [set(_production_argv(w)) - {'data/', 'data-test/'} for w in WORKFLOWS]
    assert argvs[0] == argvs[1]


def test_cache_only_bern2_combines_with_xref_tiers():
    config = build_config(['--enable-bern2', '--bern2-cache-only', '--aopo-terms',
                           '--vocabulary', 'both', '--xref-tiers'])
    assert config.xref_tiers and config.bern2_url == ''


def test_the_aopo_mirror_leaves_the_skos_links_alone():
    g, _ = _graph(aopo_terms=True)
    pro = URIRef('https://identifiers.org/pr/PR:000000001')
    exact = URIRef('https://identifiers.org/uniprot/P00001')
    close = URIRef('https://identifiers.org/uniprot/P00002')
    g.add((pro, SKOS.exactMatch, exact))
    g.add((pro, SKOS.closeMatch, close))
    out, _ = obo_iris.mirror_graph(g, aopo.AopoRegistry())
    assert set(out.predicate_objects(pro)) >= {(SKOS.exactMatch, exact), (SKOS.closeMatch, close)}
    assert len(list(out.triples((pro, None, None)))) == 2
    assert not list(out.triples((None, OWL.sameAs, None)))
