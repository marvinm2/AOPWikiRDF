"""AOP-Wiki XML parser module.

Extracted from AOP-Wiki_XML_to_RDF_conversion.py (lines 347-1201).
Parses AOP-Wiki XML into typed entity dictionaries.

No module-level side effects. No logging.basicConfig(). No network calls at import.
"""

import html
import logging
import os
import re
import stat
import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional
from xml.etree.ElementTree import parse

from aopwiki_rdf.config import PipelineConfig
from aopwiki_rdf.utils import clean_html_tags, validate_entity_counts, validate_required_fields, validate_xml_structure

logger = logging.getLogger(__name__)

# --- Constants ---
AOPXML_NS = '{http://www.aopkb.org/aop-xml}'
HTML_TAG_PATTERN = re.compile(r'<[^>]+>')


def _get_ke_id(element):
    """Resolve key event ID from element regardless of XML schema version.

    Pre-2022-07-01 XML uses the 'id' attribute for key-event elements inside
    AOP sections. Post-2022-07-01 uses 'key-event-id'. Standalone key-event
    elements always use 'id' across all versions.
    """
    ke_id = element.get('key-event-id')
    if ke_id is None:
        ke_id = element.get('id')
    return ke_id


@dataclass
class ParsedEntities:
    """Container for all entity dictionaries extracted from AOP-Wiki XML."""
    refs: Dict[str, Dict[str, str]]
    aopdict: Dict[str, dict]
    kedict: Dict[str, dict]
    kerdict: Dict[str, dict]
    stressordict: Dict[str, dict]
    chemicaldict: Dict[str, dict]
    taxdict: Dict[str, dict]
    celldict: Dict[str, dict]
    organdict: Dict[str, dict]
    bpdict: Dict[str, dict]
    bodict: Dict[str, dict]
    badict: Dict[str, dict]
    prodict: Dict[str, list]


# --- Main parser function ---

_HREF_PATTERN = re.compile(r'<a\b[^>]*?\bhref="([^"]+)"[^>]*>(.*?)</a>', re.IGNORECASE | re.DOTALL)


def _plain_text(text, keep_links=False):
    """Text of an HTML field without its tags, or None when nothing is left.

    ``keep_links`` writes a link target after its anchor text when the text does
    not already show it: many DOIs and PubMed links in AOP-Wiki reference lists
    exist only in the ``href``. In-page anchors (``#...``) are left out.
    """
    if text is None:
        return None
    if keep_links:
        def with_target(match):
            target, anchor = match.group(1), match.group(2)
            shown = html.unescape(HTML_TAG_PATTERN.sub('', anchor))
            if '://' not in target or html.unescape(target) in shown:
                return anchor
            return f'{anchor} ({target})'
        text = _HREF_PATTERN.sub(with_target, text)
    return HTML_TAG_PATTERN.sub('', text).strip() or None


# XML fields read for --aopo-terms only: record -> (XML path, key). The keys start
# with an underscore because nothing else in the writer may pick them up; the
# values are plain text and are escaped when written.
_AOPO_TEXT_FIELDS = {
    'aop': (('references', '_references'), ('development-strategy', '_development_strategy'),
            ('point-of-contact', '_point_of_contact'), ('oecd-project', '_oecd_project'), ('handbook-version', '_handbook_version'),
            ('overall-assessment/known-modulating-factors', '_known_modulating_factors')),
    'key-event': (('references', '_references'), ('creation-timestamp', '_created'),
                  ('last-modification-timestamp', '_modified')),
    'key-event-relationship': (('references', '_references'), ('source', '_source'),
                               ('weight-of-evidence/value', '_weight_of_evidence_value')),
    'stressor': (('exposure-characterization', '_exposure_characterization'),),
}


def _add_aopo_text_fields(root, aopxml, records):
    """Add the fields of ``_AOPO_TEXT_FIELDS`` to the parsed records."""
    for tag, fields in _AOPO_TEXT_FIELDS.items():
        for elem in root.findall(aopxml + tag):
            record = records[tag].get(elem.get('id'))
            if record is None:
                continue
            for path, key in fields:
                found = elem.find('/'.join(aopxml + step for step in path.split('/')))
                value = _plain_text(found.text, keep_links=key == '_references') if found is not None else None
                if value:
                    record[key] = value
            if tag == 'aop':
                coaches = [_plain_text(c.text) for c in elem.iter(aopxml + 'coach')]
                if any(coaches):
                    record['_coaches'] = list(dict.fromkeys(filter(None, coaches)))
            if tag == 'stressor':
                terms = [(c.get('user-term') or '').strip() for c in elem.iter(aopxml + 'chemical-initiator')]
                if any(terms):
                    record['_user_terms'] = list(dict.fromkeys(filter(None, terms)))


def parse_aopwiki_xml(xml_path: str, config: PipelineConfig = None) -> ParsedEntities:
    """Parse AOP-Wiki XML file and return all entity dictionaries.

    Args:
        xml_path: Path to the AOP-Wiki XML file.
        config: Optional PipelineConfig for network-dependent operations
                (BridgeDb chemical mapping, promapping.txt download).
                If None, chemical BridgeDb mapping and protein mapping are skipped.

    Returns:
        ParsedEntities dataclass with all 13 entity dictionaries.
    """
    aopxml = AOPXML_NS

    # Resolve config values
    if config is not None:
        bridgedb_url = config.bridgedb_url
        request_timeout = config.request_timeout
        max_retries = config.max_retries
        promapping_url = config.promapping_url
        filepath = str(config.data_dir) + '/'
    else:
        bridgedb_url = None
        request_timeout = 30
        max_retries = 3
        promapping_url = None
        filepath = None

    # Parse XML
    tree = parse(xml_path)
    root = tree.getroot()

    # Validate XML structure
    try:
        validate_xml_structure(root, aopxml)
    except ValueError as e:
        logger.error(f"XML structure validation failed: {e}")
        raise

    # ---------------------------------------------------------------
    # Reference extraction (monolith lines 354-365)
    # ---------------------------------------------------------------
    refs = {'AOP': {}, 'KE': {}, 'KER': {}, 'Stressor': {}}
    for ref in root.find(aopxml + 'vendor-specific').findall(aopxml + 'aop-reference'):
        refs['AOP'][ref.get('id')] = ref.get('aop-wiki-id')
    for ref in root.find(aopxml + 'vendor-specific').findall(aopxml + 'key-event-reference'):
        refs['KE'][ref.get('id')] = ref.get('aop-wiki-id')
    for ref in root.find(aopxml + 'vendor-specific').findall(aopxml + 'key-event-relationship-reference'):
        refs['KER'][ref.get('id')] = ref.get('aop-wiki-id')
    for ref in root.find(aopxml + 'vendor-specific').findall(aopxml + 'stressor-reference'):
        refs['Stressor'][ref.get('id')] = ref.get('aop-wiki-id')
    for item in refs:
        logger.info(f'Found {len(refs[item])} identifiers for entity type: {item}')

    # Validate entity counts
    try:
        validate_entity_counts(refs)
    except Exception as e:
        logger.error(f"Entity count validation failed: {e}")

    # ---------------------------------------------------------------
    # AOP extraction (monolith lines 374-464)
    # ---------------------------------------------------------------
    aopdict = {}
    kedict = {}
    for AOP in root.findall(aopxml + 'aop'):
        aopdict[AOP.get('id')] = {}
        aopdict[AOP.get('id')]['dc:identifier'] = 'aop:' + refs['AOP'][AOP.get('id')]
        aopdict[AOP.get('id')]['rdfs:label'] = '"AOP ' + refs['AOP'][AOP.get('id')] + '"'
        aopdict[AOP.get('id')]['foaf:page'] = '<https://aopwiki.org/aops/' + refs['AOP'][AOP.get('id')] + '>'
        title_elem = AOP.find(aopxml + 'title')
        aopdict[AOP.get('id')]['dc:title'] = '"' + (title_elem.text if title_elem is not None and title_elem.text else '') + '"'
        short_name_elem = AOP.find(aopxml + 'short-name')
        aopdict[AOP.get('id')]['dcterms:alternative'] = short_name_elem.text if short_name_elem is not None else None
        aopdict[AOP.get('id')]['dc:description'] = []
        if AOP.find(aopxml + 'background') is not None:
            if AOP.find(aopxml + 'background').text is not None:
                aopdict[AOP.get('id')]['dc:description'].append('"""' + HTML_TAG_PATTERN.sub('', AOP.find(aopxml + 'background').text) + '"""')
        authors_elem = AOP.find(aopxml + 'authors')
        if authors_elem is not None and authors_elem.text is not None:
            aopdict[AOP.get('id')]['dc:creator'] = '"""' + HTML_TAG_PATTERN.sub('', authors_elem.text) + '"""'
        abstract_elem = AOP.find(aopxml + 'abstract')
        if abstract_elem is not None and abstract_elem.text is not None:
            aopdict[AOP.get('id')]['dcterms:abstract'] = '"""' + HTML_TAG_PATTERN.sub('', abstract_elem.text) + '"""'
        status_elem = AOP.find(aopxml + 'status')
        if status_elem is not None:
            wiki_status = status_elem.find(aopxml + 'wiki-status')
            if wiki_status is not None:
                aopdict[AOP.get('id')]['dcterms:accessRights'] = '"' + wiki_status.text + '"'
            oecd_status = status_elem.find(aopxml + 'oecd-status')
            if oecd_status is not None:
                aopdict[AOP.get('id')]['oecd-status'] = '"' + oecd_status.text + '"'
            saaop_status = status_elem.find(aopxml + 'saaop-status')
            if saaop_status is not None:
                aopdict[AOP.get('id')]['saaop-status'] = '"' + saaop_status.text + '"'
            wiki_license_el = status_elem.find(aopxml + 'wiki-license')
            if wiki_license_el is not None and wiki_license_el.text:
                aopdict[AOP.get('id')]['_wiki_license'] = wiki_license_el.text
        oecd_proj_elem = AOP.find(aopxml + 'oecd-project')
        aopdict[AOP.get('id')]['oecd-project'] = oecd_proj_elem.text if oecd_proj_elem is not None else None
        source_elem = AOP.find(aopxml + 'source')
        aopdict[AOP.get('id')]['dc:source'] = source_elem.text if source_elem is not None else None
        created_elem = AOP.find(aopxml + 'creation-timestamp')
        aopdict[AOP.get('id')]['dcterms:created'] = created_elem.text if created_elem is not None else None
        modified_elem = AOP.find(aopxml + 'last-modification-timestamp')
        aopdict[AOP.get('id')]['dcterms:modified'] = modified_elem.text if modified_elem is not None else None
        for appl in AOP.findall(aopxml + 'applicability'):
            for sex in appl.findall(aopxml + 'sex'):
                if 'pato:0000047' not in aopdict[AOP.get('id')]:
                    aopdict[AOP.get('id')]['pato:0000047'] = [[sex.find(aopxml + 'evidence').text, sex.find(aopxml + 'sex').text]]
                else:
                    aopdict[AOP.get('id')]['pato:0000047'].append([sex.find(aopxml + 'evidence').text, sex.find(aopxml + 'sex').text])
            for life in appl.findall(aopxml + 'life-stage'):
                if 'aopo:LifeStageContext' not in aopdict[AOP.get('id')]:
                    aopdict[AOP.get('id')]['aopo:LifeStageContext'] = [[life.find(aopxml + 'evidence').text, life.find(aopxml + 'life-stage').text]]
                else:
                    aopdict[AOP.get('id')]['aopo:LifeStageContext'].append([life.find(aopxml + 'evidence').text, life.find(aopxml + 'life-stage').text])
        aopdict[AOP.get('id')]['aopo:has_key_event'] = {}
        if AOP.find(aopxml + 'key-events') is not None:
            for KE in AOP.find(aopxml + 'key-events').findall(aopxml + 'key-event'):
                ke_id = _get_ke_id(KE)
                if ke_id is None or ke_id not in refs['KE']:
                    logger.warning(f"Skipping KE with unresolvable ID in AOP {AOP.get('id')}")
                    continue
                aopdict[AOP.get('id')]['aopo:has_key_event'][ke_id] = {}
                aopdict[AOP.get('id')]['aopo:has_key_event'][ke_id]['dc:identifier'] = 'aop.events:' + refs['KE'][ke_id]
        aopdict[AOP.get('id')]['aopo:has_key_event_relationship'] = {}
        if AOP.find(aopxml + 'key-event-relationships') is not None:
            for KER in AOP.find(aopxml + 'key-event-relationships').findall(aopxml + 'relationship'):
                aopdict[AOP.get('id')]['aopo:has_key_event_relationship'][KER.get('id')] = {}
                aopdict[AOP.get('id')]['aopo:has_key_event_relationship'][KER.get('id')]['dc:identifier'] = 'aop.relationships:' + refs['KER'][KER.get('id')]
                aopdict[AOP.get('id')]['aopo:has_key_event_relationship'][KER.get('id')]['adjacency'] = KER.find(aopxml + 'adjacency').text
                aopdict[AOP.get('id')]['aopo:has_key_event_relationship'][KER.get('id')]['quantitative-understanding-value'] = KER.find(aopxml + 'quantitative-understanding-value').text
                aopdict[AOP.get('id')]['aopo:has_key_event_relationship'][KER.get('id')]['aopo:has_evidence'] = KER.find(aopxml + 'evidence').text
        aopdict[AOP.get('id')]['aopo:has_molecular_initiating_event'] = {}
        for MIE in AOP.findall(aopxml + 'molecular-initiating-event'):
            mie_id = _get_ke_id(MIE)
            if mie_id is None or mie_id not in refs['KE']:
                logger.warning(f"Skipping MIE with unresolvable ID in AOP {AOP.get('id')}")
                continue
            aopdict[AOP.get('id')]['aopo:has_molecular_initiating_event'][mie_id] = {}
            aopdict[AOP.get('id')]['aopo:has_molecular_initiating_event'][mie_id]['dc:identifier'] = 'aop.events:' + refs['KE'][mie_id]
            aopdict[AOP.get('id')]['aopo:has_key_event'][mie_id] = {}
            aopdict[AOP.get('id')]['aopo:has_key_event'][mie_id]['dc:identifier'] = 'aop.events:' + refs['KE'][mie_id]
            esc_elem = MIE.find(aopxml + 'evidence-supporting-chemical-initiation')
            if esc_elem is not None and esc_elem.text is not None:
                kedict[mie_id] = {}
                aopdict[AOP.get('id')]['dc:description'].append('"""' + HTML_TAG_PATTERN.sub('', esc_elem.text) + '"""')
        aopdict[AOP.get('id')]['aopo:has_adverse_outcome'] = {}
        for AO in AOP.findall(aopxml + 'adverse-outcome'):
            ao_id = _get_ke_id(AO)
            if ao_id is None or ao_id not in refs['KE']:
                logger.warning(f"Skipping AO with unresolvable ID in AOP {AOP.get('id')}")
                continue
            aopdict[AOP.get('id')]['aopo:has_adverse_outcome'][ao_id] = {}
            aopdict[AOP.get('id')]['aopo:has_adverse_outcome'][ao_id]['dc:identifier'] = 'aop.events:' + refs['KE'][ao_id]
            aopdict[AOP.get('id')]['aopo:has_key_event'][ao_id] = {}
            aopdict[AOP.get('id')]['aopo:has_key_event'][ao_id]['dc:identifier'] = 'aop.events:' + refs['KE'][ao_id]
            examples_elem = AO.find(aopxml + 'examples')
            if examples_elem is not None and examples_elem.text is not None:
                kedict[ao_id] = {}
                aopdict[AOP.get('id')]['dc:description'].append('"""' + HTML_TAG_PATTERN.sub('', examples_elem.text) + '"""')
        aopdict[AOP.get('id')]['nci:C54571'] = {}
        if AOP.find(aopxml + 'aop-stressors') is not None:
            for stressor in AOP.find(aopxml + 'aop-stressors').findall(aopxml + 'aop-stressor'):
                aopdict[AOP.get('id')]['nci:C54571'][stressor.get('stressor-id')] = {}
                aopdict[AOP.get('id')]['nci:C54571'][stressor.get('stressor-id')]['dc:identifier'] = 'aop.stressor:' + refs['Stressor'][stressor.get('stressor-id')]
                aopdict[AOP.get('id')]['nci:C54571'][stressor.get('stressor-id')]['aopo:has_evidence'] = stressor.find(aopxml + 'evidence').text
        overall_assessment = AOP.find(aopxml + 'overall-assessment')
        if overall_assessment is not None:
            oa_desc = overall_assessment.find(aopxml + 'description')
            if oa_desc is not None and oa_desc.text is not None:
                aopdict[AOP.get('id')]['nci:C25217'] = '"""' + HTML_TAG_PATTERN.sub('', oa_desc.text) + '"""'
            oa_ke_ess = overall_assessment.find(aopxml + 'key-event-essentiality-summary')
            if oa_ke_ess is not None and oa_ke_ess.text is not None:
                aopdict[AOP.get('id')]['nci:C48192'] = '"""' + HTML_TAG_PATTERN.sub('', oa_ke_ess.text) + '"""'
            oa_appl = overall_assessment.find(aopxml + 'applicability')
            if oa_appl is not None and oa_appl.text is not None:
                aopdict[AOP.get('id')]['aopo:AopContext'] = '"""' + HTML_TAG_PATTERN.sub('', oa_appl.text) + '"""'
            oa_woe = overall_assessment.find(aopxml + 'weight-of-evidence-summary')
            if oa_woe is not None and oa_woe.text is not None:
                aopdict[AOP.get('id')]['aopo:has_evidence'] = '"""' + HTML_TAG_PATTERN.sub('', oa_woe.text) + '"""'
            oa_quant = overall_assessment.find(aopxml + 'quantitative-considerations')
            if oa_quant is not None and oa_quant.text is not None:
                aopdict[AOP.get('id')]['edam:operation_3799'] = '"""' + HTML_TAG_PATTERN.sub('', oa_quant.text) + '"""'
        pot_appl_elem = AOP.find(aopxml + 'potential-applications')
        if pot_appl_elem is not None and pot_appl_elem.text is not None:
            aopdict[AOP.get('id')]['nci:C25725'] = '"""' + HTML_TAG_PATTERN.sub('', pot_appl_elem.text) + '"""'
    logger.info(f'Completed AOP parsing: {len(aopdict)} Adverse Outcome Pathways processed')

    # Validate AOP required fields
    try:
        validate_required_fields(aopdict, 'AOP', ['dc:identifier', 'dc:title'])
    except Exception as e:
        logger.error(f"AOP required fields validation failed: {e}")

    # ---------------------------------------------------------------
    # Chemical extraction (monolith lines 474-823)
    # ---------------------------------------------------------------
    chedict = {}
    listofchebi = []
    listofchemspider = []
    listofwikidata = []
    listofchembl = []
    listofdrugbank = []
    listofpubchem = []
    listoflipidmaps = []
    listofhmdb = []
    listofkegg = []
    listofcas = []
    listofinchikey = []
    listofcomptox = []

    # First pass: collect all chemical information and CAS numbers for batch processing
    chemicals_to_map = []
    cas_to_chemical_id = {}

    for che in root.findall(aopxml + 'chemical'):
        chedict[che.get('id')] = {}
        if che.find(aopxml + 'casrn') is not None:
            if 'NOCAS' not in che.find(aopxml + 'casrn').text:
                cas_number = che.find(aopxml + 'casrn').text
                chedict[che.get('id')]['dc:identifier'] = 'cas:' + cas_number
                listofcas.append('cas:' + cas_number)
                chedict[che.get('id')]['cheminf:000446'] = '"' + cas_number + '"'

                # Collect for batch processing
                chemicals_to_map.append((che.get('id'), cas_number))
                if cas_number not in cas_to_chemical_id:
                    cas_to_chemical_id[cas_number] = []
                cas_to_chemical_id[cas_number].append(che.get('id'))
            else:
                chedict[che.get('id')]['dc:identifier'] = '"' + che.find(aopxml + 'casrn').text + '"'

    # Batch BridgeDb chemical mapping (only when config is provided)
    if chemicals_to_map and bridgedb_url is not None:
        from aopwiki_rdf.mapping.chemical_mapper import map_chemicals
        chem_result = map_chemicals(chedict, root, aopxml,
                                    bridgedb_url=bridgedb_url, timeout=request_timeout)
        chedict = chem_result['chedict']
        listofchebi = chem_result['listofchebi']
        listofchemspider = chem_result['listofchemspider']
        listofwikidata = chem_result['listofwikidata']
        listofchembl = chem_result['listofchembl']
        listofpubchem = chem_result['listofpubchem']
        listofdrugbank = chem_result['listofdrugbank']
        listofkegg = chem_result['listofkegg']
        listoflipidmaps = chem_result['listoflipidmaps']
        listofhmdb = chem_result['listofhmdb']

    # Continue with other chemical properties (InChI keys, names, etc.)
    for che in root.findall(aopxml + 'chemical'):
        if che.find(aopxml + 'jchem-inchi-key') is not None:
            chedict[che.get('id')]['cheminf:000059'] = 'inchikey:' + str(che.find(aopxml + 'jchem-inchi-key').text)
            listofinchikey.append('inchikey:' + str(che.find(aopxml + 'jchem-inchi-key').text))
        if che.find(aopxml + 'preferred-name') is not None:
            chedict[che.get('id')]['dc:title'] = '"' + che.find(aopxml + 'preferred-name').text + '"'
        if che.find(aopxml + 'dsstox-id') is not None:
            chedict[che.get('id')]['cheminf:000568'] = 'comptox:' + che.find(aopxml + 'dsstox-id').text
            listofcomptox.append('comptox:' + che.find(aopxml + 'dsstox-id').text)
        if che.find(aopxml + 'synonyms') is not None:
            chedict[che.get('id')]['dcterms:alternative'] = []
            for synonym in che.find(aopxml + 'synonyms').findall(aopxml + 'synonym'):
                chedict[che.get('id')]['dcterms:alternative'].append(synonym.text[:-1])
    logger.info(f'Completed chemical parsing: {len(chedict)} chemicals processed')

    # ---------------------------------------------------------------
    # Stressor extraction (monolith lines 826-847)
    # ---------------------------------------------------------------
    strdict = {}
    for stressor in root.findall(aopxml + 'stressor'):
        strdict[stressor.get('id')] = {}
        strdict[stressor.get('id')]['dc:identifier'] = 'aop.stressor:' + refs['Stressor'][stressor.get('id')]
        strdict[stressor.get('id')]['rdfs:label'] = '"Stressor ' + refs['Stressor'][stressor.get('id')] + '"'
        strdict[stressor.get('id')]['foaf:page'] = '<https://aopwiki.org/stressors/' + refs['Stressor'][stressor.get('id')] + '>'
        strdict[stressor.get('id')]['dc:title'] = '"' + stressor.find(aopxml + 'name').text + '"'
        if stressor.find(aopxml + 'description').text is not None:
            strdict[stressor.get('id')]['dc:description'] = '"""' + HTML_TAG_PATTERN.sub('', stressor.find(aopxml + 'description').text) + '"""'
        strdict[stressor.get('id')]['dcterms:created'] = stressor.find(aopxml + 'creation-timestamp').text
        strdict[stressor.get('id')]['dcterms:modified'] = stressor.find(aopxml + 'last-modification-timestamp').text
        strdict[stressor.get('id')]['aopo:has_chemical_entity'] = []
        strdict[stressor.get('id')]['linktochemical'] = []
        if stressor.find(aopxml + 'chemicals') is not None:
            for chemical in stressor.find(aopxml + 'chemicals').findall(aopxml + 'chemical-initiator'):
                strdict[stressor.get('id')]['aopo:has_chemical_entity'].append('"' + chemical.get('user-term') + '"')
                strdict[stressor.get('id')]['linktochemical'].append(chemical.get('chemical-id'))
    logger.info(f'Completed stressor parsing: {len(strdict)} stressors processed')

    # ---------------------------------------------------------------
    # Taxonomy extraction (monolith lines 850-865)
    # ---------------------------------------------------------------
    taxdict = {}
    for tax in root.findall(aopxml + 'taxonomy'):
        taxdict[tax.get('id')] = {}
        taxdict[tax.get('id')]['dc:source'] = tax.find(aopxml + 'source').text
        taxdict[tax.get('id')]['dc:title'] = tax.find(aopxml + 'name').text
        if taxdict[tax.get('id')]['dc:source'] == 'NCBI':
            taxdict[tax.get('id')]['dc:identifier'] = 'ncbitaxon:' + tax.find(aopxml + 'source-id').text
        elif taxdict[tax.get('id')]['dc:source'] is not None:
            taxdict[tax.get('id')]['dc:identifier'] = '"' + tax.find(aopxml + 'source-id').text + '"'
        else:
            taxdict[tax.get('id')]['dc:identifier'] = '"' + tax.find(aopxml + 'source-id').text + '"'
    logger.info(f'Taxonomy parsing completed: {len(taxdict)} taxonomies processed')

    # ---------------------------------------------------------------
    # AOP Taxonomy second pass (monolith lines 868-880)
    # ---------------------------------------------------------------
    for AOP in root.findall(aopxml + 'aop'):
        for appl in AOP.findall(aopxml + 'applicability'):
            for tax in appl.findall(aopxml + 'taxonomy'):
                if 'ncbitaxon:131567' not in aopdict[AOP.get('id')]:
                    if 'dc:identifier' in taxdict[tax.get('taxonomy-id')]:
                        aopdict[AOP.get('id')]['ncbitaxon:131567'] = [[tax.get('taxonomy-id'), tax.find(aopxml + 'evidence').text, taxdict[tax.get('taxonomy-id')]['dc:identifier'], taxdict[tax.get('taxonomy-id')]['dc:source'], taxdict[tax.get('taxonomy-id')]['dc:title']]]
                else:
                    if 'dc:identifier' in taxdict[tax.get('taxonomy-id')]:
                        aopdict[AOP.get('id')]['ncbitaxon:131567'].append([tax.get('taxonomy-id'), tax.find(aopxml + 'evidence').text, taxdict[tax.get('taxonomy-id')]['dc:identifier'], taxdict[tax.get('taxonomy-id')]['dc:source'], taxdict[tax.get('taxonomy-id')]['dc:title']])
    logger.info(f'AOP taxonomy second pass completed')

    # ---------------------------------------------------------------
    # KE components: biological actions (monolith lines 883-897)
    # ---------------------------------------------------------------
    bioactdict = {None: {}}
    bioactdict[None]['dc:identifier'] = None
    bioactdict[None]['dc:source'] = None
    bioactdict[None]['dc:title'] = None
    for bioact in root.findall(aopxml + 'biological-action'):
        bioactdict[bioact.get('id')] = {}
        bioactdict[bioact.get('id')]['dc:source'] = '"' + bioact.find(aopxml + 'source').text + '"'
        bioactdict[bioact.get('id')]['dc:title'] = '"' + bioact.find(aopxml + 'name').text + '"'
        bioactdict[bioact.get('id')]['dc:identifier'] = '"' + bioact.find(aopxml + 'name').text + '"'
    logger.info(f'Biological Activity parsing completed: {len(bioactdict)} annotations processed')

    # ---------------------------------------------------------------
    # KE components: biological processes (monolith lines 902-949)
    # ---------------------------------------------------------------
    bioprodict = {
        None: {
            'dc:identifier': None,
            'dc:source': None,
            'dc:title': None
        }
    }

    source_prefix_map_bp = {
        '"GO"': ('go:', 3),
        '"MI"': ('mi:', 0),
        '"MP"': ('mp:', 3),
        '"MESH"': ('mesh:', 0),
        '"HP"': ('hp:', 3),
        '"PCO"': ('pco:', 4),
        '"NBO"': ('nbo:', 4),
        '"VT"': ('vt:', 3),
        '"RBO"': ('rbo:', 4),
        '"NCI"': ('nci:', 4),
        '"IDO"': ('ido:', 4),
    }

    for biopro in root.findall(aopxml + 'biological-process'):
        biopro_id = biopro.get('id')
        bioprodict[biopro_id] = {}

        source = f'"{biopro.find(aopxml + "source").text}"'
        name = f'"{biopro.find(aopxml + "name").text}"'
        source_id = biopro.find(aopxml + 'source-id').text.strip()

        bioprodict[biopro_id]['dc:source'] = source
        bioprodict[biopro_id]['dc:title'] = name

        if source in source_prefix_map_bp:
            prefix, offset = source_prefix_map_bp[source]
            identifier = prefix + source_id[offset:]
            bioprodict[biopro_id]['dc:identifier'] = identifier
        else:
            bioprodict[biopro_id]['dc:identifier'] = source_id

    logger.info(f'Biological Process parsing completed: {len(bioprodict)} annotations processed')

    # ---------------------------------------------------------------
    # KE components: biological objects (monolith lines 954-1005)
    # ---------------------------------------------------------------
    bioobjdict = {
        None: {
            'dc:identifier': None,
            'dc:source': None,
            'dc:title': None
        }
    }
    objectstoskip = []
    prolist = []

    source_prefix_map_bo = {
        '"PR"': ('pr:', 3),
        '"CL"': ('cl:', 3),
        '"MESH"': ('mesh:', 0),
        '"GO"': ('go:', 3),
        '"UBERON"': ('uberon:', 7),
        '"CHEBI"': ('chebio:', 6),
        '"MP"': ('mp:', 3),
        '"FMA"': ('fma:', 4),
        '"PCO"': ('pco:', 4),
        '"MGI"': ('mgi:', 4),
    }

    for bioobj in root.findall(aopxml + 'biological-object'):
        bioobj_id = bioobj.get('id')
        bioobjdict[bioobj_id] = {}

        source = f'"{bioobj.find(aopxml + "source").text}"'
        name = f'"{bioobj.find(aopxml + "name").text}"'
        source_id = bioobj.find(aopxml + 'source-id').text.strip()

        bioobjdict[bioobj_id]['dc:source'] = source
        bioobjdict[bioobj_id]['dc:title'] = name

        if source in source_prefix_map_bo:
            prefix, offset = source_prefix_map_bo[source]
            identifier = prefix + source_id[offset:]
            bioobjdict[bioobj_id]['dc:identifier'] = identifier

            if source == '"PR"':
                prolist.append(identifier)
        else:
            bioobjdict[bioobj_id]['dc:identifier'] = f'"{source_id}"'

    logger.info(f'Biological Object parsing completed: {len(bioobjdict)} annotations processed')

    # ---------------------------------------------------------------
    # Protein ontology mapping (monolith lines 1008-1063)
    # ---------------------------------------------------------------
    prodict = {}
    hgnclist = []
    uniprotlist = []
    ncbigenelist = []

    if prolist and promapping_url is not None and filepath is not None:
        pro = "promapping.txt"
        try:
            from aopwiki_rdf.mapping.protein_ontology import fetch_to_file
            logger.info("Downloading protein mapping file")
            fetch_to_file(promapping_url, filepath + pro)
            logger.info(f"Successfully downloaded {pro}")
        except Exception as e:
            logger.error(f"Failed to download protein mapping file: {e}")
            # Don't raise -- continue without protein mapping
            prolist = []

        if prolist:
            try:
                fileStatsObj = os.stat(filepath + pro)
                PromodificationTime = time.ctime(fileStatsObj[stat.ST_MTIME])
                logger.info(f"Protein mapping file last modified: {PromodificationTime}")
            except OSError as e:
                logger.error(f"Could not get file stats for {pro}: {e}")

            try:
                f = open(filepath + pro, "r", encoding='utf-8')
            except IOError as e:
                logger.error(f"Failed to open promapping file {filepath + pro}: {e}")
                f = None

            if f is not None:
                for line in f:
                    a = line.split('\t')
                    key = 'pr:' + a[0][3:]
                    if key in prolist:
                        if key not in prodict:
                            prodict[key] = []
                        if 'HGNC:' in a[1]:
                            prodict[key].append('hgnc:' + a[1][5:])
                            hgnclist.append('hgnc:' + a[1][5:])
                        if 'NCBIGene:' in a[1]:
                            prodict[key].append('ncbigene:' + a[1][9:])
                            ncbigenelist.append('ncbigene:' + a[1][9:])
                        if 'UniProtKB:' in a[1]:
                            prodict[key].append('uniprot:' + a[1].split(',')[0][10:])
                            uniprotlist.append('uniprot:' + a[1].split(',')[0][10:])
                        if prodict[key] == []:
                            del prodict[key]
                f.close()
            logger.info(f'Protein mapping completed: added {len(hgnclist) + len(ncbigenelist) + len(uniprotlist)} identifiers for {len(prodict)} Protein Ontology terms')

    # ---------------------------------------------------------------
    # Key Event extraction (monolith lines 1067-1152)
    # ---------------------------------------------------------------
    celldict = {}
    organdict = {}
    listofkedescriptions = []
    for ke in root.findall(aopxml + 'key-event'):
        if ke.get('id') not in kedict:
            kedict[ke.get('id')] = {}
        kedict[ke.get('id')]['dc:identifier'] = 'aop.events:' + refs['KE'][ke.get('id')]
        kedict[ke.get('id')]['rdfs:label'] = '"KE ' + refs['KE'][ke.get('id')] + '"'
        kedict[ke.get('id')]['foaf:page'] = '<https://aopwiki.org/events/' + refs['KE'][ke.get('id')] + '>'
        kedict[ke.get('id')]['dc:title'] = '"' + ke.find(aopxml + 'title').text + '"'
        kedict[ke.get('id')]['dcterms:alternative'] = ke.find(aopxml + 'short-name').text
        kedict[ke.get('id')]['nci:C25664'] = '"""' + ke.find(aopxml + 'biological-organization-level').text + '"""'
        if ke.find(aopxml + 'description').text is not None:
            kedict[ke.get('id')]['dc:description'] = '"""' + HTML_TAG_PATTERN.sub('', ke.find(aopxml + 'description').text) + '"""'
        if ke.find(aopxml + 'measurement-methodology').text is not None:
            kedict[ke.get('id')]['mmo:0000000'] = '"""' + HTML_TAG_PATTERN.sub('', ke.find(aopxml + 'measurement-methodology').text) + '"""'
        # Coverage gap-fix (Plan 09-03, XML-02): KE-level taxonomic-applicability
        # evidence free text (also present at KER level above). Additive, guarded.
        ke_esta = ke.find(aopxml + 'evidence-supporting-taxonomic-applicability')
        if ke_esta is not None and ke_esta.text is not None:
            kedict[ke.get('id')]['nci:C17469'] = '"""' + HTML_TAG_PATTERN.sub('', ke_esta.text) + '"""'
        kedict[ke.get('id')]['biological-organization-level'] = ke.find(aopxml + 'biological-organization-level').text
        kedict[ke.get('id')]['dc:source'] = ke.find(aopxml + 'source').text
        for appl in ke.findall(aopxml + 'applicability'):
            for sex in appl.findall(aopxml + 'sex'):
                if 'pato:0000047' not in kedict[ke.get('id')]:
                    kedict[ke.get('id')]['pato:0000047'] = [[sex.find(aopxml + 'evidence').text, sex.find(aopxml + 'sex').text]]
                else:
                    kedict[ke.get('id')]['pato:0000047'].append([sex.find(aopxml + 'evidence').text, sex.find(aopxml + 'sex').text])
            for life in appl.findall(aopxml + 'life-stage'):
                if 'aopo:LifeStageContext' not in kedict[ke.get('id')]:
                    kedict[ke.get('id')]['aopo:LifeStageContext'] = [[life.find(aopxml + 'evidence').text, life.find(aopxml + 'life-stage').text]]
                else:
                    kedict[ke.get('id')]['aopo:LifeStageContext'].append([life.find(aopxml + 'evidence').text, life.find(aopxml + 'life-stage').text])
            for tax in appl.findall(aopxml + 'taxonomy'):
                if 'ncbitaxon:131567' not in kedict[ke.get('id')]:
                    if 'dc:identifier' in taxdict[tax.get('taxonomy-id')]:
                        kedict[ke.get('id')]['ncbitaxon:131567'] = [[tax.get('taxonomy-id'), tax.find(aopxml + 'evidence').text, taxdict[tax.get('taxonomy-id')]['dc:identifier'], taxdict[tax.get('taxonomy-id')]['dc:source'], taxdict[tax.get('taxonomy-id')]['dc:title']]]
                else:
                    if 'dc:identifier' in taxdict[tax.get('taxonomy-id')]:
                        kedict[ke.get('id')]['ncbitaxon:131567'].append([tax.get('taxonomy-id'), tax.find(aopxml + 'evidence').text, taxdict[tax.get('taxonomy-id')]['dc:identifier'], taxdict[tax.get('taxonomy-id')]['dc:source'], taxdict[tax.get('taxonomy-id')]['dc:title']])
        kedict[ke.get('id')]['biological-events'] = []
        kedict[ke.get('id')]['biological-event'] = {}
        kedict[ke.get('id')]['biological-event']['go:0008150'] = []
        kedict[ke.get('id')]['biological-event']['pato:0001241'] = []
        kedict[ke.get('id')]['biological-event']['pato:0000001'] = []
        bioevents = ke.find(aopxml + 'biological-events')
        if bioevents is not None:
            for event in bioevents.findall(aopxml + 'biological-event'):
                event_entry = {}
                if event.get('process-id') is not None:
                    event_entry['process'] = bioprodict[event.get('process-id')]['dc:identifier']
                    kedict[ke.get('id')]['biological-event']['go:0008150'].append(bioprodict[event.get('process-id')]['dc:identifier'])
                if event.get('object-id') is not None:
                    event_entry['object'] = bioobjdict[event.get('object-id')]['dc:identifier']
                    kedict[ke.get('id')]['biological-event']['pato:0001241'].append(bioobjdict[event.get('object-id')]['dc:identifier'])
                if event.get('action-id') is not None:
                    event_entry['action'] = bioactdict[event.get('action-id')]['dc:identifier']
                    kedict[ke.get('id')]['biological-event']['pato:0000001'].append(bioactdict[event.get('action-id')]['dc:identifier'])
                kedict[ke.get('id')]['biological-events'].append(event_entry)
        if ke.find(aopxml + 'cell-term') is not None:
            kedict[ke.get('id')]['aopo:CellTypeContext'] = {}
            kedict[ke.get('id')]['aopo:CellTypeContext']['dc:source'] = '"' + ke.find(aopxml + 'cell-term').find(aopxml + 'source').text + '"'
            kedict[ke.get('id')]['aopo:CellTypeContext']['dc:title'] = '"' + ke.find(aopxml + 'cell-term').find(aopxml + 'name').text + '"'
            if kedict[ke.get('id')]['aopo:CellTypeContext']['dc:source'] == '"CL"':
                kedict[ke.get('id')]['aopo:CellTypeContext']['dc:identifier'] = ['cl:' + ke.find(aopxml + 'cell-term').find(aopxml + 'source-id').text[3:], ke.find(aopxml + 'cell-term').find(aopxml + 'source-id').text]
            elif kedict[ke.get('id')]['aopo:CellTypeContext']['dc:source'] == '"UBERON"':
                kedict[ke.get('id')]['aopo:CellTypeContext']['dc:identifier'] = ['uberon:' + ke.find(aopxml + 'cell-term').find(aopxml + 'source-id').text[7:], ke.find(aopxml + 'cell-term').find(aopxml + 'source-id').text]
            else:
                kedict[ke.get('id')]['aopo:CellTypeContext']['dc:identifier'] = ['"' + ke.find(aopxml + 'cell-term').find(aopxml + 'source-id').text + '"', 'placeholder']
            # Also store in celldict for standalone access
            celldict[ke.get('id')] = kedict[ke.get('id')]['aopo:CellTypeContext']
        if ke.find(aopxml + 'organ-term') is not None:
            kedict[ke.get('id')]['aopo:OrganContext'] = {}
            kedict[ke.get('id')]['aopo:OrganContext']['dc:source'] = '"' + ke.find(aopxml + 'organ-term').find(aopxml + 'source').text + '"'
            kedict[ke.get('id')]['aopo:OrganContext']['dc:title'] = '"' + ke.find(aopxml + 'organ-term').find(aopxml + 'name').text + '"'
            if kedict[ke.get('id')]['aopo:OrganContext']['dc:source'] == '"UBERON"':
                kedict[ke.get('id')]['aopo:OrganContext']['dc:identifier'] = ['uberon:' + ke.find(aopxml + 'organ-term').find(aopxml + 'source-id').text[7:], ke.find(aopxml + 'organ-term').find(aopxml + 'source-id').text]
            else:
                kedict[ke.get('id')]['aopo:OrganContext']['dc:identifier'] = [
                    '"' + ke.find(aopxml + 'organ-term').find(aopxml + 'source-id').text + '"', 'placeholder']
            # Also store in organdict for standalone access
            organdict[ke.get('id')] = kedict[ke.get('id')]['aopo:OrganContext']
        if ke.find(aopxml + 'key-event-stressors') is not None:
            kedict[ke.get('id')]['nci:C54571'] = {}
            for stressor in ke.find(aopxml + 'key-event-stressors').findall(aopxml + 'key-event-stressor'):
                kedict[ke.get('id')]['nci:C54571'][stressor.get('stressor-id')] = {}
                kedict[ke.get('id')]['nci:C54571'][stressor.get('stressor-id')]['dc:identifier'] = strdict[stressor.get('stressor-id')]['dc:identifier']
                kedict[ke.get('id')]['nci:C54571'][stressor.get('stressor-id')]['aopo:has_evidence'] = stressor.find(aopxml + 'evidence').text
    logger.info(f'Key Events parsing completed: {len(kedict)} events processed')

    # ---------------------------------------------------------------
    # KER extraction (monolith lines 1155-1201)
    # ---------------------------------------------------------------
    kerdict = {}
    for ker in root.findall(aopxml + 'key-event-relationship'):
        kerdict[ker.get('id')] = {}
        kerdict[ker.get('id')]['dc:identifier'] = 'aop.relationships:' + refs['KER'][ker.get('id')]
        kerdict[ker.get('id')]['rdfs:label'] = '"KER ' + refs['KER'][ker.get('id')] + '"'
        kerdict[ker.get('id')]['foaf:page'] = '<https://aopwiki.org/relationships/' + refs['KER'][ker.get('id')] + '>'
        kerdict[ker.get('id')]['dc:source'] = ker.find(aopxml + 'source').text
        kerdict[ker.get('id')]['dcterms:created'] = ker.find(aopxml + 'creation-timestamp').text
        kerdict[ker.get('id')]['dcterms:modified'] = ker.find(aopxml + 'last-modification-timestamp').text
        if ker.find(aopxml + 'description').text is not None:
            kerdict[ker.get('id')]['dc:description'] = '"""' + HTML_TAG_PATTERN.sub('', ker.find(aopxml + 'description').text) + '"""'
        for weight in ker.findall(aopxml + 'weight-of-evidence'):
            if weight.find(aopxml + 'biological-plausibility').text is not None:
                kerdict[ker.get('id')]['nci:C80263'] = '"""' + HTML_TAG_PATTERN.sub('', weight.find(aopxml + 'biological-plausibility').text) + '"""'
            if weight.find(aopxml + 'emperical-support-linkage').text is not None:
                kerdict[ker.get('id')]['edam:data_2042'] = '"""' + HTML_TAG_PATTERN.sub('', weight.find(aopxml + 'emperical-support-linkage').text) + '"""'
            if weight.find(aopxml + 'uncertainties-or-inconsistencies').text is not None:
                kerdict[ker.get('id')]['nci:C71478'] = '"""' + HTML_TAG_PATTERN.sub('', weight.find(aopxml + 'uncertainties-or-inconsistencies').text) + '"""'
        # Coverage gap-fixes (Plan 09-03, XML-02): KER-level free-text WoE /
        # quantitative-understanding sub-elements that were present in the XML
        # but never mapped to RDF. Each is additive and guarded with is not None.
        ecs = ker.find(aopxml + 'evidence-collection-strategy')
        if ecs is not None and ecs.text is not None:
            kerdict[ker.get('id')]['nci:C103159'] = '"""' + HTML_TAG_PATTERN.sub('', ecs.text) + '"""'
        kmf = ker.find(aopxml + 'known-modulating-factors')
        if kmf is not None and kmf.text is not None:
            kerdict[ker.get('id')]['nci:C68821'] = '"""' + HTML_TAG_PATTERN.sub('', kmf.text) + '"""'
        esta = ker.find(aopxml + 'evidence-supporting-taxonomic-applicability')
        if esta is not None and esta.text is not None:
            kerdict[ker.get('id')]['nci:C17469'] = '"""' + HTML_TAG_PATTERN.sub('', esta.text) + '"""'
        qu = ker.find(aopxml + 'quantitative-understanding')
        if qu is not None:
            qu_desc = qu.find(aopxml + 'description')
            if qu_desc is not None and qu_desc.text is not None:
                kerdict[ker.get('id')]['edam:operation_3799'] = '"""' + HTML_TAG_PATTERN.sub('', qu_desc.text) + '"""'
            rrr = qu.find(aopxml + 'response-response-relationship')
            if rrr is not None and rrr.text is not None:
                kerdict[ker.get('id')]['edam:operation_3438'] = '"""' + HTML_TAG_PATTERN.sub('', rrr.text) + '"""'
            ts = qu.find(aopxml + 'time-scale')
            if ts is not None and ts.text is not None:
                kerdict[ker.get('id')]['nci:C25207'] = '"""' + HTML_TAG_PATTERN.sub('', ts.text) + '"""'
            ffl = qu.find(aopxml + 'feedforward-feedback-loops')
            if ffl is not None and ffl.text is not None:
                kerdict[ker.get('id')]['nci:C25343'] = '"""' + HTML_TAG_PATTERN.sub('', ffl.text) + '"""'
        kerdict[ker.get('id')]['aopo:has_upstream_key_event'] = {}
        kerdict[ker.get('id')]['aopo:has_upstream_key_event']['id'] = ker.find(aopxml + 'title').find(aopxml + 'upstream-id').text
        kerdict[ker.get('id')]['aopo:has_upstream_key_event']['dc:identifier'] = 'aop.events:' + refs['KE'][ker.find(aopxml + 'title').find(aopxml + 'upstream-id').text]
        kerdict[ker.get('id')]['aopo:has_downstream_key_event'] = {}
        kerdict[ker.get('id')]['aopo:has_downstream_key_event']['id'] = ker.find(aopxml + 'title').find(aopxml + 'downstream-id').text
        kerdict[ker.get('id')]['aopo:has_downstream_key_event']['dc:identifier'] = 'aop.events:' + refs['KE'][ker.find(aopxml + 'title').find(aopxml + 'downstream-id').text]
        # AOP-Wiki renamed <taxonomic-applicability> to <applicability> on KERs in the
        # 2022-Q3 XML schema. Both names are accepted so historical snapshots round-trip.
        for appl in (ker.findall(aopxml + 'applicability') + ker.findall(aopxml + 'taxonomic-applicability')):
            for sex in appl.findall(aopxml + 'sex'):
                if 'pato:0000047' not in kerdict[ker.get('id')]:
                    kerdict[ker.get('id')]['pato:0000047'] = [[sex.find(aopxml + 'evidence').text, sex.find(aopxml + 'sex').text]]
                else:
                    kerdict[ker.get('id')]['pato:0000047'].append([sex.find(aopxml + 'evidence').text, sex.find(aopxml + 'sex').text])
            for life in appl.findall(aopxml + 'life-stage'):
                if 'aopo:LifeStageContext' not in kerdict[ker.get('id')]:
                    kerdict[ker.get('id')]['aopo:LifeStageContext'] = [[life.find(aopxml + 'evidence').text, life.find(aopxml + 'life-stage').text]]
                else:
                    kerdict[ker.get('id')]['aopo:LifeStageContext'].append([life.find(aopxml + 'evidence').text, life.find(aopxml + 'life-stage').text])
            for tax in appl.findall(aopxml + 'taxonomy'):
                if 'ncbitaxon:131567' not in kerdict[ker.get('id')]:
                    if 'dc:identifier' in taxdict[tax.get('taxonomy-id')]:
                        kerdict[ker.get('id')]['ncbitaxon:131567'] = [[tax.get('taxonomy-id'), tax.find(aopxml + 'evidence').text, taxdict[tax.get('taxonomy-id')]['dc:identifier'], taxdict[tax.get('taxonomy-id')]['dc:source'], taxdict[tax.get('taxonomy-id')]['dc:title']]]
                else:
                    if 'dc:identifier' in taxdict[tax.get('taxonomy-id')]:
                        kerdict[ker.get('id')]['ncbitaxon:131567'].append([tax.get('taxonomy-id'), tax.find(aopxml + 'evidence').text, taxdict[tax.get('taxonomy-id')]['dc:identifier'], taxdict[tax.get('taxonomy-id')]['dc:source'], taxdict[tax.get('taxonomy-id')]['dc:title']])
    logger.info(f'Key Event Relationships parsing completed: {len(kerdict)} relationships processed')

    # ---------------------------------------------------------------
    # Return ParsedEntities
    # ---------------------------------------------------------------
    _add_aopo_text_fields(root, aopxml, {
        'aop': aopdict, 'key-event': kedict, 'key-event-relationship': kerdict, 'stressor': strdict})

    return ParsedEntities(
        refs=refs,
        aopdict=aopdict,
        kedict=kedict,
        kerdict=kerdict,
        stressordict=strdict,
        chemicaldict=chedict,
        taxdict=taxdict,
        celldict=celldict,
        organdict=organdict,
        bpdict=bioprodict,
        bodict=bioobjdict,
        badict=bioactdict,
        prodict=prodict,
    )
