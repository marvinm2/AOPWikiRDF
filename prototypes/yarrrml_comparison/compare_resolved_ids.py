"""Controlled test: original mappings, resolved public IDs, and resolved links.

All variants retain the same RDF semantics, XML text and mapping coverage.
The IDs-only variant keeps every original relationship join. The links variant
additionally replaces those joins with direct references to pre-resolved IDs.
"""

import argparse
import copy
import hashlib
import json
import os
from pathlib import Path
import shutil
import statistics
import sys

import yaml

from benchmark_resources import HERE, measure
from pre_resolve_ids import verify


class Dumper(yaml.SafeDumper):
    def increase_indent(self, flow=False, indentless=False):
        return super().increase_indent(flow, False)


Dumper.add_representer(list, lambda d, v: d.represent_sequence(
    "tag:yaml.org,2002:seq", v, flow_style=all(isinstance(x, (str, int, float, bool)) for x in v)))


def build_variants():
    original = yaml.safe_load((HERE / "mapping.yarrrml.yml").read_text())
    replacements = {}
    for reference in ("aop-reference", "key-event-reference", "key-event-relationship-reference"):
        for wildcard in ("*:", ""):
            replacements[f'$(for $id in @id return ../{wildcard}vendor-specific/{wildcard}{reference}[@id = $id]/@aop-wiki-id)'] = '$(@public-id)'
    replacements.update({
        '$(for $id in ../../@id return ../../../*:vendor-specific/*:aop-reference[@id = $id]/@aop-wiki-id)': '$(@public-aop-id)',
        '$(for $id in @id return ../../../*:vendor-specific/*:key-event-relationship-reference[@id = $id]/@aop-wiki-id)': '$(@public-ker-id)',
        '$(for $id in ../@id return ../../*:vendor-specific/*:aop-reference[@id = $id]/@aop-wiki-id)': '$(@public-aop-id)',
    })
    def replace(value):
        if isinstance(value, str):
            for before, after in replacements.items():
                value = value.replace(before, after)
            if 'for $id' in value:
                raise AssertionError(f"Unconverted lookup: {value}")
            return value
        if isinstance(value, list):
            return [replace(v) for v in value]
        if isinstance(value, dict):
            return {k: replace(v) for k, v in value.items()}
        return value
    ids_only = replace(copy.deepcopy(original))
    # Confirm that joins are unchanged in the experiment isolating ID searches.
    for name, mapping in original["mappings"].items():
        before = [rule for rule in mapping["po"] if isinstance(rule, dict) and "mapping" in rule.get("o", {})]
        after = [rule for rule in ids_only["mappings"][name]["po"] if isinstance(rule, dict) and "mapping" in rule.get("o", {})]
        assert before == after, name
    direct = copy.deepcopy(ids_only)
    templates = {
        ("ker", "aopo:has_upstream_key_event"): 'https://identifiers.org/aop.events/$(@upstream-public-id)',
        ("ker", "aopo:has_downstream_key_event"): 'https://identifiers.org/aop.events/$(@downstream-public-id)',
        ("assessment", "aopo:assesses_key_event_relationship"): 'https://identifiers.org/aop.relationships/$(@public-ker-id)',
        ("assessment", "dcterms:isPartOf"): 'https://identifiers.org/aop/$(@public-aop-id)',
        ("aop_ker_link", "aopo:has_key_event_relationship"): 'https://identifiers.org/aop.relationships/$(@public-ker-id)',
    }
    for name, mapping in direct["mappings"].items():
        rules = []
        for rule in mapping["po"]:
            if isinstance(rule, dict) and "mapping" in rule.get("o", {}):
                predicate = rule["p"]
                if name == "aop" and predicate == "aopo:has_key_event_relationship_assessment":
                    continue  # Emit this same link once per assessment record below.
                if name in {"aop_ke_link", "mie_link", "ao_link"}:
                    value = 'https://identifiers.org/aop.events/$(@public-ke-id)'
                else:
                    value = templates[(name, predicate)]
                rule = {"p": predicate, "o": {"value": value, "type": "iri"}}
            rules.append(rule)
        mapping["po"] = rules
    direct["mappings"]["aop_ker_link"]["po"].append({
        "p": "aopo:has_key_event_relationship_assessment",
        "o": {"value": 'https://identifiers.org/aop/$(@public-aop-id)#ker_$(@public-ker-id)', "type": "iri"},
    })
    return {"original": original, "ids_only": ids_only, "ids_and_links": direct}


def aggregate(runs):
    return {"runs": len(runs), "median_conversion_seconds": round(statistics.median(r["mapping"]["seconds"] for r in runs), 4),
            "median_preprocessing_seconds": round(statistics.median(r.get("preprocessing", {}).get("seconds", 0) for r in runs), 4),
            "median_total_seconds": round(statistics.median(r["total_seconds"] for r in runs), 4),
            "maximum_peak_resident_mib": max(max(r["mapping"]["peak_resident_mib"], r.get("preprocessing", {}).get("peak_resident_mib", 0)) for r in runs),
            "maximum_peak_private_commit_mib": max(max(r["mapping"]["peak_private_commit_mib"], r.get("preprocessing", {}).get("peak_private_commit_mib", 0)) for r in runs)}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--java", default="java")
    ap.add_argument("--heap-mib", type=int, default=1024)
    ap.add_argument("--timeout", type=int, default=900)
    ap.add_argument("--cases", nargs="+", choices=["real_aops_20", "full_export"], default=["real_aops_20", "full_export"])
    ap.add_argument("--small-runs", type=int, default=3)
    args = ap.parse_args()
    out = HERE / "outputs/id_resolution"
    out.mkdir(exist_ok=True)
    variants = build_variants()
    python_exe = getattr(sys, "_base_executable", sys.executable)
    python_env = dict(os.environ)
    python_env["PYTHONPATH"] = str(HERE / ".tools/venv/Lib/site-packages")
    report = {"question": "Do repeated public-ID searches or relationship joins account for the observed runtime?",
              "java_maximum_heap_mib": args.heap_mib, "timeout_seconds": args.timeout,
              "runtime_method": "Fresh sequential Java processes with identical heap/settings; preprocessing included in variant totals; mapping compilation reported separately",
              "full_input_runs": 1, "sample_runs_per_variant": args.small_runs,
              "rmlmapper_version": "8.1.0-r380", "yarrrml_parser_version": "1.12.2",
              "source_mapping_sha256": hashlib.sha256((HERE / "mapping.yarrrml.yml").read_bytes()).hexdigest(),
              "cases": []}
    def save():
        (out / "summary.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    for case_name in args.cases:
        source = (HERE / "outputs/real_aops_20/input.xml" if case_name == "real_aops_20"
                  else HERE / "outputs/resources/full_export/input.xml")
        case_dir = out / case_name
        case_dir.mkdir(exist_ok=True)
        case = {"case": case_name, "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
                "input_bytes": source.stat().st_size, "variants": {}}
        report["cases"].append(case)
        for name, mapping in variants.items():
            work = case_dir / name
            work.mkdir(exist_ok=True)
            mapping_file = work / "mapping.yarrrml.yml"
            mapping_file.write_text(yaml.dump(mapping, Dumper=Dumper, sort_keys=False, width=1000), encoding="utf-8")
            compile_result = measure(["node", str(HERE / ".tools/node_modules/@rmlio/yarrrml-parser/bin/parser.js"),
                                      "-i", str(mapping_file), "-o", str(work / "mapping.rml.ttl")], work, work / "compiler.log", 60)
            if not compile_result["success"]:
                raise RuntimeError(f"Compilation failed: {work}")
            case["variants"][name] = {"compile": compile_result, "runs": []}
        repeat = args.small_runs if case_name == "real_aops_20" else 1
        for i in range(repeat):
            order = ["original", "ids_only", "ids_and_links"] if i % 2 == 0 else ["ids_and_links", "ids_only", "original"]
            for name in order:
                work = case_dir / name
                run = {"run": i+1}
                if name == "original":
                    shutil.copyfile(source, work / "input.xml")
                else:
                    run["preprocessing"] = measure([
                        python_exe, str(HERE / "pre_resolve_ids.py"), str(source), str(work / "input.xml"),
                    ], work, work / f"preprocess-{i+1}.log", 120, env=python_env)
                    if not run["preprocessing"]["success"]:
                        raise RuntimeError(f"ID preprocessing failed: {work}")
                run["mapping"] = measure([
                    args.java, "-Xms64m", f"-Xmx{args.heap_mib}m", "-jar",
                    str(HERE / ".tools/rmlmapper-8.1.0-r380-all.jar"),
                    "-m", str(work / "mapping.rml.ttl"), "-o", str(work / "yarrrml.ttl"),
                    "-s", "turtle", "-b", "https://example.org/yarrrml-pilot/",
                ], work, work / f"mapper-{i+1}.log", args.timeout)
                run["total_seconds"] = round(run["mapping"]["seconds"] + run.get("preprocessing", {}).get("seconds", 0), 4)
                case["variants"][name]["runs"].append(run)
                save()
                print(json.dumps({"case": case_name, "variant": name, **run}), flush=True)
                if not run["mapping"]["success"]:
                    raise RuntimeError(f"Mapping failed; saved measurements in {work}")
                run["rdf_sha256"] = hashlib.sha256((work / "yarrrml.ttl").read_bytes()).hexdigest()
                save()
        # RDF and XML verification are outside the timed processes. No value
        # normalization is allowed in RDF equality checks between variants.
        from rdflib import Graph
        reference = Graph().parse(case_dir / "original/yarrrml.ttl", format="turtle")
        for name, variant in case["variants"].items():
            work = case_dir / name
            actual = Graph().parse(work / "yarrrml.ttl", format="turtle")
            missing, extra = reference - actual, actual - reference
            (work / "missing.nt").write_text(missing.serialize(format="nt"), encoding="utf-8")
            (work / "extra.nt").write_text(extra.serialize(format="nt"), encoding="utf-8")
            variant["comparison"] = {"reference_triples": len(reference), "variant_triples": len(actual),
                                     "missing_triples": len(missing), "extra_triples": len(extra),
                                     "exact_graph_equal": not missing and not extra}
            if name != "original":
                variant["xml_verification"] = verify(source, work / "input.xml")
            variant["summary"] = aggregate(variant["runs"])
            variant["mapping_sha256"] = hashlib.sha256((work / "mapping.yarrrml.yml").read_bytes()).hexdigest()
            variant["input_sha256"] = hashlib.sha256((work / "input.xml").read_bytes()).hexdigest()
            save()
            if missing or extra:
                raise AssertionError(f"RDF changed in {case_name}/{name}")
        print(json.dumps({"case_completed": case_name, "summary": {n: v["summary"] for n, v in case["variants"].items()}}), flush=True)
        del reference, actual, missing, extra
        # Do not retain parsed RDF in the benchmark coordinator for the next case.
        import gc
        gc.collect()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
