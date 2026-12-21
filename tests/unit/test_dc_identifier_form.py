"""dc:identifier on AOPs, KEs and KERs as IRI, literal CURIE or both (#132)."""

import os
import tempfile

import pytest
from rdflib import Graph, Literal, Namespace, URIRef

from aopwiki_rdf.config import PipelineConfig
from aopwiki_rdf.rdf.writer import _identifier_object, write_aop_rdf
from tests.unit.test_rdf_writer import (
    _minimal_aop, _minimal_entities_with_aops, _write_minimal_prefixes)

DC = Namespace("http://purl.org/dc/elements/1.1/")
AOP1 = URIRef("https://identifiers.org/aop/1")


def test_identifier_object_forms():
    assert _identifier_object("aop.events:10") == "aop.events:10"
    assert _identifier_object("aop.events:10", "iri") == "aop.events:10"
    assert _identifier_object("aop.events:10", "curie") == '"aop.events:10"'
    assert _identifier_object("aop.events:10", "both") == 'aop.events:10, "aop.events:10"'


def _identifiers(form):
    config = None if form is None else PipelineConfig(dc_identifier=form)
    entities = _minimal_entities_with_aops({"1": _minimal_aop(identifier="aop:1")})
    with tempfile.TemporaryDirectory() as tmpdir:
        prefix_csv = os.path.join(tmpdir, "prefixes.csv")
        _write_minimal_prefixes(prefix_csv)
        out = os.path.join(tmpdir, "AOPWikiRDF.ttl")
        write_aop_rdf(out, entities, prefix_csv, config=config)
        g = Graph().parse(out, format="turtle")
    return set(g.objects(AOP1, DC.identifier))


def test_default_writes_the_iri():
    assert _identifiers(None) == {AOP1}
    assert _identifiers("iri") == {AOP1}


def test_curie_writes_only_the_literal():
    assert _identifiers("curie") == {Literal("aop:1")}


def test_both_writes_iri_and_literal():
    assert _identifiers("both") == {AOP1, Literal("aop:1")}


def test_unknown_form_is_rejected():
    with pytest.raises(ValueError):
        PipelineConfig(dc_identifier="url")


def test_cli_flag():
    from run_conversion import build_config
    assert build_config([]).dc_identifier == "iri"
    assert build_config(["--dc-identifier", "both"]).dc_identifier == "both"
