"""Publications cited in the AOP-Wiki reference sections (#115, #182).

AOP-Wiki stores the references of an AOP, key event or KER as one HTML text
field, written by hand or pasted from a reference manager. This module reads the
DOIs and PubMed IDs out of that field and groups them into publications, one per
paper, shared by every record that cites it.

How it works:

1. The HTML is cut into *entries* at block-level tags (``<p>``, ``<li>``,
   ``<br>``, ...). Inline tags are removed without leaving a space, so an
   identifier that is interrupted by markup comes out whole.
2. DOIs and PubMed IDs are read from the text of an entry and from its link
   targets, and cleaned (see ``clean_doi``). A candidate that is visibly cut off
   is dropped and counted, never guessed.
3. An entry with exactly one DOI and one PubMed ID states that the two are the
   same paper, so they become one publication. The optional PMID-to-DOI table
   (``vocab/pubmed-doi.tsv``, made by ``scripts/build_pubmed_doi_map.py``) does
   the same for papers cited by DOI in one place and by PubMed ID in another.

References without an identifier are not touched; they stay in the text block
that ``--aopo-terms`` writes. Nothing here uses the network.
"""

import html
import logging
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import unquote

logger = logging.getLogger(__name__)

PUBMED_DOI_TABLE = Path(__file__).resolve().parents[3] / 'vocab' / 'pubmed-doi.tsv'

# --- HTML to entries -------------------------------------------------------

_COMMENT = re.compile(r'<!--.*?-->', re.DOTALL)
_BLOCK_TAG = re.compile(
    r'</?(?:p|div|br|hr|li|ul|ol|dl|dt|dd|tr|td|th|table|tbody|thead|blockquote|pre|h[1-6])\b[^>]*>',
    re.IGNORECASE)
# A tag name has to follow the bracket: old Wiley DOIs contain "<311::AID-TERA4>".
_INLINE_TAG = re.compile(r'</?[a-zA-Z][^<>]*>')
_HREF = re.compile(r'<a\b[^>]*?\bhref\s*=\s*(?:"([^"]*)"|\'([^\']*)\')', re.IGNORECASE)
_INVISIBLE = dict.fromkeys(map(ord, '\u200b\u200c\u200d\u2060\ufeff\u00ad'))


def split_entries(markup):
    """Yield ``(text, link_targets)`` for each block of a reference section."""
    for block in _BLOCK_TAG.split(_COMMENT.sub('', markup or '')):
        text = html.unescape(_INLINE_TAG.sub('', block)).translate(_INVISIBLE)
        text = ' '.join(text.split())
        if text or '<a' in block:
            yield text, [html.unescape(a or b).strip() for a, b in _HREF.findall(block)]


# --- DOIs --------------------------------------------------------------------

_DOI_START = r'10\.\d{4,9}/'
_DOI = re.compile(r'(?<![\d.])' + _DOI_START + r'\S+')
# "10. 1038/nrm2008" and "10.1016/ j.taap.2010.12.010"
_SPACE_IN_PREFIX = re.compile(r'(?<![\d.])10\.\s*(\d{4,9})\s*/\s*(?=[A-Za-z0-9(])')
# "10.1186/1471- 2164-12-193": the hyphen says the DOI goes on after the space.
_SPACE_AFTER_HYPHEN = re.compile(r'(' + _DOI_START + r'[^\s,;]*[-\u2010-\u2013_])\s+(?=[A-Za-z0-9])')
# "10.1016/j. taap.2010.12.010": nothing but a journal code so far, so it goes on.
_SPACE_AFTER_CODE = re.compile(r'(' + _DOI_START + r'[A-Za-z.]+\.)\s+(?=[a-z0-9][^\s]*\d)')

_HYPHENS = dict.fromkeys(map(ord, '\u2010\u2011\u2012\u2013\u2014\u2212'), '-')
# Text that follows a DOI without a space in between.
_GLUED = re.compile(
    r'(?:https?:|www\.|\.?\[?(?:pmid|pmcid|epub\b|pubmed|accessed|available)|[.,;]?doi\b|' + _DOI_START + r').*$',
    re.IGNORECASE)
# "...cjc.012.10106Huang", "...0488-yReider", "...2018.-Ra", "...947701.NSCLCs"
_GLUED_WORD = re.compile(
    r'(?:(?:(?<=\d)|(?<=-[xyzXYZ]))[.,;]?[A-Z][a-z]{2,}|(?<=\d-\d)[A-Z][a-z]+|\.-[A-Z][a-z]+|(?<=\d)\.[A-Z]{3,}s?)[,.]?$')
# Publisher page parts that follow the DOI in a URL.
_URL_TAIL = re.compile(
    r'(?:/(?:full|abstract|abs|pdf|epdf|epub|html|summary|meta|references|metrics|bibtex|xml|id|format|attachment|suppl_file)\b.*'
    r'|\.(?:pdf|full|abstract|html?|long|short)(?:\.pdf|\+html)?)$', re.IGNORECASE)
_PREPRINT_VERSION = re.compile(r'(?<=\d)v\d+(?:\.full(?:-text)?|\.abstract)?$', re.IGNORECASE)
_SICI = re.compile(r'(?:\(sici\))?\d{4}-?\d{3}[\dx]\((?:19|20)\d\d')
_SICI_END = re.compile(r'co;2(?:-.)?$')
_CLOSERS = {')': '(', ']': '[', '>': '<', '}': '{'}


def _rejoin(text):
    """Close the gaps that line breaks and spaces left inside DOIs."""
    text = _SPACE_IN_PREFIX.sub(r'10.\1/', text)
    text = _SPACE_AFTER_CODE.sub(r'\1', text)
    return _SPACE_AFTER_HYPHEN.sub(r'\1', text)


def _strip_end(doi):
    """Remove closing punctuation that is not part of the DOI."""
    while doi:
        last = doi[-1]
        if last in '.,;:\'"*|\\/?!&=':
            doi = doi[:-1]
        elif last in _CLOSERS and doi.count(last) > doi.count(_CLOSERS[last]):
            doi = doi[:-1]
        else:
            break
    return doi


def clean_doi(candidate):
    """Return ``(doi, None)`` in lower case, or ``(None, reason)``.

    DOIs are case-insensitive, so lower case makes one paper one node.
    """
    doi = candidate
    while '%' in doi and unquote(doi) != doi:      # links are encoded once or twice
        doi = unquote(doi)
    doi = ''.join(doi.translate(_HYPHENS).translate(_INVISIBLE).split())
    doi = re.split(r'[^\x21-\x7e]', doi, maxsplit=1)[0]
    head = re.match(_DOI_START, doi)
    if not head:
        return None, 'no suffix'
    prefix, suffix = head.group(0), doi[head.end():]
    suffix = re.split(r'["`{}|\\^]|\]\(|\?|&\w+=', suffix, maxsplit=1)[0]
    if '#' in suffix and not re.search(r';2-#', suffix):
        suffix = suffix.split('#', 1)[0]
    suffix = _GLUED.sub('', suffix)
    previous = None
    while previous != suffix:
        previous = suffix
        suffix = _URL_TAIL.sub('', _strip_end(suffix))
        suffix = _GLUED_WORD.sub('', suffix)
    if prefix == '10.1101/':
        suffix = _PREPRINT_VERSION.sub('', suffix)
    suffix = suffix.lower()
    if not suffix or suffix[-1] in '-_(<[' or not re.search(r'\d', suffix):
        return None, 'cut off'
    # SICI-style DOIs end in a version part such as ".co;2-x" or ".co;2"; without
    # it, or with an open bracket, the end is missing.
    if _SICI.match(suffix) and not _SICI_END.search(suffix):
        return None, 'cut off'
    if suffix.count('(') > suffix.count(')'):
        return None, 'cut off'
    return prefix + suffix, None


def _find_dois(text):
    for match in _DOI.finditer(text):
        token = match.group(0)
        # Two DOIs without a space in between: read each on its own.
        starts = [m.start() for m in re.finditer(_DOI_START, token)]
        for start, end in zip(starts, starts[1:] + [len(token)]):
            yield token[start:end]


# --- PubMed IDs ----------------------------------------------------------------

_PMID_TEXT = re.compile(
    r'(?:\bPMID|\bPubMed(?:\s+(?:PMID|ID))?)\s*[:#]?\s*(\d{1,8})(?!\d)', re.IGNORECASE)
_PMID_URL = re.compile(
    r'(?:ncbi\.nlm\.nih\.gov/(?:m/)?pubmed/|pubmed\.ncbi\.nlm\.nih\.gov/)\s*(?:\?term=)?(\d{1,8})(?![\d.])',
    re.IGNORECASE)


def _find_pmids(text):
    for pattern in (_PMID_TEXT, _PMID_URL):
        for match in pattern.finditer(text):
            yield match.group(1).lstrip('0')


# --- One entry -----------------------------------------------------------------

# PubMed citations name a second paper after these words: the correction, the
# published version of a preprint, a comment. The record does not cite that one.
_LINKED_NOTICE = re.compile(
    r'\b(?:Erratum|Corrigendum|Comment|Retraction|Expression of concern|Update|Republished)\s+(?:in|for|on|of|from)\s*:'
    r'.*?(?=\bPMID\b|$)', re.IGNORECASE)

def extract_identifiers(text, links=()):
    """Return ``(dois, pmids, rejected)`` for one entry, each in order of appearance.

    ``rejected`` lists ``(candidate, reason)``. A link target and the text it
    belongs to often hold two versions of one DOI. When one is the start of the
    other, the link is the better one, unless it is the link that was cut off.
    """
    rejected = []
    text = _LINKED_NOTICE.sub('', text)

    def collect(sources):
        found = []
        for source in sources:
            for candidate in _find_dois(_rejoin(source)):
                doi, reason = clean_doi(candidate)
                if doi:
                    found.append(doi)
                else:
                    rejected.append((candidate, reason))
        return list(dict.fromkeys(found))

    from_text = collect([text])
    from_links = collect([unquote(link) for link in links])
    # Some links end in an "h" left over from a pasted "https"; the text has the DOI.
    # A link cut short of a DOI in the text is the same paper, not a second one.
    from_links = [d for d in from_links
                  if not (d.endswith('h') and d[:-1] in from_text)
                  and not any(doi != d and doi.startswith(d) for doi in from_text)]
    dois = []
    for doi in from_text:
        longer = [d for d in from_links if d != doi and d.startswith(doi)]
        dois.append((longer or [doi])[0])
    dois = list(dict.fromkeys(dois + from_links))
    pmids = list(dict.fromkeys(
        pmid for source in [text, *map(unquote, links)] for pmid in _find_pmids(source) if pmid))
    # A cut-off link does not matter when the text has the whole DOI.
    rejected = [(c, why) for c, why in rejected
                if not any(doi.startswith(_strip_end(unquote(c)).lower()) for doi in dois)]
    return dois, pmids, rejected


# --- All records -----------------------------------------------------------------

_LEADING_NUMBER = re.compile(r'^(?:\[\d{1,3}\]|\(?\d{1,3}[.)])\s+')
_IDENTIFIER_TEXT = re.compile(r'https?://\S+|' + _DOI_START + r'\S+|\b(?:PMID|PMCID|doi|PubMed|Epub)\b|PMC\d+', re.IGNORECASE)
MAX_CITATION = 1500

RECORD_TAGS = (('aop', 'aopdict'), ('key-event', 'kedict'), ('key-event-relationship', 'kerdict'))


@dataclass
class Publication:
    """One cited paper, report or book; has a DOI, a PubMed ID or both."""
    doi: str = ''
    pmids: list = field(default_factory=list)
    citation: str = ''


@dataclass
class ReferenceIndex:
    """``publications``: key -> Publication; ``citing``: record IRI/CURIE -> keys."""
    publications: dict
    citing: dict
    stats: dict


def citation_text(text):
    """The entry as a citation string, or '' when it does not read as one citation.

    That is when it is little more than an identifier, or when another reference
    follows the identifier because AOP-Wiki has no markup between the two.
    """
    text = _LEADING_NUMBER.sub('', text).strip()
    parts = re.split(_DOI_START + r'\S+', text)
    words, after = (sum(c.isalpha() for c in _IDENTIFIER_TEXT.sub('', part))
                    for part in (' '.join(parts), parts[-1]))
    if len(text) > MAX_CITATION or words < 25 or (len(parts) > 1 and after >= 40):
        return ''
    return text


def load_pubmed_doi_table(path=PUBMED_DOI_TABLE):
    """Read ``pmid<TAB>doi`` rows; an absent file or a blank DOI adds nothing."""
    path = Path(path)
    if not path.exists():
        logger.info("No PubMed-to-DOI table at %s; merging only what AOP-Wiki states", path)
        return {}
    table = {}
    for line in path.read_text(encoding='utf-8').splitlines():
        pmid, _, doi = line.partition('\t')
        if pmid.isdigit() and doi.strip():
            table[pmid] = doi.strip().lower()
    return table


def build_reference_index(xml_root, aopxml, entities, pubmed_doi=None):
    """Collect the publications cited by the AOPs, KEs and KERs in ``entities``.

    Records that are not in ``entities`` (filtered out earlier) are skipped.
    ``pubmed_doi`` maps PubMed ID to DOI and wins over the pairs AOP-Wiki states.
    """
    pubmed_doi = load_pubmed_doi_table() if pubmed_doi is None else pubmed_doi
    stats = Counter()
    entries = []                        # (record, dois, pmids, text)
    stated = defaultdict(Counter)       # pmid -> Counter of DOIs in the same entry
    for tag, attribute in RECORD_TAGS:
        records = getattr(entities, attribute)
        for elem in xml_root.findall(aopxml + tag):
            record = records.get(elem.get('id'))
            section = elem.find(aopxml + 'references')
            if record is None or section is None or not (section.text or '').strip():
                continue
            stats['sections'] += 1
            for text, links in split_entries(section.text):
                dois, pmids, rejected = extract_identifiers(text, links)
                stats['rejected'] += len(rejected)
                for candidate, why in rejected:
                    logger.debug("Reference identifier dropped (%s) in %s: %s",
                                 why, record['dc:identifier'], candidate)
                if len(dois) == 1 and len(pmids) == 1:
                    stated[pmids[0]][dois[0]] += 1
                if dois or pmids:
                    entries.append((record['dc:identifier'], dois, pmids, text))

    def doi_of(pmid):
        if pmid in pubmed_doi:
            return pubmed_doi[pmid]
        ranked = stated[pmid].most_common(2) if pmid in stated else []
        if not ranked or (len(ranked) == 2 and ranked[0][1] == ranked[1][1]):
            return None                 # nothing stated, or two DOIs equally often
        return ranked[0][0]

    publications, citing, citations = {}, defaultdict(dict), defaultdict(Counter)
    for record, dois, pmids, text in entries:
        keys = dict.fromkeys(dois)
        for doi in dois:
            publications.setdefault(doi, Publication(doi=doi))
        for pmid in pmids:
            doi = doi_of(pmid)
            key = doi or 'pmid:' + pmid
            publication = publications.setdefault(key, Publication(doi=doi or ''))
            if pmid not in publication.pmids:
                publication.pmids.append(pmid)
            keys[key] = None
        citing[record].update(keys)
        citation = citation_text(text) if len(keys) == 1 else ''
        if citation:
            citations[next(iter(keys))][citation] += 1
    for key, texts in citations.items():
        # Records cite one paper in different words; take the most common wording,
        # then the longest, then the first in the alphabet, so builds are stable.
        publications[key].citation = min(texts, key=lambda t: (-texts[t], -len(t), t))
    for publication in publications.values():
        publication.pmids.sort(key=int)

    stats.update(
        publications=len(publications),
        with_doi=sum(bool(p.doi) for p in publications.values()),
        with_pmid=sum(bool(p.pmids) for p in publications.values()),
        with_both=sum(bool(p.doi and p.pmids) for p in publications.values()),
        citing_records=len(citing),
        links=sum(map(len, citing.values())),
    )
    logger.info("References: %s", ', '.join(f'{k} {v}' for k, v in sorted(stats.items())))
    return ReferenceIndex(publications, {r: list(k) for r, k in citing.items()}, dict(stats))
