"""
Normalization module: NFKC, ASCII-folding, designator removal, token extraction.
No fuzzy matching - only deterministic text operations.
"""

import re
import unicodedata
from typing import Dict, List, Optional
from cleanco import basename


# Corporate designator patterns for entity type hints
ENTITY_TYPE_PATTERNS = {
    'Corp': r'\b(Corp|Corporation|Incorporated|Inc)\b',
    'LLC': r'\b(LLC|L\.L\.C\.|Limited Liability Company)\b',
    'LLP': r'\b(LLP|L\.L\.P\.|Limited Liability Partnership)\b',
    'LP': r'\b(LP|L\.P\.|Limited Partnership)\b',
    'Partnership': r'\b(Partnership|Partners)\b',
    'PLC': r'\b(PLC|P\.L\.C\.|Public Limited Company)\b',
    'Ltd': r'\b(Ltd|Limited)\b',
    'GmbH': r'\b(GmbH|Gesellschaft mit beschränkter Haftung)\b',
    'AG': r'\b(AG|Aktiengesellschaft)\b',
    'SA': r'\b(SA|S\.A\.|Société Anonyme|Sociedad Anónima)\b',
    'NV': r'\b(NV|N\.V\.)\b',
    'KK': r'\b(KK|K\.K\.|Kabushiki Kaisha)\b',
    'AB': r'\b(AB|Aktiebolag)\b',
    'AS': r'\b(AS|A\.S\.)\b',
    'Oy': r'\b(Oy|Oyj)\b',
}

# Jurisdiction hints (simple country code detection)
JURISDICTION_PATTERNS = {
    'US': r'\b(Inc|LLC|Corp|Corporation|LP|LLP)\b',
    'UK': r'\b(Ltd|Limited|PLC|plc)\b',
    'DE': r'\b(GmbH|AG)\b',
    'FR': r'\b(SA|S\.A\.S\.|SAS|SARL)\b',
    'NL': r'\b(NV|BV|B\.V\.)\b',
    'JP': r'\b(KK|K\.K\.|Kabushiki Kaisha)\b',
    'SE': r'\b(AB|Aktiebolag)\b',
    'NO': r'\b(AS|A\.S\.)\b',
    'FI': r'\b(Oy|Oyj)\b',
    'ES': r'\b(SA|S\.A\.|SL)\b',
    'IT': r'\b(SpA|S\.p\.A\.|Srl|S\.r\.l\.)\b',
}


def normalize_legal(text: str) -> str:
    """
    Normalize to legal form: NFKC → lowercase → ASCII-fold → punctuation removed.
    KEEP corporate designators (Inc, LLC, GmbH, etc.) for legal matching.
    
    Args:
        text: Raw company name string
        
    Returns:
        Normalized legal name (designators intact)
    """
    if not text:
        return ""
    
    # NFKC normalization (compatibility decomposition + composition)
    text = unicodedata.normalize('NFKC', text)
    
    # Lowercase
    text = text.lower()
    
    # ASCII-fold: decompose and strip combining marks
    text = ''.join(
        c for c in unicodedata.normalize('NFD', text)
        if unicodedata.category(c) != 'Mn'
    )
    
    # Remove punctuation but keep spaces
    text = re.sub(r'[^\w\s]', ' ', text)
    
    # Collapse whitespace
    text = re.sub(r'\s+', ' ', text).strip()
    
    return text


def normalize_display(text: str) -> str:
    """
    Normalize to display form: same as legal but REMOVE corporate designators.
    Uses cleanco to strip Inc/LLC/GmbH/KK/etc. for equivalence matching.
    KEEPS spaces for readability - variants like "Astra Zeneca" vs "AstraZeneca"
    should be handled by fuzzy matching or LLM, not by destroying readability.
    
    Args:
        text: Raw company name string
        
    Returns:
        Normalized display name (designators removed, spaces preserved)
    """
    if not text:
        return ""
    
    # First apply legal normalization
    normalized = normalize_legal(text)
    
    # Strip designators using cleanco
    try:
        # cleanco.basename removes corporate designators
        clean_name = basename(normalized)
        return clean_name.strip()
    except Exception:
        # Fallback if cleanco fails
        return normalized


def extract_tokens(text: str) -> List[str]:
    """
    Extract word tokens from normalized text.
    
    Args:
        text: Normalized company name
        
    Returns:
        List of word tokens (lowercased, no punctuation)
    """
    if not text:
        return []
    
    # Split on whitespace, filter empty
    tokens = [t for t in text.split() if t]
    return tokens


def extract_initials(text: str) -> str:
    """
    Extract initials from company name (first letter of each word).
    Useful for acronym matching (BMS, GSK, etc.).
    
    Args:
        text: Company name (raw or normalized)
        
    Returns:
        Initials string (e.g., "Abbott Laboratories" → "AL")
    """
    if not text:
        return ""
    
    tokens = extract_tokens(normalize_legal(text))
    initials = ''.join(t[0] for t in tokens if t)
    return initials.upper()


def detect_entity_type(text: str) -> Optional[str]:
    """
    Detect entity type hint from designators (Corp, LLC, GmbH, etc.).
    
    Args:
        text: Company name (raw)
        
    Returns:
        Entity type label or None
    """
    if not text:
        return None
    
    text_upper = text.upper()
    
    for entity_type, pattern in ENTITY_TYPE_PATTERNS.items():
        if re.search(pattern, text, re.IGNORECASE):
            return entity_type
    
    return None


def detect_jurisdiction(text: str) -> Optional[str]:
    """
    Detect jurisdiction hint from legal form designators.
    
    Args:
        text: Company name (raw)
        
    Returns:
        ISO country code or None
    """
    if not text:
        return None
    
    for country_code, pattern in JURISDICTION_PATTERNS.items():
        if re.search(pattern, text, re.IGNORECASE):
            return country_code
    
    return None


def normalize_mention(mention: str) -> Dict[str, any]:
    """
    Full normalization pipeline for a single mention.
    Returns all derived features.
    
    Args:
        mention: Raw company name string from COI data
        
    Returns:
        Dictionary with:
            - raw: original string
            - norm_legal: normalized with designators
            - norm_display: normalized without designators
            - tokens: word list
            - initials: first letters
            - entity_type: detected legal form (Corp, LLC, etc.)
            - jurisdiction: detected country code
    """
    return {
        'raw': mention,
        'norm_legal': normalize_legal(mention),
        'norm_display': normalize_display(mention),
        'tokens': extract_tokens(normalize_display(mention)),
        'initials': extract_initials(mention),
        'entity_type': detect_entity_type(mention),
        'jurisdiction': detect_jurisdiction(mention),
    }


if __name__ == '__main__':
    # Test cases
    test_cases = [
        "Pfizer, Inc.",
        "Abbott Laboratories",
        "GlaxoSmithKline plc",
        "Bayer Aktiengesellschaft",
        "Novartis AG",
        "Société Générale S.A.",
        "株式会社武田薬品工業",  # Takeda Pharmaceutical Company Limited (Japanese)
    ]
    
    print("Normalization Test Cases:")
    print("=" * 80)
    
    for mention in test_cases:
        result = normalize_mention(mention)
        print(f"\nRaw: {result['raw']}")
        print(f"Legal: {result['norm_legal']}")
        print(f"Display: {result['norm_display']}")
        print(f"Tokens: {result['tokens']}")
        print(f"Initials: {result['initials']}")
        print(f"Entity Type: {result['entity_type']}")
        print(f"Jurisdiction: {result['jurisdiction']}")
