"""Explain alternative-engine differences without modifying any RDF outputs."""

from collections import Counter
import json

from rdflib import Graph, Literal

from benchmark_resources import HERE


def inspect(case):
    root = HERE / "outputs/alternatives"
    runs = {engine: json.loads((root / engine / "prepared" / case / "result.json").read_text())
            for engine in ("morph", "rdfizer")}
    assert all(run["success"] for run in runs.values()), case
    for field in ("original_input_sha256", "prepared_input_sha256", "mapping_sha256"):
        assert runs["morph"][field] == runs["rdfizer"][field], (case, field)
    assert runs["morph"]["matches_existing_rmlmapper_output"], case
    source = HERE / "outputs" / ("full_export_retry_1024m" if case == "full_export" else case)
    reference = Graph().parse(source / "yarrrml.ttl")
    actual = Graph().parse(root / "rdfizer/prepared" / case / "yarrrml.ttl")
    remaining = set(actual - reference)
    counts = Counter()
    changed_apostrophes = []
    unresolved = []
    for s, p, obj in sorted(reference - actual, key=lambda t: tuple(map(str, t))):
        reason = None
        for candidate in sorted((t for t in remaining if t[:2] == (s, p)), key=lambda t: str(t[2])):
            value = candidate[2]
            if not isinstance(obj, Literal) or not isinstance(value, Literal):
                continue
            if (obj.datatype, obj.language) != (value.datatype, value.language):
                continue
            left = str(obj).replace("\r\n", "\n").strip()
            right = str(value).replace("\r\n", "\n").strip()
            if left == right:
                reason = "surrounding_whitespace_and_line_endings"
            elif left == right.replace("\\'", "'"):
                reason = "added_backslashes_before_apostrophes_also_allowing_whitespace"
                changed_apostrophes.append({"subject": str(s), "predicate": str(p),
                                            "added_backslashes": right.count("\\'") - left.count("\\'")})
            if reason:
                counts[reason] += 1
                remaining.remove(candidate)
                break
        if not reason:
            unresolved.append({"subject": str(s), "predicate": str(p)})
    return {"case": case, "matching_prepared_inputs_and_mapping": True,
            "morph_matches_rmlmapper_exactly": True,
            "rdfizer_missing_vs_rmlmapper": len(reference - actual),
            "rdfizer_extra_vs_rmlmapper": len(actual - reference),
            "rdfizer_explanations": dict(counts), "apostrophe_changes": changed_apostrophes,
            "unexplained_missing": unresolved, "unexplained_extra_count": len(remaining),
            "note": "Diagnostic normalization only; saved RDF and exact comparison results are unchanged."}


if __name__ == "__main__":
    cases = ["fixture", "legacy_attributes", "missing_optional", "shared_ker", "real_aops_20", "full_export"]
    results = [inspect(case) for case in cases]
    (HERE / "outputs/alternatives/inspection-summary.json").write_text(
        json.dumps(results, indent=2) + "\n", encoding="utf-8")
    for result in results:
        print(json.dumps({key: value for key, value in result.items() if key != "apostrophe_changes"}))
