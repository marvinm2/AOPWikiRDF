"""Graded SKOS cross-reference links (#168, --xref-tiers)."""

import datetime
import json
from unittest import mock

import pytest
from rdflib import Graph, Namespace, URIRef
from rdflib.namespace import OWL, RDF

from aopwiki_rdf.config import PipelineConfig
from aopwiki_rdf.mapping import xref_tiers as xt
from aopwiki_rdf.mapping.protein_ontology import download_and_parse_promapping
from aopwiki_rdf.rdf.writer import write_enriched_rdf, write_genes_rdf

SKOS = Namespace("http://www.w3.org/2004/02/skos/core#")
CHEMINF = Namespace("http://semanticscience.org/resource/CHEMINF_")
IDO = "https://identifiers.org/"


# --- helpers ---------------------------------------------------------------


def test_flag_insensitive_inchikey():
    std = "IISBACLAFKSPIT-UHFFFAOYSA-N"
    non_std = "IISBACLAFKSPIT-UHFFFAOYNA-N"
    assert xt.flag_insensitive_inchikey("inchikey:" + std) == std
    assert xt.flag_insensitive_inchikey(non_std) == std
    assert xt.flag_insensitive_inchikey("inchikey:None") is None
    assert xt.flag_insensitive_inchikey(None) is None


def test_normalise_hmdb():
    assert xt.normalise_hmdb("HMDB00123") == "HMDB0000123"
    assert xt.normalise_hmdb("HMDB0000123") == "HMDB0000123"
    assert xt.normalise_hmdb("not-hmdb") == "not-hmdb"


def test_split_links_legacy_only_when_on():
    links = [xt.Link("a:1", xt.EXACT), xt.Link("b:1", xt.CLOSE, True),
             xt.Link("b:2", xt.CLOSE, False)]
    assert xt.split_links(links, legacy_on=True) == (["a:1", "b:1"], ["b:1", "b:2"])
    assert xt.split_links(links, legacy_on=False) == (["a:1"], ["b:1", "b:2"])


# --- genes -----------------------------------------------------------------

UNIPROT_TSV = (
    "Entry\tHGNC\tGene Names (primary)\n"
    "P04637\tHGNC:11998;\tTP53\n"
    "Q12791\tHGNC:6284;\tKCNMA1\n"
    "P62805\tHGNC:4781;HGNC:4782;\tH4C1\n"
    "Q96P20\tHGNC:16400;\tNLRP3\n"
)


def _uniprot(tmp_path):
    path = tmp_path / "u.tsv"
    path.write_text(UNIPROT_TSV, encoding="utf-8")
    return xt.load_uniprot_reviewed(path)


def test_load_uniprot_reviewed(tmp_path):
    acc_to_hgnc, hgnc_to_acc = _uniprot(tmp_path)
    assert acc_to_hgnc["P62805"] == {"4781", "4782"}
    assert hgnc_to_acc["4782"] == ["P62805"]


def test_filter_gene_uniprot_keeps_own_reviewed_and_fills(tmp_path):
    acc_to_hgnc, hgnc_to_acc = _uniprot(tmp_path)
    geneiddict = {
        # KCNMA1: one reviewed own product among TrEMBL noise
        "hgnc:6284": ["ncbigene:3778", "uniprot:Q12791", "uniprot:A0A0A0", "uniprot:B4DX"],
        # TP53 also given a protein that belongs to another gene
        "hgnc:11998": ["ncbigene:7157", "uniprot:P04637", "uniprot:Q12791"],
        # NLRP3: BridgeDb returns only TrEMBL -> filled from UniProt
        "hgnc:16400": ["uniprot:X9ZZZ9"],
        # no reviewed entry at all
        "hgnc:1": ["ensembl:ENSG1", "uniprot:Q0"],
    }
    out, listofuniprot, stats = xt.filter_gene_uniprot(geneiddict, acc_to_hgnc, hgnc_to_acc)
    assert out["hgnc:6284"] == ["ncbigene:3778", "uniprot:Q12791"]
    assert out["hgnc:11998"] == ["ncbigene:7157", "uniprot:P04637"]
    assert out["hgnc:16400"] == ["uniprot:Q96P20"]
    assert out["hgnc:1"] == ["ensembl:ENSG1"]
    assert stats["filled"] == ["hgnc:16400"]
    assert stats["genes_without_uniprot"] == ["hgnc:1"]
    assert listofuniprot == ["uniprot:Q12791", "uniprot:P04637", "uniprot:Q96P20"]
    assert geneiddict["hgnc:6284"][2] == "uniprot:A0A0A0"  # input untouched


def test_tier_gene_links():
    links = xt.tier_gene_links({
        "hgnc:1": ["ncbigene:1", "ensembl:E1", "uniprot:P1"],
        "hgnc:2": ["ncbigene:2", "uniprot:P2", "uniprot:P3"],   # two proteins
        "hgnc:3": ["uniprot:H4"], "hgnc:4": ["uniprot:H4"],      # shared histone
    })
    assert links["hgnc:1"] == [xt.Link("ncbigene:1", xt.EXACT), xt.Link("ensembl:E1", xt.EXACT),
                               xt.Link("uniprot:P1", xt.CLOSE, True)]
    assert all(not l.legacy for l in links["hgnc:2"] if l.predicate == xt.CLOSE)
    assert links["hgnc:3"] == [xt.Link("uniprot:H4", xt.CLOSE, False)]


# --- Protein Ontology --------------------------------------------------------

PROMAPPING = (
    "PR:000000001\tHGNC:1234\texact\n"
    "PR:000000001\tUniProtKB:P11111\tis_a\n"
    "PR:000000002\tUniProtKB:P37173, Leu-308, CHEBI:50342\texact\n"
    "PR:000000002\tNCBIGene:7048\tis_a\n"
)


def _parse_pro(tmp_path, skip):
    (tmp_path / "promapping.txt").write_text(PROMAPPING, encoding="utf-8")
    with mock.patch("aopwiki_rdf.mapping.protein_ontology.fetch_to_file",
                    side_effect=OSError("offline")), \
            mock.patch("aopwiki_rdf.mapping.protein_ontology.time.sleep"):
        return download_and_parse_promapping(
            promapping_url="https://example.invalid/promapping.txt",
            data_dir=tmp_path, prolist=["pr:000000001", "pr:000000002"],
            max_retries=1, skip_modified_forms=skip)


def test_promapping_records_column_3_and_skips_modified_forms(tmp_path):
    result = _parse_pro(tmp_path, skip=True)
    assert result["prodict"] == {"pr:000000001": ["hgnc:1234", "uniprot:P11111"],
                                 "pr:000000002": ["ncbigene:7048"]}
    assert result["pro_match_type"]["pr:000000001"] == {"hgnc:1234": "exact",
                                                        "uniprot:P11111": "is_a"}
    links = xt.tier_pr_links(result["prodict"], result["pro_match_type"])
    assert links["pr:000000001"] == [xt.Link("hgnc:1234", xt.EXACT),
                                     xt.Link("uniprot:P11111", xt.CLOSE, True)]


def test_promapping_without_skip_keeps_old_behaviour(tmp_path):
    result = _parse_pro(tmp_path, skip=False)
    assert result["prodict"]["pr:000000002"] == ["uniprot:P37173", "ncbigene:7048"]


# --- chemicals -------------------------------------------------------------

BPA_KEY = "IISBACLAFKSPIT-UHFFFAOYSA-N"


def _chem_result():
    chedict = {
        "c1": {"dc:identifier": "cas:80-05-7", "cheminf:000059": "inchikey:" + BPA_KEY,
               "cheminf:000407": ["chebi:33216", "chebi:33216"],
               "cheminf:000140": ["pubchem.compound:6623", "pubchem.compound:999"],
               "cheminf:000408": ["hmdb:HMDB32133"],
               "cheminf:000567": ["wikidata:Q298491"],
               "cheminf:000405": ["chemspider:6371"]},
        "c2": {"dc:identifier": "cas:7439-92-1", "cheminf:000059": "inchikey:None",
               "cheminf:000407": ["chebi:46961", "chebi:25016"],
               "cheminf:000409": ["kegg.compound:C12144", "kegg.compound:D00001"]},
    }
    return {"chedict": chedict}


def test_clean_chemical_targets():
    chem_result = _chem_result()
    excluded = xt.clean_chemical_targets(
        chem_result, {"cas:7439-92-1": {"chebi:46961": "wrong",
                                        "kegg.compound:C12144": "wrong"}})
    c1, c2 = chem_result["chedict"]["c1"], chem_result["chedict"]["c2"]
    assert c1["cheminf:000407"] == ["chebi:33216"]
    assert c1["cheminf:000408"] == ["hmdb:HMDB0032133"]
    assert c2["cheminf:000407"] == ["chebi:25016"]
    assert c2["cheminf:000409"] == ["kegg.drug:D00001"]
    assert {e["target"] for e in excluded} == {"chebi:46961", "kegg.compound:C12144"}
    assert "chebi:46961" not in chem_result["listofchebi"]
    assert chem_result["listofkegg"] == ["kegg.drug:D00001"]


def test_excluded_pair_reported_once():
    chem_result = _chem_result()
    chem_result["chedict"]["c2"]["cheminf:000407"].append("chebi:46961")  # BridgeDb repeats it
    excluded = xt.clean_chemical_targets(chem_result, {"cas:7439-92-1": {"chebi:46961": "wrong"}})
    assert excluded == [{"cas": "cas:7439-92-1", "target": "chebi:46961", "reason": "wrong"}]


def test_tier_chemical_links_uses_inchikey_identity():
    chem_result = _chem_result()
    xt.clean_chemical_targets(chem_result, {})
    verified = {BPA_KEY: {"chebi:33216", "pubchem.compound:6623", "hmdb:HMDB0032133"}}
    wikidata = {"wikidata:Q298491": {BPA_KEY}}
    links = xt.tier_chemical_links(chem_result["chedict"], verified, wikidata)
    by_target = {l.target: l for l in links["cas:80-05-7"]}
    assert by_target["chebi:33216"].predicate == xt.EXACT
    assert by_target["pubchem.compound:6623"].predicate == xt.EXACT
    assert by_target["wikidata:Q298491"].predicate == xt.EXACT
    # a second PubChem CID: not verified, and not 1:1 in its namespace
    assert by_target["pubchem.compound:999"] == xt.Link("pubchem.compound:999", xt.CLOSE, False)
    # ChemSpider is not in UniChem: closeMatch, legacy because it is 1:1
    assert by_target["chemspider:6371"] == xt.Link("chemspider:6371", xt.CLOSE, True)
    # no AOP-Wiki InChIKey: nothing can be verified
    assert all(l.predicate == xt.CLOSE for l in links["cas:7439-92-1"])


def test_lookup_structure_ids_uses_and_keeps_cache(tmp_path):
    cache_path = tmp_path / "cache.json"
    today = datetime.date(2026, 12, 10)
    chedict = _chem_result()["chedict"]
    with mock.patch.object(xt, "_unichem_lookup", return_value=["chebi:33216"]) as uc, \
            mock.patch.object(xt, "_wikidata_lookup",
                              return_value={"Q298491": [BPA_KEY]}):
        verified, wikidata, stats = xt.lookup_structure_ids(chedict, cache_path, today=today)
    assert uc.call_count == 1
    assert verified[BPA_KEY] == {"chebi:33216"}
    assert wikidata["wikidata:Q298491"] == {BPA_KEY}
    # A later run whose lookups all fail keeps the cached answers.
    with mock.patch.object(xt, "_unichem_lookup", return_value=None), \
            mock.patch.object(xt, "_wikidata_lookup", return_value=None):
        verified, wikidata, stats = xt.lookup_structure_ids(
            chedict, cache_path, today=today + datetime.timedelta(days=60))
    assert verified[BPA_KEY] == {"chebi:33216"}
    assert stats["unichem_failed"] == 1
    assert json.loads(cache_path.read_text())["unichem"][BPA_KEY]["fetched"] == "2026-12-10"


# --- writers ---------------------------------------------------------------


def _graph(path):
    g = Graph()
    g.parse(path, format="turtle")
    return g


@pytest.mark.parametrize("legacy", [True, False])
def test_enriched_writer_tiers(tmp_path, legacy):
    chem_result = _chem_result()
    xt.clean_chemical_targets(chem_result, {})
    verified = {BPA_KEY: {"chebi:33216"}}
    chem_links = xt.tier_chemical_links(chem_result["chedict"], verified, {})
    prodict = {"pr:000000001": ["hgnc:1234", "uniprot:P11111"]}
    pro_links = xt.tier_pr_links(prodict, {"pr:000000001": {"hgnc:1234": "exact"}})
    out = tmp_path / "AOPWikiRDF-Enriched.ttl"
    write_enriched_rdf(str(out), {
        "chedict": chem_result["chedict"],
        "bioobjdict": {"b1": {"dc:identifier": "pr:000000001"}},
        "prodict": prodict, "chem_links": chem_links, "pro_links": pro_links,
    }, config=PipelineConfig(xref_tiers=True, emit_legacy_predicates=legacy))
    g = _graph(out)
    assert not list(g.triples((None, OWL.sameAs, None)))
    cas = URIRef(IDO + "cas/80-05-7")
    chebi = URIRef(IDO + "chebi/CHEBI:33216")
    chemspider = URIRef(IDO + "chemspider/6371")
    assert (cas, SKOS.exactMatch, chebi) in g
    assert (cas, SKOS.closeMatch, chemspider) in g
    assert ((cas, SKOS.exactMatch, chemspider) in g) is legacy
    assert (cas, SKOS.exactMatch, URIRef(IDO + "pubchem.compound/999")) not in g
    assert (URIRef(IDO + "cas/7439-92-1"), SKOS.closeMatch,
            URIRef(IDO + "kegg.drug/D00001")) in g
    pr = URIRef("http://purl.obolibrary.org/obo/PR_000000001")
    assert (pr, SKOS.exactMatch, URIRef(IDO + "hgnc/1234")) in g
    assert (pr, SKOS.closeMatch, URIRef(IDO + "uniprot/P11111")) in g


def test_genes_writer_tiers(tmp_path):
    geneiddict = {"hgnc:11998": ["ncbigene:7157", "ensembl:ENSG00000141510",
                                 "uniprot:P04637"]}
    out = tmp_path / "AOPWikiRDF-Genes.ttl"
    write_genes_rdf(str(out), {
        "kedict": {}, "kerdict": {}, "hgnclist": ["hgnc:11998"],
        "geneiddict": geneiddict, "listofentrez": ["ncbigene:7157"],
        "listofensembl": ["ensembl:ENSG00000141510"], "listofuniprot": ["uniprot:P04637"],
        "gene_links": xt.tier_gene_links(geneiddict), "symbol_lookup": {"11998": "TP53"},
    }, config=PipelineConfig(xref_tiers=True, emit_legacy_predicates=False))
    g = _graph(out)
    gene = URIRef(IDO + "hgnc/11998")
    assert not list(g.triples((None, OWL.sameAs, None)))
    assert (gene, SKOS.exactMatch, URIRef(IDO + "ncbigene/7157")) in g
    assert (gene, SKOS.exactMatch, URIRef(IDO + "ensembl/ENSG00000141510")) in g
    assert (gene, SKOS.closeMatch, URIRef(IDO + "uniprot/P04637")) in g
    assert (gene, SKOS.exactMatch, URIRef(IDO + "uniprot/P04637")) not in g
