"""Annotate XML for engines with limited field references; no RDF generation.

Retains the AOP-Wiki namespace and nonempty text. Adds resolved IDs and parent IDs,
canonicalizes KE target attributes, and renames nested KE references to avoid
ambiguity with standalone key-event entities in SDM-RDFizer's XML iterator.
Omits empty mapped text elements and trims assessment ratings as Python does.
"""

import gc
import json
from pathlib import Path
import time
import xml.etree.ElementTree as ET

AW = "http://www.aopkb.org/aop-xml"
NS = {"aw": AW}
ET.register_namespace("", AW)


def prepare_xml(source, destination):
    start = time.perf_counter()
    tree = ET.parse(source)
    root = tree.getroot()
    tables = root.find("aw:vendor-specific", NS)
    refs = {tag: {n.get("id"): n.get("aop-wiki-id") for n in tables.findall("aw:" + ref, NS)}
            for tag, ref in (("aop", "aop-reference"), ("key-event", "key-event-reference"),
                             ("key-event-relationship", "key-event-relationship-reference"))}
    counts = {}
    for tag, lookup in refs.items():
        records = root.findall("aw:" + tag, NS)
        counts[tag] = len(records)
        for node in records:
            node.set("public-id", lookup[node.get("id")])
            if tag == "key-event-relationship":
                for end in ("upstream-id", "downstream-id"):
                    node.set(end, node.findtext("aw:title/aw:" + end, namespaces=NS))
    for aop in root.findall("aw:aop", NS):
        for tag in ("key-events/key-event", "key-event-relationships/relationship",
                    "molecular-initiating-event", "adverse-outcome"):
            for node in aop.findall("aw:" + tag.replace("/", "/aw:"), NS):
                node.set("owner-id", aop.get("id"))
                node.set("owner-public-id", refs["aop"][aop.get("id")])
                if tag == "key-event-relationships/relationship":
                    node.set("ker-public-id", refs["key-event-relationship"][node.get("id")])
                    for rating in ("evidence", "adjacency", "quantitative-understanding-value"):
                        child = node.find("aw:" + rating, NS)
                        if child is not None and child.text is not None:
                            child.text = child.text.strip() or None
                else:
                    node.set("target-id", node.get("key-event-id", node.get("id")))
                if tag == "key-events/key-event":
                    node.tag = f"{{{AW}}}aop-ke-link"
    # Both original mappings and the Python reference omit absent text values.
    # Remove empty mapped leaf elements from the derived view, keeping records
    # such as biological-event elements whose attributes carry information.
    text_fields = {"abstract", "background", "description", "short-name", "source", "title",
                   "creation-timestamp", "last-modification-timestamp", "evidence", "adjacency",
                   "quantitative-understanding-value", "examples", "evidence-supporting-chemical-initiation"}
    removed_empty = 0
    for parent in root.iter():
        for node in list(parent):
            if node.tag.rsplit("}", 1)[-1] in text_fields and len(node) == 0 and node.text is None:
                parent.remove(node)
                removed_empty += 1
    tree.write(destination, encoding="utf-8", xml_declaration=True)
    del tree, root, refs, tables
    gc.collect()
    result = {"seconds": round(time.perf_counter() - start, 4), "records": counts,
              "prepared_bytes": Path(destination).stat().st_size,
              "empty_text_elements_omitted": removed_empty,
              "note": "Resolved IDs, parent links, endpoint attributes, and omission of empty text elements; no HTML cleanup"}
    return result
