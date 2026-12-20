"""Annotate a derived XML copy with public IDs; leave existing content unchanged."""

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path

from lxml import etree

NS = {"aw": "http://www.aopkb.org/aop-xml"}
ADDED = {"public-id", "public-aop-id", "public-ke-id", "public-ker-id",
         "upstream-public-id", "downstream-public-id"}


def load(path):
    return etree.parse(str(path), etree.XMLParser(remove_blank_text=False, strip_cdata=False,
                                                 resolve_entities=False, no_network=True))


def annotate(source, destination):
    tree = load(source)
    root = tree.getroot()
    if any(ADDED & set(node.attrib) for node in root.iter() if isinstance(node.tag, str)):
        raise ValueError("Input already contains an attribute reserved for the experiment")
    references = root.find("aw:vendor-specific", NS)
    families = {"aop": "aop-reference", "key-event": "key-event-reference",
                "key-event-relationship": "key-event-relationship-reference"}
    tables = {}
    for family, reference in families.items():
        table = {}
        for node in references.findall("aw:" + reference, NS):
            key, value = node.get("id"), node.get("aop-wiki-id")
            if not key or not value or (key in table and table[key] != value):
                raise ValueError(f"Invalid or ambiguous reference in {family}")
            table[key] = value
        tables[family] = table
    counts = Counter()
    # These are lookup tables over XML IDs, not RDF mapping rules.
    for family in families:
        for node in root.findall("aw:" + family, NS):
            node.set("public-id", tables[family][node.get("id")])
            counts[family] += 1
    for aop in root.findall("aw:aop", NS):
        public_aop = aop.get("public-id")
        for path in ("aw:key-events/aw:key-event", "aw:molecular-initiating-event", "aw:adverse-outcome"):
            for link in aop.findall(path, NS):
                new_id, old_id = link.get("key-event-id"), link.get("id")
                if new_id and old_id and new_id != old_id:
                    raise ValueError("Both KE reference attributes exist with different values")
                link.set("public-aop-id", public_aop)
                link.set("public-ke-id", tables["key-event"][new_id or old_id])
                counts["ke_references"] += 1
        for link in aop.findall("aw:key-event-relationships/aw:relationship", NS):
            link.set("public-aop-id", public_aop)
            link.set("public-ker-id", tables["key-event-relationship"][link.get("id")])
            counts["ker_references"] += 1
    for ker in root.findall("aw:key-event-relationship", NS):
        for end in ("upstream", "downstream"):
            internal_id = ker.findtext(f"aw:title/aw:{end}-id", namespaces=NS)
            ker.set(f"{end}-public-id", tables["key-event"][internal_id])
            counts["ker_endpoints"] += 1
    tree.write(str(destination), encoding="UTF-8", xml_declaration=True, pretty_print=False)
    return {"lookup_tables": {key: len(value) for key, value in tables.items()},
            "annotated_records": dict(counts), "derived_xml_bytes": destination.stat().st_size}


def verify(source, derived):
    original = load(source)
    annotated = load(derived)
    for node in annotated.getroot().iter():
        if isinstance(node.tag, str):
            for name in ADDED:
                node.attrib.pop(name, None)
    before = hashlib.sha256(etree.tostring(original, method="c14n")).hexdigest()
    after = hashlib.sha256(etree.tostring(annotated, method="c14n")).hexdigest()
    if before != after:
        raise AssertionError("Derived XML differs beyond the added public-ID attributes")
    return {"original_content_preserved": True, "canonical_xml_sha256": before}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("source", type=Path)
    ap.add_argument("destination", type=Path)
    ap.add_argument("--verify-only", action="store_true")
    args = ap.parse_args()
    result = verify(args.source, args.destination) if args.verify_only else annotate(args.source, args.destination)
    print(json.dumps(result), flush=True)


if __name__ == "__main__":
    main()
