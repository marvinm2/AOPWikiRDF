"""Pipeline configuration dataclass."""

from dataclasses import dataclass, field
from pathlib import Path


# The three forms the assertion layer can take (config.vocabulary).
VOCABULARIES = ("legacy", "aopo", "both")


@dataclass
class PipelineConfig:
    """Pipeline configuration with production defaults.

    All fields have sensible defaults matching the current production
    constants in AOP-Wiki_XML_to_RDF_conversion.py (lines 36-43).
    """

    data_dir: Path = field(default_factory=lambda: Path("data/"))
    bridgedb_url: str = "https://webservice.bridgedb.org/Human/"
    aopwiki_xml_url: str = "https://aopwiki.org/downloads/aop-wiki-xml.gz"
    promapping_url: str = "https://proconsortium.org/download/current/promapping.txt"
    hgnc_download_url: str = (
        "https://www.genenames.org/cgi-bin/download/custom"
        "?col=gd_hgnc_id&col=gd_app_sym&col=gd_app_name"
        "&col=gd_prev_sym&col=gd_aliases&col=gd_pub_acc_ids"
        "&col=md_ensembl_id&status=Approved&format=text&submit=submit"
    )
    # VoID metadata advertisement. Defaults match the production endpoint and
    # data dump; deployments serving the data elsewhere (e.g. the versioned
    # multi-endpoint) override these so per-version VoID points at their host.
    sparql_endpoint: str = "https://aopwiki.rdf.bigcat-bioinformatics.org/sparql"
    data_dump_base: str = "https://raw.githubusercontent.com/marvinm2/AOPWikiRDF/master/data"
    # Named graphs advertised in ServiceDescription.ttl: the data, the VoID and
    # the service description itself are each loaded into their own graph.
    data_graph: str = "http://aopwiki.org/"
    void_graph: str = "http://aopwiki.org/void"
    service_description_graph: str = "http://aopwiki.org/servicedescription"
    # HCLS dataset description levels, DCAT distributions and data service, and a
    # PROV-O run activity in the VoID (#122, #123). Touches AOPWikiRDF-Void.ttl
    # only. When on, the subsets' dcat:downloadURLs to the XML source (dead
    # links) give way to the TTL distributions. Nothing is added when the XML
    # file name gives no dataset version. Off by default: the owner switches it on.
    void_hcls: bool = False
    max_retries: int = 3
    request_timeout: int = 30
    log_level: str = "INFO"
    hgnc_min_genes: int = 19000
    emit_legacy_predicates: bool = True
    filter_arr_aops: bool = False

    # BERN2 NER+EL gene mapping (Phase A: code only, flag off).
    # When enable_bern2 is True, the pipeline supplements the regex
    # gene_mapper with BERN2-derived HGNC IDs from KE/KER descriptions.
    # See prototypes/ner_el_spike/REPORT.md for the feasibility evidence.
    enable_bern2: bool = False
    bern2_url: str = "http://bern2.korea.ac.kr/plain"
    ner_cache_dir: Path = field(default_factory=lambda: Path("data/cache/bern2/"))
    # Minimum BERN2 confidence (prob) for a gene annotation to be kept.
    # The low-prob tail is dominated by entity-linking errors (HTML
    # entities, drug names, generic-word mislinks); 0.70 removes ~3% of
    # NER-only gene associations at ~90% precision. Annotations with no
    # prob are kept. Set to 0.0 to disable filtering.
    ner_min_prob: float = 0.70
    # When a BERN2 lookup fails for a KE description (the hosted API is
    # unreachable / all retries exhausted), degrade gracefully to the regex
    # genes already present in edam:data_1025 rather than unioning an empty
    # NER set (NER-04). The degraded KE keeps its regex genes intact, is
    # flagged _ner_degraded for audit, and the run logs a loud ERROR plus a
    # coverage metric. INERT unless enable_bern2 is True -- and enable_bern2
    # itself defaults False, so the default production run is byte-identical
    # regardless of this flag. Set False to restore the prior union-with-empty
    # behaviour on failure.
    ner_fallback_on_failure: bool = True

    # External-IRI labeling (Phase 8: infrastructure first, flag off).
    # When enable_iri_labels is True, the writer emits a single untagged
    # rdfs:label co-located with dc:source on external/component IRIs and on
    # minted+external predicates, sourced from the in-memory label maps
    # (no new network calls -- LABEL-02), and the pipeline writes the honest
    # label-coverage-report.json artifact (LABEL-04 / D-07). Default False
    # reproduces the prior output bytes exactly (COMPAT-01) and is NOT flipped
    # in production this phase.
    enable_iri_labels: bool = False

    # Typed dates (#143). When True, the XML-sourced dcterms:created and
    # dcterms:modified on AOPs, KERs and stressors are written as
    # "..."^^xsd:dateTime, so MAX/ORDER BY/comparisons work in SPARQL. A value
    # that is not YYYY-MM-DDThh:mm:ss stays a plain literal and is counted in
    # the log. Default False keeps the plain literals (COMPAT-01).
    typed_dates: bool = False

    # Taxon normalisation (#145). When True, taxonomy terms that carry an NCBI
    # taxid without an NCBI source (WCS_<taxid>, NCBI Taxonomy Browser URLs) are
    # written as ncbitaxon:<taxid>, and the writer emits one taxon node per IRI.
    # WikiUser_<n> terms stay strings. Default False keeps the output unchanged
    # (COMPAT-01); the taxonomy count in data/taxonomy-report.json runs always.
    normalise_taxa: bool = False

    # Per-AOP KER assessments (#152). AOP-Wiki rates a KER's weight of evidence,
    # quantitative understanding and adjacency per AOP, and the same KER gets
    # different calls in different AOPs. When True, the writer emits one
    # aopo:KeyEventRelationshipAssessment node per AOP-KER pair carrying the
    # three calls. Default False keeps the output unchanged (COMPAT-01).
    ker_assessments: bool = False

    # Classes on the InChIKey and CompTox nodes (#133). When True, the nodes that
    # chemicals link to with cheminf:000059 and cheminf:000568 are typed with those
    # CHEMINF identifier classes, as the other chemical xref nodes are. Only adds
    # triples. Default False keeps the output unchanged (COMPAT-01).
    type_xref_nodes: bool = False

    # AOPO terms (#152 follow-on). When True the writer additionally emits the
    # AOP Ontology terms listed in vocab/aopo-terms.tsv: an owl:equivalentClass /
    # owl:equivalentProperty link from every aopo: term already in use to its OBO
    # PURL, the AOPO value individuals, and AOPO predicates alongside the borrowed
    # NCIt/EDAM/PATO/NCBITaxon IRIs and the lowerCamelCase aopo: names. Purely
    # additive, except that a KER assessment carries the value individual instead of
    # the string. Default False keeps the
    # output unchanged (COMPAT-01).
    aopo_terms: bool = False
    # Append to the VoID which AOPO version vocab/aopo-terms.tsv was built from
    # (#178, rdf/aopo_provenance.py). Only with aopo_terms. Default False.
    aopo_void_provenance: bool = False

    # Cited publications (#115, #182). When True, the DOIs and PubMed IDs in the
    # reference sections of AOPs, KEs and KERs become one bibo:Document node per
    # publication, linked from each citing record with dcterms:references. No
    # network; the text block from aopo_terms stays. Default False keeps the
    # output unchanged (COMPAT-01).
    reference_nodes: bool = False

    # Which vocabulary the assertion layer carries (T18, amended 2026-12-10).
    # Requires aopo_terms for anything but "legacy":
    #   "legacy" -- today's output: the http://aopkb.org/aop_ontology# names only.
    #   "aopo"   -- AOPO OBO PURLs only. The main file is rewritten after writing
    #               so that every aopo: IRI becomes the AOPO term it stands for,
    #               per vocab/aopo-terms.tsv (rdf/obo_iris.py). Breaks consumers
    #               that query the aopo: names.
    #   "both"   -- the AOPO assertion beside the legacy one, for the transition
    #               window: consumers keep working without a reasoner, and the
    #               literals that the "aopo" rewrite cannot carry (a literal on an
    #               AOPO object property) stay on their legacy predicate, so no
    #               AOP-Wiki value is dropped. Roughly +90k triples.
    # Default "legacy" keeps the output unchanged (COMPAT-01).
    vocabulary: str = "legacy"

    # Form of dc:identifier on AOPs, KEs and KERs (#132):
    #   "iri"   -- today's output: the subject's own IRI, which adds no
    #              information and reads as a KE -> KE link to schema miners.
    #   "curie" -- a literal CURIE ("aop.events:10"), as genes and proteins have.
    #   "both"  -- the two, for the transition window: queries that join on the
    #              IRI form (four SNORQL examples) keep working.
    # Default "iri" keeps the output unchanged (COMPAT-01).
    dc_identifier: str = "iri"

    # Back-compatible alias for vocabulary == "aopo" (the original --obo-iris
    # flag). Set either one; __post_init__ keeps the two in step.
    obo_iris: bool = False

    # Graded cross-reference links (#168). When True, no owl:sameAs is written
    # anywhere and every cross-reference gets one of two SKOS tiers
    # (mapping/xref_tiers.py): skos:exactMatch where a source confirms a
    # same-scope one-to-one link (gene -> NCBI Gene / Ensembl, PRO "exact", a
    # chemical target with the same InChIKey), skos:closeMatch for the rest
    # (gene -> UniProt after the reviewed-entry filter, PRO "is_a", other
    # chemical targets). The CAS node loses rdf:type CHEMINF_000446 and the
    # identifiers.org -> purl.uniprot.org link keeps only rdfs:seeAlso.
    # emit_legacy_predicates then means: also write the legacy skos:exactMatch on
    # closeMatch pairs that are one-to-one within their namespace (the 12-week
    # transition). Default False keeps the output unchanged (COMPAT-01).
    xref_tiers: bool = False
    # URL of the human reviewed UniProt entries with their HGNC ids, used by
    # the gene -> UniProt filter under xref_tiers.
    uniprot_reviewed_url: str = (
        "https://rest.uniprot.org/uniprotkb/stream"
        "?query=organism_id:9606+AND+reviewed:true"
        "&fields=accession,xref_hgnc,gene_primary&format=tsv"
    )
    # Cache of the InChIKey lookups (UniChem, Wikidata) that decide which
    # chemical targets get skos:exactMatch. Committed with the data, like the
    # BERN2 cache, so a failed lookup keeps the last answer.
    xref_cache_path: Path = field(
        default_factory=lambda: Path("data/cache/xref/inchikey-lookups.json"))
    # Answer the InChIKey lookups from the cache only (no network).
    xref_cache_only: bool = False
    # Protein Ontology links from HGNC only (#114). When True, only the PR -> HGNC
    # rows of promapping.txt are kept, plus the exact PR -> UniProtKB rows (a
    # species-specific term to its own accession, e.g. PR:Q12809 -> Q12809); the
    # PR -> NCBIGene and is_a PR -> UniProtKB rows (any species) are dropped.
    # Human UniProt comes through the gene -> reviewed
    # UniProt step under xref_tiers. Default False keeps the output unchanged
    # (COMPAT-01).
    pro_hgnc_only: bool = False

    # Local-iteration knob, NOT for production. HGNC gene mapping is ~99% of the
    # pipeline wall clock (1871s of a 1894s full run) and the main RDF file does
    # not depend on it, so skipping it turns a ~32 minute run into well under a
    # minute while schema work is in progress. Drops the "HGNC Gene Mapping" and
    # "Write Genes RDF" stages, so AOPWikiRDF-Genes.ttl is NOT written and the
    # main file carries no gene rdfs:label. Default False runs every stage.
    skip_gene_mapping: bool = False

    # Pinned-snapshot knob (COMPAT-01). When set, _stage_parse reads this XML
    # file (gunzip if .gz) instead of downloading config.aopwiki_xml_url, so the
    # COMPAT gate can regenerate the pipeline deterministically against a
    # committed snapshot rather than date.today() + a live network fetch.
    # Default None keeps the current network download path -- byte-identical to
    # prior production output (A1).
    xml_file: Path | None = None

    def __post_init__(self):
        """Ensure path-typed fields are Path objects."""
        if isinstance(self.data_dir, str):
            self.data_dir = Path(self.data_dir)
        if isinstance(self.ner_cache_dir, str):
            self.ner_cache_dir = Path(self.ner_cache_dir)
        if isinstance(self.xref_cache_path, str):
            self.xref_cache_path = Path(self.xref_cache_path)
        if isinstance(self.xml_file, str):
            self.xml_file = Path(self.xml_file)
        # obo_iris is the older spelling of vocabulary == "aopo"; accept either.
        if self.vocabulary not in VOCABULARIES:
            raise ValueError(
                f"vocabulary must be one of {sorted(VOCABULARIES)}, not {self.vocabulary!r}")
        if self.dc_identifier not in ("iri", "both", "curie"):
            raise ValueError(
                f"dc_identifier must be iri, both or curie, not {self.dc_identifier!r}")
        if self.obo_iris and self.vocabulary == "legacy":
            self.vocabulary = "aopo"
        self.obo_iris = self.vocabulary == "aopo"
