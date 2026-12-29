"""Retry unchanged prototype mappings on the full XML and compare their output.

This remains a comparison of the declared mapping scope, with enrichment off.
It does not implement the missing production mappings.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys

from benchmark_resources import HERE, measure, input_counts


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--java", default="java")
    ap.add_argument("--heap-mib", type=int, default=1024)
    ap.add_argument("--timeout", type=int, default=900)
    args = ap.parse_args()
    out = HERE / "outputs" / f"full_export_retry_{args.heap_mib}m"
    out.mkdir(parents=True, exist_ok=True)
    source = HERE / "outputs/resources/full_export/input.xml"
    xml_path = out / "input.xml"
    shutil.copyfile(source, xml_path)
    report = {
        "case": out.name, "input_bytes": xml_path.stat().st_size,
        "input_sha256": hashlib.sha256(xml_path.read_bytes()).hexdigest(),
        "entities": input_counts(xml_path),
        "mapping_sha256": hashlib.sha256((HERE / "mapping.yarrrml.yml").read_bytes()).hexdigest(),
        "java_maximum_heap_mib": args.heap_mib, "timeout_seconds": args.timeout,
        "scope": "All mappings currently implemented in mapping.yarrrml.yml; BERN2 and other enrichment disabled",
        "status": "running",
    }
    def save():
        (out / "retry.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    save()
    print(json.dumps({"starting": report}), flush=True)
    actual_python = getattr(sys, "_base_executable", sys.executable)
    python_env = dict(os.environ)
    python_env["PYTHONPATH"] = str(HERE / ".tools/venv/Lib/site-packages")
    report["python"] = measure([
        actual_python, str(HERE / "benchmark_resources.py"), "--worker",
        str(xml_path), str(out / "python-full.ttl"),
    ], out, out / "python.log", 120, env=python_env)
    save()
    if not report["python"]["success"]:
        report["status"] = "python_failed"
        save()
        return 1
    report["compile"] = measure([
        "node", str(HERE / ".tools/node_modules/@rmlio/yarrrml-parser/bin/parser.js"),
        "-i", str(HERE / "mapping.yarrrml.yml"), "-o", str(out / "mapping.rml.ttl"),
    ], out, out / "compiler.log", 60)
    save()
    if not report["compile"]["success"]:
        report["status"] = "compiler_failed"
        save()
        return 1
    report["rmlmapper"] = measure([
        args.java, "-Xms64m", f"-Xmx{args.heap_mib}m", "-jar",
        str(HERE / ".tools/rmlmapper-8.1.0-r380-all.jar"),
        "-m", str(out / "mapping.rml.ttl"), "-o", str(out / "yarrrml.ttl"),
        "-s", "turtle", "-b", "https://example.org/yarrrml-pilot/",
    ], out, out / "mapper.log", args.timeout)
    save()
    if not report["rmlmapper"]["success"]:
        report["status"] = "mapper_timeout" if report["rmlmapper"]["timed_out"] else "mapper_failed"
        save()
        print(json.dumps(report), flush=True)
        return 1
    print(json.dumps({"conversion_finished": report["rmlmapper"]}), flush=True)
    # Import RDF and pipeline libraries only after Java exits so their memory
    # does not compete with the measured conversion.
    from rdflib import Graph
    from run_comparison import project, write_graph
    from inspect_outputs import inspect_case
    baseline = Graph().parse(out / "python-full.ttl", format="turtle")
    reference = project(baseline)
    reference.serialize(out / "python-scoped.ttl", format="turtle")
    actual = Graph().parse(out / "yarrrml.ttl", format="turtle")
    missing, extra = reference - actual, actual - reference
    write_graph(missing, out / "missing.nt")
    write_graph(extra, out / "extra.nt")
    report["comparison"] = {
        "python_full_triples": len(baseline), "python_scoped_triples": len(reference),
        "yarrrml_triples": len(actual), "missing_triples": len(missing),
        "extra_triples": len(extra), "exact_matches": len(set(reference) & set(actual)),
        "graph_equal": not missing and not extra,
    }
    report["status"] = "converted_and_compared"
    save()
    del baseline, reference, actual, missing, extra
    inspection = inspect_case(out)
    report["inspection"] = {key: inspection[key] for key in (
        "missing_nonliteral_statements", "extra_nonliteral_statements",
        "classified_text_differences", "unclassified_missing", "unclassified_extra")}
    save()
    print(json.dumps(report), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
