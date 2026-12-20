"""Run isolated Morph-KGC and SDM-RDFizer experiments against saved references."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys

from benchmark_resources import HERE, measure


def worker(engine, config):
    import runpy
    import socket
    def no_network(*args, **kwargs):
        raise RuntimeError("Network is disabled during engine execution")
    socket.socket.connect = no_network
    socket.create_connection = no_network
    if os.environ.get("AOP_RML_PREPARE") == "1":
        from prepare_alternative_xml import prepare_xml
        preparation = prepare_xml("original.xml", "input.xml")
        Path("preparation.json").write_text(json.dumps(preparation, indent=2) + "\n", encoding="utf-8")
    sys.argv = (["morph_kgc", config] if engine == "morph" else ["rdfizer", "-c", config])
    runpy.run_module("morph_kgc" if engine == "morph" else "rdfizer", run_name="__main__")


def engine_config(engine, out):
    if engine == "morph":
        return """[CONFIGURATION]
output_file=yarrrml
output_format=N-TRIPLES
number_of_processes=1
logging_level=INFO
[DataSource1]
mappings=mapping.rml.ttl
"""
    return """[default]
main_directory=.
[datasets]
number_of_datasets=1
output_folder=.
all_in_one_file=yes
remove_duplicate=yes
name=yarrrml
ordered=yes
enrichment=no
output_format=n-triples
new_formulation=no
[dataset1]
name=yarrrml
mapping=mapping.rml.ttl
"""


def run_case(engine, case, variant, timeout):
    from rdflib import Graph
    from run_comparison import write_graph
    from inspect_outputs import inspect_case
    source = HERE / "outputs" / case
    if case == "full_export":
        source = HERE / "outputs/full_export_retry_1024m"
    out = HERE / "outputs/alternatives" / engine / variant / case
    out.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source / "input.xml", out / "input.xml")
    shutil.copyfile(source / "input.xml", out / "original.xml")
    shutil.copyfile(source / "python-scoped.ttl", out / "python-scoped.ttl")
    mapping = HERE / ("mapping-prepared.rml.ttl" if variant == "prepared" else "mapping.rml.ttl")
    shutil.copyfile(mapping, out / "mapping.rml.ttl")
    (out / "config.ini").write_text(engine_config(engine, out), encoding="utf-8")
    (out / "compiler.log").write_text("Reused existing YARRRML Parser output; compiler not rerun.\n", encoding="utf-8")
    env = dict(os.environ)
    env["PYTHONPATH"] = str(HERE / ".tools" / (engine + "-venv") / "Lib/site-packages")
    if engine == "rdfizer":
        env["PYTHONPATH"] = str(HERE / ".tools/rdfizer-venv/Lib/site-packages")
    env["AOP_RML_PREPARE"] = "1" if variant == "prepared" else "0"
    # The production GitHub runner uses UTF-8. Match it on Windows, where
    # SDM-RDFizer otherwise writes its output using the local cp1252 default.
    env["PYTHONUTF8"] = "1"
    result = measure([
        getattr(sys, "_base_executable", sys.executable), str(Path(__file__).resolve()),
        "--worker", engine, str(out / "config.ini"),
    ], out, out / "mapper.log", timeout, env=env)
    result.update(engine=engine, case=case, variant=variant)
    result["original_input_sha256"] = hashlib.sha256((out / "original.xml").read_bytes()).hexdigest()
    result["mapping_sha256"] = hashlib.sha256(mapping.read_bytes()).hexdigest()
    result["prepared_input_sha256"] = hashlib.sha256((out / "input.xml").read_bytes()).hexdigest()
    if (out / "preparation.json").exists():
        result["preparation"] = json.loads((out / "preparation.json").read_text())
    output = out / "yarrrml.nt"
    if output.exists():
        try:
            actual = Graph().parse(output, format="nt")
            reference = Graph().parse(out / "python-scoped.ttl", format="turtle")
            actual.serialize(out / "yarrrml.ttl", format="turtle")
            missing, extra = reference - actual, actual - reference
            write_graph(missing, out / "missing.nt")
            write_graph(extra, out / "extra.nt")
            result.update(python_triples=len(reference), engine_triples=len(actual),
                          exact_matches=len(set(actual) & set(reference)),
                          missing_triples=len(missing), extra_triples=len(extra))
            mapper_reference = Graph().parse(source / "yarrrml.ttl", format="turtle")
            result["matches_existing_rmlmapper_output"] = set(actual) == set(mapper_reference)
            result["missing_vs_rmlmapper"] = len(mapper_reference - actual)
            result["extra_vs_rmlmapper"] = len(actual - mapper_reference)
            inspection = inspect_case(out)
            result["inspection"] = {key: inspection[key] for key in (
                "missing_nonliteral_statements", "extra_nonliteral_statements", "classified_text_differences")}
            result["unclassified_missing_count"] = len(inspection["unclassified_missing"])
            result["unclassified_extra_count"] = len(inspection["unclassified_extra"])
        except Exception as exc:
            result["output_error"] = repr(exc)
    else:
        result["output_error"] = "No yarrrml.nt output file"
    (out / "result.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result), flush=True)
    return result


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--worker", nargs=2, metavar=("ENGINE", "CONFIG"))
    ap.add_argument("--engines", nargs="+", default=["morph", "rdfizer"])
    ap.add_argument("--cases", nargs="+", default=["fixture"])
    ap.add_argument("--variant", default="unchanged")
    ap.add_argument("--timeout", type=int, default=120)
    args = ap.parse_args()
    if args.worker:
        worker(*args.worker)
        return
    results = [run_case(engine, case, args.variant, args.timeout)
               for engine in args.engines for case in args.cases]
    out = HERE / "outputs/alternatives"
    (out / f"summary-{args.variant}.json").write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
