# YARRRML evaluation for AOP-Wiki conversion

For the shared branch contents and an independent SDM-RDFizer sample run, start with [HANDOFF.md](HANDOFF.md).

**Research conclusion: keep Python in production. If YARRRML implementation proceeds, use Morph-KGC as the preferred candidate from the engines tested here.** Morph-KGC reproduced all 73,065 statements from the RMLMapper prototype on the full XML export, taking 94 seconds and 394 MiB peak physical memory, including a new Python XML preparation step. SDM-RDFizer finished in 25 seconds but changed some literal values, including adding backslashes before apostrophes. Neither alternative accepted the original mappings unchanged. A migration still needs equivalent text cleaning, the remaining mappings, and evidence that the team finds the rules easier to maintain. This is not a complete production-pipeline comparison.

**The controlled ID-resolution test adds a viable RMLMapper alternative:** resolving IDs and relationship targets in Python, then emitting links directly, produced exactly the same 73,065 statements in **8.55 seconds including preprocessing**, using approximately **1,203 MiB peak physical RAM**. Public-ID resolution alone took 176 seconds against a fresh 253-second control. The largest runtime reduction came from removing relationship joins. The Morph-KGC preference therefore rests on Python integration and lower measured resident memory; RMLMapper should not be rejected on the speed of the original mappings alone. See the controlled comparison below.

YARRRML can reproduce the identifiers, relationships, and KER assessments tested here. The expanded comparison covers 20 real AOPs, 194 Key Events, and 195 Key Event Relationships. Of the 5,691 RDF statements compared, 5,504 match Python's output exactly. The remaining 187 statements contain text that Python cleans differently: descriptions and abstracts need equivalent HTML removal and line-ending handling.

This directory contains working conversion experiments and their inspected outputs. YARRRML rules are translated into RML, then executed by RMLMapper or, with adapted mappings and prepared XML, Morph-KGC and SDM-RDFizer. The resulting RDF is compared with output from the repository's actual Python parser and writer. Production code is unchanged.

## What changed after testing the alternative engines

- **Two alternatives were actually run:** Morph-KGC 2.10.0 and SDM-RDFizer 4.7.5.15.4.1, each on four fixture cases, the 20-AOP sample, and the full export. FlexRML, RMLStreamer, and Matey remain untested locally.
- **The recommendation includes an explicit trade-off:** prefer Morph-KGC for Python integration and lower measured resident memory if implementation proceeds. The subsequent controlled test also demonstrated fast, exact output from RMLMapper after moving ID and relationship-target resolution into Python. SDM-RDFizer changed text values, so runtime alone does not make it the recommended choice.
- **The proposed design includes XML preparation in Python:** both alternatives rejected the original mappings. The successful variant resolves IDs and simplifies the XML references before the mapping engine runs. Preparation is included in the reported alternative-engine time and memory measurements.
- **The limits remain explicit:** the alternatives produce 73,065 statements within the implemented scope. Python produces 134,267 core statements, leaving 61,202 outside this prototype's coverage. Morph-KGC also retains the 2,416 known text differences from Python. The new tests support tool selection; they do not complete the production replacement.

## Tools used in the experiment

The conversions ran locally using command-line tools. YARRRML describes the mapping rules; the selected engine performs the conversion after those rules have been translated into RML.

| Tool | Version | What it did |
|---|---|---|
| [YARRRML Parser](https://github.com/RMLio/yarrrml-parser), npm package `@rmlio/yarrrml-parser` | 1.12.2 | Translated [the YAML mapping rules](mapping.yarrrml.yml) into [an RML mapping file](mapping.rml.ttl). |
| [RMLMapper](https://github.com/RMLio/rmlmapper-java) | 8.1.0-r380 | Read the XML, executed the generated RML mappings, and wrote RDF in Turtle format. |
| [Morph-KGC](https://morph-kgc.readthedocs.io/en/stable/documentation/) | 2.10.0 | Executed adapted RML on prepared XML and wrote N-Triples. Its direct YARRRML input option was not tested. |
| [SDM-RDFizer](https://github.com/SDM-TIB/SDM-RDFizer) | 4.7.5.15.4.1 | Executed the same adapted RML and prepared XML and wrote N-Triples. This is the installed Python package version. |
| Node.js | 24.13.0 | Ran YARRRML Parser. |
| Java | 21.0.9 | Ran RMLMapper. |
| Python and the repository's existing parser and RDF writer | Python 3.13.0 | Produced the reference RDF from the same XML input. |
| RDFLib | 7.6.0 | Compared the RDF statements and saved the exact missing and additional statements. |

The sequence was:

```text
YARRRML mapping rules -> YARRRML Parser -> RML mapping file
XML + RML mapping file -> RMLMapper -> RDF
Same XML -> existing Python converter -> reference RDF
Both RDF outputs -> RDFLib -> comparison results

Alternative-engine tests:
Same original XML -> Python preparation -> derived XML
Adapted YARRRML -> same YARRRML Parser -> adapted RML
Derived XML + adapted RML -> Morph-KGC or SDM-RDFizer -> RDF
RDF -> exact comparisons with Python and saved RMLMapper output
```

## What was tried and what was not

| Item | Status | What this means |
|---|---|---|
| Local YARRRML-to-RML compilation and XML-to-RDF execution | Executed | Both command-line tools were run, and the generated RDF was checked against Python output. |
| Public ID lookup, selected properties, relationship links, and AOP-specific KER assessments | Executed | These mappings were tested on the sample XML, one real AOP, and a broader selection of 20 real AOPs. |
| Older ID attributes, missing optional fields, and different assessments of a shared KER | Executed | Modified copies of the sample XML tested these cases. The final mappings match Python output for all three. |
| HTML text handling | Compared; differences remain | For RMLMapper and Morph-KGC, inspection identified 174 description values and 13 abstracts that differ in the 20-AOP sample, and 2,067 descriptions and 349 abstracts in the full snapshot. HTML removal and line-ending handling explain these differences. SDM-RDFizer adds whitespace and apostrophe-escaping differences, detailed below. Equivalent text cleaning has not yet been implemented. |
| Parent-level joins over repeated relationship paths | Tried, then replaced | The broader test exposed 48 missing links involving initiating events and adverse outcomes. Processing each event reference separately recovered all 48. The final mapping processes repeated links as individual records. |
| RMLMapper strict mode | Tried, then replaced | It rejected missing optional relationship paths in this experiment. The final comparison uses normal mode. |
| [Matey](https://github.com/RMLio/matey) browser editor | Researched only | Its documentation was reviewed. The editor was not opened, configured, or used to author or execute these mappings. Its usability for team collaboration was not tested. |
| Morph-KGC and SDM-RDFizer | Installed and executed | Both rejected the original mapping on the fixture. With prepared XML and adapted mappings, both completed four fixtures, the 20-AOP sample, and the full export. Morph-KGC matched RMLMapper exactly; SDM-RDFizer changed text values. Details below. |
| FlexRML and RMLStreamer | Documentation reviewed only | Neither was installed or executed. |
| Hosted mapping API | Not tried | All conversion execution was local. |
| Full XML conversion and comparison for implemented mappings | Completed with all three engines | RMLMapper completed on retry in 436 seconds with a 1 GiB Java heap. Morph-KGC and SDM-RDFizer completed the prepared-input variant in 94 and 25 seconds respectively. All 73,065 scoped statements were compared for each engine. Remaining production mappings and enrichment are outside these results. |
| Remaining mappings and external enrichment | Not evaluated | Chemical/stressor mappings, taxonomy, biological events, licensing, dataset metadata, gene detection, and external database lookups were outside the comparison. |
| Runtime and process memory | Measured for the current implementations | Python and RMLMapper each had three fresh-process runs on the 20-AOP sample, plus the full-export measurements and RMLMapper retry. Each alternative had one measured run per prepared-input case, including the full export. The configurations differ, output coverage differs from Python, and enrichment is disabled. |
| Pre-resolved IDs and direct relationship links in RMLMapper | Controlled variants executed | Three runs per variant on 20 AOPs and one per variant on the full export. All versions produced identical RDF. Resolving public IDs alone improved full-input time by about 30%; resolving targets and removing joins reduced total preprocessing and mapping time from 253 seconds to 8.55 seconds. Full-input memory use did not improve. |
| Production integration and team maintenance workflow | Not tried | The production pipeline was not changed. No deployment or collaborative editing exercise was performed. |

## Recommendation

Keep the current Python converter as the production implementation. The instrument comparison is complete enough to recommend Morph-KGC for a separate implementation issue, conditional on accepting a Python XML preparation stage. The next decision is whether the team can understand, change, and review these rules more easily than the current Python modules. Feasibility alone is not a sufficient reason to migrate.

YARRRML's potential benefits are explicit mapping files, review of ontology changes separately from procedural code, and reuse of mapping definitions across compatible tools. These are maintenance and workflow benefits, not demonstrated speed or memory improvements. They remain to be demonstrated for this team. The original issue's reference to a 2,500-line script should also be reconsidered: the current local Python implementation already has separate parser, mapping, writer, and orchestration modules. It is the relevant baseline for a migration decision.

| Instrument | Recommendation | Reason |
|---|---|---|
| YARRRML | Retain as a candidate mapping format. | The tested mappings are feasible, but a migration should depend on demonstrated maintenance benefits and acceptable execution costs. |
| YARRRML Parser | Use where the selected engine needs compiled RML. | Version 1.12.2 was executed successfully. Some other engines accept YARRRML directly. |
| RMLMapper | A viable fast candidate with pre-resolved relationship targets, if its RAM and Java requirements are acceptable. | The original mapping took several minutes. The controlled direct-link variant produced identical RDF in 8.55 seconds including preprocessing, with approximately 1,203 MiB resident RAM. This demonstrates that mapping design materially affects its runtime. |
| Morph-KGC | Preferred candidate if implementation proceeds. | It matched the saved RMLMapper graph exactly on all six prepared-input cases, including the full export. Its 94-second full run included preparation and used 394 MiB resident RAM. It still needs the documented text cleanup and remaining mapping coverage. |
| SDM-RDFizer | Do not select on runtime alone. | It completed the full export in 25 seconds, but changed whitespace and added literal backslashes before apostrophes. Those value changes need resolution before claiming equivalent output. |
| Python | Keep the current production converter, orchestration, and enrichment. | It is the working baseline. Downloads, BERN2, other external lookups, caching, and metadata handling remain appropriate Python responsibilities if mappings are later migrated. |
| Matey | Treat as an optional editor. | Documentation was reviewed, but its usability and suitability for team collaboration were not tested. It is not required for command-line execution or GitHub Actions. |

**BERN2 remains part of the recommended conversion pipeline.** Python should continue coordinating its gene annotation requests, cache, and fallback behavior. BERN2 was disabled during this experiment to isolate the mapping comparison; preserving its output must be verified during implementation.

The current Python converter is already split into modules. Any migration should build on that structure and replace individual mapping responsibilities in stages. The benefit to demonstrate is easier maintenance and review. The measured run provides no reason to adopt YARRRML for speed.

The full migration requires substantial compatibility work beyond the demonstrated mappings: text cleaning, the remaining XML structures, production configuration options, integration with enrichment and publication, and acceptable full-export resource use. A production switch should wait until the required output matches across a full export, with intentional changes documented separately. The research supports Morph-KGC as the next implementation candidate; it does not establish a complete replacement converter.

## RMLMapper history and alternative engines

The current Java implementation's changelog starts with version 0.1.0 on **2 July 2018**, approximately eight years before this evaluation. The tested version, 8.1.0, is the release currently identified as latest by the project's release page. Its age does not establish that it is obsolete or explain the observed performance. The retry shows that the initial four-minute cutoff was too short for the tested full-input mapping run. The contribution of heap size and mapping design has not been isolated. [RMLMapper changelog](https://github.com/RMLio/rmlmapper-java/blob/development/CHANGELOG.md), [release page](https://github.com/RMLio/rmlmapper-java/releases/tag/v8.1.0).

YARRRML is the mapping format and RMLMapper is one execution engine. Choosing the format does not require choosing that engine. Engines can differ in XPath support, functions, RML versions, and execution behavior, so compatibility must be checked rather than assumed.

| Alternative | Relevance to AOP-Wiki | Important limitation | Local test status |
|---|---|---|---|
| [Morph-KGC](https://morph-kgc.readthedocs.io/en/stable/documentation/) | Python integration and XML support; the strongest candidate in these tests. | The original complex XPath lookups failed. The successful variant uses Python preparation and simpler paths. | Executed on four fixtures, 20 AOPs, and full export; exact match to RMLMapper. |
| [SDM-RDFizer](https://github.com/SDM-TIB/SDM-RDFizer) | Python RML engine; shortest full-export runtime observed here. | Original namespace-wildcard iterator failed. Prepared-input runs completed but altered literal values. | Executed on the same six cases; exact fixture matches, text differences on real data. |
| [FlexRML](https://github.com/wintechis/flex-rml) | A native C++ engine focused on speed and memory efficiency; its current README documents XML sources. | The project explicitly describes itself as experimental, with stability not guaranteed. It is an exploratory option rather than an immediate production recommendation. | Documentation reviewed only. |
| [RMLStreamer](https://github.com/RMLio/RMLStreamer) | An alternative designed for larger inputs and streams. | Its documented setup requires a Flink cluster, including for local execution. That adds operational complexity to a weekly conversion job. | Documentation reviewed only. |

The specific Morph-KGC restriction is described in its [XML reference documentation](https://morph-kgc.readthedocs.io/en/latest/rml/#hierarchical-data). Its [stable documentation](https://morph-kgc.readthedocs.io/en/stable/documentation/#yarrrml) separately confirms YARRRML support. The recommendation here rests on the local tests below, rather than documentation or generic performance claims.

## Alternative-engine tests and output inspection

Both engines were first given the original compiled RML and original fixture XML. Morph-KGC failed with `SyntaxError: invalid predicate` on the complex XPath references; SDM-RDFizer failed with `KeyError: ':'` while processing the namespace-wildcard iterator. Neither was a direct replacement for RMLMapper with those rules.

To test a practical alternative, [a small Python preparation step](prepare_alternative_xml.py) creates a derived XML file. It resolves public IDs from the reference tables, adds parent and endpoint IDs, and supplies a consistent target-ID attribute for older and newer KE references. It also renames nested KE references to avoid an SDM-RDFizer iterator ambiguity, trims assessment ratings as Python does, and omits empty mapped text elements. Empty tags had caused Morph-KGC to emit `None` text and SDM-RDFizer to fail. The original XML remains saved separately. The namespace and nonempty descriptive text are retained; HTML cleaning is not added.

[The adapted YARRRML](mapping-prepared.yarrrml.yml) uses these attributes and simple field paths. YARRRML Parser compiled it into [RML](mapping-prepared.rml.ttl), which both engines executed. Neither engine's source code was modified. Morph-KGC used one process. SDM-RDFizer used duplicate removal, ordered processing, N-Triples output, and no enrichment. Both ran with UTF-8 enabled; otherwise SDM-RDFizer failed on Windows when writing a Unicode character. Direct YARRRML execution, native engine functions, and alternative tuning configurations were not tested.

| Prepared-input case | Morph-KGC inspection | SDM-RDFizer inspection |
|---|---|---|
| Fixture, older ID attributes, missing optional fields, shared KER | Exact Python and RMLMapper matches: 66, 66, 62, and 73 statements respectively. | Same exact matches. |
| 20 real AOPs | 5,691 statements; exact RMLMapper match. Against Python, the same 187 known HTML/line-ending differences remain. | 5,691 statements; 207 differ from Python. Against RMLMapper, 197 values differ: 190 through whitespace/line endings and seven also through added backslashes before apostrophes. |
| Full export | 73,065 statements; exact RMLMapper match. Against Python, the same 2,416 known HTML/line-ending differences remain. | 73,065 statements; 2,680 differ from Python. Against RMLMapper, 2,567 values differ: 2,535 through whitespace/line endings and 32 also through added backslashes before apostrophes. |

All compared identifiers, types, and links match in the successful alternative-engine runs. The real-data SDM-RDFizer differences concern literal values. Apart from the apostrophe changes, they are explained by surrounding whitespace and line endings. For example, a parsed RDF value contains `Young\'s` where the reference contains `Young's`: the backslash is part of the text value, not just a different RDF serialization. Against Python, HTML removal explains some of those changes inside markup; apostrophe changes still remain in ten full-export values and two sample values after the diagnostic HTML/whitespace normalization. Diagnostic normalization does not change the outputs or make the exact comparison pass. The original inspection therefore still records ten unclassified pairs for the full SDM-RDFizer run; [the supplementary inspection](outputs/alternatives/inspection-summary.json) identifies their cause and accounts for all differences against RMLMapper.

| Full-export implementation | Time | Peak physical memory | Peak committed memory | Output |
|---|---:|---:|---:|---|
| Existing Python core conversion, earlier reference run | 2.84 s | 288.38 MiB | 881.07 MiB | 134,267 statements; 73,065 selected for comparison |
| RMLMapper, original XML and original mapping, earlier retry | 436.13 s | 1,241.16 MiB | 1,308.53 MiB | 73,065 statements |
| RMLMapper, original mappings, fresh controlled run | 253.03 s | 1,019.56 MiB | 1,274.91 MiB | 73,065 statements; exact earlier RMLMapper match |
| Python ID resolution + RMLMapper, existing joins retained | 176.06 s | 1,197.55 MiB | 1,265.59 MiB | 73,065 statements; exact RMLMapper match |
| Python ID/target resolution + RMLMapper, direct links | 8.55 s | 1,203.31 MiB | 1,267.91 MiB | 73,065 statements; exact RMLMapper match |
| Python preparation + Morph-KGC | 94.45 s | 394.00 MiB | 977.87 MiB | 73,065 statements; exact RMLMapper match |
| Python preparation + SDM-RDFizer | 25.39 s | 606.27 MiB | 1,201.52 MiB | 73,065 statements; text changes described above |

Each alternative row is one fresh-process trial, including interpreter startup, XML preparation, engine imports, conversion, and writing. Preparation itself took approximately 0.86 seconds on the full export. Compilation and subsequent graph comparison are excluded. Both alternatives used byte-identical prepared XML and compiled RML, checked by hashes. They processed the same full source snapshot as the earlier runs: 587 AOPs, 1,583 KEs, and 2,336 KERs. The 20-AOP runs took 10.02 seconds / 194.63 MiB resident for Morph-KGC and 3.81 seconds / 161.96 MiB for SDM-RDFizer.

These results show that execution design can reduce the observed cost of this prototype. They do not isolate an engine-only ranking: the alternative engines use their prepared XML and adapted mappings, while the controlled RMLMapper variants below use a separate preparation and mapping design. The RMLMapper variants do isolate changes within one engine. The old 436-second run should not be used to attribute the alternatives' entire improvement to engine choice. Python still has the shortest observed runtime despite producing more statements. No converter ran BERN2 or other external enrichment, and these Windows trials do not predict GitHub Actions performance directly.

**Recommendation from these tests:** Morph-KGC remains a reasonable preferred candidate for Python integration and lower measured physical memory, while the optimized RMLMapper variant is a viable faster execution path in these trials if its higher RAM use and Java dependency are acceptable. Both preserve the tested RDF. Their different preparation and mapping designs prevent treating the timings as an engine-only benchmark. Keep SDM-RDFizer as an alternative requiring text-preservation work. Any adoption should accept a Python preparation stage and verify text cleanup, remaining mappings, production options, and target-runner resources before switching production.

## Controlled test of ID resolution and relationship joins

This test asks whether the expensive part of the original RMLMapper conversion is repeated public-ID searches, relationship joins, or both. It changes the prototype only; production code and the original mapping file are unchanged.

| Version | Change from the original |
|---|---|
| Original | Raw XML, XPath searches through the reference tables, and existing relationship joins. |
| IDs only | A small Python step builds ID dictionaries once and writes public IDs onto a derived XML copy. Mappings read those attributes instead of searching the reference tables. Every original relationship join remains unchanged. |
| IDs and direct links | The same derived XML as the IDs-only version, but relationship objects are written directly from resolved target IDs. The mapper no longer needs those joins. |

[The preprocessing code](pre_resolve_ids.py) adds public IDs, parent AOP IDs, KER IDs, and endpoint IDs. It does not clean text or change existing IDs, values, or XML structures. XML canonicalization confirmed that removing the added attributes restores the original content exactly. Both prepared variants receive byte-identical XML. An automated assertion checks that the IDs-only mapping retains all original joins.

All variants use RMLMapper 8.1.0-r380, the same Java executable, a 1 GiB heap, fresh sequential processes, and the same underlying source XML. The sample uses three runs per variant with alternating order; the full export uses one run per variant. Preprocessing is included in the totals below. Mapping compilation and subsequent RDF/XML verification are measured or performed separately and excluded from those totals.

| Version | 20-AOP total, median of three runs | Full-input preprocessing | Full-input mapping | Full-input total | Full-input peak physical RAM |
|---|---:|---:|---:|---:|---:|
| Original | 4.67 s | None | 253.03 s | 253.03 s | 1,019.56 MiB |
| IDs only | 5.35 s | 0.71 s | 175.35 s | 176.06 s | 1,197.55 MiB |
| IDs and direct links | 3.54 s | 0.83 s | 7.72 s | 8.55 s | 1,203.31 MiB |

The full source contains 587 AOPs, 1,583 KEs, and 2,336 KERs. Every variant produced the same **73,065 RDF statements**, with **zero missing or extra statements** between variants. The sample versions also match exactly on all 5,691 statements. Saved RDF hashes are identical across the three sample repetitions within each variant. The fresh original full-output graph was also checked against the earlier full retry and is identical. No text normalization was applied to make these equality checks pass.

Public-ID lookup is a real contributor at the larger input size: resolving IDs once reduced full-input total time by approximately 30%. It did not demonstrate a benefit on the small sample, where startup and run-to-run variation matter more. Resolving relationship targets and removing the joins produced the larger change: approximately **29.6 times faster**, or a **96.6% reduction** in total preprocessing and mapping time, against the fresh original control.

The controlled result therefore supports a more specific conclusion than blaming XPath in general: repeated ID searches contribute, but the join-based relationship execution is the larger observed cost in these mappings. A small preprocessing stage can remove both without modifying RMLMapper or changing the tested RDF. It does not remove every possible XPath cost or establish the best engine for other mappings.

**Memory did not improve on the full input.** Peak physical RAM was about 1.2 GiB for the prepared variants, versus about 1.0 GiB in the fresh control. Peak committed memory was similar: approximately 1,266–1,268 MiB prepared versus 1,275 MiB original. These are maximum individual-process peaks from sequential preprocessing and mapping; the benchmark coordinator is excluded. Compilation used about 0.19–0.26 seconds per full-input variant; adding it would make the direct-link total approximately 8.74 seconds.

The current control completed in 253 seconds, whereas an earlier unchanged run took 436 seconds. This variation is why the optimization ratios use the fresh control, not the historical number. One full trial per variant supports the large observed improvement but does not establish a precise, generally repeatable speed ratio.

This optimization does not add the 61,202 statements outside the prototype's coverage or fix the known HTML/line-ending differences from Python. It preserves the original YARRRML graph exactly. Completing those areas remains implementation work.

[Controlled-test measurements](outputs/id_resolution/summary.json) include per-run time, preprocessing cost, process-memory peaks, input/mapping/RDF hashes, canonical XML verification, and exact graph comparisons. The generated full-input mappings are saved for [IDs only](outputs/id_resolution/full_export/ids_only/mapping.yarrrml.yml) and [IDs with direct links](outputs/id_resolution/full_export/ids_and_links/mapping.yarrrml.yml).

## What a complete production comparison would mean

A full XML input file and a complete production pipeline are different test scopes.

| Test | Completed in this research? | What it establishes |
|---|---|---|
| Compare selected mappings on the same 20-AOP XML sample | Yes | Selected RDF structures match, with the documented text differences. |
| Convert and compare the implemented mappings against the whole saved XML export | Yes, with all three engines | RMLMapper completed on retry; Morph-KGC and SDM-RDFizer completed with prepared XML. All 73,065 scoped statements were compared and inspected for each engine. Python also generates additional areas outside that scope. |
| Compare complete production pipelines with equivalent outputs | No | The complete YARRRML replacement does not exist. Remaining mappings, production feature options, BERN2 and other enrichment, metadata, and workflow integration were not exercised together. |

The last comparison would run both complete pipelines on the same XML, use the same production options and controlled enrichment inputs or caches, and compare the required RDF outputs and total process-tree resources. It is an acceptance check if implementation proceeds. The alternative-engine tests above already provide compatibility and resource evidence for the implemented mapping scope; they do not supply the remaining production behavior.

## What belongs in research and what belongs in implementation

Resource measurements are useful during instrument research because they can identify practical limits before the project adopts a tool. They can be collected using the current prototype without completing every mapping. They do not establish the performance of a complete replacement converter when the two implementations still produce different amounts of RDF.

| Area | Work at the research stage | Work in the implementation issue |
|---|---|---|
| Chemical/stressor mappings, taxonomy, biological events, and licensing | Record that the current comparison does not establish compatibility for these areas. The XML mapping approach has been demonstrated, but these specific rules remain untested. | Implement the rules selected for migration and compare their output with Python. Each area needs its own coverage checks. |
| Dataset metadata | Retain Python metadata generation in the recommended design; this experiment did not compare that output. | Verify that metadata still correctly describes the datasets generated by the combined pipeline. It does not have to be rewritten in YARRRML. |
| Gene detection and external lookups | Retain BERN2 and the existing Python enrichment components. They were disabled to isolate the mapping experiment. | Verify their integration, gene associations, caches, and fallback behavior with the new mapping stages. |
| Runtime and memory | Measure the current implementations on the same saved XML and state the differences in output coverage and execution settings. | Repeat the measurements when both pipelines have the same required behavior, including the production options, in the intended GitHub Actions environment. |

This separates a tool-selection recommendation from a claim that the complete replacement has already been implemented and validated.

## Original RMLMapper comparison results

An RDF statement, also called a triple, records one fact, such as an AOP's title or its link to a Key Event. The comparison checks the statements and their values, so matching statement counts alone are insufficient.

| Test | Python statements compared | YARRRML statements | Result |
|---|---:|---:|---|
| Existing sample XML | 66 | 66 | Exact match |
| Older `id` attributes on KE references | 66 | 66 | Exact match |
| Missing optional abstracts and backgrounds | 62 | 62 | Exact match |
| Two AOPs assigning different ratings to the same KER | 73 | 73 | Exact match |
| Sample XML with HTML in its abstract | 66 | 66 | Abstract text differs |
| Real AOP 1 from the pinned export | 100 | 100 | Abstract text differs |
| Broader selection of 20 real AOPs | 5,691 | 5,691 | 5,504 exact matches; 187 text values differ |
| Full XML snapshot, implemented mapping scope | 73,065 | 73,065 | 70,649 exact matches; 2,416 text values differ |

Both real-data samples were extracted from `data/compat-golden/aop-wiki-xml-2026-06-18.gz`. The first contains one AOP, four KEs, and three KERs. The broader sample contains 20 AOPs, 194 KEs, 195 KERs, and their supporting XML records, totaling 6,296,332 bytes. Original IDs, field values, and the XML namespace are retained; the extraction script writes a new XML file containing the selected records. The original Python/RMLMapper comparison adds no public-ID fields before conversion; the later alternative-engine tests explicitly prepare a separate XML view as described above.

The 20 AOPs were selected to include many linked events, shared KERs, long text, missing optional fields, and varied applicability and biological-event records. Among them, seven lack an abstract and twelve lack background text. The sample is deliberately varied, rather than random or statistically representative. Selection reasons are saved in [selection.json](outputs/real_aops_20/selection.json). Applicability and biological-event mappings themselves remain outside the comparison.

## Inspection of the original RMLMapper outputs

The generated RDF, exact differences, and compiler and mapper logs were inspected. The assessment below refers to the final 20-AOP run, after correcting the missing-link problem.

| Output checked | Inspection result | Meaning for the project |
|---|---|---|
| Entity identifiers and types | Both outputs contain the same 20 AOPs, 194 KEs, and 195 KERs. All compared identifier statements match. | The tested mappings preserve public AOP-Wiki identities. |
| AOP membership | All 230 AOP-to-KE links and 214 AOP-to-KER links match exactly. | The corrected mappings preserve the tested pathway connections. |
| Initiating events and adverse outcomes | All 20 initiating-event links and 35 adverse-outcome links match exactly. | Processing each repeated event reference separately resolves the omissions found in the initial broader run. |
| KER endpoints | All 195 upstream and 195 downstream links match exactly. | The tested relationships connect the same events as Python's output. |
| AOP-specific assessments | All 214 assessment nodes, their AOP and KER links, and their evidence, adjacency, and quantitative-understanding ratings match. | Ratings remain attached to the correct AOP and KER, including shared KERs. |
| Descriptions and abstracts | 174 description values and 13 abstract values differ. For each value, removing HTML tags and normalizing CRLF to LF accounts for the complete difference. No other unexplained differences remain. | Text conversion is the remaining compatibility problem within the tested mapping scope. It must be resolved before claiming equivalent output. |
| Compiler and mapper logs | Both logs are empty in the final broader run. | The tools reported no messages; correctness is supported by the statement comparison, not by the logs alone. |

The first 20-AOP run missed 48 links: 24 general KE membership links, three initiating-event links, and 21 adverse-outcome links. The single-AOP test had not exposed these cases. The mapping was changed to process each initiating-event and adverse-outcome reference as its own record. The rerun recovered all 48 without adding unexpected links. [Initial inspection](outputs/real_aops_20_initial/inspection.json) and [final inspection](outputs/real_aops_20/inspection.json) retain the evidence.

The final outputs each contain 5,691 statements. Of these, 5,504 are identical. The remaining 187 pairs have different text values; they are still reported as exact differences. The diagnostic text comparison explains them but does not silently treat the original RDF outputs as equal.

The original comparison timed Python parsing and writing after imports, while RMLMapper started a new Java process. Those timings are retained in the comparison summary but should not be used as a fair startup comparison. The separate measurements below include fresh-process startup for both converters and add process-memory measurements.

## Full XML comparison after retry

The first full-input run was stopped at four minutes. That was a bounded attempt, not proof that RMLMapper could not complete the conversion. The retry used the same XML and unchanged mapping file, verified by matching file hashes. Its Java heap limit increased from 512 MiB to 1 GiB and its deadline from four to fifteen minutes. Conversion finished after 436.13 seconds, before the new deadline.

The complete XML contains 587 AOPs, 1,583 KEs, and 2,336 KERs. Python produced 134,267 core RDF statements. Selecting the types and predicates implemented by the prototype gave 73,065 reference statements; RMLMapper also produced 73,065. Both RDF files were parsed successfully and their statements compared.

| Inspection | Full-input result |
|---|---|
| Entity coverage | The same 587 AOPs, 1,583 KEs, 2,336 KERs, and 3,277 AOP-specific assessment nodes occur in both scoped outputs. |
| Exact statement matches | 70,649 statements match exactly. |
| Descriptions | 2,067 text values differ. HTML removal and line-ending normalization explain each difference completely. |
| Abstracts | 349 text values differ for the same reasons. |
| Identifiers, types, links, and other compared values | No missing or unexpected statements remain outside the explained text differences. |
| Logs | Compiler and mapper logs are empty. |

The initial cutoff therefore left an avoidable gap, which this retry resolves for the implemented mappings. It does not resolve text cleaning or extend mapping coverage to the complete production pipeline. The [retry record](outputs/full_export_retry_1024m/retry.json) and [full-input inspection](outputs/full_export_retry_1024m/inspection.json) contain the results.

## Runtime and memory measurements

The following table records the original Python/RMLMapper measurements. Each converter ran separately on the same saved XML. Python imports and Java startup are included. XML preparation, RDF validation, enrichment, and comparison are outside these timed processes. Successful output files were subsequently checked as valid Turtle. The alternative-engine table above uses a different execution path and includes its Python XML preparation in both time and memory measurements.

| Input and converter | Runs | Elapsed time | Peak physical memory | Peak committed memory | Result |
|---|---:|---:|---:|---:|---|
| 20 AOPs, Python | 3 | 1.02 s median | 107.62 MiB | 699.82 MiB | Completed; 11,561 core statements |
| 20 AOPs, RMLMapper | 3 | 7.78 s median | 437.29 MiB | 490.63 MiB | Completed; 5,691 prototype statements |
| Initial full export, Python | 1 | 2.55 s | 288.38 MiB | 881.15 MiB | Completed; 134,267 core statements |
| Initial full export, RMLMapper, 512 MiB heap | 1 | Stopped at 240 s | 671.50 MiB observed | 733.46 MiB observed | Timed out; no completed RDF file |
| Full-input retry, Python | 1 | 2.84 s | 288.38 MiB | 881.07 MiB | Completed; 134,267 core statements |
| Full-input retry, RMLMapper, 1 GiB heap | 1 | 436.13 s | 1,241.16 MiB | 1,308.53 MiB | Completed; 73,065 prototype statements |

Memory figures for the three-run cases are the maximum recorded peaks across those runs. Physical memory is the process's peak working set: memory resident in RAM. Committed memory records private allocations that require backing storage; it is not the same as physical RAM use. Python used less resident RAM in the sample, but more committed memory, so a single unqualified claim that either converter "uses less memory" would be misleading.

The full snapshot is 49,642,635 bytes. Java was initially limited to a 512 MiB heap because approximately 1.1 GiB of physical memory was available before that benchmark. Approximately 1.65 GiB was available before the retry, which used a 1 GiB heap. The heap limit does not cap the complete Java process, which also has native and other memory allocations. The initial attempt's peaks describe only the period before it was stopped; the completed retry provides a measured peak for that configuration.

Both heap size and deadline changed, so the retry does not establish whether the original 512 MiB configuration would also have finished with more time. One read-only diagnostic sample during the retry showed active XPath evaluation for joins, with approximately 472 MiB of heap in use at 166 seconds. This is consistent with CPU work and is not evidence of an out-of-memory failure; a single sample does not identify the overall bottleneck. [Diagnostic sample](outputs/full_export_retry_1024m/diagnostic-166s.json).

YARRRML compilation was measured separately: approximately 0.47 seconds for the sample run, 0.26 seconds for the initial full-input run, and 0.36 seconds for the retry, with about 54 MiB peak physical memory. Compilation translates the same mapping rules and does not process the XML itself. It is not included in the RMLMapper times above.

These are measurements of the current implementations, not a complete production performance comparison. Python writes additional mapping areas that the prototype omits, and neither converter runs BERN2, other external enrichment, or dataset metadata generation in this benchmark. The combined Python-and-Java pipeline may also retain memory in both processes simultaneously. Once implementation is complete, measure the whole pipeline with equivalent outputs and production options in GitHub Actions. The Windows measurements here cannot directly predict that Linux runner's resource use.

The measurements support two recommendations: do not adopt YARRRML for an assumed speed or memory advantage, and judge the completed full-input run against an agreed execution budget before selecting the engine. If the measured costs are unacceptable, investigate the mapping design or another engine rather than assuming the mapping format itself is unsuitable. [Initial resource measurements](outputs/resources/summary.json) and the [completed retry](outputs/full_export_retry_1024m/retry.json) retain the settings, input hashes, per-run peaks, and exit status.

## What the findings mean for the project

| Finding | Effect on implementation and maintenance |
|---|---|
| Public AOP-Wiki IDs can be resolved directly in XPath with RMLMapper. | This worked with the original engine. Morph-KGC and SDM-RDFizer needed a Python preparation step to resolve IDs and use simpler paths. Engine selection therefore changes where this responsibility belongs. |
| Repeated relationships need to be processed individually. | The broader test confirmed that this also applies to initiating events and adverse outcomes. Applying the same pattern recovered all 48 missing links. Future mappings must explicitly cover repeated XML elements. |
| Empty optional fields can be handled. | Missing fields do not need to prevent conversion. The final run uses normal mapper mode because strict mode rejected absent optional relationship paths in this experiment. Comparisons and log checks are still needed to detect unintended omissions. |
| Text handling must be specified explicitly. | Moving a field into YARRRML does not automatically reproduce the Python code that cleans its value. HTML removal and line-ending handling must be implemented and checked before equivalent output can be claimed. |
| The mapping rules still require technical knowledge. | YARRRML makes the rules available in YAML files, but XPath expressions, joins, and compiler behavior still need explanation. Easier collaboration is a benefit to evaluate with the team, rather than an outcome established by matching RDF. |

## Scope of the next implementation issue

If the project chooses to implement YARRRML, start from the tested prepared-input candidates: Morph-KGC for Python integration and lower measured resident memory, or the direct-link RMLMapper variant if its higher memory and Java requirements are acceptable. Verify the selected design on the intended runner and demonstrate that representative mapping changes are easier for the team. Retaining the existing modular Python converter is a valid outcome.

1. **Resolve the text differences.** Reproduce the existing HTML-cleaning behavior and choose consistent line endings. Require exact matches for the 5,691 statements in the 20-AOP sample and the 73,065 statements in the full-input comparison, unless a specific output change is agreed and documented.
2. **Add the remaining mapping areas and check retained outputs.** The broader 20-AOP run is complete. Use those examples to add and check applicability, biological events, chemicals/stressors, and licensing where they are selected for migration. Verify metadata produced by the retained Python stages. Increase the sample where a required structure is absent. Treat each added area as a separate comparison so omissions remain visible.
3. **Preserve production options and enrichment.** Check typed dates, taxonomy normalization, AOPO terms, external labels, BERN2 gene annotations, caching, and fallback behavior. The current comparison uses a narrower configuration than production.
4. **Integrate and test GitHub Actions.** Start with a separate comparison workflow that runs both converters on the same saved XML and uploads the differences without committing or publishing data. For the recommended variant, install pinned Morph-KGC dependencies and Node.js/YARRRML Parser if compiling during the job. Java is needed only if RMLMapper remains part of that workflow. Retain the existing weekly production workflow while implementation is being validated.
5. **Validate the full export before a production change.** Once the intended mapping coverage is complete, compare a full export and measure runtime and peak memory. Preserve required output filenames and the existing validation and publication checks. Keep Python as the pipeline coordinator, invoking the selected engine for the mapping stages it replaces.
6. **Review whether the rules are easier to maintain.** Use representative mapping changes to assess how easily the team can find, change, and review a rule. Consider the added tooling alongside any reduction in Python mapping code. Easier collaboration remains an expected benefit to verify with the team.

These are proposed tasks for a separate implementation issue. The broader conversion and output inspection described above are complete; the remaining mappings and production integration are not. The [production workflow reviewed for this assessment](https://github.com/marvinm2/AOPWikiRDF/blob/02025a481e69536b7506bef316ee5917f182d436/.github/workflows/rdfgeneration.yml) was not changed.

## Community practices relevant to implementation

The [RML debugging guidance](https://rml.io/docs/rml/debugging-guidelines/) recommends checking generated Turtle syntax, access to input files, and whether references actually select the intended values. The dropped-link problem in this experiment shows why a successful tool execution must be followed by checks of the generated statements.

The [TED mapping methodology](https://docs.ted.europa.eu/ODS/latest/mapping/mapping_how.html) uses representative XML examples and explicit correspondences between source fields and ontology structures. Its [toolchain documentation](https://docs.ted.europa.eu/ODS/latest/mapping/toolchain.html) describes XPath coverage, SPARQL assertions, and SHACL validation. These are useful practices for the next implementation issue: test field coverage and expected relationships as well as file syntax.

TED also reports moving from YARRRML to direct RML for technical reasons that the toolchain page does not specify. YARRRML should therefore be adopted on the strength of the AOP-Wiki tests and maintenance experience, with generated RML available for diagnosis. Its convenience should not be assumed to remove the need for technical mapping knowledge.

The [Knowledge Graph Construction Community's conformance challenge](https://kg-construct.github.io/workshop/2025/challenge.html) tests engines against individual RML modules. This supports checking the actual features required by AOP-Wiki rather than treating all engines as interchangeable. For this project, the practical approach is to check namespace handling, ID lookups, repeated records, functions, and joins; compare exact expected RDF and domain constraints; then benchmark equivalent mappings on representative XML. A result from a different format or mapping should not be treated as proof of performance here. There is no single engine choice established by these sources as best for AOP-Wiki.

## What was compared

The comparison covers AOP, KE, and KER types, public identifiers, labels, selected descriptive properties, dates where emitted by Python, AOP membership, molecular initiating event and adverse outcome links, KER endpoints, and AOP-specific KER assessments and ratings.

Chemical and stressor mappings, taxonomy, biological-event modeling, licensing, external enrichment, dataset metadata, and other feature-flag combinations remain outside this comparison. The 5,691 statements in the broader test represent the selected mappings, not the complete Python output of 11,561 statements for that input.

The reference output comes from `parse_aopwiki_xml` and `write_aop_rdf`, with `ker_assessments=True`. External enrichment is disabled, and the Python run explicitly blocks socket connections. The runner first saves the full Python RDF, then selects the predefined types and predicates covered by the experiment. It compares that selection with the complete YARRRML output, counting both missing and unexpected statements. The selection rules are recorded in `outputs/summary.json`.

The source iterators use XML namespace wildcards. RMLMapper 8.1.0 also resolves the unprefixed field references used here against this input's default namespace; another XPath processor may behave differently. The generated RML is saved so that compiler output can be inspected when a mapping behaves unexpectedly.

## Files supporting the assessment

The inspection conclusions are reported above. The underlying files are retained for reproducibility:

- [YARRRML mapping rules](mapping.yarrrml.yml) and [generated RML](mapping.rml.ttl).
- [Comparison summary](outputs/summary.json) and [inspection results for all cases](outputs/inspection-summary.json).
- [Runtime and memory measurements](outputs/resources/summary.json).
- [Controlled ID-resolution comparison](outputs/id_resolution/summary.json) and [preprocessing code](pre_resolve_ids.py).
- [Completed full-input retry](outputs/full_export_retry_1024m/retry.json) and [its RDF inspection](outputs/full_export_retry_1024m/inspection.json).
- [Alternative-engine results](outputs/alternatives/summary-prepared.json), [supplementary output inspection](outputs/alternatives/inspection-summary.json), and [unchanged-mapping failures](outputs/alternatives/summary-unchanged.json).
- [Prepared-input YARRRML](mapping-prepared.yarrrml.yml), [compiled RML](mapping-prepared.rml.ttl), and [XML preparation code](prepare_alternative_xml.py).
- [Broader XML sample](outputs/real_aops_20/input.xml), [Python RDF included in the comparison](outputs/real_aops_20/python-scoped.ttl), and [YARRRML RDF](outputs/real_aops_20/yarrrml.ttl).

Each test's output directory contains the full Python RDF, the selected Python RDF, mapper RDF, logs, exact `missing.nt` and `extra.nt` differences, `comparison.json`, and `inspection.json`.

## Run the comparison again

The completed run used Python 3.13.0, Node 24.13.0, Java 21.0.9, `@rmlio/yarrrml-parser` 1.12.2, and RMLMapper 8.1.0-r380. Python dependencies are pinned in [requirements.lock.txt](requirements.lock.txt). Input, mapping, and mapper-jar SHA256 hashes are recorded in the summary. Downloaded tools are isolated in the ignored `.tools` directory.

From this directory, with `python`, `node`, `npm`, and Java 21 available:

```powershell
python -m venv .tools/venv
& .tools/venv/Scripts/python.exe -m pip install -r requirements.lock.txt
npm.cmd install --prefix .tools --save-exact @rmlio/yarrrml-parser@1.12.2
Invoke-WebRequest 'https://github.com/RMLio/rmlmapper-java/releases/download/v8.1.0/rmlmapper-8.1.0-r380-all.jar' -OutFile '.tools/rmlmapper-8.1.0-r380-all.jar'
& .tools/venv/Scripts/python.exe run_comparison.py --java java
& .tools/venv/Scripts/python.exe inspect_outputs.py
```

Alternatively, pass an absolute Java executable path with `--java`. Both scripts write only under this prototype directory. The default comparison now includes the 20-AOP sample and returns exit code 1 because its 187 exact text differences remain unresolved. It still saves the results for inspection. The original HTML and single-AOP diagnostic cases have a separate allowance for their one checked abstract difference; they are not reported as exact matches. `inspect_outputs.py` classifies the saved differences without changing the RDF or the comparison result.

To repeat the Windows resource measurements with the same Java heap limit and four-minute timeout per conversion:

```powershell
& .tools/venv/Scripts/python.exe benchmark_resources.py --java java --heap-mib 512 --full-timeout 240
```

The benchmark runs the 20-AOP sample three times per converter and attempts the full export once per converter. It uses Windows process counters, polls the OS-reported memory peaks every 30 milliseconds, and queries them again at exit when available. It launches the actual Python interpreter directly so that memory measurements include Python and its dependencies rather than just the Windows virtual-environment launcher. The collection script saves failed attempts as data; consult each run's `success` and `timed_out` fields rather than treating script completion as a successful conversion.

To repeat the completed full-input retry and its exact RDF comparison:

```powershell
& .tools/venv/Scripts/python.exe retry_full_comparison.py --java java --heap-mib 1024 --timeout 900
```

This command uses the full XML saved by the resource benchmark, reruns the Python reference and unchanged prototype mappings, and inspects all statements in the declared mapping scope. It runs one trial per converter; the single trial and diagnostic sampling do not constitute a statistical performance study.

To repeat the alternative-engine tests, first generate the saved Python/RMLMapper reference cases above. Install the engines into separate environments using [the Morph-KGC lock file](requirements-morph.lock.txt) and [the SDM-RDFizer lock file](requirements-rdfizer.lock.txt):

```powershell
python -m venv .tools/morph-venv
& .tools/morph-venv/Scripts/python.exe -m pip install -r requirements-morph.lock.txt
python -m venv .tools/rdfizer-venv
& .tools/rdfizer-venv/Scripts/python.exe -m pip install -r requirements-rdfizer.lock.txt
& .tools/venv/Scripts/python.exe test_alternative_engines.py --variant unchanged --cases fixture
& .tools/venv/Scripts/python.exe test_alternative_engines.py --variant prepared --cases fixture legacy_attributes missing_optional shared_ker real_aops_20 full_export --timeout 900
& .tools/venv/Scripts/python.exe inspect_alternatives.py
```

The runner uses the saved compiled mappings, including `mapping-prepared.rml.ttl`. To recompile the adapted YAML after editing it, run `& .tools/node_modules/.bin/yarrrml-parser.cmd -i mapping-prepared.yarrrml.yml -o mapping-prepared.rml.ttl`. The alternative runner is Windows-specific because its environment layout and memory measurement use Windows paths and process counters. It blocks network connections during conversion, includes preparation inside each measured worker, and saves inputs, mappings, RDF, logs, hashes, and exact comparisons per case. A process `success` flag indicates execution completed; inspect the graph comparison fields separately to assess correctness.

To repeat the controlled ID-resolution test with the same Java settings:

```powershell
& .tools/venv/Scripts/python.exe compare_resolved_ids.py --java java --heap-mib 1024 --timeout 900
```

This runs all three variants on the 20-AOP sample and full XML, includes preprocessing time, and verifies exact RDF equality. The source inputs are the saved sample and full XML from the earlier comparison and resource runs. Use `--cases real_aops_20` for only the smaller three-run comparison. The script generates separate mappings and outputs under `outputs/id_resolution/` and leaves the original conversion files unchanged.

## Proposed follow-up ticket if YARRRML is adopted

### Preserve description and abstract text when converting with YARRRML

**Condition:** Include this ticket in the implementation work if the project adopts YARRRML. It is not required to complete the instrument research issue.

**Problem:** The Python converter removes HTML formatting from descriptions and abstracts. The YARRRML prototype currently preserves it. For example, Python produces `Receptor activation.`, while the prototype can produce `<p>Receptor activation.</p>`. Line endings also differ between the outputs.

In the 20-AOP comparison, this affects 174 description fields across AOPs, KEs, and KERs, plus 13 AOP abstracts. Removing HTML tags and standardizing line endings accounts for all 187 differences. The implementation must reproduce the existing text cleanup so that adopting YARRRML preserves the text received by downstream users.

The completed full-input comparison extends this finding to 2,067 description values and 349 abstracts, for 2,416 explained text differences.

**Tasks:**

- Identify the existing cleanup rules for each description and abstract field and apply equivalent behavior in the new conversion path.
- Define consistent handling of line endings without removing meaningful paragraph breaks or changing the text.
- Check examples with HTML, plain text, multiple paragraphs, quotes, Unicode characters, and missing or empty fields.
- Rerun the saved comparisons and update the output inspection with the results.

**Acceptance criteria:**

- The current 20-AOP comparison matches Python's reference output for all 5,691 statements, with no missing or additional statements, unless a specific output change is agreed and documented.
- The full-input comparison matches for all 73,065 statements in its declared scope under the same condition.
- The HTML example and the single-AOP comparison also match exactly.
- Text cleanup preserves wording and meaningful whitespace, and produces valid RDF literals.
- Identifier, relationship, and assessment comparisons continue to pass.
- The cleanup behavior and line-ending policy are documented, and remaining differences are reported explicitly rather than hidden by the comparison script.
