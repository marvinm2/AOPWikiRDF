#!/usr/bin/env python3
"""Look up the DOI of every PubMed ID in the AOP-Wiki reference sections.

Writes vocab/pubmed-doi.tsv, which --reference-nodes reads so that a paper cited by
DOI in one place and by PubMed ID in another becomes one node. Run by hand when new
PubMed IDs have appeared; the conversion itself never uses the network.

    python scripts/build_pubmed_doi_map.py data/aop-wiki-xml-YYYY-MM-DD

PubMed IDs that are already in the table are kept as they are and not looked up
again (--refresh looks up all). A PubMed ID that PubMed has without a DOI gets an
empty second column; one that PubMed does not know is left out and reported.
"""

import argparse
import gzip
import sys
import time
from pathlib import Path
from xml.etree.ElementTree import parse

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))

from aopwiki_rdf.parser.references import (  # noqa: E402
    PUBMED_DOI_TABLE, RECORD_TAGS, clean_doi, extract_identifiers, split_entries)
from aopwiki_rdf.parser.xml_parser import AOPXML_NS  # noqa: E402

ESUMMARY = 'https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esummary.fcgi'
BATCH = 200
HEADER = (
    '# PubMed ID to DOI for the papers in the AOP-Wiki reference sections.\n'
    '# Made by scripts/build_pubmed_doi_map.py from NCBI E-utilities; do not edit by hand.\n'
    '# pmid\tdoi (empty: PubMed has no DOI)\n'
)


def pmids_in_export(path):
    """Every PubMed ID in the reference sections of an XML export (.gz or plain)."""
    with open(path, 'rb') as probe:
        opener = gzip.open if probe.read(2) == b'\x1f\x8b' else open
    with opener(path, 'rb') as handle:
        root = parse(handle).getroot()
    found = set()
    for tag, _ in RECORD_TAGS:
        for elem in root.findall(AOPXML_NS + tag):
            for text, links in split_entries(elem.findtext(AOPXML_NS + 'references')):
                found.update(extract_identifiers(text, links)[1])
    return found


def read_table(path):
    """``{pmid: doi or ''}`` of an existing table."""
    if not path.exists():
        return {}
    rows = (line.partition('\t') for line in path.read_text(encoding='utf-8').splitlines())
    return {pmid: doi.strip() for pmid, _, doi in rows if pmid.isdigit()}


def parse_summaries(result):
    """``{pmid: doi or ''}`` from an esummary JSON ``result``; unknown IDs are absent."""
    table = {}
    for pmid in result.get('uids', []):
        record = result.get(pmid, {})
        if 'error' in record:
            continue
        dois = [a['value'] for a in record.get('articleids', []) if a.get('idtype') == 'doi']
        table[pmid] = (clean_doi(dois[0])[0] or '') if dois else ''
    return table


def look_up(pmids):
    table = {}
    for start in range(0, len(pmids), BATCH):
        batch = pmids[start:start + BATCH]
        response = requests.post(
            ESUMMARY, data={'db': 'pubmed', 'retmode': 'json', 'id': ','.join(batch)}, timeout=60)
        response.raise_for_status()
        table.update(parse_summaries(response.json()['result']))
        time.sleep(0.5)                 # NCBI allows three requests per second
    return table


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n', 1)[0])
    parser.add_argument('xml_file', help='AOP-Wiki XML export, .gz or plain')
    parser.add_argument('--output', type=Path, default=PUBMED_DOI_TABLE)
    parser.add_argument('--refresh', action='store_true', help='look up every PubMed ID again')
    args = parser.parse_args(argv)

    wanted = pmids_in_export(args.xml_file)
    table = {} if args.refresh else read_table(args.output)
    missing = sorted(wanted - set(table), key=int)
    table.update(look_up(missing))
    unknown = [pmid for pmid in missing if pmid not in table]
    rows = ''.join(f'{pmid}\t{table[pmid]}\n' for pmid in sorted(table, key=int))
    args.output.write_text(HEADER + rows, encoding='utf-8')
    print(f'{len(wanted)} PubMed IDs in the export, {len(missing)} looked up, '
          f'{sum(not d for d in table.values())} without a DOI')
    if unknown:
        print('Not in PubMed:', ', '.join(unknown))


if __name__ == '__main__':
    main()
