# SPARQL Example Queries for AOP-Wiki RDF

This document provides curated SPARQL queries for querying the AOP-Wiki RDF dataset. These queries are designed to work against the current schema using SKOS cross-references (`skos:exactMatch|skos:closeMatch`, see `docs/schema.md`) and numeric HGNC identifiers.

## SPARQL Endpoint

The public SPARQL endpoint is available at:

```
https://aopwiki.rdf.bigcat-bioinformatics.org/sparql/
```

You can also run these queries against a local Virtuoso instance loaded with the AOP-Wiki RDF files. See the project README for local setup instructions.

## Prefix Declarations

Most queries below use these common prefixes:

```sparql
PREFIX aopo: <http://aopkb.org/aop_ontology#>
PREFIX dc: <http://purl.org/dc/elements/1.1/>
PREFIX dcterms: <http://purl.org/dc/terms/>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
PREFIX foaf: <http://xmlns.com/foaf/0.1/>
PREFIX owl: <http://www.w3.org/2002/07/owl#>
PREFIX edam: <http://edamontology.org/>
PREFIX cheminf: <http://semanticscience.org/resource/CHEMINF_>
PREFIX nci: <http://ncicb.nci.nih.gov/xml/owl/EVS/Thesaurus.owl#>
PREFIX ncbitaxon: <http://purl.bioontology.org/ontology/NCBITAXON/>
PREFIX hgnc: <https://identifiers.org/hgnc/>
PREFIX cas: <https://identifiers.org/cas/>
```

---

## 1. List All Adverse Outcome Pathways

Retrieve all AOPs with their titles and page links.

```sparql
SELECT ?aop ?title ?page
WHERE {
  ?aop a aopo:AdverseOutcomePathway ;
       dc:title ?title ;
       foaf:page ?page .
}
ORDER BY ?aop
```

## 2. Get Key Events for a Specific AOP

Find all Key Events belonging to AOP 12, including their titles.

```sparql
SELECT ?ke ?keTitle
WHERE {
  <https://identifiers.org/aop/12> aopo:has_key_event ?ke .
  ?ke dc:title ?keTitle .
}
ORDER BY ?ke
```

## 3. Find AOPs Associated with a Specific Chemical by CAS Number

Search for AOPs linked to Bisphenol A (CAS 80-05-7) through stressors.

```sparql
SELECT DISTINCT ?aop ?aopTitle ?stressor ?chemName
WHERE {
  ?chem a cheminf:000000 ;
        dc:title ?chemName ;
        cheminf:000446 "80-05-7" .
  ?stressor aopo:has_chemical_entity ?chem .
  ?aop a aopo:AdverseOutcomePathway ;
       nci:C54571 ?stressor ;
       dc:title ?aopTitle .
}
ORDER BY ?aop
```

## 4. Get Gene Associations for a Key Event

Find genes mapped to Key Event 888 from text mining of its description.

```sparql
SELECT ?gene ?geneLabel
WHERE {
  <https://identifiers.org/aop.events/888> edam:data_1025 ?gene .
  ?gene rdfs:label ?geneLabel .
}
ORDER BY ?geneLabel
```

## 5. List All Key Event Relationships with Upstream and Downstream Events

```sparql
SELECT ?ker ?upstreamKE ?upstreamTitle ?downstreamKE ?downstreamTitle
WHERE {
  ?ker a aopo:KeyEventRelationship ;
       aopo:has_upstream_key_event ?upstreamKE ;
       aopo:has_downstream_key_event ?downstreamKE .
  ?upstreamKE dc:title ?upstreamTitle .
  ?downstreamKE dc:title ?downstreamTitle .
}
ORDER BY ?ker
LIMIT 100
```

## 6. Find Chemicals with Cross-References to External Databases

List chemicals that have cross-references to external identifiers (from `AOPWikiRDF-Enriched.ttl`).

```sparql
SELECT ?chemical ?chemName (GROUP_CONCAT(DISTINCT ?xref; separator=", ") AS ?crossRefs)
WHERE {
  ?chemical a cheminf:000000 ;
            dc:title ?chemName .
  ?chemical skos:exactMatch|skos:closeMatch ?xref .
}
GROUP BY ?chemical ?chemName
ORDER BY ?chemName
LIMIT 50
```

## 7. Count Entities by Type

Get counts of all major entity types in the dataset.

```sparql
SELECT
  (COUNT(DISTINCT ?aop) AS ?AOPs)
  (COUNT(DISTINCT ?ke) AS ?KeyEvents)
  (COUNT(DISTINCT ?ker) AS ?KERs)
  (COUNT(DISTINCT ?stressor) AS ?Stressors)
  (COUNT(DISTINCT ?chemical) AS ?Chemicals)
WHERE {
  { ?aop a aopo:AdverseOutcomePathway }
  UNION { ?ke a aopo:KeyEvent }
  UNION { ?ker a aopo:KeyEventRelationship }
  UNION { ?stressor a nci:C54571 }
  UNION { ?chemical a cheminf:000000 }
}
```

## 8. Find AOPs by Taxonomic Applicability

Find AOPs applicable to a specific species (e.g., Homo sapiens, NCBI Taxon 9606).

```sparql
SELECT DISTINCT ?aop ?aopTitle ?speciesName
WHERE {
  ?aop a aopo:AdverseOutcomePathway ;
       dc:title ?aopTitle ;
       aopo:has_key_event ?ke .
  ?ke ncbitaxon:131567 ?taxon .
  ?taxon a ncbitaxon:131567 ;
         dc:title ?speciesName .
  FILTER(CONTAINS(?speciesName, "Homo sapiens"))
}
ORDER BY ?aop
```

## 9. Find HGNC Genes with Their Cross-Reference Identifiers

List HGNC genes and their mapped Entrez, Ensembl, and UniProt identifiers.

```sparql
SELECT ?gene ?symbol ?xrefId ?xrefSource
WHERE {
  ?gene a edam:data_2298 ;
        rdfs:label ?symbol ;
        skos:exactMatch|skos:closeMatch ?xref .
  ?xref dc:identifier ?xrefId ;
        dc:source ?xrefSource .
}
ORDER BY ?symbol
LIMIT 50
```

## 10. Find Key Events with Specific Biological Organization Level

List Key Events that have cell type or organ context annotations.

```sparql
SELECT ?ke ?keTitle ?cellType ?cellTitle ?organ ?organTitle
WHERE {
  ?ke a aopo:KeyEvent ;
      dc:title ?keTitle .
  OPTIONAL {
    ?ke aopo:CellTypeContext ?cellType .
    ?cellType dc:title ?cellTitle .
  }
  OPTIONAL {
    ?ke aopo:OrganContext ?organ .
    ?organ dc:title ?organTitle .
  }
  FILTER(BOUND(?cellType) || BOUND(?organ))
}
ORDER BY ?ke
LIMIT 50
```

## 11. Filter AOPs by Per-AOP Licence

Each AOP carries a `dcterms:license` URI derived from the upstream `<wiki-license>` field. `<https://creativecommons.org/licenses/by-sa/4.0/>` marks AOPs published under CC-BY-SA 4.0; `<https://rightsstatements.org/page/InC/1.0/>` marks AOPs still under All Rights Reserved during their grace period.

### 11a. List only CC-BY-SA-licensed AOPs

```sparql
SELECT ?aop ?title
WHERE {
  ?aop a aopo:AdverseOutcomePathway ;
       dc:title ?title ;
       dcterms:license <https://creativecommons.org/licenses/by-sa/4.0/> .
}
ORDER BY ?aop
```

### 11b. Count AOPs by licence

```sparql
SELECT ?licence (COUNT(?aop) AS ?count)
WHERE {
  ?aop a aopo:AdverseOutcomePathway ;
       dcterms:license ?licence .
}
GROUP BY ?licence
ORDER BY DESC(?count)
```

### 11c. Find AOPs without a declared licence

Useful for spotting AOPs from older XML snapshots where the `<wiki-license>` element was not yet present upstream (pre-Release 2.6, 2023-04-29).

```sparql
SELECT ?aop ?title
WHERE {
  ?aop a aopo:AdverseOutcomePathway ;
       dc:title ?title .
  FILTER NOT EXISTS { ?aop dcterms:license ?licence }
}
ORDER BY ?aop
```

## 12. The same question on `aopo:` and on `AOPO:`

From release 2026.12.10 on, the data says everything twice: on the legacy names (`aopo:`,
`http://aopkb.org/aop_ontology#`) and on the AOP Ontology terms (`AOPO:`,
`http://purl.obolibrary.org/obo/AOPO_`). The two prefixes differ only in case, and SPARQL prefixes are
case-sensitive. The legacy names will be dropped in a later release; see
[Migrating from `aopo:` to `AOPO:`](schema.md#migrating-from-aopo-to-aopo) for the plan and the table of
old and new terms.

The molecular initiating events of AOP 12, on the legacy names:

```sparql
PREFIX aopo: <http://aopkb.org/aop_ontology#>
PREFIX dc: <http://purl.org/dc/elements/1.1/>
SELECT ?mie ?title WHERE {
  <https://identifiers.org/aop/12> aopo:has_molecular_initiating_event ?mie .
  ?mie a aopo:KeyEvent ; dc:title ?title .
}
```

The same question on the AOPO terms:

```sparql
PREFIX AOPO: <http://purl.obolibrary.org/obo/AOPO_>
PREFIX dc: <http://purl.org/dc/elements/1.1/>
SELECT ?mie ?title WHERE {
  <https://identifiers.org/aop/12> AOPO:0100036 ?mie .   # has molecular initiating event
  ?mie a AOPO:0000105 ; dc:title ?title .                # key event
}
```

Both return the same rows. Mixing the cases does not raise an error: `aopo:0100036` and
`AOPO:has_molecular_initiating_event` are valid IRIs that nothing in the data uses, so a query with either
returns 0 rows. Digits go with `AOPO:`, words with `aopo:`.

## 13. Cited Publications

These need a build with `--reference-nodes` (see `docs/schema.md`, "Cited publications"). Each
publication is one `bibo:Document`, named by its `https://doi.org/` IRI or, without a DOI, by
`https://identifiers.org/pubmed/<pmid>`. AOPs, key events and KERs point at it with
`dcterms:references`.

```sparql
PREFIX bibo: <http://purl.org/ontology/bibo/>
PREFIX aop: <https://identifiers.org/aop/>
```

### 13a. The publications behind an AOP, including its key events and KERs

```sparql
SELECT ?paper ?doi ?pmid (GROUP_CONCAT(DISTINCT STR(?record); separator=" ") AS ?citedBy)
WHERE {
  VALUES ?aop { aop:3 }
  { ?aop dcterms:references ?paper . BIND(?aop AS ?record) }
  UNION { ?aop aopo:has_key_event ?record . ?record dcterms:references ?paper }
  UNION { ?aop aopo:has_key_event_relationship ?record . ?record dcterms:references ?paper }
  OPTIONAL { ?paper bibo:doi ?doi }
  OPTIONAL { ?paper bibo:pmid ?pmid }
}
GROUP BY ?paper ?doi ?pmid
ORDER BY ?paper
```

On the 2026-12-14 export this gives 110 publications for AOP 3.

### 13b. The publications cited by the most AOPs

Counts an AOP when it cites the paper itself or through one of its key events or KERs.

```sparql
SELECT ?paper ?citation (COUNT(DISTINCT ?aop) AS ?aops)
WHERE {
  ?aop a aopo:AdverseOutcomePathway .
  { ?aop dcterms:references ?paper }
  UNION { ?aop aopo:has_key_event/dcterms:references ?paper }
  UNION { ?aop aopo:has_key_event_relationship/dcterms:references ?paper }
  OPTIONAL { ?paper dcterms:bibliographicCitation ?citation }
}
GROUP BY ?paper ?citation
ORDER BY DESC(?aops)
LIMIT 20
```

### 13c. Which records cite a given paper

Look the paper up by DOI (lower case) or by PubMed ID; both are plain strings.

```sparql
SELECT ?record ?title
WHERE {
  ?paper bibo:doi "10.1002/ana.10728" .     # or: ?paper bibo:pmid "33735523"
  ?record dcterms:references ?paper .
  OPTIONAL { ?record dc:title ?title }      # KERs have no title
}
```

### 13d. How many records cite at least one identified publication

```sparql
SELECT ?type (COUNT(DISTINCT ?record) AS ?records) (COUNT(*) AS ?links)
WHERE {
  ?record dcterms:references ?paper ;
          a ?type .
  FILTER(?type IN (aopo:AdverseOutcomePathway, aopo:KeyEvent, aopo:KeyEventRelationship))
}
GROUP BY ?type
```

References without a DOI or PubMed ID are not publication nodes; they are still in the reference
text block (`AOPO:0200008`, with `--aopo-terms`).
