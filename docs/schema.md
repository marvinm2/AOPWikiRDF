# AOP-Wiki RDF Schema Reference

This document describes the RDF schema used by the AOPWikiRDF dataset, including all entity types, their properties, namespace prefixes, and the relationships between entities.

## Overview

The AOPWikiRDF dataset represents Adverse Outcome Pathways (AOPs) from the [AOP-Wiki](https://aopwiki.org) in RDF/Turtle format. The dataset is split across four output files:

| File | Description |
|------|-------------|
| `AOPWikiRDF.ttl` | Core entity data: AOPs, Key Events, Key Event Relationships, Stressors, Chemicals, Taxonomies, Biological Events, and mapped gene/chemical identifiers |
| `AOPWikiRDF-Genes.ttl` | Gene association triples linking Key Events and KERs to genes found in their description text |
| `AOPWikiRDF-Enriched.ttl` | Cross-reference triples (`skos:exactMatch` / `skos:closeMatch`, see [Cross-references](#cross-references-skos-tiers)) linking chemicals and Protein Ontology terms to external database identifiers |
| `AOPWikiRDF-Void.ttl` | VoID metadata describing the dataset, its subsets, provenance, and linksets |

Together these files provide a complete semantic web representation of AOP-Wiki content with enriched cross-references to external databases.

## Namespace Prefixes

### Core AOP Namespaces

| Prefix | URI | Usage |
|--------|-----|-------|
| `aop` | `https://identifiers.org/aop/` | AOP identifiers (e.g., `aop:1`) |
| `aop.events` | `https://identifiers.org/aop.events/` | Key Event identifiers (e.g., `aop.events:1`) |
| `aop.relationships` | `https://identifiers.org/aop.relationships/` | KER identifiers (e.g., `aop.relationships:1`) |
| `aop.stressor` | `https://identifiers.org/aop.stressor/` | Stressor identifiers |
| `aopo` | `http://aopkb.org/aop_ontology#` | AOP Ontology terms under their legacy names (entity types, relationships) |
| `AOPO` | `http://purl.obolibrary.org/obo/AOPO_` | AOP Ontology terms under their numeric identifiers |

`aopo` and `AOPO` are two namespaces that differ only in case. The data carries both, and the legacy one will
be dropped: see [Migrating from `aopo:` to `AOPO:`](#migrating-from-aopo-to-aopo).

### Ontology Namespaces

| Prefix | URI | Usage |
|--------|-----|-------|
| `pato` | `http://purl.obolibrary.org/obo/PATO_` | Phenotypic qualities (sex, biological objects, actions) |
| `go` | `http://purl.obolibrary.org/obo/GO_` | Gene Ontology biological processes |
| `cheminf` | `http://semanticscience.org/resource/CHEMINF_` | Chemical Information Ontology (chemical entity types) |
| `nci` | `http://ncicb.nci.nih.gov/xml/owl/EVS/Thesaurus.owl#` | NCI Thesaurus (stressor type, applicability) |
| `ncbitaxon` | `http://purl.bioontology.org/ontology/NCBITAXON/` | NCBI Taxonomy |
| `edam` | `http://edamontology.org/` | EDAM Ontology (gene data types) |
| `cl` | `http://purl.obolibrary.org/obo/CL_` | Cell Ontology |
| `uberon` | `http://purl.obolibrary.org/obo/UBERON_` | Uberon anatomy ontology |
| `mmo` | `http://purl.obolibrary.org/obo/MMO_` | Measurement Method Ontology |

### Identifier Namespaces

| Prefix | URI | Usage |
|--------|-----|-------|
| `cas` | `https://identifiers.org/cas/` | CAS Registry Numbers |
| `inchikey` | `https://identifiers.org/inchikey/` | InChIKey identifiers |
| `chebi` | `https://identifiers.org/chebi/CHEBI:` | ChEBI identifiers |
| `chemspider` | `https://identifiers.org/chemspider/` | ChemSpider identifiers |
| `wikidata` | `https://identifiers.org/wikidata/` | Wikidata identifiers |
| `chembl.compound` | `https://identifiers.org/chembl.compound/` | ChEMBL compound identifiers |
| `pubchem.compound` | `https://identifiers.org/pubchem.compound/` | PubChem compound identifiers |
| `drugbank` | `https://identifiers.org/drugbank/` | DrugBank identifiers |
| `kegg.compound` | `https://identifiers.org/kegg.compound/` | KEGG Compound identifiers |
| `lipidmaps` | `https://identifiers.org/lipidmaps/` | LIPID MAPS identifiers |
| `hmdb` | `https://identifiers.org/hmdb/` | HMDB identifiers |
| `hgnc` | `https://identifiers.org/hgnc/` | HGNC gene identifiers (numeric) |
| `ncbigene` | `https://identifiers.org/ncbigene/` | NCBI Gene (Entrez) identifiers |
| `uniprot` | `https://identifiers.org/uniprot/` | UniProt identifiers |
| `ensembl` | `https://identifiers.org/ensembl/` | Ensembl identifiers |
| `comptox` | `https://identifiers.org/comptox/` | CompTox identifiers |
| `pubmed` | `https://identifiers.org/pubmed/` | PubMed IDs of cited publications (with `--reference-nodes`) |

### Metadata Namespaces

| Prefix | URI | Usage |
|--------|-----|-------|
| `dc` | `http://purl.org/dc/elements/1.1/` | Dublin Core elements |
| `dcterms` | `http://purl.org/dc/terms/` | Dublin Core terms |
| `rdfs` | `http://www.w3.org/2000/01/rdf-schema#` | RDF Schema |
| `owl` | `http://www.w3.org/2002/07/owl#` | OWL (ontology declarations; no longer used for cross-references, see #168) |
| `foaf` | `http://xmlns.com/foaf/0.1/` | FOAF (homepage links) |
| `skos` | `http://www.w3.org/2004/02/skos/core#` | SKOS (concept matching) |
| `void` | `http://rdfs.org/ns/void#` | VoID dataset descriptions |
| `pav` | `http://purl.org/pav/` | PAV provenance ontology |
| `dcat` | `http://www.w3.org/ns/dcat#` | DCAT data catalog vocabulary |
| `sh` | `http://www.w3.org/ns/shacl#` | SHACL prefix declarations |
| `xsd` | `http://www.w3.org/2001/XMLSchema#` | XML Schema datatypes |

## Entity Type Reference

### Adverse Outcome Pathway (`aopo:AdverseOutcomePathway`)

**File:** `AOPWikiRDF.ttl`
**Subject pattern:** `aop:{id}` (e.g., `aop:1`)

| Property | Type | Cardinality | Description |
|----------|------|-------------|-------------|
| `dc:identifier` | URI | 1 | AOP identifier URI (the subject itself). With `--dc-identifier curie` a literal CURIE (`"aop:1"`) instead, with `both` the two (#132) |
| `rdfs:label` | Literal | 1 | AOP label (e.g., "AOP 1") |
| `dc:title` | Literal | 1 | AOP title |
| `foaf:page` | URI | 1 | AOP-Wiki page URL (`https://aopwiki.org/aops/{id}`) |
| `rdfs:seeAlso` | URI | 1 | Same as foaf:page |
| `dcterms:alternative` | Literal | 1 | Short name |
| `dc:source` | Literal | 1 | Source identifier |
| `dcterms:created` | Literal | 1 | Creation timestamp (`xsd:dateTime` with `--typed-dates`, else a plain string) |
| `dcterms:modified` | Literal | 1 | Last modification timestamp (`xsd:dateTime` with `--typed-dates`, else a plain string) |
| `dc:description` | Literal | 0..n | Abstract/description text |
| `aopo:has_key_event` | URI | 0..n | Links to Key Events in this AOP |
| `aopo:has_key_event_relationship` | URI | 0..n | Links to KERs in this AOP |
| `aopo:has_molecular_initiating_event` | URI | 0..n | Molecular initiating events |
| `aopo:has_adverse_outcome` | URI | 0..n | Adverse outcomes |
| `nci:C54571` | URI | 0..n | Associated stressors |
| `nci:C25217` | Literal | 0..1 | Overall assessment (text of `<overall-assessment><description>`). The OECD status is `nci:C25688` |
| `nci:C48192` | Literal | 0..1 | Essentiality of the key events (`<key-event-essentiality-summary>`) |
| `aopo:AopContext` | Literal | 0..1 | Domain of applicability (`<overall-assessment><applicability>`) |
| `aopo:has_evidence` | Literal | 0..1 | Overall evidence assessment |
| `edam:operation_3799` | Literal | 0..1 | Quantitative considerations (on KERs: quantitative understanding) |
| `nci:C25725` | Literal | 0..1 | Potential applications of the AOP (`<potential-applications>`) |
| `dc:creator` | Literal | 0..1 | Author(s) |
| `dcterms:accessRights` | Literal | 0..1 | Access rights |
| `dcterms:abstract` | Literal | 0..1 | Abstract |
| `nci:C25688` | Literal | 0..n | OECD/SAAOP status |
| `dcterms:license` | URI | 0..1 | Per-AOP licence URI. Derived from the upstream `<wiki-license>` XML element. Values: `<https://creativecommons.org/licenses/by-sa/4.0/>` for AOPs published under CC-BY-SA 4.0, or `<https://rightsstatements.org/page/InC/1.0/>` for AOPs still under All Rights Reserved during their 30-day grace period (auto-conversion to CC-BY-SA activated upstream on 2026-04-30). |
| `pato:0000047` | Literal | 0..n | Sex applicability |
| `aopo:LifeStageContext` | Literal | 0..n | Life stage applicability |
| `ncbitaxon:131567` | URI or Literal | 0..n | Taxonomic applicability (NCBITaxon IRI; plain string for non-NCBI AOP-Wiki terms, see Taxonomy below) |

### Key Event (`aopo:KeyEvent`)

**File:** `AOPWikiRDF.ttl`
**Subject pattern:** `aop.events:{id}` (e.g., `aop.events:1`)

| Property | Type | Cardinality | Description |
|----------|------|-------------|-------------|
| `dc:identifier` | URI | 1 | KE identifier URI (the subject itself). With `--dc-identifier curie` a literal CURIE (`"aop.events:10"`) instead, with `both` the two (#132) |
| `rdfs:label` | Literal | 1 | KE label |
| `dc:title` | Literal | 1 | KE title |
| `foaf:page` | URI | 1 | AOP-Wiki page URL (`https://aopwiki.org/events/{id}`) |
| `rdfs:seeAlso` | URI | 1 | Same as foaf:page |
| `dcterms:alternative` | Literal | 1 | Short name |
| `dc:source` | Literal | 1 | Source identifier |
| `dc:description` | Literal | 0..1 | Description text |
| `mmo:0000000` | Literal | 0..1 | Measurement method |
| `nci:C25664` | Literal | 0..1 | Level of biological organisation (Molecular, Cellular, Tissue, Organ, Individual, Population) |
| `aopo:CellTypeContext` | URI | 0..1 | Cell type context |
| `aopo:OrganContext` | URI | 0..1 | Organ context |
| `aopo:hasBiologicalEvent` | URI | 0..n | Biological events |
| `go:0008150` | URI | 0..n | Biological process |
| `pato:0000001` | URI | 0..n | Biological action (quality) |
| `pato:0001241` | URI | 0..n | Biological object |
| `nci:C54571` | URI | 0..n | Associated stressors |
| `dcterms:isPartOf` | URI | 0..n | Parent AOPs |
| `pato:0000047` | Literal | 0..n | Sex applicability |
| `aopo:LifeStageContext` | Literal | 0..n | Life stage applicability |
| `ncbitaxon:131567` | URI or Literal | 0..n | Taxonomic applicability (NCBITaxon IRI; plain string for non-NCBI AOP-Wiki terms, see Taxonomy below) |

### Key Event Relationship (`aopo:KeyEventRelationship`)

**File:** `AOPWikiRDF.ttl`
**Subject pattern:** `aop.relationships:{id}` (e.g., `aop.relationships:1`)

| Property | Type | Cardinality | Description |
|----------|------|-------------|-------------|
| `dc:identifier` | URI | 1 | KER identifier URI (the subject itself). With `--dc-identifier curie` a literal CURIE (`"aop.relationships:10"`) instead, with `both` the two (#132) |
| `rdfs:label` | Literal | 1 | KER label |
| `foaf:page` | URI | 1 | AOP-Wiki page URL (`https://aopwiki.org/relationships/{id}`) |
| `rdfs:seeAlso` | URI | 1 | Same as foaf:page |
| `dcterms:created` | Literal | 1 | Creation timestamp (`xsd:dateTime` with `--typed-dates`, else a plain string) |
| `dcterms:modified` | Literal | 1 | Last modification timestamp (`xsd:dateTime` with `--typed-dates`, else a plain string) |
| `aopo:has_upstream_key_event` | URI | 1 | Upstream Key Event |
| `aopo:has_downstream_key_event` | URI | 1 | Downstream Key Event |
| `dc:description` | Literal | 0..1 | Description text |
| `nci:C80263` | Literal | 0..1 | Biological plausibility |
| `edam:data_2042` | Literal | 0..1 | Empirical support |
| `nci:C71478` | Literal | 0..1 | Uncertainties |
| `dcterms:isPartOf` | URI | 0..n | Parent AOPs |
| `pato:0000047` | Literal | 0..n | Sex applicability |
| `aopo:LifeStageContext` | Literal | 0..n | Life stage applicability |
| `ncbitaxon:131567` | URI or Literal | 0..n | Taxonomic applicability (NCBITaxon IRI; plain string for non-NCBI AOP-Wiki terms, see Taxonomy below) |

### KER within an AOP (`aopo:KeyEventRelationshipAssessment`, with `--ker-assessments`)

**File:** `AOPWikiRDF.ttl`
**Subject pattern:** `<https://identifiers.org/aop/{aop}#ker_{ker}>` (e.g., `<https://identifiers.org/aop/241#ker_1629>`)

AOP-Wiki rates a KER's weight of evidence, quantitative understanding and adjacency in each AOP that
uses it, and a KER reused across AOPs can get different calls (on the 2026-12-02 export: 3,300 AOP-KER
pairs; of the 441 KERs used in more than one AOP, 170 have different evidence calls and 17 different
adjacency). With `--ker-assessments` each pair gets its own node; the AOP keeps its plain
`aopo:has_key_event_relationship` link as well. The names mirror the AOP Ontology draft terms
(`key_event_relationship_assessment` and its properties) and will move with them (#152).
The weekly build runs with the flag from the 2026-12-05 release on.

| Property | Type | Cardinality | Description |
|----------|------|-------------|-------------|
| `aopo:assesses_key_event_relationship` | URI | 1 | The KER (`aop.relationships:{id}`) |
| `dcterms:isPartOf` | URI | 1 | The AOP the calls belong to |
| `aopo:has_evidence` | Literal | 0..1 | Weight of evidence in this AOP: High, Moderate, Low, Not Specified |
| `aopo:has_quantitative_understanding_level` | Literal | 0..1 | Quantitative understanding in this AOP: High, Moderate, Low, Not Specified |
| `aopo:has_adjacency` | Literal | 0..1 | `adjacent` or `non-adjacent` in this AOP |

With `--aopo-terms` these three carry an AOPO value individual instead of the string. To get the
AOP-Wiki wording, follow `skos:altLabel`: `?a aopo:has_evidence/skos:altLabel ?evidence` (see
[AOP Ontology terms](#aop-ontology-terms---aopo-terms)).

On the AOP: `aopo:has_key_event_relationship_assessment` (URI, 0..n) points at its nodes.

```sparql
PREFIX aopo: <http://aopkb.org/aop_ontology#>
PREFIX dcterms: <http://purl.org/dc/terms/>
SELECT ?aop ?evidence ?qu ?adjacency WHERE {
  ?a aopo:assesses_key_event_relationship <https://identifiers.org/aop.relationships/2009> ;
     dcterms:isPartOf ?aop .
  OPTIONAL { ?a aopo:has_evidence ?evidence }
  OPTIONAL { ?a aopo:has_quantitative_understanding_level ?qu }
  OPTIONAL { ?a aopo:has_adjacency ?adjacency }
}
```

### Stressor (`nci:C54571`)

**File:** `AOPWikiRDF.ttl`
**Subject pattern:** `aop.stressor:{id}` (e.g., `aop.stressor:1`)

| Property | Type | Cardinality | Description |
|----------|------|-------------|-------------|
| `dc:identifier` | URI | 1 | Stressor identifier URI |
| `rdfs:label` | Literal | 1 | Stressor label |
| `dc:title` | Literal | 1 | Stressor title |
| `foaf:page` | URI | 1 | AOP-Wiki page URL (`https://aopwiki.org/stressors/{id}`) |
| `dcterms:created` | Literal | 1 | Creation timestamp (`xsd:dateTime` with `--typed-dates`, else a plain string) |
| `dcterms:modified` | Literal | 1 | Last modification timestamp (`xsd:dateTime` with `--typed-dates`, else a plain string) |
| `dc:description` | Literal | 0..1 | Description text |
| `aopo:has_chemical_entity` | URI | 0..n | Associated chemicals |
| `dcterms:isPartOf` | URI | 0..n | Parent AOPs and KEs |

### Chemical (`cheminf:000000`)

**File:** `AOPWikiRDF.ttl`
**Subject pattern:** `cas:{cas-number}` (e.g., `cas:80-05-7`)

The node stands for the chemical. Builds before `--xref-tiers` also typed it
`cheminf:000446` (CAS registry number), an information content entity, which is
inconsistent with `cheminf:000000` under BFO; that second type is gone (#168). The
CAS number itself stays as the `cheminf:000446` literal.

| Property | Type | Cardinality | Description |
|----------|------|-------------|-------------|
| `dc:identifier` | URI | 1 | Chemical identifier URI |
| `cheminf:000446` | Literal | 0..1 | CAS Registry Number |
| `cheminf:000059` | URI | 0..1 | InChIKey |
| `dc:title` | Literal | 0..1 | Chemical name |
| `cheminf:000568` | Literal | 0..1 | CompTox identifier |
| `dcterms:alternative` | Literal | 0..n | Alternative names/synonyms |
| `dcterms:isPartOf` | URI | 0..n | Parent stressors |

With `--type-xref-nodes` (off by default) the InChIKey and CompTox nodes are typed with the same
CHEMINF IRIs, `cheminf:000059` (InChIKey) and `cheminf:000568` (DSSTOX substance identifier), as the
other chemical identifier nodes are. On the 2026-12-14 export this adds 878 triples (424 InChIKey and
450 CompTox nodes, plus the two classes' declarations and comments) and removes none. The
placeholder node `inchikey:None`, written for chemicals without an InChIKey, stays untyped.

Chemicals may also appear with mapped database identifier types:

| RDF Type | Description | Properties |
|----------|-------------|------------|
| `cheminf:000407` | ChEBI identifier | `cheminf:000407`, `dc:identifier`, `dc:source` |
| `cheminf:000405` | ChemSpider identifier | `cheminf:000405`, `dc:identifier`, `dc:source` |
| `cheminf:000567` | Wikidata identifier | `cheminf:000567`, `dc:identifier`, `dc:source` |
| `cheminf:000412` | ChEMBL identifier | `cheminf:000412`, `dc:identifier`, `dc:source` |
| `cheminf:000140` | PubChem identifier | `cheminf:000140`, `dc:identifier`, `dc:source` |
| `cheminf:000406` | DrugBank identifier | `cheminf:000406`, `dc:identifier`, `dc:source` |
| `cheminf:000409` | KEGG identifier | `cheminf:000409`, `dc:identifier`, `dc:source` |
| `cheminf:000564` | LIPID MAPS identifier | `cheminf:000564`, `dc:identifier`, `dc:source` |
| `cheminf:000408` | HMDB identifier | `cheminf:000408`, `dc:identifier`, `dc:source` |

### Gene Associations (`edam:data_1025`)

**File:** `AOPWikiRDF-Genes.ttl` and `AOPWikiRDF.ttl`

Key Events and Key Event Relationships are linked to genes via the `edam:data_1025` predicate. Gene identifiers appear as subjects with these properties:

**HGNC gene identifiers** (subject pattern: `hgnc:{numeric-id}`, e.g., `hgnc:11998`):

| Property | Type | Cardinality | Description |
|----------|------|-------------|-------------|
| `rdf:type` | URI | 2 | `edam:data_2298` (HGNC ID), `edam:data_1025` (Gene) |
| `rdfs:label` | Literal | 1 | Gene symbol (e.g., "TP53") |
| `edam:data_2298` | Literal | 1 | Numeric HGNC ID |
| `dc:identifier` | Literal | 1 | Full HGNC identifier string |
| `dc:source` | Literal | 1 | "HGNC" |
| `skos:exactMatch` | URI | 0..n | NCBI Gene and Ensembl gene ids (and, during the transition, a one-to-one UniProt entry) |
| `skos:closeMatch` | URI | 0..n | Reviewed UniProt entries that are this gene's product |

**Entrez Gene identifiers** (subject pattern: `ncbigene:{id}`):

| Property | Type | Cardinality | Description |
|----------|------|-------------|-------------|
| `rdf:type` | URI | 2 | `edam:data_1027` (NCBI gene ID), `edam:data_1025` (Gene) |
| `edam:data_1027` | Literal | 1 | Entrez Gene ID |
| `dc:identifier` | Literal | 1 | Full identifier string |
| `dc:source` | Literal | 1 | "Entrez Gene" |

**Ensembl identifiers** (subject pattern: `ensembl:{id}`):

| Property | Type | Cardinality | Description |
|----------|------|-------------|-------------|
| `rdf:type` | URI | 2 | `edam:data_1033` (Ensembl ID), `edam:data_1025` (Gene) |
| `edam:data_1033` | Literal | 1 | Ensembl ID |
| `dc:identifier` | Literal | 1 | Full identifier string |
| `dc:source` | Literal | 1 | "Ensembl" |

**UniProt identifiers** (subject pattern: `uniprot:{id}`):

| Property | Type | Cardinality | Description |
|----------|------|-------------|-------------|
| `rdf:type` | URI | 2 | `edam:data_2291` (UniProt ID), `edam:data_1025` (Gene) |
| `edam:data_2291` | Literal | 1 | UniProt accession |
| `dc:identifier` | Literal | 1 | Full identifier string |
| `dc:source` | Literal | 1 | "UniProt" |

#### Gene-mapping provenance (BERN2-primary)

**File:** `AOPWikiRDF-Genes.ttl`

When BERN2 NER+EL gene mapping is enabled in production (the live default), the genes
file additionally carries PROV-O provenance describing how each gene link was detected.
Two mapping methods are declared as `prov:Activity` resources, with BERN2 marked as the
featured (recall-extending) method:

| Subject | Type | Properties | Description |
|---------|------|------------|-------------|
| `:BERN2NERMapping` | `prov:Activity` | `rdfs:label`, `:isFeaturedMethod true`, `:minConfidence "0.70"^^xsd:decimal`, `prov:used <http://bern2.korea.ac.kr/plain>`, `prov:wasDerivedFrom :AOPWikiXMLSource` | BERN2 NER+EL gene mapping — the featured recall-extending method (additive to the regex baseline, not an override) |
| `:RegexGeneMapping` | `prov:Activity` | `rdfs:label`, `:isFeaturedMethod false`, `prov:used <https://www.genenames.org/>`, `prov:wasDerivedFrom :AOPWikiXMLSource` | HGNC dictionary regex gene mapping — the baseline method that seeds and orders the `edam:data_1025` union |
| `:AOPWikiXMLSource` | `prov:Entity` | `rdfs:label` | The AOP-Wiki XML export |

The two detection predicates are wired to their generating activity so a SPARQL consumer
can resolve the canonical method without out-of-band docs:

- `:geneDetectedByNER prov:wasGeneratedBy :BERN2NERMapping`
- `:geneDetectedByRegex prov:wasGeneratedBy :RegexGeneMapping`

**Note on `:isFeaturedMethod` semantics:** "featured" denotes the recall-EXTENDING method
canonically surfaced for discovery, NOT a precedence that overrides regex — the
`edam:data_1025` union is regex-baseline + NER-additive (a BERN2 outage never thins the
regex genes). `:minConfidence "0.70"` is the floor applied to *scored* annotations only;
unscored neural-normalised entities are deliberately retained. The authoritative source
for these activity definitions is `src/aopwiki_rdf/rdf/namespaces.py`
(`GENES_PROVENANCE_ACTIVITIES`).

#### Human-readable labels on minted IRIs (`rdfs:label`)

When IRI labels are enabled in production (alongside BERN2-primary), the minted `:` gene
provenance predicates and the BERN2 confidence/featured flags additionally carry
human-readable `rdfs:label` values so they self-describe in a SPARQL editor:

- `:geneDetectedByNER rdfs:label "gene detected by BERN2 NER+EL (featured recall-extending method)"`
- `:geneDetectedByRegex rdfs:label "gene detected by HGNC dictionary regex (baseline method)"`
- `:isFeaturedMethod rdfs:label "is featured method (BERN2 primacy flag)"`
- `:minConfidence rdfs:label "minimum BERN2 annotation confidence retained"`

These label rows are double-gated (emitted only when both BERN2 and IRI labels are on).
Reused external ontology predicates (Dublin Core, OWL/RDFS, AOP Ontology, EDAM, NCIt, PATO,
GO, MMO, CHEMINF) likewise carry `rdfs:label` rows in the main `AOPWikiRDF.ttl` file under the
same IRI-label flag. For opaque ontology predicates the label names the AOP-Wiki XML field they
carry, because the source label rarely does (`nci:C25664` is "Scale" in NCIt; here it is "level of
biological organisation"). Terms whose use needs more than a label also get an `rdfs:comment`:
what they sit on, what their values look like, and IRIs used both as a class and as a predicate
(`nci:C54571`, `ncbitaxon:131567`, `edam:data_1025`, ...), which keep their single class label.
The classes from `typelabels.txt` are typed `owl:Class`, and their descriptions are repeated as
`rdfs:comment`, because LLM query tools such as SIB's sparql-llm read labels and comments only
for `owl:Class` subjects. The authoritative source is `EXTERNAL_PREDICATE_LABELS`,
`EXTERNAL_TERM_COMMENTS` and `EXTRA_OWL_CLASSES` in `src/aopwiki_rdf/rdf/writer.py`;
`tests/integration/test_predicate_label_coverage.py` fails when a predicate in the production
output has no label.
The authoritative source for the minted-predicate labels is
`src/aopwiki_rdf/rdf/namespaces.py` (`GENES_MINTED_PREDICATE_LABELS`).

### Enriched Cross-References

**File:** `AOPWikiRDF-Enriched.ttl`

This file links AOP-Wiki entities to external database identifiers with the two
SKOS tiers described under [Cross-references](#cross-references-skos-tiers):

**Chemical cross-references:** CAS-identified chemicals to ChEBI, ChemSpider, Wikidata, ChEMBL, PubChem, DrugBank, KEGG (COMPOUND and DRUG), LIPID MAPS and HMDB identifiers.

**Protein ontology cross-references:** Protein Ontology terms to HGNC, NCBI Gene and UniProt identifiers.

## Cross-references (SKOS tiers)

Since #168 (`--xref-tiers`) no cross-reference is written as `owl:sameAs`. Every
link is one of two SKOS predicates, so one property path finds them all:
`?x skos:exactMatch|skos:closeMatch ?y`.

| Link | Predicate | Rule |
|------|-----------|------|
| HGNC gene -> NCBI Gene, Ensembl | `skos:exactMatch` | BridgeDb, as returned |
| HGNC gene -> UniProt | `skos:closeMatch` | BridgeDb accessions kept only if they are human Swiss-Prot entries whose UniProt HGNC cross-reference is this gene; a gene left without one gets UniProt's own reviewed entries for its HGNC id |
| PR term -> HGNC, NCBI Gene, UniProt | `skos:exactMatch` / `skos:closeMatch` | column 3 of `promapping.txt`: `exact` / `is_a`; rows for modified forms (`UniProtKB:P37173, Leu-308, ...`) are left out; with `--pro-hgnc-only` (#114, off by default) only the HGNC rows and the `exact` UniProtKB rows (a species-specific term to its own accession) are kept |
| CAS chemical -> ChEBI, PubChem, ChEMBL, DrugBank, HMDB, KEGG, LIPID MAPS, Wikidata | `skos:exactMatch` | the target has the same InChIKey as the AOP-Wiki chemical, ignoring the standard/non-standard flag (UniChem; Wikidata P235) |
| CAS chemical -> any other BridgeDb target (incl. ChemSpider) | `skos:closeMatch` | |
| identifiers.org UniProt -> purl.uniprot.org | `rdfs:seeAlso` | (main file) |

Why: `owl:sameAs` is identity and `skos:exactMatch` is transitive (SKOS S45). On
release 2026.12.09 the old links closed into 3,218 identity components that merged
a gene with all its proteins, different genes (HLA-DQA1/HLA-DQA2), different
species (through PRO `is_a` rows) and different chemicals (Lead with
phytosphingosine). `skos:closeMatch` does not chain.

Clean-up of the chemical targets: HMDB ids are written in the 7-digit form, KEGG
D-numbers under `kegg.drug:`, repeated targets once, and the pairs in
`vocab/xref-exclusions.tsv` (confirmed BridgeDb errors) are left out. Each build
writes `xref-tiers-report.json` with the counts per tier, the excluded pairs, the
UniProt filter result and the coverage of the InChIKey lookups. The lookups are
cached in `data/cache/xref/inchikey-lookups.json`; a failed lookup keeps the
cached answer, or leaves the pair at `skos:closeMatch`.

**Transition.** For 12 weekly builds after the switch, a `skos:closeMatch` pair
that is one-to-one within its namespace (the subject has no other target in that
database and the target belongs to no other subject) also carries the old
`skos:exactMatch`, so queries written for `skos:exactMatch` keep working for
those pairs. That is consistent with SKOS S46 because `exactMatch` is a
sub-property of `closeMatch`. The window ends with `--no-legacy-exactmatch`; the
dates are in the release notes and #168. Queries that use `owl:sameAs` return no
rows from the first tiered build.

**First tiered build.** It shrinks `AOPWikiRDF-Genes.ttl` by about half (193,477 to
99,836 triples on the 2026-12-14 export; the 10,267 gene associations stay), and the
publish gate in `rdfgeneration.yml` blocks any file that loses more than 5% of its
triples. A scheduled run fails there and commits nothing. Run that one build by hand
(Actions, RDF Generation, Run workflow) with `expect_gene_change` set to `drop`; later
weekly builds compare against it and pass as usual.

## Taxonomic applicability

AOP-Wiki taxonomy terms come from several sources, and only `NCBI`-sourced terms are written as
`ncbitaxon:<id>` IRIs by default. With `--normalise-taxa` (#145), two more sources become IRIs,
because they carry an NCBI taxid anyway:

- "common ecological/toxicological species" terms with source-id `WCS_<taxid>`;
- terms whose source is an NCBI Taxonomy Browser URL (`...wwwtax.cgi?...&id=<taxid>`).

`WikiUser_<n>` terms were created by wiki users and have no external identifier ("mammals",
"rodents", "human, mouse, rat"), so they stay plain strings; with the flag the string is the term's
name rather than its bare id (`"mammals"`, not `"WikiUser_17"`, #149). With the flag each
taxon IRI is written once: every AOP-Wiki name for it as `dc:title`, every source as
`dc:source`, and one `rdfs:label` (the first NCBI-sourced name, else the first name). Some
AOP-Wiki names are broader than the taxid they point at (`WCS_35525` is Daphnia magna but is also
used for "crustaceans"); the `dc:title` values keep that visible.

Every run writes `data/taxonomy-report.json`: applicability references on AOPs, KEs and KERs by
kind (`ncbi`, `normalised`, `ncbi_resolvable`, `wiki_user`, `other`) and the WikiUser terms with
their use counts. On the 2026-11-16 export, 2,061 of 4,048 references are NCBI IRIs without the
flag and 3,463 with it; the remaining 585 are WikiUser terms.

Its `life_stages` section (#154) lists every `aopo:LifeStageContext` value with the number of AOPs,
KEs and KERs using it, and flags human age bands (the US EPA childhood age groups such as "1 to < 3
months", plus "Nursing Child" and "Prepubertal"). AOP-Wiki keeps life stage and taxonomy as separate
lists, so `human_age_band_records` lists the records that give a human age band while also listing
a species with a non-human NCBI taxid; groups without a taxid ("mammals") are shown but not counted.
On the 2026-12-02 export: 30 values, 9 of them human age bands, on 31 records, 20 of which also list
a non-human species.

## AOP Ontology terms (`--aopo-terms`)

The AOP Ontology (AOPO) is being rewritten OBO-style, with numeric identifiers and OBO PURLs
(`http://purl.obolibrary.org/obo/AOPO_0100058`). This converter has always written AOPO's
readable names in `http://aopkb.org/aop_ontology#`, and several AOP-specific fields on IRIs
borrowed from other vocabularies because AOPO had no term for them. `--aopo-terms` adds AOPO's
own terms for those fields and ties both forms to the ontology. The flag is off by default
(flag-off output is byte-identical); the weekly build runs with it from December 2026 on. 25 of the
terms (11 biological actions, 12 life stages and two text properties) are not in `aopo.owl` yet: they
are proposed in InSilicoVida-Research-Lab/aopo#3, and their identifiers may still change.

Every term comes from `vocab/aopo-terms.tsv`, generated from `aopo.owl` in
[InSilicoVida-Research-Lab/aopo](https://github.com/InSilicoVida-Research-Lab/aopo) (not yet registered),
and resolved through `src/aopwiki_rdf/rdf/aopo.py`. The emitted form is one column of that file,
so switching to OBO PURLs later is a change there rather than in the writer.

The registry is built by `scripts/build_aopo_registry.py` from `aopo.owl` at a pinned aopo commit,
which its header records with the ontology's version IRI. Labels, definitions and value classes are
refreshed from the ontology; the other columns are curated in the script by AOPO identifier. The
build fails when a term this converter emits is missing from the ontology or deprecated there. The
`AOPO registry refresh` workflow (Mondays) regenerates it from aopo's `main` and opens a pull request
when the rows or the ontology version change. `--aopo-void-provenance` (off by default, needs
`--aopo-terms`) adds the ontology version to the VoID as `pav:importedFrom` of the dataset.

**Three rules.**

1. *Readable names, with equivalence.* The IRI stays `aopo:has_oecd_status`, and the file declares
   `aopo:has_oecd_status owl:equivalentProperty AOPO:0100058`. The numeric PURLs are
   pre-release and do not resolve yet, so emitting them as the primary form would break the
   dashboard, the SNORQL library and the other consumers.
   Each declared term also carries its OWL type (`owl:Class`, `owl:ObjectProperty`,
   `owl:DatatypeProperty`), its label and, when the ontology gives one, its definition
   (`IAO:0000115`), copied from `aopo.owl` through the registry. The classes that
   `typelabels.txt` already labels (`aopo:KeyEvent`, `rdfs:label "Key Event"`) keep that one
   label and carry the AOPO name as `skos:prefLabel`. `aopo:has_evidence` and
   `aopo:has_chemical_entity` are not typed, because they still carry literals in this dataset
   (the AOP weight-of-evidence summary, and `"NOCAS"` for a chemical without a CAS number).
2. *Additive, with one exception.* Every borrowed IRI, camelCase name and string stays in the file.
   The exception is the KER assessment: there `aopo:has_evidence`,
   `aopo:has_quantitative_understanding_level` and `aopo:has_adjacency` carry the AOPO value
   individual **instead of** the string. With both on one predicate, a query reading all three calls
   returned eight rows per assessment. The AOP-Wiki wording is the `skos:altLabel` of the individual.
3. *Categorical values get an individual.* The seven categorical fields gain AOPO value
   individuals (`AOPO:0300001` and up), declared in the file with their class, their label and
   the AOP-Wiki wording as `skos:altLabel`. A value the ontology has no
   individual for keeps its string and is reported at the end of the run.

| Subject | AOPO term | Beside | Object |
|---------|-----------|--------|--------|
| AOP | `aopo:has_oecd_status` | `nci:C25688` | value individual (OECD status) |
| AOP | `aopo:has_wiki_license` | `dcterms:license` | value individual (wiki licence) |
| AOP | `aopo:weight_of_evidence_summary` | `aopo:has_evidence` | free text |
| AOP | `aopo:applicability_description` | `aopo:AopContext` | free text |
| AOP, KE, KER | `aopo:has_applicability` | — | applicability statement IRI |
| AOP, KE | `aopo:has_stressor_association` | `nci:C54571` | stressor association IRI |
| Applicability statement | `aopo:applies_to_sex` | `pato:0000047` on the AOP, KE or KER | value individual (sex) |
| Applicability statement | `aopo:applies_to_life_stage` | `aopo:LifeStageContext` on the AOP, KE or KER | value individual (12 stages) |
| Applicability statement | `aopo:applies_to_taxon` | `ncbitaxon:131567` on the AOP, KE or KER | NCBITaxon IRI |
| Stressor association | `aopo:associates_stressor` | — | stressor IRI |
| Both | `aopo:has_evidence` | — | value individual (evidence level) |
| KE | `aopo:has_biological_organization_level` | `nci:C25664` | value individual (level) |
| KE | `aopo:has_cell_term` | `aopo:CellTypeContext` | CL/UBERON IRI |
| KE | `aopo:has_organ_term` | `aopo:OrganContext` | UBERON IRI |
| KE | `aopo:has_biological_event` | `aopo:hasBiologicalEvent` | biological event IRI |
| Biological event | `a aopo:KeyEventComponent` | `a aopo:BiologicalEvent` | second `rdf:type` |
| Biological event | `aopo:has_process`, `aopo:has_object` | `aopo:hasProcess`, `aopo:hasObject` | GO / PATO IRI |
| KER assessment | `aopo:has_evidence`, `aopo:has_quantitative_understanding_level`, `aopo:has_adjacency` | — | value individual instead of the string |
| Biological event | `aopo:has_action` | `aopo:hasAction` | value individual (11 AOP-Wiki actions) |
| AOP | `aopo:quantitative_considerations` | `edam:operation_3799` | free text |
| KER | `aopo:quantitative_understanding_description` | `edam:operation_3799` | free text |

`aopo:has_evidence` is written twice over: the AOP's free-text weight-of-evidence summary (219),
and the KER assessment's evidence level (3,300). With the flag the summary also gets its own term
(`aopo:weight_of_evidence_summary`, AOPO:0200033) so the two fields are separable, and the KER
levels become value individuals. The 219 summaries are the only strings left on the predicate.

### Rated applicability and stressors

AOP-Wiki rates every sex, life stage and taxon an AOP, KE or KER applies to, and every stressor of an
AOP, as High, Moderate, Low or Not Specified. Those ratings were parsed and never written. With the
flag each one gets a node:

```turtle
<https://identifiers.org/aop/12#life-stage_during-brain-development>
    a aopo:ApplicabilityStatement ;
    rdfs:label "During brain development" ;
    aopo:has_evidence AOPO:0300020 .   # evidence level not specified

<https://identifiers.org/aop/3#stressor_222>
    a aopo:StressorAssociation ;
    aopo:associates_stressor aop.stressor:222 ;
    aopo:has_evidence AOPO:0300012 .   # high evidence level
```

The node IRI is a hash on the AOP, KE or KER (`#sex_`, `#life-stage_`, `#taxon_`, `#stressor_`), so it is
the same in every build. `rdfs:label` is the AOP-Wiki value as written. It is the only link to the
value where AOPO has nothing to point at: a prose life stage, or a taxon that is a name without an NCBI
taxid. When two AOP-Wiki terms of one record share a taxon IRI ("human" and "Homo sapiens"), each keeps
its own node, the second with the suffix `_2`.

AOPO declares the statement as the domain of `applies_to_sex`, `applies_to_life_stage` and
`applies_to_taxon`, so they are written there and not on the AOP, KE or KER, which keep the existing
predicates.

On the 2026-12-08 export this gives 7,360 applicability statements (1,633 sex, 1,685 life stage, 4,042
taxon) and 898 stressor associations, one for each rating in the XML. The export has no KE-level
stressors.

```sparql
# Key events with high evidence for human applicability
PREFIX aopo: <http://aopkb.org/aop_ontology#>
PREFIX AOPO: <http://purl.obolibrary.org/obo/AOPO_>
PREFIX ncbitaxon: <http://purl.bioontology.org/ontology/NCBITAXON/>
SELECT DISTINCT ?ke WHERE {
  ?ke a aopo:KeyEvent ; aopo:has_applicability ?statement .
  ?statement aopo:applies_to_taxon ncbitaxon:9606 ; aopo:has_evidence AOPO:0300012 .  # high evidence level
}
```

### Fields that had no predicate

These AOP-Wiki fields were not in the RDF at all. With the flag they are. A field another record type
already has keeps that predicate, so one query covers every record; the rest use their AOPO term.

| Subject | Predicate | Values (2026-12-08) |
|---------|-----------|--------------------:|
| AOP, KE, KER | `aopo:references` | 295, 613, 742 |
| KE | `dcterms:created`, `dcterms:modified` | 1,611 each |
| KER | `dc:source` | 2,393 |
| KER | `aopo:weight_of_evidence_value` | 295 |
| AOP | `nci:C68821` (known modulating factors, as on KERs) | 270 |
| AOP | `aopo:development_strategy` | 136 |
| AOP | `aopo:oecd_project` | 140 |
| AOP | `aopo:point_of_contact` | 577 |
| AOP | `aopo:coach` (one value per coach) | 128 |
| AOP | `aopo:handbook_version` | 604 |
| Stressor | `aopo:user_term` (the name the developer typed for a chemical) | 458 |
| Stressor | `aopo:exposure_characterization` | 10 |

References are one text per record, as in AOP-Wiki, without HTML. A web link that exists only in the HTML
is written after its text, in parentheses, so DOIs and PubMed links stay. References account for most of
the added size (8.3 MB: about 36,000 lines, 220 bytes each on average). Point of contact and coach are
names only, as AOP-Wiki publishes them. External links are not written yet.

### Free-text fields: mapped once, not duplicated

Fourteen AOP-specific free-text fields are written on IRIs borrowed from NCIt, EDAM and MMO. Those
predicates hold 6,285 triples and 10.1 MB of text, so writing the AOPO term beside each literal
would grow the file by ~44% without adding information. Instead the AOPO term is declared **once**
against the borrowed IRI:

```turtle
mmo:0000000   skos:closeMatch    AOPO:0200017 ;
              rdfs:comment       "carries the AOP-Wiki measurement methodology in this dataset" .
nci:C68821    skos:relatedMatch  AOPO:0200024 ;
              rdfs:comment       "carries the AOP-Wiki known modulating factors in this dataset" .
```

The relation is a SKOS mapping and **not** `owl:equivalentProperty`, for two reasons. Each borrowed
IRI is a *class* used as a predicate, so an equivalence to an AOPO data property would be a type
error. And several do not denote the field at all (checked in OLS4, 2026-12-08): `nci:C48192` is
"Importance Weight", `nci:C25725` "Intent", `nci:C68821` "Regulation", `nci:C17469` "Taxonomy",
`nci:C25343` "Mechanism". `skos:closeMatch` marks the seven that do denote the field,
`skos:relatedMatch` the six that do not — for those, only the AOPO term should be read as naming
what the literal holds. A consumer that does not reason has to follow the mapping itself;
materialising it is one CONSTRUCT.

`edam:operation_3799` is the exception, written out rather than mapped: it carries the AOP's
quantitative considerations *and* the KER's quantitative understanding description, so one
predicate-level mapping cannot say which is which. The two AOPO terms are emitted per subject
instead (~1 MB).

**Not written.** The SAAOP status shares `nci:C25688` with the OECD status and has no AOPO term of
its own; it stays on the borrowed IRI (it occurs zero times in current exports). Taxon names
without an NCBI taxid, and the handful of component values that are names rather than IRIs, stay on
the legacy predicate, because an object property cannot carry them. Of the 30 life-stage values,
12 individuals cover 1,432 of 1,685 uses; the 10 US EPA human age bands and intervals and the 6
values that are prose rather than stages have no individual. They keep `aopo:LifeStageContext` and the
label on their applicability statement, and are listed in the run's report.

### Terms proposed but not yet in the ontology

23 value individuals carry `proposed` status in the registry: the 11 biological actions
(`AOPO:0300037`–`0300047`) and the 12 life stages (`AOPO:0300048`–`0300059`), plus two data
properties (`AOPO:0200046` overall-assessment description, `AOPO:0200047` quantitative-understanding
description). They were agreed on 2026-12-08 and are **not in `aopo.owl` yet**; the identifiers
continue the ontology's blocks and must be reserved there before anything downstream depends
on them. The nine actions that have a PATO counterpart carry it as `skos:closeMatch`, except
`increased` and `decreased`, which are `relatedMatch`: PATO:0102003 and PATO:0102004 state they are
only to be used to define pre-coordinated terms. `functional change` and `morphological change` have
no PATO counterpart — PATO carries the attributes (`PATO:0001509` functionality, `PATO:0000051`
morphology) but no "altered" quality.

On the 2026-12-08 export, with the weekly build's flags plus `--aopo-terms`: 152
`aopo:has_oecd_status`, 604 `aopo:has_wiki_license`, 1,611 `aopo:has_biological_organization_level`,
1,130 `aopo:has_action`, 1,633 `aopo:applies_to_sex`, 1,432 `aopo:applies_to_life_stage`, 3,456
`aopo:applies_to_taxon`, 3,300 each of `aopo:has_adjacency` and
`aopo:has_quantitative_understanding_level` individuals, 11,558 `aopo:has_evidence` individuals (3,300
KER assessments, 7,360 applicability statements, 898 stressor associations), 219
`aopo:weight_of_evidence_summary`, 175 `aopo:quantitative_considerations` and 437
`aopo:quantitative_understanding_description`. The main file grows from 22.0 MB to 37.0 MB (+68%),
measured without gene labels.

```sparql
# AOPs endorsed by the WPHA/WNT, through the value individual rather than the string
PREFIX aopo: <http://aopkb.org/aop_ontology#>
PREFIX AOPO: <http://purl.obolibrary.org/obo/AOPO_>
SELECT ?aop WHERE { ?aop aopo:has_oecd_status AOPO:0300036 }  # WPHA/WNT endorsed
```

### Which vocabulary the assertion layer carries (`--vocabulary`)

AOP-Wiki RDF asserts its predicates and classes in `http://aopkb.org/aop_ontology#`, the namespace
AOPO was first published in, while the AOPO terms the values now use are OBO PURLs. `--vocabulary`
(anything but `legacy` requires `--aopo-terms`) chooses which of the two the assertion layer carries:

| mode | the assertion layer | in the weekly build |
|---|---|---|
| `legacy` | the `aopo:` names only, as every release before 2026.12.10. The default of the command line | off |
| `aopo` | the AOPO PURLs only; `http://aopkb.org/aop_ontology#` does not occur | off, after the window |
| `both` | the AOPO assertion beside the legacy one, for the transition window | **on**, since 2026.12.10 |

`--obo-iris` is the older spelling of `--vocabulary aopo`. The rewrite runs on the finished main file
rather than in the writer, because the parser holds the `aopo:` names as dictionary keys that the
writer emits verbatim (`src/aopwiki_rdf/rdf/obo_iris.py`); one table, `vocab/aopo-terms.tsv`, decides
every IRI in either mode.

#### `aopo`: the PURLs replace the names

Every `aopo:` IRI becomes the AOPO OBO PURL it stands for. It breaks every query written for the
`aopo:` names, so it is reached through the `both` window below rather than switched on by itself.

* The readable names map through the registry's `emitted_iri` column (`aopo:has_key_event` →
  `AOPO:0100031`, `aopo:KeyEvent` → `AOPO:0000105`).
* The names with no AOPO term of their own map through its `legacy_alias` column:
  `hasBiologicalEvent`, `hasProcess`, `hasObject`, `hasAction` → their snake_case twins
  (`0100061`–`0100064`), so each pair collapses into one triple; `BiologicalEvent` → key event
  component (`0000106`); `CellTypeContext` / `OrganContext` → has cell term / has organ term
  (`0100066` / `0100067`) as predicates and cell term / organ term (`0000243` / `0000244`) as classes;
  `AopContext` → applicability description (`0200035`, which already carried the same text);
  `LifeStageContext` → life stage description (`0200048`, proposed, not in `aopo.owl` yet).
* The old names' own declarations are dropped. Every AOPO class and property the file uses is declared
  from the registry instead: OWL type, label and, where `aopo.owl` has one, definition (IAO:0000115).
  No `owl:equivalentProperty` lines remain, since nothing is left to be equivalent.
* No AOPO object property carries a literal. Dropped: the 1,130 `aopo:hasAction` strings (the same
  KEC carries the action individual, whose `skos:altLabel` is the wording), the 219 AOP summaries on
  `has_evidence` (kept on `weight_of_evidence_summary`), 7 `"NOCAS"` chemicals and 2 `"N/A"` objects.
  Two OBO CURIEs written as strings (`"UBERON:0001255"`, `"UBERON:0001283"`) become IRIs. One value is
  lost: `"TAIR:AT5G64350"` as a biological object. The run reports all of these, and writes
  `aopo-only-report.json` beside the file: each dropped literal with no other form on its subject
  (subject, property, value), counts of those kept elsewhere, the CURIEs written as IRIs, and the AOPO
  terms the file uses that `aopo.owl` does not define yet, with their triple counts.
* An `aopo:` IRI that neither column covers stops the run.

On the 2026-12-08 export (weekly flags plus `--aopo-terms --vocabulary aopo`, no gene labels):
218,343 → 211,910 triples, 201 old declarations replaced by 59 AOPO declarations. The SHACL shapes in
`shapes/` still target the `aopo:` names, so such a file validates against `shapes-obo/` instead
(generated from `shapes/` by `scripts/generate_obo_shapes.py`; `run_shacl_validation.py --obo-iris`).

```sparql
# the same query on a --vocabulary aopo build
PREFIX AOPO: <http://purl.obolibrary.org/obo/AOPO_>
SELECT ?aop WHERE { ?aop AOPO:0100058 AOPO:0300036 }  # has OECD status: WPHA/WNT endorsed
```

#### `both`: the AOPO assertion beside the legacy one

The switch from one vocabulary to the other is a transition window, not a single release: for a
number of weekly builds the file says everything twice, so a consumer can be ported when it suits it
and both kinds of query work meanwhile, without a reasoner. This is the shape the
`skos:exactMatch`-beside-`skos:closeMatch` window uses for cross-references.

* Everything the file already said stays, declarations and `owl:equivalentProperty` lines included.
  Each triple that names an `aopo:` term as its predicate or its object gains a second triple on the
  AOPO term; the declarations of the old names are not mirrored, since each already carries its
  equivalence line.
* **Nothing is dropped.** A literal sitting on what is an object property in AOPO stays on its legacy
  predicate and only the mirror is skipped: the 1,130 `aopo:hasAction` strings, the 219 AOP
  weight-of-evidence summaries, 7 `"NOCAS"` chemicals, 3 `"N/A"`/`"TAIR:AT5G64350"` objects. This is
  the one thing `aopo` mode cannot do, and the reason the window exists.
* The twin spellings collapse: `hasAction` and `has_action` are one AOPO property, so the second of
  the pair mirrors onto a triple that is already there.
* `AOPO:` is declared beside `aopo:` in the SHACL prefix declarations of the service description.
* An `aopo:` IRI that the registry does not cover stops the run, in this mode as in the other.

On the same export: 218,343 → 303,782 triples (+85,439) — 85,264 AOPO assertions beside the legacy
ones, 5,045 twin mirrors collapsed, 172 declaration lines for 59 AOPO terms, and 3 for the prefix.
The legacy layer is untouched to the triple: 48 predicates with 73,076 triples and 10 classes with
18,592 `rdf:type` triples, exactly as in a `legacy` build. Such a file conforms against **both**
`shapes/` and `shapes-obo/`.

### Migrating from `aopo:` to `AOPO:`

Every release from 2026.12.10 on says everything twice: once on the legacy names in
`http://aopkb.org/aop_ontology#`, once on the AOP Ontology terms in
`http://purl.obolibrary.org/obo/AOPO_`. A later release will drop the legacy names. **That release has not
been chosen.** The date and the work that comes first are tracked in
[#174](https://github.com/marvinm2/AOPWikiRDF/issues/174), and the release notes and this section will
name the release once it is fixed. Queries on the legacy names work until then, and then return nothing.

What changes is limited to the `aopo:` predicates and classes. Entity IRIs (`aop:12`, `aop.events:888`)
and the predicates from other vocabularies (`dc:title`, `nci:C25688`, `pato:0000047`, ...) stay.

To port a query, replace each `aopo:` name by its term in the [table](#old-and-new-terms) below and check
the [values](#trap-2-some-values-are-individuals-not-strings) it compares with. Before:

```sparql
# Key events of AOP 12, on the legacy name
PREFIX aopo: <http://aopkb.org/aop_ontology#>
SELECT ?ke WHERE { <https://identifiers.org/aop/12> aopo:has_key_event ?ke }
```

After:

```sparql
# Key events of AOP 12, on the AOPO term
PREFIX AOPO: <http://purl.obolibrary.org/obo/AOPO_>
SELECT ?ke WHERE { <https://identifiers.org/aop/12> AOPO:0100031 ?ke }  # has key event
```

Both return the same 8 key events in release 2026.12.19.

#### Trap 1: `aopo:` and `AOPO:` differ only in case

SPARQL prefixes are case-sensitive, so these are two namespaces that look alike:

| Prefix | Namespace | Local names |
|---|---|---|
| `aopo:` | `http://aopkb.org/aop_ontology#` | readable: `aopo:has_key_event`, `aopo:KeyEvent` |
| `AOPO:` | `http://purl.obolibrary.org/obo/AOPO_` | seven digits: `AOPO:0100031`, `AOPO:0000105` |

Mixing them up is not an error. `aopo:0100031` is a valid IRI that occurs nowhere in the data, so the query
returns 0 rows, and so does `AOPO:has_key_event`. Digits go with capitals, words with lower case. The
query examples ask [one question both ways](sparql-examples.md#12-the-same-question-on-aopo-and-on-aopo).

The [Bioregistry](https://bioregistry.io/aopo) record `aopo` still has the legacy namespace and a pattern
that allows letters only, so the numeric AOPO ids are not registered there
([bioregistry#2268](https://github.com/biopragmatics/bioregistry/issues/2268)). Bioregistry matches prefixes
without regard to case, so a tool that takes its prefixes from there can read `AOPO:` as `aopo:`. Declare
both prefixes in the query yourself.

#### Trap 2: some values are individuals, not strings

The categorical AOP-Wiki values ("High", "Adult", "WPHA/WNT Endorsed") are AOPO individuals on the AOPO
terms. Comparing them with a string returns 0 rows. Match one by its IRI, or by the AOP-Wiki wording in
`skos:altLabel`. The `rdfs:label` is AOPO's own name and is often different ("high evidence level" for
"High").

```sparql
# KER assessments with high evidence. By IRI:
PREFIX AOPO: <http://purl.obolibrary.org/obo/AOPO_>
SELECT (COUNT(*) AS ?n) WHERE { ?a a AOPO:0000245 ; AOPO:0100027 AOPO:0300012 }
```

```sparql
# The same, by the AOP-Wiki wording:
PREFIX AOPO: <http://purl.obolibrary.org/obo/AOPO_>
PREFIX skos: <http://www.w3.org/2004/02/skos/core#>
SELECT (COUNT(*) AS ?n) WHERE { ?a a AOPO:0000245 ; AOPO:0100027/skos:altLabel "High" }
```

Both count 1,325 in release 2026.12.19; `AOPO:0100027 "High"` counts 0. `High` is the wording of two
individuals, one for evidence (`AOPO:0300012`) and one for quantitative understanding (`AOPO:0300026`), so
keep the predicate in the pattern.

Where the string went depends on the field:

| Field | String | AOPO individual |
|---|---|---|
| KER evidence, quantitative understanding, adjacency | gone, also from the `aopo:` names | `AOPO:0100027`, `AOPO:0100071`, `AOPO:0100070` on the KER assessment |
| Biological action | `aopo:hasAction`, goes with the legacy names | `AOPO:0100064` on the biological event |
| OECD status | stays on `nci:C25688` | `AOPO:0100058` on the AOP |
| Level of biological organisation | stays on `nci:C25664` | `AOPO:0100065` on the KE |
| Sex | stays on `pato:0000047` | `AOPO:0100076` on the applicability statement |
| Life stage | stays, on `AOPO:0200048` instead of `aopo:LifeStageContext` | `AOPO:0100077` on the applicability statement |

Sex and life stage individuals are one step further away, because AOPO puts them on the applicability
statement that also carries the rating. Not every life stage has an individual (see
[Free-text fields](#free-text-fields-mapped-once-not-duplicated)); the strings on `AOPO:0200048` are complete.

```sparql
# Key events that apply to adults
PREFIX AOPO: <http://purl.obolibrary.org/obo/AOPO_>
SELECT DISTINCT ?ke WHERE {
  ?ke a AOPO:0000105 ; AOPO:0100068 ?statement .   # key event; has applicability
  ?statement AOPO:0100077 AOPO:0300050 .           # applies to life stage: adult
}
```

This finds 79 key events in release 2026.12.19. The legacy string, `aopo:LifeStageContext "Adult"` on a key event, finds 62, because AOP-Wiki
also writes the stage as "Adults".

One legacy predicate held two fields: `aopo:has_evidence` is the evidence level on an assessment and the
free-text weight-of-evidence summary on an AOP. The summary is on `AOPO:0200033`, not on `AOPO:0100027`.

#### Old and new terms

`OrganContext` and `CellTypeContext` are listed twice, because they were used both as a class and as a
predicate. The table is generated from `vocab/aopo-terms.tsv`.

<!-- BEGIN legacy-to-AOPO table: generated by scripts/generate_aopo_mapping.py, do not edit -->

58 legacy terms: 10 classes and 48 predicates.

| Legacy term | Used as | AOPO term | AOPO label | Value on the AOPO term | Note |
|---|---|---|---|---|---|
| `aopo:AdverseOutcomePathway` | class | `AOPO:0000062` | adverse outcome pathway |  |  |
| `aopo:ApplicabilityStatement` | class | `AOPO:0000231` | applicability statement |  |  |
| `aopo:BiologicalEvent` | class | `AOPO:0000106` | key event component |  | same AOPO term as `aopo:KeyEventComponent` |
| `aopo:CellTypeContext` | class | `AOPO:0000243` | cell term |  |  |
| `aopo:KeyEvent` | class | `AOPO:0000105` | key event |  |  |
| `aopo:KeyEventComponent` | class | `AOPO:0000106` | key event component |  |  |
| `aopo:KeyEventRelationship` | class | `AOPO:0000107` | key event relationship |  |  |
| `aopo:KeyEventRelationshipAssessment` | class | `AOPO:0000245` | key event relationship assessment |  |  |
| `aopo:OrganContext` | class | `AOPO:0000244` | organ term |  |  |
| `aopo:StressorAssociation` | class | `AOPO:0000232` | stressor association |  |  |
| `aopo:AopContext` | predicate | `AOPO:0200035` | applicability description | literal | same AOPO term as `aopo:applicability_description` |
| `aopo:applicability_description` | predicate | `AOPO:0200035` | applicability description | literal |  |
| `aopo:applies_to_life_stage` | predicate | `AOPO:0100077` | applies to life stage | individual: life stage |  |
| `aopo:applies_to_sex` | predicate | `AOPO:0100076` | applies to sex | individual: sex |  |
| `aopo:applies_to_taxon` | predicate | `AOPO:0100075` | applies to taxon | IRI |  |
| `aopo:assesses_key_event_relationship` | predicate | `AOPO:0100078` | assesses key event relationship | IRI |  |
| `aopo:associates_stressor` | predicate | `AOPO:0100079` | associates stressor | IRI |  |
| `aopo:CellTypeContext` | predicate | `AOPO:0100066` | has cell term | IRI | same AOPO term as `aopo:has_cell_term` |
| `aopo:coach` | predicate | `AOPO:0200041` | coach | literal |  |
| `aopo:development_strategy` | predicate | `AOPO:0200037` | development strategy | literal |  |
| `aopo:exposure_characterization` | predicate | `AOPO:0200016` | exposure characterization | literal |  |
| `aopo:handbook_version` | predicate | `AOPO:0200043` | handbook version | literal |  |
| `aopo:has_action` | predicate | `AOPO:0100064` | has action | individual: biological action |  |
| `aopo:has_adjacency` | predicate | `AOPO:0100070` | has adjacency | individual: adjacency |  |
| `aopo:has_adverse_outcome` | predicate | `AOPO:0100007` | has adverse outcome | IRI |  |
| `aopo:has_applicability` | predicate | `AOPO:0100068` | has applicability | IRI |  |
| `aopo:has_biological_event` | predicate | `AOPO:0100061` | has biological event | IRI |  |
| `aopo:has_biological_organization_level` | predicate | `AOPO:0100065` | has biological organization level | individual: biological organization level |  |
| `aopo:has_cell_term` | predicate | `AOPO:0100066` | has cell term | IRI |  |
| `aopo:has_chemical_entity` | predicate | `AOPO:0100021` | has chemical entity | IRI |  |
| `aopo:has_downstream_key_event` | predicate | `AOPO:0000026` | has downstream key event | IRI |  |
| `aopo:has_evidence` | predicate | `AOPO:0100027` | has evidence | individual: evidence level | the free text on an AOP is on `AOPO:0200033` (weight of evidence summary) |
| `aopo:has_key_event` | predicate | `AOPO:0100031` | has key event | IRI |  |
| `aopo:has_key_event_relationship` | predicate | `AOPO:0100032` | has key event relationship | IRI |  |
| `aopo:has_key_event_relationship_assessment` | predicate | `AOPO:0100069` | has key event relationship assessment | IRI |  |
| `aopo:has_molecular_initiating_event` | predicate | `AOPO:0100036` | has molecular initiating event | IRI |  |
| `aopo:has_object` | predicate | `AOPO:0100063` | has object | IRI |  |
| `aopo:has_oecd_status` | predicate | `AOPO:0100058` | has OECD status | individual: OECD status |  |
| `aopo:has_organ_term` | predicate | `AOPO:0100067` | has organ term | IRI |  |
| `aopo:has_process` | predicate | `AOPO:0100062` | has process | IRI |  |
| `aopo:has_quantitative_understanding_level` | predicate | `AOPO:0100071` | has quantitative understanding level | individual: quantitative understanding level |  |
| `aopo:has_stressor_association` | predicate | `AOPO:0100074` | has stressor association | IRI |  |
| `aopo:has_upstream_key_event` | predicate | `AOPO:0000048` | has upstream key event | IRI |  |
| `aopo:has_wiki_license` | predicate | `AOPO:0100059` | has wiki license | individual: wiki license |  |
| `aopo:hasAction` | predicate | `AOPO:0100064` | has action | individual: biological action | same AOPO term as `aopo:has_action`; the legacy name carries the AOP-Wiki string |
| `aopo:hasBiologicalEvent` | predicate | `AOPO:0100061` | has biological event | IRI | same AOPO term as `aopo:has_biological_event` |
| `aopo:hasObject` | predicate | `AOPO:0100063` | has object | IRI | same AOPO term as `aopo:has_object` |
| `aopo:hasProcess` | predicate | `AOPO:0100062` | has process | IRI | same AOPO term as `aopo:has_process` |
| `aopo:LifeStageContext` | predicate | `AOPO:0200048` | life stage description | literal | the coded value is on `AOPO:0100077` (applies to life stage); not in `aopo.owl` yet |
| `aopo:oecd_project` | predicate | `AOPO:0200042` | OECD project | literal |  |
| `aopo:OrganContext` | predicate | `AOPO:0100067` | has organ term | IRI | same AOPO term as `aopo:has_organ_term` |
| `aopo:point_of_contact` | predicate | `AOPO:0200039` | point of contact | literal |  |
| `aopo:quantitative_considerations` | predicate | `AOPO:0200034` | quantitative considerations | literal |  |
| `aopo:quantitative_understanding_description` | predicate | `AOPO:0200047` | quantitative understanding description | literal | not in `aopo.owl` yet |
| `aopo:references` | predicate | `AOPO:0200008` | references | literal |  |
| `aopo:user_term` | predicate | `AOPO:0200015` | user term | literal |  |
| `aopo:weight_of_evidence_summary` | predicate | `AOPO:0200033` | weight of evidence summary | literal |  |
| `aopo:weight_of_evidence_value` | predicate | `AOPO:0200025` | weight of evidence value | literal |  |

<!-- END legacy-to-AOPO table -->

#### The mapping as a file

The same mapping is in the repository in two forms, generated together with the table
(`scripts/generate_aopo_mapping.py`):

* [`vocab/aopo-legacy.sssom.tsv`](../vocab/aopo-legacy.sssom.tsv), in
  [SSSOM](https://mapping-commons.github.io/sssom/) format, with the role of each term in `subject_type` and
  `object_type`;
* [`vocab/aopo-legacy.ttl`](../vocab/aopo-legacy.ttl), the pairs as `skos:exactMatch` triples. Loaded beside
  the data in your own triple store, it lets a query keep the old name and look up the new one. The public
  endpoint does not hold this file.

```sparql
# Needs vocab/aopo-legacy.ttl in the store
PREFIX aopo: <http://aopkb.org/aop_ontology#>
PREFIX skos: <http://www.w3.org/2004/02/skos/core#>
SELECT ?ke WHERE {
  aopo:has_key_event skos:exactMatch ?hasKeyEvent .
  <https://identifiers.org/aop/12> ?hasKeyEvent ?ke .
}
```

The join replaces names only. Values that became individuals still need the change described under trap 2.

## Cited publications (`--reference-nodes`)

Each AOP, key event and KER has a reference section in AOP-Wiki: one HTML text field, typed by hand
or pasted from a reference manager. With `--aopo-terms` it is written as one text block
(`AOPO:0200008`). `--reference-nodes` also reads the DOIs and PubMed IDs out of it and gives each
publication one node, shared by every record that cites it. The flag is off by default (flag-off
output is unchanged); the weekly build uses it since 2026-12-20.

```turtle
aop.events:177            dcterms:references  <https://doi.org/10.1002/cpz1.75> .

<https://doi.org/10.1002/cpz1.75>
    a                              bibo:Document ;
    bibo:doi                       "10.1002/cpz1.75" ;
    bibo:pmid                      "33735523" ;
    skos:exactMatch                pubmed:33735523 ;
    dcterms:bibliographicCitation  "..." .
```

* **Node IRI.** `https://doi.org/<doi>` when the publication has a DOI, otherwise
  `https://identifiers.org/pubmed/<pmid>` (prefix `pubmed:`). DOIs are written in lower case, as
  DOIs are case-insensitive; characters an IRI cannot hold (`<`, `>` in old Wiley DOIs) are
  percent-encoded in the IRI and kept as they are in `bibo:doi`.
* **One paper, one node.** A DOI and a PubMed ID in the same reference are the same paper. For papers
  cited by DOI in one record and by PubMed ID in another, the committed table
  `vocab/pubmed-doi.tsv` (PubMed ID to DOI, from NCBI) merges the two. The conversion never looks
  anything up; `scripts/build_pubmed_doi_map.py <xml>` refreshes the table by hand and only looks up
  PubMed IDs it does not have yet.
* **Clean-up.** HTML entities and tags are removed, also inside a DOI (`10.1016/<i>j</i>.taap...`);
  encoded links are decoded; DOIs broken by a line break or a space after a hyphen are joined; the
  sentence punctuation, closing brackets, publisher page parts (`/full`, `/pdf`, `/metrics`),
  preprint versions (`v1`) and words glued to the end (`...947701.NSCLCs`) are removed. A DOI that is
  visibly cut off is dropped, not guessed. PubMed IDs come from `PMID:`, `PubMed:` and PubMed links;
  the paper named after "Erratum in:" or "Comment in:" is not counted as cited.
* **Citation text.** `dcterms:bibliographicCitation` carries the reference as written, when the
  entry is one reference with real text around the identifier. When records word it differently,
  the most common wording is kept.
* **What is not covered yet.** References without a DOI or PubMed ID (reports, books, many older
  papers) are only in the text block; matching them against Crossref or PubMed is left for later and
  would be marked as derived (#64). The entries are not split into single references beyond the
  ones that carry an identifier.

On the 2026-12-14 export (full weekly flags, cache-only BERN2): 308,833 → 354,367 triples
(+45,534), none removed. 7,854 publications (7,807 with a DOI, 871 with a PubMed ID, 824 with
both, 47 with only a PubMed ID), 12,548 `dcterms:references` links from 154 AOPs, 314 KEs and 383
KERs, 7,770 with a citation text. 456 of 604 AOPs reach at least one publication through their own
section or their KEs and KERs. 31 candidates were dropped as cut off. A random sample of 70
extracted identifiers checked against the source text was 70/70 correct; so were 30 drawn from
the 221 (1.6 %) that needed clean-up. The one kind of wrong link seen is an entry that names a
paper and its correction in one line, where both are linked. A DOI that is already wrong in
AOP-Wiki is copied as it is: about ten on this export end early or carry a stray suffix and still
look complete (`10.18632/oncotarget.153` for `.1537`, `10.3390/cancers1414331`), and some of
those are another paper's DOI. Example queries are in
`docs/sparql-examples.md` (section 13).

## Entity Relationship Diagram

```mermaid
graph TD
    AOP["aopo:AdverseOutcomePathway<br/>(aop:{id})"]
    KE["aopo:KeyEvent<br/>(aop.events:{id})"]
    KER["aopo:KeyEventRelationship<br/>(aop.relationships:{id})"]
    STR["nci:C54571 Stressor<br/>(aop.stressor:{id})"]
    CHE["cheminf:000000 Chemical<br/>(cas:{cas})"]
    GENE["edam:data_1025 Gene<br/>(hgnc:{id})"]
    XREF["skos:exactMatch / skos:closeMatch<br/>Cross-references"]

    AOP -->|aopo:has_key_event| KE
    AOP -->|aopo:has_key_event_relationship| KER
    AOP -->|aopo:has_molecular_initiating_event| KE
    AOP -->|aopo:has_adverse_outcome| KE
    AOP -->|nci:C54571| STR
    KER -->|aopo:has_upstream_key_event| KE
    KER -->|aopo:has_downstream_key_event| KE
    STR -->|aopo:has_chemical_entity| CHE
    KE -->|edam:data_1025| GENE
    KER -->|edam:data_1025| GENE
    CHE -.->|skos:exactMatch / closeMatch| XREF
    GENE -.->|skos:exactMatch / closeMatch| XREF
```

## File Structure

### AOPWikiRDF.ttl

The main file contains all core entity data in this order:

1. Namespace prefix declarations (from `prefixes.csv`)
2. SHACL prefix declarations
3. AOP triples (type, metadata, links to KEs/KERs/stressors)
4. Key Event triples (type, metadata, biological events, cell/organ context)
5. Biological Event triples (`aopo:BiologicalEvent` with process, object, action)
6. Key Event Relationship triples (type, metadata, upstream/downstream KE links)
7. Taxonomy triples (`ncbitaxon:131567`)
8. Stressor triples (type, metadata, chemical links)
9. Biological Process/Object/Action triples (GO, PATO types)
10. Cell Type and Organ Context triples
11. Chemical triples (CAS, InChIKey, CompTox, names)
12. Mapped chemical database identifiers (ChEBI, ChemSpider, etc.)
13. Mapped gene identifiers (HGNC, Entrez, UniProt)
14. Class labels from `typelabels.txt`

### AOPWikiRDF-Genes.ttl

Contains gene mapping associations:

1. Gene prefix declarations
2. Key Event gene mappings (`aop.events:{id} edam:data_1025 hgnc:{id}, ...`)
3. KER gene mappings (`aop.relationships:{id} edam:data_1025 hgnc:{id}, ...`)
4. HGNC gene identifier triples with `skos:exactMatch` (Entrez, Ensembl) and `skos:closeMatch` (UniProt) cross-references
5. Entrez Gene identifier triples
6. Ensembl identifier triples
7. UniProt identifier triples

### AOPWikiRDF-Enriched.ttl

Contains cross-reference enrichment triples:

1. Header comment with generation date
2. Enriched prefix declarations
3. Chemical cross-references (CAS chemicals to external databases)
4. Protein ontology cross-references (PR terms to external identifiers)

### AOPWikiRDF-Void.ttl

Contains VoID dataset metadata:

1. VoID prefix declarations
2. Parent dataset (`:AOPWikiRDF`) with `void:subset` links to the three content files,
   `dcterms:publisher` (Maastricht University's ROR id, labelled with the department), plus
   the release-identity fields described under *Versioning* below
3. Pure source subset (`:AOPWikiRDF.ttl`) with provenance and triple counts
4. Enriched subset (`:AOPWikiRDF-Enriched.ttl`) with BridgeDb provenance
5. Genes subset (`:AOPWikiRDF-Genes.ttl`) with HGNC provenance
6. HGNC linkset metadata
7. Promapping linkset metadata
8. Class and property partitions describing the schema of the data graph
9. Linksets to the external datasets the data points into

#### Linksets

One `void:Linkset` per external dataset and linking property, computed from the data
files by `aopwiki_rdf.rdf.void_stats.link_target`. Object IRIs in an identifiers.org
collection (other than AOP-Wiki's own `aop.*`) or a UniProt PURL target that collection's
identifiers.org registry page; OBO terms target the ontology's `.owl` IRI.

```turtle
:void-ls-…  a void:Linkset ;
    void:subjectsTarget :AOPWikiRDF ;
    void:objectsTarget <https://registry.identifiers.org/registry/hgnc> ;
    void:linkPredicate edam:data_1025 ;
    void:triples 10304 .
```

Like the partitions, linksets are typed `void:Linkset` only, so their `void:triples`
stay out of the dataset triple count (see the YummyData note below). The publisher is
read by YummyData only from the dataset whose `void:sparqlEndpoint` equals the
endpoint URL it has registered, so that IRI is written without a trailing slash.

#### Schema partitions

`:AOPWikiRDF` also carries summary statistics for the data graph:
`void:entities`, `void:classes`, `void:properties`, `void:distinctSubjects`,
`void:distinctObjects` and one `void:vocabulary` per namespace in use. The schema
itself is published as a nested partition tree in the shape written by the SIB
void-generator, which is what tools such as rdfsolve and the SPARQL editor read:

```turtle
:AOPWikiRDF void:classPartition :void-cp-… .
:void-cp-…  void:class aopo:KeyEvent ; void:entities 1602 ;
            void:propertyPartition :void-pp-… .
:void-pp-…  void:property dcterms:isPartOf ; void:triples 3750 ;
            void:classPartition :void-ocp-… .        # IRI objects, per object class
:void-ocp-… void:class aopo:AdverseOutcomePathway ; void:triples 3750 .
# literal objects instead get void-ext:datatypePartition [ void-ext:datatype xsd:string ; void:triples n ]
```

Dataset-level `void:propertyPartition` nodes (`:void-p-…`) give per-property
`void:triples`, `void:distinctSubjects` and `void:distinctObjects`. The statistics
cover the union of the three data files, i.e. what is loaded into
`http://aopwiki.org/`; they are computed by `aopwiki_rdf.rdf.void_stats`. Partition
IRIs are derived from a hash of their key, so they are stable between releases.

This query lists every class → property → class/datatype pattern:

```sparql
PREFIX void: <http://rdfs.org/ns/void#>
PREFIX void-ext: <http://ldf.fi/void-ext#>
SELECT ?subjectClass ?property ?objectClass ?datatype ?count
FROM <http://aopwiki.org/void> WHERE {
  ?dataset void:classPartition ?cp . ?cp void:class ?subjectClass ; void:propertyPartition ?pp .
  ?pp void:property ?property .
  { ?pp void:classPartition [ void:class ?objectClass ; void:triples ?count ] }
  UNION
  { ?pp void-ext:datatypePartition [ void-ext:datatype ?datatype ; void:triples ?count ] }
}
```

#### Versioning

Two different things carry versions, and they are deliberately *not* the same
value. Conflating them is what left the served RDF advertising `pav:version "1.3"`
long after that label stopped meaning anything (issue #101).

| What | Where | Scheme | Example |
|---|---|---|---|
| The **dataset** — one weekly snapshot | `pav:version` on `:AOPWikiRDF` | calendar, from the XML export date | `"2026.08.01"` |
| The **software** — this repository | `pav:createdWith` commit URL on `:AOPWikiRDF` | git commit | `<https://github.com/marvinm2/AOPWikiRDF/commit/0eeca9a…>` |
| The **software**, for citation | `CITATION.cff`, git tags | calendar / semver | `2026.05`, `v2.2` |

`pav:version` is **derived at generation time** from the AOP-Wiki XML filename
(`aop-wiki-xml-2026-08-01` → `2026.08.01`) by
`aopwiki_rdf.provenance.derive_dataset_version`, so it cannot drift out of date.
If the filename does not carry a parseable date the triple is **omitted** rather
than guessed — no version is honest, a stale one is not.

The commit URL means a consumer can pin an exact release from the endpoint alone:

```sparql
PREFIX pav: <http://purl.org/pav/>
SELECT ?version ?builtOn ?commit WHERE {
  <https://aopwiki.rdf.bigcat-bioinformatics.org/AOPWikiRDF>
      pav:version ?version ;
      pav:createdOn ?builtOn ;
      pav:createdWith ?commit .
  FILTER(isIRI(?commit))
}
```

The `isIRI` filter is defensive rather than required here — pinning the subject to
`:AOPWikiRDF` is already enough, because only the parent carries a commit URL. It
is worth keeping if you loosen the subject, since `pav:createdWith` is reused on
the *subset* nodes with string literals naming the input files.

`dcat:accrualPeriodicity` is `freq:weekly`, matching the actual regeneration
cadence (Saturdays 08:00 UTC). It previously read `freq:quarterly`, which told
consumers to expect refreshes four times less often than they actually happen.

#### HCLS levels and the run activity (`--void-hcls`, off by default)

With `--void-hcls` (config `void_hcls`) the VoID also follows the three levels of the
[W3C HCLS dataset description profile](https://www.w3.org/TR/hcls-dataset/) and records
the run with PROV-O (issues #122, #123). The data files are unchanged.

| Level | Node | Adds |
|---|---|---|
| Summary | `:AOPWikiRDF` (existing) | `dctypes:Dataset`, title, description, concept DOI, paper, keywords, contact (the issue tracker), `pav:hasCurrentVersion` |
| Version | `:AOPWikiRDF-<version>` (new) | `dcterms:isVersionOf :AOPWikiRDF`, `pav:version`, created/issued, creators (ORCID), publisher, licence, `dcat:distribution` to the three files, `prov:wasGeneratedBy`, `prov:wasDerivedFrom` the inputs |
| Distribution | `:AOPWikiRDF.ttl`, `:AOPWikiRDF-Enriched.ttl`, `:AOPWikiRDF-Genes.ttl` (existing subsets) | `dcat:Distribution`, `dcat:downloadURL`/`void:dataDump` (the file under `data_dump_base`), `dcat:mediaType` text/turtle, `dcat:byteSize`, `dcat:accessService` the endpoint |

The SPARQL endpoint becomes a `dcat:DataService` (`dcat:endpointURL`, `dcat:servesDataset
:AOPWikiRDF`). The run is a `prov:Activity` `:AOPWikiRDF-<version>-run` with
`prov:startedAtTime`/`prov:endedAtTime`, `prov:used` for the XML export (with its
`pav:version` and, when the run downloaded it, `pav:retrievedFrom`), HGNC, the Protein
Ontology mapping and BridgeDb (one `dcterms:hasPart` per gene and chemical database with
its version and build date), `prov:wasAssociatedWith` the generating commit, and
`rdfs:seeAlso` the GitHub Actions run when there is one. HGNC and promapping publish no
release number; their date is the linksets' `pav:importedOn`.

Three things consumers should know:

- `:AOPWikiRDF` keeps everything it had (`pav:version`, `void:subset`, partitions, ...),
  although HCLS keeps those off the summary level. Every known consumer names this IRI.
- `void:triples` stays on the three subset nodes only, and the version node is not a
  `void:Dataset`, so tools that sum `void:triples` over `void:Dataset` do not count twice.
- The subsets' old `dcat:downloadURL`s pointed at the AOP-Wiki XML export (and 404); with
  the option on they are replaced by the TTL file URLs. The version node also carries the
  commit as `pav:createdWith`, so the `isIRI` note above no longer holds for every subject.

Nothing is added when the XML file name gives no dataset version. Every constant
(DOI, paper, keywords, creators, licence) is taken from `CITATION.cff`, `README.md`,
`data/LICENSE-DATA` or the Zenodo upload workflow, and `tests/unit/test_void_hcls.py`
checks it against them.

### ServiceDescription.ttl

SPARQL service description for the public endpoint at `https://aopwiki.rdf.bigcat-bioinformatics.org/sparql`.
Its `sd:defaultDataset` lists three named graphs: `http://aopwiki.org/`, whose
`sd:graph` is the `:AOPWikiRDF` VoID dataset; `http://aopwiki.org/void`, which holds
`AOPWikiRDF-Void.ttl`; and `http://aopwiki.org/servicedescription`, which holds
`ServiceDescription.ttl`. Keeping the metadata out of the data graph means schema
statistics and mined schemas describe AOP-Wiki data only, and keeping the two metadata
files apart lets an endpoint serve either one by CONSTRUCTing a single graph.

Partition nodes are deliberately **not** typed `void:Dataset`, and `:AOPWikiRDF` carries
no `void:triples` of its own (its three file subsets do). YummyData's crawler sums
`void:triples` over every subject typed `void:Dataset`, so either would inflate the
triple count it reports for the endpoint.
