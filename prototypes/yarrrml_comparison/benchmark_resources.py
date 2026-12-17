"""Measure fresh conversion processes on Windows, without changing production.

Each converter runs separately on identical XML. Python retains its full core
writer; YARRRML implements the existing limited mapping scope. This measures the
current implementations, not two complete production-equivalent converters.
"""

import argparse
import ctypes
from ctypes import wintypes
import gzip
import hashlib
import json
import os
from pathlib import Path
import shutil
import statistics
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
OUT = HERE / "outputs/resources"


class ProcessMemory(ctypes.Structure):
    _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD)] + [
        (name, ctypes.c_size_t) for name in (
            "PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage",
            "QuotaPagedPoolUsage", "QuotaPeakNonPagedPoolUsage", "QuotaNonPagedPoolUsage",
            "PagefileUsage", "PeakPagefileUsage")]


def measure(command, cwd, log_path, timeout, env=None):
    get_memory = ctypes.WinDLL("psapi", use_last_error=True).GetProcessMemoryInfo
    get_memory.argtypes = [wintypes.HANDLE, ctypes.POINTER(ProcessMemory), wintypes.DWORD]
    get_memory.restype = wintypes.BOOL
    peak_resident = peak_commit = samples = 0
    timed_out = False
    start = time.perf_counter()
    last_progress = start
    with log_path.open("w", encoding="utf-8") as log:
        process = subprocess.Popen(command, cwd=cwd, env=env, stdout=log, stderr=subprocess.STDOUT,
                                   creationflags=subprocess.CREATE_NO_WINDOW)
        while True:
            memory = ProcessMemory()
            memory.cb = ctypes.sizeof(memory)
            if get_memory(wintypes.HANDLE(int(process._handle)), ctypes.byref(memory), memory.cb):
                peak_resident = max(peak_resident, memory.PeakWorkingSetSize)
                peak_commit = max(peak_commit, memory.PeakPagefileUsage)
                samples += 1
            finished = process.poll() is not None
            if finished:
                break
            if time.perf_counter() - start > timeout:
                timed_out = True
                process.kill()
                process.wait()
                break
            if time.perf_counter() - last_progress >= 15:
                print(json.dumps({"progress": log_path.name, "elapsed_seconds": round(time.perf_counter() - start, 1),
                                  "peak_resident_mib": round(peak_resident / 2**20, 2),
                                  "peak_private_commit_mib": round(peak_commit / 2**20, 2)}), flush=True)
                last_progress = time.perf_counter()
            time.sleep(0.03)
        elapsed = time.perf_counter() - start
    if not samples:
        raise RuntimeError(f"Windows did not provide memory counters for {command[0]}")
    log_text = log_path.read_text(encoding="utf-8", errors="replace")
    return {
        "seconds": round(elapsed, 4), "peak_resident_bytes": peak_resident,
        "peak_resident_mib": round(peak_resident / 2**20, 2),
        "peak_private_commit_bytes": peak_commit,
        "peak_private_commit_mib": round(peak_commit / 2**20, 2),
        "memory_samples": samples, "exit_code": process.returncode,
        "pid": process.pid,
        "timed_out": timed_out,
        "success": process.returncode == 0 and not timed_out and "ERROR" not in log_text,
        "log": str(log_path.relative_to(HERE)),
    }


def python_worker(input_path, output_path):
    import logging
    import socket
    sys.path.insert(0, str(REPO / "src"))
    from aopwiki_rdf.config import PipelineConfig
    from aopwiki_rdf.parser.xml_parser import parse_aopwiki_xml
    from aopwiki_rdf.rdf.writer import write_aop_rdf
    def no_network(*args, **kwargs):
        raise RuntimeError("Network is disabled during resource measurement")
    socket.socket.connect = no_network
    socket.create_connection = no_network
    logging.basicConfig(level=logging.WARNING)
    parsed = parse_aopwiki_xml(str(input_path))
    entities = vars(parsed).copy()
    entities.update(strdict=parsed.stressordict, chedict=parsed.chemicaldict,
                    bioobjdict=parsed.bodict, bioprodict=parsed.bpdict, bioactdict=parsed.badict)
    write_aop_rdf(str(output_path), entities, str(REPO / "prefixes.csv"),
                  config=PipelineConfig(ker_assessments=True))


def input_counts(path):
    counts = {"aop": 0, "key-event": 0, "key-event-relationship": 0}
    depth = 0
    for event, elem in ET.iterparse(path, events=("start", "end")):
        if event == "start":
            depth += 1
        else:
            if depth == 2:
                tag = elem.tag.rsplit("}", 1)[-1]
                if tag in counts:
                    counts[tag] += 1
                elem.clear()
            depth -= 1
    return counts


def summarize(runs):
    successful = [r for r in runs if r["success"]]
    return {
        "successful_runs": len(successful), "attempted_runs": len(runs),
        "median_seconds": round(statistics.median(r["seconds"] for r in successful), 4) if successful else None,
        "maximum_peak_resident_mib": max(r["peak_resident_mib"] for r in runs),
        "maximum_peak_private_commit_mib": max(r["peak_private_commit_mib"] for r in runs),
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--java", default="java")
    ap.add_argument("--heap-mib", type=int, default=512)
    ap.add_argument("--small-runs", type=int, default=3)
    ap.add_argument("--full-timeout", type=int, default=240)
    ap.add_argument("--cases", nargs="+", choices=["real_aops_20", "full_export"],
                    default=["real_aops_20", "full_export"])
    ap.add_argument("--worker", nargs=2, metavar=("INPUT_XML", "OUTPUT_TTL"))
    ap.add_argument("--validate", metavar="OUTPUT_TTL")
    args = ap.parse_args()
    if args.worker:
        python_worker(*(Path(p).resolve() for p in args.worker))
        return
    if args.validate:
        from rdflib import Graph
        graph = Graph().parse(args.validate, format="turtle")
        print(json.dumps({"valid_turtle": True, "triples": len(graph)}))
        return
    OUT.mkdir(parents=True, exist_ok=True)
    compiler = HERE / ".tools/node_modules/@rmlio/yarrrml-parser/bin/parser.js"
    mapper = HERE / ".tools/rmlmapper-8.1.0-r380-all.jar"
    # Windows venv python.exe is a launcher that spawns another process. Run the
    # actual interpreter directly so its imports and memory are measured.
    python_exe = getattr(sys, "_base_executable", sys.executable)
    python_env = dict(os.environ)
    python_env["PYTHONPATH"] = str(HERE / ".tools/venv/Lib/site-packages")
    report = {
        "method": "Separate fresh processes, startup/imports included, sequential runs; XML preparation and RDF validation excluded",
        "memory_metric": "Windows GetProcessMemoryInfo peak working set and peak private commit; polled every 30 ms, including a final exit query",
        "scope_limit": "Python writes all core RDF; YARRRML writes only the prototype mapping scope. Neither runs gene detection, BERN2 or external lookups.",
        "java_maximum_heap_mib": args.heap_mib,
        "python_executable": python_exe,
        "mapping_sha256": hashlib.sha256((HERE / "mapping.yarrrml.yml").read_bytes()).hexdigest(),
        "mapper_jar_sha256": hashlib.sha256(mapper.read_bytes()).hexdigest(),
        "cases": [],
    }
    for name in args.cases:
        case_dir = OUT / name
        case_dir.mkdir(exist_ok=True)
        input_path = case_dir / "input.xml"
        if name == "full_export":
            with gzip.open(REPO / "data/compat-golden/aop-wiki-xml-2026-06-18.gz", "rb") as src:
                with input_path.open("wb") as dst:
                    shutil.copyfileobj(src, dst)
        else:
            shutil.copyfile(HERE / "outputs/real_aops_20/input.xml", input_path)
        case = {"case": name, "input_bytes": input_path.stat().st_size,
                "input_sha256": hashlib.sha256(input_path.read_bytes()).hexdigest(),
                "entities": input_counts(input_path)}
        case["compile"] = measure([
            "node", str(compiler), "-i", str(HERE / "mapping.yarrrml.yml"),
            "-o", str(case_dir / "mapping.rml.ttl"),
        ], case_dir, case_dir / "compiler.log", 60)
        if not case["compile"]["success"]:
            raise RuntimeError("YARRRML compilation failed")
        runs = {"python": [], "rmlmapper": []}
        repeat = args.small_runs if name == "real_aops_20" else 1
        for i in range(repeat):
            methods = ("python", "rmlmapper") if i % 2 == 0 else ("rmlmapper", "python")
            for method in methods:
                if method == "python":
                    command = [python_exe, str(Path(__file__).resolve()), "--worker",
                               str(input_path), str(case_dir / "python-full.ttl")]
                else:
                    command = [args.java, "-Xms64m", f"-Xmx{args.heap_mib}m", "-jar", str(mapper),
                               "-m", str(case_dir / "mapping.rml.ttl"),
                               "-o", str(case_dir / "yarrrml.ttl"), "-s", "turtle",
                               "-b", "https://example.org/yarrrml-pilot/"]
                result = measure(command, case_dir, case_dir / f"{method}-{i+1}.log", args.full_timeout,
                                 env=python_env if method == "python" else None)
                runs[method].append(result)
                print(json.dumps({"case": name, "method": method, "run": i+1, **result}), flush=True)
                case["runs"] = runs
                (case_dir / "measurement.json").write_text(json.dumps(case, indent=2) + "\n", encoding="utf-8")
                if not result["success"]:
                    # Preserve a bounded failed attempt instead of repeating it.
                    break
            if any(not r["success"] for values in runs.values() for r in values):
                break
        case["summary"] = {method: summarize(values) if values else None for method, values in runs.items()}
        case["output_bytes"] = {method: (case_dir / filename).stat().st_size
                                for method, filename in (("python", "python-full.ttl"), ("rmlmapper", "yarrrml.ttl"))
                                if (case_dir / filename).exists()}
        case["validation"] = {}
        for method, filename in (("python", "python-full.ttl"), ("rmlmapper", "yarrrml.ttl")):
            if runs[method] and all(r["success"] for r in runs[method]):
                validation = subprocess.run([python_exe, str(Path(__file__).resolve()), "--validate",
                                             str(case_dir / filename)], env=python_env, cwd=case_dir,
                                            capture_output=True, text=True, timeout=120)
                case["validation"][method] = (json.loads(validation.stdout) if validation.returncode == 0
                                              else {"valid_turtle": False, "error": validation.stderr[-1500:]})
        report["cases"].append(case)
        (OUT / "summary.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"summary": [c["summary"] for c in report["cases"]]}), flush=True)


if __name__ == "__main__":
    main()
