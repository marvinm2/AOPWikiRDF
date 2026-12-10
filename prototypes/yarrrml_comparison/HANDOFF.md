# Running the shared experiment

This branch contains the research scripts, original and adapted mappings, pinned dependencies, selected XML samples and reference graphs, and saved inspection summaries. Downloaded tools and environments are excluded. The full XML snapshot is already available in the repository at `data/compat-golden/aop-wiki-xml-2026-06-18.gz`; duplicate decompressed exports and full generated graphs are not included here.

## Run SDM-RDFizer independently on the 20-AOP sample

Use Python 3.13 in an activated, isolated virtual environment. From this prototype directory, install the pinned SDM-RDFizer dependencies:

```text
python -m pip install -r requirements-rdfizer.lock.txt
```

Prepare an isolated run directory and the adapted XML. These commands work without the Windows measurement wrapper:

```text
python -c "from pathlib import Path; import shutil; from prepare_alternative_xml import prepare_xml; work=Path('.tools/colleague-sdm'); work.mkdir(parents=True, exist_ok=True); print(prepare_xml('outputs/real_aops_20/input.xml', work/'input.xml')); shutil.copyfile('mapping-prepared.rml.ttl', work/'mapping.rml.ttl'); shutil.copyfile('sdm-rdfizer.example.ini', work/'config.ini')"
cd .tools/colleague-sdm
python -X utf8 -m rdfizer -c config.ini
```

The engine writes `yarrrml.nt` in that run directory. The supplied compiled RML means Node.js and Java are not required for this SDM-RDFizer run. This route runs the engine only; it does not collect the Windows process-memory measurements or automatically compare the result.

Compare the parsed RDF statements against `outputs/real_aops_20/python-scoped.ttl` and `outputs/real_aops_20/yarrrml.ttl` (the saved RMLMapper graph). RDFLib is included in the dependencies. Each reference has 5,691 statements; equal counts alone do not establish equal values. Our SDM-RDFizer run produced 207 differing statement pairs against scoped Python and 197 against RMLMapper. Inspect whitespace and added literal backslashes before apostrophes.

The original mapping is `mapping.rml.ttl`; the prepared-input mapping is `mapping-prepared.rml.ttl`. They require different XML views. The original failed in our SDM-RDFizer fixture test; do not use it with prepared XML as though it were the same experiment.

## Reproduce the measured comparison

The main README gives dependency installation and commands for `test_alternative_engines.py`. Its memory measurement and virtual-environment paths currently assume Windows. On Windows, the supplied fixture and 20-AOP references allow those cases to run without rerunning Java first. To run only SDM-RDFizer, add `--engines rdfizer`.

Full-export RDF and decompressed XML files were excluded to keep this handoff small. Regenerate those files using the main README's resource benchmark and full-input retry before running `--cases full_export`. Likewise, `inspect_alternatives.py` checks regenerated alternative RDF across all six cases; the saved JSON inspections can be read directly without regenerating them.

## Scope and recommendations

See README.md for the complete assessment, including the later controlled RMLMapper ID-resolution test. Keep Python in production. Morph-KGC remains the preferred implementation candidate for Python integration and lower observed resident memory; SDM-RDFizer's shorter runtime does not resolve its text changes. The tested mapping scope is 73,065 full-export statements, compared with 134,267 core statements from Python. BERN2 and other enrichment were disabled in the measurements.
