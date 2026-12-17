"""Run the real Python converter and YARRRML/RMLMapper on bounded XML cases.

Run with the isolated venv. Writes only beneath this prototype directory.
Dependencies: see requirements.lock.txt; Node, yarrrml-parser 1.12.2, Java 21,
and the RMLMapper 8.1.0 standalone jar are also required.
"""

import argparse
from collections import Counter
import copy
import gzip
import hashlib
import importlib.metadata
import json
import logging
from pathlib import Path
import re
import socket
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO / "src"))

from rdflib import Graph, Namespace, RDF
from rdflib.compare import isomorphic

from aopwiki_rdf.config import PipelineConfig
from aopwiki_rdf.parser.xml_parser import parse_aopwiki_xml
from aopwiki_rdf.rdf.writer import write_aop_rdf

AW = "http://www.aopkb.org/aop-xml"
NS = {"aw": AW}
ET.register_namespace("", AW)
AOPO = Namespace("http://aopkb.org/aop_ontology#")
DC = Namespace("http://purl.org/dc/elements/1.1/")
DCT = Namespace("http://purl.org/dc/terms/")
RDFS = Namespace("http://www.w3.org/2000/01/rdf-schema#")
FOAF = Namespace("http://xmlns.com/foaf/0.1/")

# Fixed, declared scope: never derive the reference graph by intersecting outputs.
COMMON = {RDF.type, DC.identifier, FOAF.page, RDFS.seeAlso, RDFS.label}
SCOPE = {
    AOPO.AdverseOutcomePathway: COMMON | {
        DC.title, DCT.alternative, DC.source, DCT.created, DCT.modified,
        DCT.abstract, DC.description, AOPO.has_key_event,
        AOPO.has_molecular_initiating_event, AOPO.has_adverse_outcome,
        AOPO.has_key_event_relationship, AOPO.has_key_event_relationship_assessment,
    },
    AOPO.KeyEvent: COMMON | {
        DC.title, DCT.alternative, DC.source, DC.description,
    },
    AOPO.KeyEventRelationship: COMMON | {
        DCT.created, DCT.modified, DC.description,
        AOPO.has_upstream_key_event, AOPO.has_downstream_key_event,
    },
    AOPO.KeyEventRelationshipAssessment: {
        RDF.type, DCT.isPartOf, AOPO.assesses_key_event_relationship,
        AOPO.has_evidence, AOPO.has_quantitative_understanding_level,
        AOPO.has_adjacency,
    },
}


def forbid_network(*args, **kwargs):
    raise RuntimeError("Network access is disabled during the Python baseline")


def run_command(command, cwd, log_path):
    start = time.perf_counter()
    result = subprocess.run(command, cwd=cwd, capture_output=True, text=True,
                            encoding="utf-8", errors="replace", timeout=120)
    elapsed = time.perf_counter() - start
    log_path.write_text(result.stdout + result.stderr, encoding="utf-8")
    output = result.stdout + result.stderr
    if result.returncode or "ERROR" in output or "prefix \"" in output or "Skipping." in output:
        raise RuntimeError(f"Command failed or reported an error; see {log_path}")
    return elapsed


def project(graph):
    result = Graph()
    for cls, predicates in SCOPE.items():
        for subject in graph.subjects(RDF.type, cls):
            for triple in graph.triples((subject, None, None)):
                if triple[1] in predicates and (triple[1] != RDF.type or triple[2] == cls):
                    result.add(triple)
    return result


def write_graph(graph, path):
    # Sorted N-Triples makes exact missing/extra statements easy to review.
    path.write_text("".join(sorted(graph.serialize(format="nt").splitlines(True))),
                    encoding="utf-8")


def fixture_case(name):
    tree = ET.parse(REPO / "tests/fixtures/sample_aopwiki.xml")
    root = tree.getroot()
    if name == "legacy_attributes":
        for node in root.iter():
            if "key-event-id" in node.attrib:
                node.set("id", node.attrib.pop("key-event-id"))
    elif name == "missing_optional":
        for node in root.findall("aw:aop", NS):
            for tag in ("abstract", "background"):
                child = node.find("aw:" + tag, NS)
                if child is not None:
                    node.remove(child)
    elif name == "shared_ker":
        # Two AOPs rate the SAME KER differently; one omits a rating value.
        aops = root.findall("aw:aop", NS)
        original = aops[0].find("aw:key-event-relationships/aw:relationship", NS)
        second = copy.deepcopy(original)
        second.find("aw:evidence", NS).text = "Low"
        second.find("aw:adjacency", NS).text = "non-adjacent"
        second.find("aw:quantitative-understanding-value", NS).text = None
        aops[1].find("aw:key-event-relationships", NS).append(second)
    elif name == "html_probe":
        root.find("aw:aop/aw:abstract", NS).text = '<p>A "quoted" café & receptor.</p>'
    return tree


def select_aops(root, count):
    """Select varied real AOPs deterministically; retain selection reasons."""
    refs = root.find("aw:vendor-specific", NS)
    public = {n.get("id"): n.get("aop-wiki-id") for n in refs.findall("aw:aop-reference", NS)}
    aops = root.findall("aw:aop", NS)
    kes = {n.get("id"): n for n in root.findall("aw:key-event", NS)}
    ker_usage = Counter(n.get("id") for aop in aops
                        for n in aop.findall("aw:key-event-relationships/aw:relationship", NS))
    candidates = []
    for aop in aops:
        ke_ids = {n.get("key-event-id", n.get("id")) for n in aop.iter()
                  if n.tag in {f"{{{AW}}}key-event", f"{{{AW}}}molecular-initiating-event",
                               f"{{{AW}}}adverse-outcome"}}
        ker_ids = {n.get("id") for n in aop.findall("aw:key-event-relationships/aw:relationship", NS)}
        candidates.append({
            "public_id": public[aop.get("id")], "internal_id": aop.get("id"),
            "ke_links": len(ke_ids), "ker_links": len(ker_ids),
            "shared_kers": sum(ker_usage[k] > 1 for k in ker_ids),
            "text_characters": sum(len(t) for t in aop.itertext()),
            "missing_abstract": not (aop.findtext("aw:abstract", default="", namespaces=NS) or "").strip(),
            "missing_background": not (aop.findtext("aw:background", default="", namespaces=NS) or "").strip(),
            "applicability_records": len(aop.findall("aw:applicability/*", NS)),
            "biological_event_records": sum(len(kes[k].findall("aw:biological-events/aw:biological-event", NS))
                                            for k in ke_ids if k in kes),
        })
    chosen = {}
    def add(candidate, reason):
        if len(chosen) < count or candidate["public_id"] in chosen:
            item = chosen.setdefault(candidate["public_id"], {**candidate, "selection_reasons": []})
            if reason not in item["selection_reasons"]:
                item["selection_reasons"].append(reason)
    add(next(c for c in candidates if c["public_id"] == "1"), "previously tested AOP")
    criteria = ("ke_links", "ker_links", "shared_kers", "text_characters", "missing_abstract",
                "missing_background", "applicability_records", "biological_event_records")
    for criterion in criteria:
        ranked = sorted(candidates, key=lambda c: (-int(c[criterion]), int(c["public_id"])))
        added = 0
        for candidate in ranked:
            if candidate[criterion] and candidate["public_id"] not in chosen:
                add(candidate, criterion)
                added += 1
                if added == 2 or len(chosen) == count:
                    break
    ordered = sorted(candidates, key=lambda c: int(c["public_id"]))
    for i in range(count):
        add(ordered[round(i * (len(ordered) - 1) / max(count - 1, 1))], "spread across public IDs")
    for candidate in ordered:
        if len(chosen) == count:
            break
        add(candidate, "fill sample")
    return list(chosen.values())


def real_subset(count=1):
    """Keep selected AOPs and their dependencies, preserving original fields/IDs."""
    with gzip.open(REPO / "data/compat-golden/aop-wiki-xml-2026-06-18.gz", "rb") as f:
        tree = ET.parse(f)
    root = tree.getroot()
    refs = root.find("aw:vendor-specific", NS)
    selection = select_aops(root, count)
    wanted_ids = {item["internal_id"] for item in selection}
    aops = [n for n in root.findall("aw:aop", NS) if n.get("id") in wanted_ids]
    ker_ids = {n.get("id") for aop in aops for n in aop.findall("aw:key-event-relationships/aw:relationship", NS)}
    ke_ids = {n.get("key-event-id", n.get("id")) for aop in aops for n in aop.iter()
              if n.tag in {f"{{{AW}}}key-event", f"{{{AW}}}molecular-initiating-event",
                           f"{{{AW}}}adverse-outcome"}}
    for ker in root.findall("aw:key-event-relationship", NS):
        if ker.get("id") in ker_ids:
            ke_ids.update(ker.findtext("aw:title/aw:" + end, namespaces=NS)
                          for end in ("upstream-id", "downstream-id"))
    selected = set(aops)
    selected.update(n for n in root.findall("aw:key-event", NS) if n.get("id") in ke_ids)
    selected.update(n for n in root.findall("aw:key-event-relationship", NS) if n.get("id") in ker_ids)
    attribute_types = {
        "key-event-id": "key-event", "stressor-id": "stressor", "chemical-id": "chemical",
        "taxonomy-id": "taxonomy", "process-id": "biological-process",
        "object-id": "biological-object", "action-id": "biological-action",
    }
    index = {(node.tag, node.get("id")): node for node in root if node.get("id")}
    while True:
        additions = set()
        for selected_node in selected:
            for descendant in selected_node.iter():
                for attribute, family in attribute_types.items():
                    key = (f"{{{AW}}}{family}", descendant.get(attribute))
                    if key in index:
                        additions.add(index[key])
        if additions <= selected:
            break
        selected.update(additions)
    for node in list(root):
        if node is not refs and node not in selected:
            root.remove(node)
    for family, reference_type in (("aop", "aop-reference"), ("key-event", "key-event-reference"),
                                   ("key-event-relationship", "key-event-relationship-reference"),
                                   ("stressor", "stressor-reference")):
        retained_ids = {n.get("id") for n in selected if n.tag == f"{{{AW}}}{family}"}
        for ref in list(refs.findall("aw:" + reference_type, NS)):
            if ref.get("id") not in retained_ids:
                refs.remove(ref)
    case = "real_aop_1" if count == 1 else f"real_aops_{count}"
    out = HERE / "outputs" / case
    out.mkdir(parents=True, exist_ok=True)
    (out / "selection.json").write_text(json.dumps({
        "method": "Deterministic varied sample; not a random or statistically representative sample",
        "source": "data/compat-golden/aop-wiki-xml-2026-06-18.gz",
        "selected_aops": selection,
    }, indent=2) + "\n", encoding="utf-8")
    return tree


def compare_case(name, tree, args):
    out = HERE / "outputs" / name
    out.mkdir(parents=True, exist_ok=True)
    xml_path = out / "input.xml"
    tree.write(xml_path, encoding="utf-8", xml_declaration=True)
    root = tree.getroot()
    if root.tag != f"{{{AW}}}data":
        raise ValueError("The pilot requires the AOP-Wiki XML namespace")
    start = time.perf_counter()
    parsed = parse_aopwiki_xml(str(xml_path))  # config=None skips external enrichment.
    entities = vars(parsed).copy()
    entities.update(strdict=parsed.stressordict, chedict=parsed.chemicaldict,
                    bioobjdict=parsed.bodict, bioprodict=parsed.bpdict, bioactdict=parsed.badict)
    baseline_path = out / "python-full.ttl"
    write_aop_rdf(str(baseline_path), entities, str(REPO / "prefixes.csv"),
                  config=PipelineConfig(ker_assessments=True))
    python_seconds = time.perf_counter() - start
    full_graph = Graph().parse(baseline_path, format="turtle")
    reference = project(full_graph)
    if not len(reference):
        raise RuntimeError("The scoped Python reference graph is empty")
    reference.serialize(out / "python-scoped.ttl", format="turtle")
    compile_seconds = run_command([
        args.node, str(Path(args.compiler).resolve()), "-i", str(HERE / "mapping.yarrrml.yml"),
        "-o", str(out / "mapping.rml.ttl"),
    ], out, out / "compiler.log")
    mapper_seconds = run_command([
        args.java, "-jar", str(Path(args.mapper).resolve()),
        "-m", str(out / "mapping.rml.ttl"), "-o", str(out / "yarrrml.ttl"),
        "-s", "turtle", "-b", "https://example.org/yarrrml-pilot/",
    ], out, out / "mapper.log")
    actual = Graph().parse(out / "yarrrml.ttl", format="turtle")
    missing, extra = reference - actual, actual - reference
    write_graph(missing, out / "missing.nt")
    write_graph(extra, out / "extra.nt")
    # This pilot intentionally uses stable IRIs rather than blank nodes.
    matched = isomorphic(reference, actual)
    # Keep exact lexical comparison above. Diagnose only the explicitly tested
    # abstract cleanup gap, without masking other unexpected differences.
    known_text_gap_only = False
    if name in {"html_probe", "real_aop_1"} and len(missing) == len(extra) == 1:
        before, after = next(iter(missing)), next(iter(extra))
        known_text_gap_only = (
            before[:2] == after[:2] and before[1] == DCT.abstract
            and str(before[2]).replace("\r\n", "\n")
            == re.sub(r"<[^>]+>", "", str(after[2])).replace("\r\n", "\n")
        )
    summary = {
        "case": name, "input_sha256": hashlib.sha256(xml_path.read_bytes()).hexdigest(),
        "input_bytes": xml_path.stat().st_size,
        "entities": {"aops": len(parsed.aopdict), "kes": len(parsed.kedict),
                     "kers": len(parsed.kerdict)},
        "python_full_triples": len(full_graph), "python_scoped_triples": len(reference),
        "yarrrml_triples": len(actual), "missing_triples": len(missing),
        "extra_triples": len(extra), "graph_equal": matched,
        "python_parse_write_seconds": round(python_seconds, 4),
        "yarrrml_compile_seconds": round(compile_seconds, 4),
        "mapper_process_seconds_including_jvm_startup": round(mapper_seconds, 4),
        "expected_gap_probe": name in {"html_probe", "real_aop_1"},
        "known_html_and_newline_gap_only": known_text_gap_only,
    }
    (out / "comparison.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary), flush=True)
    return summary


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--java", default="java")
    ap.add_argument("--node", default="node")
    ap.add_argument("--compiler", default=str(HERE / ".tools/node_modules/@rmlio/yarrrml-parser/bin/parser.js"))
    ap.add_argument("--mapper", default=str(HERE / ".tools/rmlmapper-8.1.0-r380-all.jar"))
    ap.add_argument("--cases", nargs="+", choices=["fixture", "legacy_attributes", "missing_optional",
                                                  "shared_ker", "html_probe", "real_aop_1", "real_aops_20"],
                    default=["fixture", "legacy_attributes", "missing_optional",
                             "shared_ker", "html_probe", "real_aop_1", "real_aops_20"])
    args = ap.parse_args()
    logging.basicConfig(filename=HERE / "outputs/python.log", filemode="w", level=logging.INFO, encoding="utf-8")
    # Fail any accidental baseline network request, including requests' DNS path.
    socket.socket.connect = forbid_network
    socket.create_connection = forbid_network
    results = [compare_case(name, real_subset(20 if name == "real_aops_20" else 1)
                           if name.startswith("real_aop") else fixture_case(name), args)
               for name in args.cases]
    summary = {
        "versions": {"python": sys.version.split()[0], "yarrrml_parser": "1.12.2",
                     "rmlmapper": "8.1.0-r380", **{p: importlib.metadata.version(p)
                                                  for p in ("rdflib", "pandas", "requests")}},
        "baseline": "Repository parser and RDF writer, ker_assessments=True; external enrichment disabled",
        "mapping_sha256": hashlib.sha256((HERE / "mapping.yarrrml.yml").read_bytes()).hexdigest(),
        "mapper_jar_sha256": hashlib.sha256(Path(args.mapper).read_bytes()).hexdigest(),
        "scope": {str(cls): sorted(map(str, predicates)) for cls, predicates in SCOPE.items()},
        "cases": results,
    }
    (HERE / "outputs/summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return 0 if all(r["graph_equal"] or r["known_html_and_newline_gap_only"] for r in results) else 1


if __name__ == "__main__":
    (HERE / "outputs").mkdir(exist_ok=True)
    raise SystemExit(main())
