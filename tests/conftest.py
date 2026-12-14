"""Shared pytest fixtures for AOP-Wiki RDF tests."""

import os
import pytest


@pytest.fixture
def sample_xml_path():
    """Return path to the sample AOP-Wiki XML fixture."""
    return os.path.join(os.path.dirname(__file__), 'fixtures', 'sample_aopwiki.xml')


@pytest.fixture(autouse=True)
def _closed_bern2_breaker():
    """Every test starts with the BERN2 circuit breaker closed."""
    from aopwiki_rdf.mapping import ner_el_mapper
    ner_el_mapper.reset_bern2_breaker()
    yield
    ner_el_mapper.reset_bern2_breaker()
