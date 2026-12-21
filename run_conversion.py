#!/usr/bin/env python3
"""Wrapper script for AOP-Wiki RDF conversion.

Constructs a PipelineConfig from CLI arguments and calls the pipeline
main() function. No exec(), no string replacement.
"""

import argparse
from pathlib import Path

from aopwiki_rdf.config import PipelineConfig
from aopwiki_rdf.pipeline import main


def build_config(argv=None):
    """Parse CLI arguments and construct a PipelineConfig.

    Testability-only helper: builds the argument parser, parses ``argv``
    (or ``sys.argv`` when None), and returns the constructed PipelineConfig.
    Does NOT run the pipeline -- callers that want to run it should pass the
    returned config to ``main()`` (see ``cli()``).
    """
    parser = argparse.ArgumentParser(
        description="Run AOP-Wiki XML to RDF conversion"
    )
    parser.add_argument(
        "--output-dir",
        default="data/",
        help="Output directory for generated files (default: data/)",
    )
    parser.add_argument(
        "--log-level",
        default="INFO",
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
        help="Logging level (default: INFO)",
    )
    parser.add_argument(
        "--enable-bern2",
        action="store_true",
        help=(
            "Enable BERN2 NER+EL gene enrichment of Key Event descriptions. "
            "Requires a warm cache at data/cache/bern2/ (see "
            "scripts/warm_bern2_cache.py) -- without one the first run "
            "annotates the full corpus inline over the hosted API."
        ),
    )
    parser.add_argument(
        "--bern2-cache-only",
        action="store_true",
        help=(
            "With --enable-bern2, answer BERN2 lookups from data/cache/bern2/ "
            "only and never call the hosted API. Uncached texts fall back to "
            "the regex genes. For runs while the BERN2 API is down."
        ),
    )
    parser.add_argument(
        "--enable-iri-labels",
        action="store_true",
        help=(
            "Enable external-IRI labeling: emit a single untagged rdfs:label "
            "co-located with dc:source on external/component IRIs, sourced "
            "from in-memory label maps (no new network calls). OFF by default "
            "until the production flip -- the default (flag-off) run stays "
            "byte-identical to current output."
        ),
    )
    parser.add_argument(
        "--typed-dates",
        action="store_true",
        help=(
            "Write dcterms:created/modified on AOPs, KERs and stressors as "
            "xsd:dateTime literals instead of plain strings. Values not in "
            "YYYY-MM-DDThh:mm:ss form stay plain. OFF by default."
        ),
    )
    parser.add_argument(
        "--normalise-taxa",
        action="store_true",
        help=(
            "Write taxonomy terms that carry an NCBI taxid (WCS_<taxid>, NCBI "
            "Taxonomy Browser URLs) as ncbitaxon:<taxid> IRIs instead of strings, "
            "with one taxon node per IRI. WikiUser_<n> terms stay strings. OFF by default."
        ),
    )
    parser.add_argument(
        "--ker-assessments",
        action="store_true",
        help=(
            "Write the per-AOP calls on each key event relationship (weight of "
            "evidence, quantitative understanding, adjacency) on one "
            "aopo:KeyEventRelationshipAssessment node per AOP-KER pair. "
            "OFF by default."
        ),
    )
    parser.add_argument(
        "--type-xref-nodes",
        action="store_true",
        help=(
            "Give the InChIKey and CompTox nodes a class (cheminf:000059, "
            "cheminf:000568), as the other chemical cross-reference nodes have. "
            "Only adds triples. OFF by default."
        ),
    )
    parser.add_argument(
        "--aopo-terms",
        action="store_true",
        help=(
            "Write the AOP Ontology terms in vocab/aopo-terms.tsv: equivalence "
            "links from the aopo: terms already in use to their OBO PURLs, the "
            "AOPO value individuals, and AOPO predicates alongside the borrowed "
            "NCIt/EDAM/PATO/NCBITaxon IRIs. Additive, except that a KER assessment "
            "carries the individual instead of the string. OFF by default."
        ),
    )
    parser.add_argument(
        "--reference-nodes",
        action="store_true",
        help=(
            "Write one node per publication cited by an AOP, KE or KER (from the "
            "DOIs and PubMed IDs in the reference sections) and link it with "
            "dcterms:references. No network calls. OFF by default."
        ),
    )
    parser.add_argument(
        "--aopo-void-provenance",
        action="store_true",
        help=(
            "Record in the VoID the AOPO version vocab/aopo-terms.tsv was built "
            "from (pav:importedFrom its version IRI). Requires --aopo-terms. "
            "OFF by default."
        ),
    )
    parser.add_argument(
        "--vocabulary",
        choices=("legacy", "aopo", "both"),
        default="legacy",
        help=(
            "Which vocabulary the assertion layer carries; anything but legacy "
            "requires --aopo-terms. legacy (default): the "
            "http://aopkb.org/aop_ontology# names only, as today. aopo: every "
            "aopo: IRI becomes its AOPO OBO PURL (aopo:has_key_event -> "
            "AOPO:0100031), per vocab/aopo-terms.tsv, which breaks queries "
            "written for the aopo: names. both: the AOPO assertion beside the "
            "legacy one, for the transition window, so consumers can be ported "
            "one at a time and no AOP-Wiki value is dropped (~+90k triples)."
        ),
    )
    parser.add_argument(
        "--obo-iris",
        action="store_true",
        help="The older spelling of --vocabulary aopo.",
    )
    parser.add_argument(
        "--void-hcls",
        action="store_true",
        help=(
            "Add to AOPWikiRDF-Void.ttl the HCLS summary/version/distribution "
            "levels, DCAT distributions and data service, and a PROV-O run "
            "activity (#122, #123). Off by default; the data files are unchanged."
        ),
    )
    parser.add_argument(
        "--xref-tiers",
        action="store_true",
        help=(
            "Write cross-references as two SKOS tiers instead of owl:sameAs "
            "(#168): skos:exactMatch for gene -> NCBI Gene/Ensembl, PRO 'exact' "
            "rows and InChIKey-identical chemical targets; skos:closeMatch for "
            "gene -> reviewed UniProt entries, PRO 'is_a' rows and other chemical "
            "targets. OFF by default."
        ),
    )
    parser.add_argument(
        "--no-legacy-exactmatch",
        action="store_true",
        help=(
            "With --xref-tiers: do not write the legacy skos:exactMatch beside "
            "skos:closeMatch on one-to-one pairs (ends the transition window). "
            "Without --xref-tiers: write only owl:sameAs, no skos:exactMatch."
        ),
    )
    parser.add_argument(
        "--xref-cache-only",
        action="store_true",
        help=(
            "With --xref-tiers: answer the chemical InChIKey lookups from "
            "data/cache/xref/ only, without calling UniChem or Wikidata."
        ),
    )
    parser.add_argument(
        "--pro-hgnc-only",
        action="store_true",
        help=(
            "Keep only the PR -> HGNC rows of promapping.txt, plus the exact PR -> "
            "UniProtKB rows (a species-specific term to its own accession); drop "
            "PR -> NCBIGene and the is_a PR -> UniProtKB rows, which come from every "
            "species (#114). OFF by default."
        ),
    )
    parser.add_argument(
        "--dc-identifier",
        choices=("iri", "both", "curie"),
        default="iri",
        help=(
            "Form of dc:identifier on AOPs, KEs and KERs (#132). iri (default): "
            "the subject's own IRI, as today. curie: a literal CURIE such as "
            "\"aop.events:10\". both: the two, for the transition window."
        ),
    )
    parser.add_argument(
        "--skip-gene-mapping",
        action="store_true",
        help=(
            "Skip HGNC gene mapping and the genes RDF file. Local iteration only: "
            "gene mapping is ~99%% of the run time and the main RDF does not need "
            "it, so a schema-only build takes seconds instead of ~32 minutes. "
            "AOPWikiRDF-Genes.ttl is NOT written. OFF by default."
        ),
    )
    parser.add_argument(
        "--xml-file",
        default=None,
        help=(
            "Path to a committed AOP-Wiki XML snapshot (.xml or .gz). When set, "
            "the parse stage SKIPS the network download and reads this file "
            "instead (gunzip if .gz). Used by the COMPAT closing gate to "
            "regenerate the pipeline against a pinned snapshot. Default None = "
            "unchanged network behavior, byte-identical to current output."
        ),
    )

    args = parser.parse_args(argv)
    vocabulary = "aopo" if args.obo_iris else args.vocabulary
    if args.obo_iris and args.vocabulary not in ("legacy", "aopo"):
        parser.error(f"--obo-iris and --vocabulary {args.vocabulary} ask for two vocabularies")
    if args.aopo_void_provenance and not args.aopo_terms:
        parser.error("--aopo-void-provenance requires --aopo-terms")
    if vocabulary != "legacy" and not args.aopo_terms:
        parser.error(f"--vocabulary {vocabulary} requires --aopo-terms")

    return PipelineConfig(
        data_dir=Path(args.output_dir),
        log_level=args.log_level,
        enable_bern2=args.enable_bern2,
        **({"bern2_url": ""} if args.bern2_cache_only else {}),
        enable_iri_labels=args.enable_iri_labels,
        typed_dates=args.typed_dates,
        normalise_taxa=args.normalise_taxa,
        ker_assessments=args.ker_assessments,
        type_xref_nodes=args.type_xref_nodes,
        aopo_terms=args.aopo_terms,
        reference_nodes=args.reference_nodes,
        aopo_void_provenance=args.aopo_void_provenance,
        vocabulary=vocabulary,
        void_hcls=args.void_hcls,
        xref_tiers=args.xref_tiers,
        emit_legacy_predicates=not args.no_legacy_exactmatch,
        xref_cache_only=args.xref_cache_only,
        pro_hgnc_only=args.pro_hgnc_only,
        dc_identifier=args.dc_identifier,
        skip_gene_mapping=args.skip_gene_mapping,
        xml_file=Path(args.xml_file) if args.xml_file else None,
    )


def cli():
    config = build_config()
    main(config)


if __name__ == "__main__":
    cli()
