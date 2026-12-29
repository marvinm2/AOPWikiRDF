"""Inspect exact saved differences and classify them without changing outputs."""

from collections import Counter
import json
from pathlib import Path
import re

from rdflib import Graph, Literal, RDF

HERE = Path(__file__).resolve().parent


def text_difference(expected, actual):
    if expected.datatype != actual.datatype or expected.language != actual.language:
        return None
    left = str(expected).replace("\r\n", "\n")
    right = str(actual).replace("\r\n", "\n")
    if left == right:
        return "line_endings"
    if left == re.sub(r"<[^>]+>", "", right):
        return "html_tags_and_line_endings"
    if left.strip() == right.strip():
        return "surrounding_whitespace_and_line_endings"
    if left.strip() == re.sub(r"<[^>]+>", "", right).strip():
        return "html_tags_whitespace_and_line_endings"
    return None


def inspect_case(case_dir):
    reference = Graph().parse(case_dir / "python-scoped.ttl", format="turtle")
    actual = Graph().parse(case_dir / "yarrrml.ttl", format="turtle")
    missing, extra = reference - actual, actual - reference
    remaining = set(extra)
    text_pairs = []
    unmatched_missing = []
    for s, p, obj in sorted(missing, key=lambda t: tuple(map(str, t))):
        matched = False
        if isinstance(obj, Literal):
            candidates = sorted((t for t in remaining if t[:2] == (s, p) and isinstance(t[2], Literal)),
                                key=lambda t: str(t[2]))
            for candidate in candidates:
                reason = text_difference(obj, candidate[2])
                if reason:
                    text_pairs.append({
                        "subject": str(s), "predicate": str(p), "reason": reason,
                        "python_characters": len(str(obj)), "yarrrml_characters": len(str(candidate[2])),
                        "python_preview": str(obj)[:160], "yarrrml_preview": str(candidate[2])[:160],
                    })
                    remaining.remove(candidate)
                    matched = True
                    break
        if not matched:
            unmatched_missing.append([t.n3() for t in (s, p, obj)])
    predicates = sorted(set(reference.predicates()) | set(actual.predicates()), key=str)
    per_predicate = []
    for predicate in predicates:
        expected = set(reference.triples((None, predicate, None)))
        observed = set(actual.triples((None, predicate, None)))
        per_predicate.append({"predicate": str(predicate), "python": len(expected),
                              "yarrrml": len(observed), "exact_matches": len(expected & observed),
                              "missing": len(expected - observed), "extra": len(observed - expected)})
    nonliteral_missing = [t for t in missing if not isinstance(t[2], Literal)]
    nonliteral_extra = [t for t in extra if not isinstance(t[2], Literal)]
    result = {
        "case": case_dir.name,
        "python_triples": len(reference), "yarrrml_triples": len(actual),
        "exact_matching_triples": len(set(reference) & set(actual)),
        "missing_triples": len(missing), "extra_triples": len(extra),
        "missing_nonliteral_statements": len(nonliteral_missing),
        "extra_nonliteral_statements": len(nonliteral_extra),
        "classified_text_differences": dict(Counter(p["reason"] for p in text_pairs)),
        "unclassified_missing": unmatched_missing,
        "unclassified_extra": [[t.n3() for t in triple] for triple in sorted(remaining, key=lambda t: tuple(map(str, t)))],
        "classes": [{"class": str(cls), "python_subjects": len(set(reference.subjects(RDF.type, cls))),
                     "yarrrml_subjects": len(set(actual.subjects(RDF.type, cls)))}
                    for cls in sorted(set(reference.objects(None, RDF.type)) | set(actual.objects(None, RDF.type)), key=str)],
        "per_predicate": per_predicate, "text_differences": text_pairs,
        "compiler_log_bytes": (case_dir / "compiler.log").stat().st_size,
        "mapper_log_bytes": (case_dir / "mapper.log").stat().st_size,
    }
    (case_dir / "inspection.json").write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return result


def main():
    summary = json.loads((HERE / "outputs/summary.json").read_text(encoding="utf-8"))
    inspections = [inspect_case(HERE / "outputs" / case["case"]) for case in summary["cases"]]
    (HERE / "outputs/inspection-summary.json").write_text(
        json.dumps({"cases": inspections}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    for item in inspections:
        print(json.dumps({key: item[key] for key in (
            "case", "python_triples", "yarrrml_triples", "exact_matching_triples", "missing_triples", "extra_triples",
            "missing_nonliteral_statements", "extra_nonliteral_statements", "classified_text_differences")}, ensure_ascii=False))
        if item["unclassified_missing"] or item["unclassified_extra"]:
            print("UNCLASSIFIED", item["case"], len(item["unclassified_missing"]), len(item["unclassified_extra"]))


if __name__ == "__main__":
    main()
