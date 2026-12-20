"""HCLS levels, DCAT distributions and the PROV-O run activity in the VoID (#122, #123)."""

import datetime
import pathlib
import re
from types import SimpleNamespace

import pytest
from rdflib import Graph, Literal, Namespace, URIRef
from rdflib.namespace import DCAT, DCTERMS, PROV, RDF, VOID, XSD

from aopwiki_rdf.config import PipelineConfig
from aopwiki_rdf.rdf import void_hcls
from aopwiki_rdf.rdf.writer import write_void_rdf

REPO = pathlib.Path(__file__).resolve().parents[2]
BASE = Namespace("https://aopwiki.rdf.bigcat-bioinformatics.org/")
PAV = Namespace("http://purl.org/pav/")
DCTYPES = Namespace("http://purl.org/dc/dcmitype/")
XML_NAME = "aop-wiki-xml-2026-12-14.gz"
COMMIT = "https://github.com/marvinm2/AOPWikiRDF/commit/" + "a" * 40

BRIDGEDB_LINES = [
    "DATASOURCENAME\tEnsembl", "DATASOURCEVERSION\t115", "SERIES\tstandard",
    "DATATYPE\tGeneProduct", "BUILDDATE\t20251001",
    "DATASOURCENAME\tHMDB", "DATASOURCEVERSION\t5.0", "DATATYPE\tMetabolite",
    "DATASOURCENAME\tSomethingElse", "DATATYPE\tInteraction",
    "<html>not a property line</html>",
]


def _config(**kw):
    return PipelineConfig(**{"void_hcls": True, **kw})


def _metadata(now):
    return {
        "aopwikixmlfilename": XML_NAME,
        "date": now.strftime("%Y-%m-%d"),
        "datetime_obj": now,
        "HGNCmodificationTime": "2026-12-14",
        "PromodificationTime": "2026-12-01",
        "service_desc_filepath": None,
        "triple_counts": {"main": 1000, "enriched": 500, "genes": 200},
        "dataset_version": "2026.12.14",
        "source_commit_url": COMMIT,
    }


def _write(tmp_path, config, context_extra=None, files=True):
    now = datetime.datetime(2026, 12, 20, 12, 0, 0)
    if files:
        for name, _, _ in void_hcls.DISTRIBUTIONS:
            (tmp_path / name).write_text("x" * 10)
    context = {"filepath": str(tmp_path) + "/",
               "run_started_at": datetime.datetime(2026, 12, 20, 11, 0, tzinfo=datetime.timezone.utc),
               **(context_extra or {})}
    metadata = _metadata(now)
    metadata["release_description"] = void_hcls.release_description(
        config, context, metadata, BRIDGEDB_LINES)
    out = tmp_path / "AOPWikiRDF-Void.ttl"
    write_void_rdf(str(out), metadata)
    return Graph().parse(out, format="turtle"), metadata


def test_off_by_default():
    assert PipelineConfig().void_hcls is False
    assert void_hcls.release_description(PipelineConfig(), {}, {"dataset_version": "x"}) is None


def test_off_leaves_the_void_as_before(tmp_path):
    g, _ = _write(tmp_path, PipelineConfig())
    assert (None, PROV.wasGeneratedBy, None) not in g
    assert (None, RDF.type, DCAT.Distribution) not in g
    # The old subset downloadURLs are still there.
    assert (BASE["AOPWikiRDF.ttl"], DCAT.downloadURL,
            URIRef("https://aopwiki.org/downloads/" + XML_NAME)) in g


def test_no_version_no_description():
    meta = {"aopwikixmlfilename": "foo.xml"}
    assert void_hcls.release_description(_config(), {"filepath": "/x/"}, meta) is None


def test_three_levels(tmp_path):
    g, _ = _write(tmp_path, _config())
    summary, version = BASE.AOPWikiRDF, BASE["AOPWikiRDF-2026.12.14"]
    assert (summary, RDF.type, DCTYPES.Dataset) in g
    assert (summary, PAV.hasCurrentVersion, version) in g
    assert (version, DCTERMS.isVersionOf, summary) in g
    assert (version, PAV.version, Literal("2026.12.14")) in g
    # Not a void:Dataset, so void:triples aggregators do not count it twice.
    assert (version, RDF.type, VOID.Dataset) not in g
    assert (version, VOID.triples, None) not in g
    # Everything existing consumers read is still there.
    for name in ("AOPWikiRDF.ttl", "AOPWikiRDF-Enriched.ttl", "AOPWikiRDF-Genes.ttl"):
        assert (summary, VOID.subset, BASE[name]) in g
        assert (version, DCAT.distribution, BASE[name]) in g
    assert (BASE["AOPWikiRDF.ttl"], VOID.triples, Literal(1000)) in g


def test_distributions(tmp_path):
    g, _ = _write(tmp_path, _config())
    base = PipelineConfig().data_dump_base
    for name, _, _ in void_hcls.DISTRIBUTIONS:
        d = BASE[name]
        assert (d, RDF.type, DCAT.Distribution) in g
        assert set(g.objects(d, DCAT.downloadURL)) == {URIRef(f"{base}/{name}")}
        assert (d, DCAT.mediaType, URIRef(void_hcls.TURTLE_MEDIA_TYPE)) in g
        assert (d, DCAT.byteSize, Literal(10, datatype=XSD.nonNegativeInteger)) in g
        assert (d, VOID.triples, None) in g
        assert (d, DCAT.accessService, URIRef(PipelineConfig().sparql_endpoint)) in g


def test_missing_file_has_no_byte_size(tmp_path):
    g, _ = _write(tmp_path, _config(), files=False)
    assert (None, DCAT.byteSize, None) not in g


def test_endpoint_is_a_data_service(tmp_path):
    g, _ = _write(tmp_path, _config())
    ep = URIRef(PipelineConfig().sparql_endpoint)
    assert (ep, RDF.type, DCAT.DataService) in g
    assert (ep, DCAT.servesDataset, BASE.AOPWikiRDF) in g
    assert (ep, DCAT.endpointURL, ep) in g


def test_run_activity(tmp_path):
    g, _ = _write(tmp_path, _config(), {"xml_retrieved_from": "https://aopwiki.org/downloads/" + XML_NAME})
    run = BASE["AOPWikiRDF-2026.12.14-run"]
    assert (run, RDF.type, PROV.Activity) in g
    start = g.value(run, PROV.startedAtTime).toPython()
    end = g.value(run, PROV.endedAtTime).toPython()
    assert start.isoformat().startswith("2026-12-20T11:00:00") and end >= start
    used = set(g.objects(run, PROV.used))
    xml = BASE[XML_NAME]
    assert xml in used and URIRef(PipelineConfig().bridgedb_url) in used
    assert (xml, PAV.version, Literal("2026.12.14")) in g
    assert (xml, PAV.retrievedFrom, URIRef("https://aopwiki.org/downloads/" + XML_NAME)) in g
    assert (run, PROV.wasAssociatedWith, URIRef(COMMIT)) in g
    assert (URIRef(COMMIT), RDF.type, PROV.SoftwareAgent) in g
    assert (BASE["AOPWikiRDF-2026.12.14"], PROV.wasGeneratedBy, run) in g


def test_local_xml_has_no_retrieved_from(tmp_path):
    g, _ = _write(tmp_path, _config())
    assert (BASE[XML_NAME], PAV.retrievedFrom, None) not in g


def test_bridgedb_versions(tmp_path):
    g, _ = _write(tmp_path, _config())
    parts = set(g.objects(URIRef(PipelineConfig().bridgedb_url), DCTERMS.hasPart))
    assert len(parts) == 2  # gene and chemical databases only
    versions = {str(g.value(p, PAV.version)) for p in parts}
    assert versions == {"115", "5.0"}
    assert Literal("2025-10-01", datatype=XSD.date) in set(g.objects(None, DCTERMS.created))


def test_parse_bridgedb_ignores_junk():
    dbs = void_hcls.parse_bridgedb_databases(BRIDGEDB_LINES)
    assert [d["DATASOURCENAME"] for d in dbs] == ["Ensembl", "HMDB", "SomethingElse"]
    assert void_hcls.parse_bridgedb_databases(None) == []


@pytest.mark.parametrize("env,expected", [
    ({"GITHUB_SERVER_URL": "https://github.com", "GITHUB_REPOSITORY": "marvinm2/AOPWikiRDF",
      "GITHUB_RUN_ID": "123"}, "https://github.com/marvinm2/AOPWikiRDF/actions/runs/123"),
    ({}, None),
    ({"GITHUB_SERVER_URL": "https://github.com", "GITHUB_REPOSITORY": "a/b>",
      "GITHUB_RUN_ID": "1"}, None),
])
def test_actions_run_url(env, expected):
    assert void_hcls.actions_run_url(env) == expected


def test_constants_match_their_sources():
    """No invented facts: every constant is recorded elsewhere in the repo."""
    citation = (REPO / "CITATION.cff").read_text()
    assert void_hcls.DATASET_DOI.removeprefix("https://doi.org/") in citation
    assert void_hcls.PAPER.removeprefix("https://doi.org/") in citation
    assert void_hcls.REPOSITORY in citation
    for keyword in void_hcls.KEYWORDS:
        assert keyword in citation
    assert void_hcls.LICENSE in (REPO / "data/LICENSE-DATA").read_text()
    zenodo = (REPO / ".github/workflows/upload-to-zenodo.yml").read_text()
    for orcid, name in void_hcls.CREATORS:
        assert orcid in zenodo
        last, first = name.split()[-1], name.split()[0]
        assert f"{last}, {first}" in zenodo
    assert void_hcls.ALTERNATIVE_TITLE in zenodo
    assert re.search(r'language:\s*"eng"', zenodo)
