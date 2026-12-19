#!/usr/bin/env python3
"""
Simplified COI Extraction System
- Extract authors from PubMed
- Map COI author names to PubMed authors using LLM
- Extract company names from COI using LLM; names not found in the statement are flagged (validation_warning), not removed
- Extract relationships using indices for easy LLM response
"""

import json
import os
import re
import time
import logging
import multiprocessing
import signal
import sys
import random
import threading
from typing import List, Dict, Optional
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor, as_completed
from openai import OpenAI
from dataclasses import dataclass, asdict, field
from tqdm import tqdm
import xml.etree.ElementTree as ET

# LOGGING CONFIGURATION

logging.basicConfig(level=logging.WARNING, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# ENVIRONMENT SETUP

try:
    from dotenv import load_dotenv
    loaded = load_dotenv()
    if loaded:
        logger.info("Loaded environment from .env file")
except ImportError:
    logger.warning("python-dotenv not installed, environment variables must be set manually")

LLM_MODELS = {
    "deepseek": "DeepSeek-R1",
    "llama4": "llama-4-scout",
    "gpt": "gpt-oss-120b",
    "fast": os.getenv("LLM_FAST_MODEL", "llama-4-scout")
}

use = "gpt"
# Relationship types
RELATIONSHIP_TYPES = [
    "employment_equity",
    "grants_contracts", 
    "consulting_fees",
    "payment_honoraria",
    "meeting_travel",
    "royalties_licenses",
    "manuscript_support",
    "data_safety_board",
    "others"
]

# DATA CLASSES

@dataclass
class PubMedAuthor:
    """Author from PubMed"""
    index: int  # 1-based index
    full_name: str
    pmcid: str

@dataclass
class COIAuthor:
    """Author name as it appears in COI statement"""
    coi_name: str  # Name as written in COI (e.g., "A.S.M", "P. Smith")
    pubmed_index: int  # Index of matched PubMed author (ordered by PubMed API response)
    pubmed_name: str  # Full name from PubMed
    evidence: str = ""  # Why this mapping was made (initials match, full name match, etc.)

@dataclass
class COICompany:
    """Company/organization from COI statement"""
    index: int  # 1-based index
    name: str  # Name as it appears in COI
    evidence: str = ""  # Context/evidence where company was mentioned
    validation_warning: str = ""  # Warning if name doesn't appear in original text

@dataclass
class COIRelationship:
    """Relationship between author and company"""
    author_index: int  # Index in PubMed authors list
    company_index: int  # Index in companies list
    relationship_type: str
    evidence: List[tuple]  # [(start_char, end_char), ...]
    evidence_text: List[str]  # Decoded text snippets
    type_id: int  # Relationship type ID (0-8)
    consensus_score: float = 1.0  # Share of LLM runs that agreed (e.g., 5/5 = 1.0, 3/5 = 0.6)
    from_all_authors: bool = False  # True if created from "all authors" (-1) expansion
    evidence_confidence: List[float] = field(default_factory=list)  # Confidence score for each evidence (0.0-1.0)
    total_confidence: float = 0.0  # Sum of all evidence_confidence scores (non-normalized)

# PUBMED SEARCH

class PubMedFetcher:
    """Fetch paper information from PubMed"""
    
    def __init__(self):
        pass
    
    def fetch_paper_info(self, pmcid: str) -> Optional[Dict]:
        """Fetch paper information including authors"""
        import requests
        import random
        
        clean_pmcid = pmcid.replace('PMC', '')
        url = f"https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi?db=pmc&id={clean_pmcid}&retmode=xml"
        
        max_retries = 100
        for attempt in range(max_retries):
            try:
                response = requests.get(url, timeout=30)
                response.raise_for_status()
                return self._parse_pubmed_xml(response.text, pmcid)
                
            except Exception as e:
                if attempt < max_retries - 1:
                    sleep_time = random.uniform(0.1, 0.99)
                    time.sleep(sleep_time)
                    continue
                else:
                    logger.error(f"PubMed fetch failed for {pmcid}: {e}")
                    return None
    
    def _parse_pubmed_xml(self, xml_content: str, pmcid: str) -> Optional[Dict]:
        """Parse PubMed XML response"""
        try:
            root = ET.fromstring(xml_content)
            
            # Extract title
            title_elem = root.find('.//article-title')
            title = title_elem.text if title_elem is not None else ""
            
            # Extract authors
            authors = []
            for contrib in root.findall('.//contrib[@contrib-type="author"]'):
                surname_elem = contrib.find('.//surname')
                given_elem = contrib.find('.//given-names')
                
                if surname_elem is not None:
                    surname = surname_elem.text or ""
                    given = given_elem.text or "" if given_elem is not None else ""
                    
                    if given:
                        full_name = f"{given} {surname}"
                    else:
                        full_name = surname
                    
                    authors.append(full_name)
            
            return {
                'pmcid': pmcid,
                'title': title,
                'authors': authors
            }
            
        except Exception as e:
            logger.error(f"Failed to parse PubMed XML for {pmcid}: {e}")
            return None

# LLM CLIENT

class LLMClient:
    """Client for LLM interactions"""
    
    def __init__(self):
        api_key = os.getenv('OPENAI_API_KEY')
        base_url = os.getenv('OPENAI_BASE_URL', 'https://api.openai.com/v1')
        
        if not api_key:
            print("\nERROR: No API key found!")
            print("Please set OPENAI_API_KEY in .env file\n")
            raise ValueError("OPENAI_API_KEY environment variable not set")
        
        self.client = OpenAI(api_key=api_key, base_url=base_url)
        self.models = LLM_MODELS
        self.rate_limit = float(os.getenv('API_RATE_LIMIT', '0.001'))
        self.default_model_name = os.getenv('LLM_MODEL', 'gpt')

        # Random seed handling for deterministic behavior if desired
        seed_env = os.getenv('LLM_RANDOM_SEED')
        self._random_lock = threading.Lock()
        if seed_env is not None:
            try:
                self._random = random.Random(int(seed_env))
            except ValueError:
                logger.warning("Invalid LLM_RANDOM_SEED value; falling back to non-deterministic seed")
                self._random = random.Random()
        else:
            self._random = random.Random()

        # Simple on-disk cache to avoid repeated calls
        self.cache_path = os.getenv('LLM_CACHE_PATH', 'llm_cache.jsonl')
        self._cache = {}
        try:
            if os.path.exists(self.cache_path):
                with open(self.cache_path, 'r') as f:
                    for line in f:
                        try:
                            rec = json.loads(line)
                            self._cache[rec['key']] = rec['content']
                        except Exception:
                            continue
        except Exception as e:
            logger.warning(f"LLM cache load failed: {e}")
    
    def call(self, model_name: str, prompt: str, temperature: float = 0.1, max_retries: int = 3, timeout: int = 600, seed: Optional[int] = None) -> Optional[str]:
        """Call LLM with retry logic"""
        import hashlib
        
        # Resolve model id (allow override)
        if not model_name:
            model_name = self.default_model_name
        model_id = self.models.get(model_name, model_name)

        # Cache key - include seed if provided to avoid caching across different seeds
        key_src = f"{model_id}||{temperature}||{seed}||{prompt}"
        cache_key = hashlib.sha1(key_src.encode('utf-8')).hexdigest()
        if cache_key in self._cache:
            return self._cache[cache_key]

        for attempt in range(max_retries):
            try:
                messages = [{"role": "user", "content": prompt}]
                # Use provided seed or generate random one
                if seed is not None:
                    random_seed = seed
                else:
                    with self._random_lock:
                        random_seed = self._random.randint(1, 2**31 - 1)
                
                response = self.client.chat.completions.create(
                    model=model_id,
                    messages=messages,
                    temperature=temperature,
                    seed=random_seed,
                    timeout=timeout
                )
                
                if response and response.choices:
                    choice = response.choices[0]
                    content = choice.message.content
                    time.sleep(self.rate_limit)
                    if content is None:
                        if os.getenv('LLM_DEBUG') == '1':
                            try:
                                with open('llm_debug.log', 'a') as dbg:
                                    dbg.write(json.dumps({
                                        'model': model_id,
                                        'prompt': prompt,
                                        'raw_choice': choice.model_dump() if hasattr(choice, 'model_dump') else getattr(choice, 'to_dict', lambda: str(choice))()
                                    }) + "\n")
                            except Exception:
                                pass
                        # Some models use refusal or tool calls; try other fields
                        content = getattr(choice.message, 'refusal', None)
                        if not content:
                            # Fallback to tool call or reason
                            tool_calls = getattr(choice.message, 'tool_calls', None)
                            if tool_calls:
                                content = json.dumps([tc.model_dump() if hasattr(tc, 'model_dump') else str(tc) for tc in tool_calls])
                        if not content:
                            return None
                    # persist to cache
                    try:
                        self._cache[cache_key] = content
                        with open(self.cache_path, 'a') as f:
                            f.write(json.dumps({"key": cache_key, "content": content}) + "\n")
                    except Exception:
                        pass
                    if os.getenv('LLM_DEBUG') == '1':
                        try:
                            with open('llm_debug.log', 'a') as dbg:
                                dbg.write(json.dumps({
                                    'model': model_id,
                                    'prompt': prompt,
                                    'response': content
                                }) + "\n")
                        except Exception:
                            pass
                    return content
                
            except Exception as e:
                error_msg = str(e).lower()
                is_timeout = 'timeout' in error_msg or 'timed out' in error_msg
                
                if is_timeout:
                    logger.error(f"LLM call timed out (no retry on timeout): {e}")
                    return None
                
                logger.warning(f"LLM call attempt {attempt + 1} failed: {e}")
                if attempt < max_retries - 1:
                    time.sleep(2 ** attempt)
                    continue
                logger.error(f"LLM call failed after {max_retries} attempts: {e}")
                return None
        
        return None
    
    def parse_json_response(self, response: str) -> Optional[Dict]:
        """Parse JSON from LLM response"""
        if not response:
            return None
        
        # Try direct JSON parse
        try:
            return json.loads(response)
        except json.JSONDecodeError:
            pass
        
        # Try to extract JSON from markdown
        if '```json' in response or '```' in response:
            try:
                json_match = re.search(r'```(?:json)?\s*(\{.*?\}|\[.*?\])\s*```', response, re.DOTALL)
                if json_match:
                    return json.loads(json_match.group(1))
            except:
                pass
        
        # Try to find JSON object/array
        try:
            json_match = re.search(r'(\{.*\}|\[.*\])', response, re.DOTALL)
            if json_match:
                json_str = json_match.group(1)
                # Fix common issues
                json_str = re.sub(r',\s*}', '}', json_str)
                json_str = re.sub(r',\s*]', ']', json_str)
                return json.loads(json_str)
        except:
            pass
        
        return None

# COI EXTRACTOR

class SimpleCOIExtractor:
    """Simple COI extraction: authors, companies and relationships"""
    
    def __init__(self, worker_id: str = "main"):
        self.worker_id = worker_id
        self.pubmed = PubMedFetcher()
        self.llm = LLMClient()
    
    def _generate_author_initials(self, full_name: str) -> List[str]:
        """Generate possible initials for an author name"""
        initials_variants = []
        parts = full_name.split()
        
        if len(parts) >= 2:
            # First Initial + Last Name
            initials_variants.append(f"{parts[0][0]}. {parts[-1]}")
            initials_variants.append(f"{parts[0][0]} {parts[-1]}")
            initials_variants.append(f"{parts[0][0]}.{parts[-1]}")
            
            # First + Middle Initial + Last Name
            if len(parts) >= 3:
                initials_variants.append(f"{parts[0][0]}.{parts[1][0]}. {parts[-1]}")
                initials_variants.append(f"{parts[0][0]}.{parts[1][0]} {parts[-1]}")
                initials_variants.append(f"{parts[0][0]}.{parts[1][0]}.{parts[-1]}")
            
            # Just initials
            all_initials = "".join([p[0] for p in parts])
            initials_variants.append(".".join([p[0] for p in parts]) + ".")
            initials_variants.append(".".join([p[0] for p in parts]))
            initials_variants.append(all_initials)
        
        return initials_variants
    
    def map_coi_authors_to_pubmed(self, coi_statement: str, pubmed_authors: List[str]) -> List[COIAuthor]:
        """Map COI author names to PubMed authors using LLM"""
        
        # Helper function to convert number to ordinal
        def ordinal(n):
            suffixes = {1: 'st', 2: 'nd', 3: 'rd'}
            if 10 <= n % 100 <= 20:
                suffix = 'th'
            else:
                suffix = suffixes.get(n % 10, 'th')
            return f"{n}{suffix}"
        
        # Build author list with indices, positions, and initials
        author_list = []
        for idx, name in enumerate(pubmed_authors, 1):
            initials = self._generate_author_initials(name)
            position = ordinal(idx)
            author_list.append(f"{idx}: {name} ({position} author, initials: {', '.join(initials[:5])})")
        
        prompt = f"""Map author names from the COI statement to the PubMed authors list.

COI STATEMENT:
{coi_statement}

PUBMED AUTHORS (ordered by PubMed API response):
{chr(10).join(author_list)}

TASK:
Identify all author names/initials mentioned in the COI statement and map them to the PubMed authors.

IMPORTANT NOTES:
- COI statements are written by humans and may be imperfect
- Authors may appear as: full names, last names only, initials (e.g., "A.S.M"), mixed formats (e.g., "J. Smith")
- Some authors may use initials, others full names - ALL are valid
- Match carefully using initials, name patterns, and context

Return JSON array:
[
  {{"coi_name": "A.S.M", "pubmed_index": 1, "pubmed_name": "Andy Sam Mohamed", "evidence": "initials match: A.S.M = Andy Sam Mohamed"}},
  {{"coi_name": "P. Smith", "pubmed_index": 2, "pubmed_name": "Peter Smith", "evidence": "initial + last name match: P. Smith = Peter Smith"}},
  {{"coi_name": "Jones", "pubmed_index": 3, "pubmed_name": "Robert Jones", "evidence": "last name match: Jones = Robert Jones"}}
]

REQUIRED FIELDS:
- coi_name: EXACT text as written in COI (e.g., "A.S.M", "J.J.", "Smith", "P. Smith", "John Doe")
- pubmed_index: Index from PubMed authors list (1-based, ordered by PubMed API)
- pubmed_name: Full name from PubMed
- evidence: Brief explanation of the match (initials, full name, last name, position reference, etc.)

RULES:
- Only include authors explicitly mentioned in COI statement
- If no authors mentioned, return empty array []
- Handle mixed formats (some initials, some full names)
- Be flexible with human writing variations

Return ONLY the JSON array, nothing else."""

        try:
            response = self.llm.call("gpt", prompt, temperature=0.2)
            if not response:
                return []
            
            parsed = self.llm.parse_json_response(response)
            if not isinstance(parsed, list):
                return []
            
            coi_authors = []
            for item in parsed:
                if not isinstance(item, dict):
                    continue
                
                coi_authors.append(COIAuthor(
                    coi_name=item.get('coi_name', ''),
                    pubmed_index=item.get('pubmed_index', 0),
                    pubmed_name=item.get('pubmed_name', ''),
                    evidence=item.get('evidence', '')
                ))
            
            return coi_authors
            
        except Exception as e:
            logger.error(f"Author mapping failed: {e}")
            return []
    
    def extract_companies_from_coi(self, coi_statement: str) -> List[COICompany]:
        """Extract ALL company names from COI statement with evidence using LLM"""
        
        prompt = f"""Extract EVERY company/organization name mentioned in this COI statement with evidence.

COI STATEMENT:
{coi_statement}

TASK:
Extract ALL companies, organizations, institutions, or entities mentioned in the COI statement.
- Extract EVERY mention, even if company names are similar or share words
- If "BioMarin" and "BioMarin Nederland B.V." both appear, extract BOTH separately
- If parent company and subsidiary are mentioned, extract BOTH
- Copy the EXACT name as written - do NOT paraphrase, rephrase, or correct it
- Include context/evidence showing where the company was mentioned

Return JSON array with this format:
[
  {{"name": "BioMarin Nederland B.V.", "evidence": "former employees of BioMarin Nederland B.V."}},
  {{"name": "PTC Therapeutics", "evidence": "ad hoc consultant for PTC Therapeutics"}},
  {{"name": "Sarepta Therapeutics", "evidence": "consultant for Sarepta Therapeutics"}},
  {{"name": "CRISPR Therapeutics", "evidence": "consultant for CRISPR Therapeutics"}}
]

CRITICAL RULES:
1. Extract ALL companies - don't skip any
2. If same company appears multiple times, include it once with combined evidence
3. If similar names appear (e.g., "BioMarin" and "BioMarin Pharmaceuticals, Inc."), extract BOTH as separate entries
4. Don't merge or deduplicate companies that share words (e.g., "Johnson & Johnson" and "Johnson Medical" are different)
5. ⚠️ COPY THE EXACT SPELLING AND CAPITALIZATION - DO NOT PARAPHRASE OR MODIFY
6. ⚠️ If text says "Deerfield Management", write "Deerfield Management" NOT "Deerlet Management"
7. ⚠️ If text says "Massachusetts Institute of Technology", write that EXACTLY, NOT "MIT"
8. Evidence should be a short phrase showing the context
9. Include ALL types: companies, universities, hospitals, nonprofits, government agencies, etc.
10. If no companies mentioned, return empty array []

EXAMPLES OF WHAT TO EXTRACT:
- "BioMarin" AND "BioMarin Nederland B.V." (both extracted separately)
- "University of California" AND "UC San Diego" (both extracted separately)
- "Johnson & Johnson" AND "Janssen" (both extracted, even if Janssen is J&J subsidiary)
- "Pfizer" AND "Pfizer Inc." (both extracted separately)

⚠️ CRITICAL: Extract company names EXACTLY as written. Do NOT paraphrase, do NOT correct spelling, do NOT abbreviate.

Return ONLY the JSON array, nothing else."""

        try:
            # Use GPT for company extraction with low temperature for accuracy
            # Temperature 0.15: Very deterministic to ensure consistent entity extraction
            response = self.llm.call("gpt", prompt, temperature=0.15)
            if not response:
                return []
            
            parsed = self.llm.parse_json_response(response)
            if not isinstance(parsed, list):
                return []
            
            companies = []
            for idx, item in enumerate(parsed, 1):
                if isinstance(item, dict):
                    name = item.get('name', '')
                    evidence = item.get('evidence', '')
                    
                    if name and len(name) > 1:  # Allow even 2-char companies like "3M"
                        companies.append(COICompany(
                            index=idx,
                            name=name,
                            evidence=evidence
                        ))
                elif isinstance(item, str):
                    # Backwards compatibility: handle string format
                    if len(item) > 1:
                        companies.append(COICompany(
                            index=idx,
                            name=item,
                            evidence=""
                        ))

            # Validate extracted company names against original text
            companies = self._validate_company_names(companies, coi_statement)
            
            return companies
            
        except Exception as e:
            logger.error(f"Company extraction failed: {e}")
            return []
    
    def _validate_company_names(self, companies: List[COICompany], coi_statement: str) -> List[COICompany]:
        """Validate extracted company names against original text using fuzzy matching.
        Flags mismatches but does NOT skip any companies.
        
        Args:
            companies: List of extracted companies
            coi_statement: Original COI statement text
            
        Returns:
            Same list of companies with validation_warning added where needed
        """
        from difflib import SequenceMatcher
        
        # Normalize text for comparison (lowercase, remove extra spaces)
        normalized_coi = ' '.join(coi_statement.lower().split())
        
        for company in companies:
            company_name = company.name.strip()
            normalized_name = company_name.lower()
            
            # Check if exact name exists in original text (case-insensitive)
            if normalized_name in normalized_coi:
                # Exact match found - no warning
                continue
            
            # Check if it's a very close match (typo/small variation)
            # Look for similar strings in the original text
            best_match_ratio = 0.0
            best_match_text = ""
            
            # Split COI into words and check n-grams
            words = coi_statement.split()
            for i in range(len(words)):
                for j in range(i+1, min(i+10, len(words)+1)):  # Check up to 10-word phrases
                    phrase = ' '.join(words[i:j])
                    ratio = SequenceMatcher(None, normalized_name, phrase.lower()).ratio()
                    if ratio > best_match_ratio:
                        best_match_ratio = ratio
                        best_match_text = phrase
            
            # If similarity is between 0.7-0.99, it's likely a typo/paraphrase
            if 0.7 <= best_match_ratio < 0.99:
                company.validation_warning = f"POSSIBLE_MISMATCH: Extracted '{company_name}' but found similar '{best_match_text}' (similarity: {best_match_ratio:.2f})"
                logger.warning(f"Company name validation: {company.validation_warning}")
            elif best_match_ratio < 0.7:
                # Very different - likely hallucination or acronym
                company.validation_warning = f"NAME_NOT_FOUND: '{company_name}' not found in original text (best match: '{best_match_text}', similarity: {best_match_ratio:.2f})"
                logger.warning(f"Company name validation: {company.validation_warning}")
        
        return companies
    
    def extract_relationships(self, coi_statement: str, coi_authors: List[COIAuthor], 
                            companies: List[COICompany], total_pubmed_authors: int, num_runs: int = 5) -> List[COIRelationship]:
        """Extract relationships with consensus from multiple LLM runs
        
        Args:
            coi_statement: The COI statement text
            coi_authors: List of mapped COI authors
            companies: List of extracted companies
            total_pubmed_authors: Total number of PubMed authors (for "all authors" expansion)
            num_runs: Number of independent LLM runs (default 5)
        
        Returns:
            List of relationships with consensus scores
        """
        
        if not companies:
            return []
        
        # Use different seeds for each run to ensure diversity
        # Seeds: 42, 123, 7777, 9999, 12345 (fixed seeds for reproducibility across runs)
        seeds = [42, 123, 7777, 9999, 12345, 54321, 11111, 22222, 33333, 44444]  # Up to 10 runs
        
        # Run extraction multiple times independently with different seeds
        all_runs = []
        for run_idx in range(num_runs):
            seed = seeds[run_idx] if run_idx < len(seeds) else run_idx * 1000
            logger.info(f"Running relationship extraction {run_idx + 1}/{num_runs} with seed={seed}")
            relationships = self._extract_relationships_batch(coi_statement, coi_authors, companies, total_pubmed_authors, seed=seed)
            all_runs.append(relationships)
        
        # Calculate consensus
        return self._calculate_consensus(all_runs, num_runs)
    
    def _extract_relationships_batch(self, coi_statement: str, coi_authors: List[COIAuthor], 
                                    companies: List[COICompany], total_pubmed_authors: int, seed: Optional[int] = None) -> List[COIRelationship]:
        """Extract relationships for a single batch of authors and companies"""
        
        # Build author list - if empty, use -1 for group references
        author_list = []
        if coi_authors:
            for author in coi_authors:
                author_list.append(f"{author.pubmed_index}: {author.coi_name} (PubMed: {author.pubmed_name})")
            author_section = chr(10).join(author_list)
        else:
            author_section = "No individual authors mentioned - use author index -1 for group references like 'all authors', 'the authors', etc."
        
        # Build company list
        company_list = []
        for company in companies:
            company_list.append(f"{company.index}: {company.name}")
        
        # Build relationship type mapping
        type_mapping = "\n".join([f"{i}: {rt}" for i, rt in enumerate(RELATIONSHIP_TYPES)])
        
        prompt = f"""Extract relationships from COI statement using index-based format.

COI STATEMENT:
{coi_statement}

AUTHORS (index: coi_name):
{author_section}

TOTAL PUBMED AUTHORS: {total_pubmed_authors}

COMPANIES (index: company_name):
{chr(10).join(company_list)}

RELATIONSHIP TYPES:
{type_mapping}

TASK:
Extract relationships grouped by evidence text. Return in this EXACT format:
[
  {{
    "evidence": "J.D., C.B., Su.B., Si.B., R.E., D.F., B.G., B.H., A.J., P.K., M.M., D.M., G.P., B.Q., J.T., R.V., P.V., R.W., and N.A.D. are former employees of BioMarin Nederland B.V.",
    "confidence": 0.95,
    "relationships": {{
      "0": {{
        "companies": [1, 2],
        "authors": [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]
      }}
    }}
  }},
  {{
    "evidence": "A.A.-R. discloses being ad hoc consultant for PTC Therapeutics, Sarepta Therapeutics, CRISPR Therapeutics, Summit PLC, Alpha Anomeric, BioMarin Pharmaceuticals, Inc., Eisai, Astra Zeneca, Santhera, Audentes, Global Guidepoint and GLG consultancy, Grunenthal, Wave and BioClinica.",
    "confidence": 1.0,
    "relationships": {{
      "2": {{
        "companies": [6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19],
        "authors": [19]
      }}
    }}
  }}
]

FORMAT EXPLANATION:
- Each item has "evidence" (full sentence/phrase), "confidence" (0.0-1.0), and "relationships" (dict of relationship types)
- "evidence": complete sentence or phrase from COI statement that describes the relationship
- "confidence": how confident you are about this evidence (0.0-1.0 scale)
  - 1.0: Very explicit statement with clear names (e.g., "Dr. Smith is employed by Company X")
  - 0.8-0.9: Clear but less direct (e.g., "received support from Company X")
  - 0.5-0.7: Ambiguous or indirect (e.g., "conflicts exist with Company X")
  - 0.0-0.4: Very uncertain or unclear statements
- "relationships": dictionary where keys are relationship type IDs (0-8)
- Each relationship type contains:
  - "companies": array of company indices
  - "authors": array of author indices OR [-1] if statement applies to ALL authors

⚠️ SPECIAL CASE - "ALL AUTHORS":
If COI statement says "All authors are employees of X" or "All authors declare..." or similar:
- Use authors: [-1] to indicate ALL authors
- Example: {{"evidence": "All authors are employees of Company X", "relationships": {{"0": {{"companies": [1], "authors": [-1]}}}}}}

EXAMPLES:
If evidence says "J.D., C.B. are employees of BioMarin and VICO":
{{
  "evidence": "J.D., C.B. are employees of BioMarin and VICO",
  "confidence": 1.0,
  "relationships": {{
    "0": {{
      "companies": [1, 2],
      "authors": [1, 2]
    }}
  }}
}}

If evidence says "A.A.-R. consults for PTC and receives grants from LUMC":
{{
  "evidence": "A.A.-R. consults for PTC",
  "confidence": 1.0,
  "relationships": {{
    "2": {{
      "companies": [6],
      "authors": [19]
    }}
  }}
}},
{{
  "evidence": "A.A.-R. receives grants from LUMC",
  "confidence": 0.95,
  "relationships": {{
    "1": {{
      "companies": [5],
      "authors": [19]
    }}
  }}
}}

If evidence says "conflicts may exist with Company X":
{{
  "evidence": "conflicts may exist with Company X",
  "confidence": 0.5,
  "relationships": {{
    "8": {{
      "companies": [3],
      "authors": [-1]
    }}
  }}
}}

RELATIONSHIP TYPE SELECTION:
0 (employment_equity): Employment, salary, board role, founder, equity, stock options
1 (grants_contracts): Research funding, grants, in-kind support (drugs, equipment, data, etc.)
2 (consulting_fees): Consulting, advisory services (paid)
3 (payment_honoraria): Speaker fees, honoraria for talks/lectures
4 (meeting_travel): Travel support, conference registration, accommodation
5 (royalties_licenses): Patent royalties, licensing fees, IP income
6 (manuscript_support): Medical writing, editorial help, APC payments
7 (data_safety_board): DSMB, data monitoring roles
8 (others): Anything else disclosed

IMPORTANT:
- Group by unique evidence text - one evidence can have multiple relationship types
- Use author/company indices from the lists above
- Evidence should be concise keyword extracts
- If same evidence describes multiple relationship types, include all in "relationships"
- Return empty array [] if no relationships

Return ONLY the JSON array, nothing else."""

        try:
            # Use GPT for relationship extraction with moderate-high temperature for diversity
            # Temperature 0.8: Higher temperature ensures variety across runs for consensus
            # Combined with different seeds, this maximizes diversity for better consensus
            response = self.llm.call("gpt", prompt, temperature=0.8, seed=seed)
            if not response:
                return []
            
            parsed = self.llm.parse_json_response(response)
            if not isinstance(parsed, list):
                return []
            
            relationships = []
            
            # Parse the evidence-grouped format
            for evidence_item in parsed:
                if not isinstance(evidence_item, dict):
                    continue
                
                evidence_text_str = evidence_item.get('evidence', '')
                evidence_confidence = evidence_item.get('confidence', 1.0)  # Default to 1.0 if not provided
                relationships_dict = evidence_item.get('relationships', {})
                
                if not isinstance(relationships_dict, dict):
                    continue
                
                # Process each relationship type in this evidence group
                for type_id_str, rel_data in relationships_dict.items():
                    try:
                        type_id = int(type_id_str)
                    except ValueError:
                        logger.warning(f"Skipping non-integer relationship type: {type_id_str}")
                        continue
                    
                    if not isinstance(rel_data, dict):
                        continue
                    
                    company_indices = rel_data.get('companies', [])
                    author_indices = rel_data.get('authors', [])
                    
                    if not isinstance(company_indices, list) or not isinstance(author_indices, list):
                        continue
                    
                    # Handle special case: -1 means "all authors"
                    from_all_authors = False
                    if -1 in author_indices:
                        # Expand to all PubMed author indices (1 to total_pubmed_authors)
                        author_indices = list(range(1, total_pubmed_authors + 1))
                        from_all_authors = True
                        logger.info(f"Expanded 'all authors' (-1) to {len(author_indices)} authors (indices 1-{total_pubmed_authors})")
                    
                    # Create a relationship for each author-company pair
                    for author_idx in author_indices:
                        for company_idx in company_indices:
                            relationships.append(COIRelationship(
                                author_index=author_idx,
                                company_index=company_idx,
                                relationship_type=RELATIONSHIP_TYPES[type_id] if 0 <= type_id < len(RELATIONSHIP_TYPES) else "others",
                                evidence=[(0, 0)],  # Backwards compatibility
                                evidence_text=[evidence_text_str],
                                type_id=type_id,
                                from_all_authors=from_all_authors,
                                evidence_confidence=[evidence_confidence],  # Store confidence for this evidence
                                total_confidence=evidence_confidence  # Initialize with first confidence value
                            ))
            
            return relationships
            
        except Exception as e:
            logger.error(f"Relationship extraction failed: {e}")
            return []
    
    def _calculate_consensus(self, all_runs: List[List[COIRelationship]], num_runs: int) -> List[COIRelationship]:
        """Calculate consensus score for relationships across multiple LLM runs
        
        Args:
            all_runs: List of relationship lists from each LLM run
            num_runs: Total number of runs
        
        Returns:
            List of unique relationships with consensus scores
        """
        from collections import defaultdict
        
        # Create a unique key for each relationship: (author_idx, company_idx, type_id)
        relationship_counts = defaultdict(lambda: {
            'count': 0,
            'evidence_texts': [],
            'evidence_confidences': [],  # Accumulate all confidence scores
            'relationship_obj': None
        })
        
        # Count occurrences of each unique relationship
        for run_relationships in all_runs:
            seen_in_this_run = set()
            
            for rel in run_relationships:
                # Create unique key based on author, company, and relationship type
                key = (rel.author_index, rel.company_index, rel.type_id)
                
                # Only count once per run (avoid duplicates within same run)
                if key not in seen_in_this_run:
                    relationship_counts[key]['count'] += 1
                    relationship_counts[key]['evidence_texts'].extend(rel.evidence_text)
                    relationship_counts[key]['evidence_confidences'].extend(rel.evidence_confidence)  # Accumulate confidences
                    
                    # Store one instance of the relationship object
                    if relationship_counts[key]['relationship_obj'] is None:
                        relationship_counts[key]['relationship_obj'] = rel
                    # If any run has from_all_authors=True, preserve it
                    elif rel.from_all_authors:
                        relationship_counts[key]['relationship_obj'].from_all_authors = True
                    
                    seen_in_this_run.add(key)
        
        # Build final list with consensus scores
        consensus_relationships = []
        
        for key, data in relationship_counts.items():
            count = data['count']
            consensus_score = count / num_runs
            
            # Get the stored relationship object
            rel = data['relationship_obj']
            
            # Merge all evidence texts from different runs
            unique_evidence = list(set(data['evidence_texts']))
            
            # Accumulate all confidence scores (sum, non-normalized)
            all_confidences = data['evidence_confidences']
            total_confidence = sum(all_confidences) if all_confidences else 0.0
            
            # Create new relationship with consensus score
            consensus_rel = COIRelationship(
                author_index=rel.author_index,
                company_index=rel.company_index,
                relationship_type=rel.relationship_type,
                evidence=rel.evidence,
                evidence_text=unique_evidence,
                type_id=rel.type_id,
                consensus_score=consensus_score,
                from_all_authors=rel.from_all_authors,
                evidence_confidence=all_confidences,  # All confidence scores from all runs
                total_confidence=total_confidence  # Sum of all confidences (non-normalized)
            )
            
            consensus_relationships.append(consensus_rel)
        
        # Sort by consensus score (highest first), then by author index
        consensus_relationships.sort(key=lambda x: (-x.consensus_score, x.author_index, x.company_index))
        
        return consensus_relationships
    
    def process_record(self, record: Dict) -> Dict:
        """Process a single COI record"""
        import time
        start_time = time.time()
        
        pmcid = record.get('PMCID', record.get('pmcid', ''))
        coi_statement = record.get('COI-statement', record.get('coi_statement', ''))
        
        result = {
            'pmcid': pmcid,
            'coi_statement': coi_statement,
            'pubmed_authors': [],
            'coi_authors': [],
            'companies': [],
            'relationships': [],
            'processing_status': 'started',
            'worker_id': self.worker_id,
            'timing': {}
        }
        
        try:
            # Step 1: Get authors from PubMed
            step_start = time.time()
            paper_info = self.pubmed.fetch_paper_info(pmcid)
            step_time = time.time() - step_start
            result['timing']['pubmed_fetch'] = f"{step_time:.2f}s"
            
            if not paper_info or not paper_info.get('authors'):
                result['processing_status'] = 'failed'
                result['error'] = 'No PubMed authors found'
                return result
            
            pubmed_authors = paper_info['authors']
            result['pubmed_authors'] = pubmed_authors
            
            # Step 2: Map COI author names to PubMed authors
            step_start = time.time()
            coi_authors = self.map_coi_authors_to_pubmed(coi_statement, pubmed_authors)
            step_time = time.time() - step_start
            result['timing']['author_mapping'] = f"{step_time:.2f}s"
            result['coi_authors'] = [asdict(a) for a in coi_authors]
            
            # Step 3: Extract company names from COI (no verification)
            step_start = time.time()
            companies = self.extract_companies_from_coi(coi_statement)
            step_time = time.time() - step_start
            result['timing']['company_extraction'] = f"{step_time:.2f}s"
            result['companies'] = [asdict(c) for c in companies]
            
            # Step 4: Extract relationships using index format
            # Allow extraction if companies exist - use author_index=-1 for group references like "all authors"
            if companies:
                step_start = time.time()
                relationships = self.extract_relationships(coi_statement, coi_authors, companies, len(pubmed_authors))
                step_time = time.time() - step_start
                result['timing']['relationship_extraction'] = f"{step_time:.2f}s"
                result['relationships'] = [asdict(r) for r in relationships]
            
            total_time = time.time() - start_time
            result['timing']['total'] = f"{total_time:.2f}s"
            result['processing_status'] = 'completed'
            
        except Exception as e:
            logger.error(f"Processing failed for {pmcid}: {e}")
            result['processing_status'] = 'failed'
            result['error'] = str(e)
            result['timing']['total'] = f"{time.time() - start_time:.2f}s"
        
        return result

# WORKER PROCESS

def worker_process_record(args):
    """Worker function for multiprocessing"""
    record, worker_id = args
    
    try:
        extractor = SimpleCOIExtractor(worker_id)
        result = extractor.process_record(record)
        
        return result
        
    except Exception as e:
        logger.error(f"Worker {worker_id} failed: {e}")
        return {
            'pmcid': record.get('PMCID', ''),
            'processing_status': 'failed',
            'error': str(e),
            'worker_id': worker_id
        }

# SNAPSHOT MANAGER

class SnapshotManager:
    """Manage periodic snapshots"""
    
    def __init__(self, base_dir: Path):
        self.snapshot_dir = base_dir / 'snapshots'
        self.snapshot_dir.mkdir(exist_ok=True)
    
    def save_snapshot(self, data: Dict, snapshot_id: str):
        """Save snapshot"""
        try:
            import pickle
            from datetime import datetime
            
            snapshot_file = self.snapshot_dir / f'{snapshot_id}_latest.pkl'
            
            snapshot_data = {
                'data': data,
                'timestamp': datetime.now().isoformat(),
                'record_count': len(data.get('results', [])),
                'snapshot_id': snapshot_id
            }
            
            with open(snapshot_file, 'wb') as f:
                pickle.dump(snapshot_data, f)
            
        except Exception as e:
            logger.error(f"Failed to save snapshot: {e}")
    
    def load_latest_snapshot(self, snapshot_id: str) -> Optional[Dict]:
        """Load latest snapshot"""
        try:
            import pickle
            snapshot_file = self.snapshot_dir / f'{snapshot_id}_latest.pkl'
            
            if not snapshot_file.exists():
                return None
            
            with open(snapshot_file, 'rb') as f:
                snapshot_data = pickle.load(f)
            
            return snapshot_data.get('data')
            
        except Exception as e:
            logger.error(f"Failed to load snapshot: {e}")
            return None

# MAIN CONTROLLER

class SimpleController:
    """Controller for multiprocess extraction"""
    
    def __init__(self, base_dir: Path, num_processes: int = 23, snapshot_frequency: int = 50):
        self.base_dir = base_dir
        self.num_processes = num_processes
        self.snapshot_frequency = snapshot_frequency
        self.snapshot_manager = SnapshotManager(base_dir)
    
    def process_data(self, data_file: str, start_index: int = 0, max_records: int = None, snapshot_id: str = None):
        """Process COI data with multiprocessing"""
        from datetime import datetime
        
        # Load data (handle UTF-8 BOM)
        with open(data_file, 'r', encoding='utf-8-sig') as f:
            data = json.load(f)
        
        # Check for resume
        snapshot_id = snapshot_id or f"coi_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        resume_data = self.snapshot_manager.load_latest_snapshot(snapshot_id)
        
        results = []
        processed_pmcids = set()
        
        if resume_data:
            results = resume_data.get('results', [])
            processed_pmcids = set(r.get('pmcid') for r in results if r.get('pmcid'))
            print(f"Resuming: {len(results)} records already processed")
        
        # Filter records
        records_to_process = []
        for i, record in enumerate(data[start_index:], start=start_index):
            pmcid = record.get('PMCID', '')
            if pmcid not in processed_pmcids:
                records_to_process.append(record)
            
            if max_records and len(records_to_process) >= max_records:
                break
        
        total_records = len(records_to_process)
        if total_records == 0:
            print("All records already processed!")
            return results
        
        print(f"Processing {total_records} records with {self.num_processes} workers")
        
        # Prepare worker arguments
        worker_args = [(record, f"worker_{i % self.num_processes}") 
                      for i, record in enumerate(records_to_process)]
        
        # Process with multiprocessing
        snapshot_counter = 0
        failed_count = 0
        total_relationships = 0
        
        with ProcessPoolExecutor(max_workers=self.num_processes) as executor:
            futures = {executor.submit(worker_process_record, args): args[0] 
                      for args in worker_args}
            
            with tqdm(total=total_records, desc="Processing", 
                     postfix={'failed': 0, 'relationships': 0}) as pbar:
                for future in as_completed(futures):
                    try:
                        result = future.result()
                        results.append(result)
                        
                        # Update statistics
                        if result.get('processing_status') == 'failed':
                            failed_count += 1
                        rel_count = len(result.get('relationships', []))
                        total_relationships += rel_count
                        
                        # Update progress bar
                        pbar.set_postfix({
                            'failed': failed_count,
                            'relationships': total_relationships
                        })
                        
                        snapshot_counter += 1
                        if snapshot_counter % self.snapshot_frequency == 0:
                            self.snapshot_manager.save_snapshot({'results': results}, snapshot_id)
                        
                    except Exception as e:
                        logger.error(f"Future failed: {e}")
                        failed_count += 1
                    
                    pbar.update(1)
        
        # Final snapshot
        self.snapshot_manager.save_snapshot({'results': results}, snapshot_id)
        
        return results

# SIGNAL HANDLING

def signal_handler(sig, frame):
    """Handle Ctrl+C gracefully"""
    print('\n\nInterrupt received - saving progress...')
    sys.exit(0)

# MAIN

def main():
    """Main entry point"""
    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)
    
    import argparse
    from datetime import datetime
    
    parser = argparse.ArgumentParser(description='Simple COI Extraction')
    parser.add_argument('--input', '-i', default='coi_statements_confirmed.json', help='Input JSON file')
    parser.add_argument('--output', '-o', default='output_simple.json', help='Output JSON file')
    parser.add_argument('--snapshot-id', default=None, help='Snapshot ID')
    parser.add_argument('--workers', '-w', type=int, 
                        default=int(os.getenv('SLURM_CPUS_PER_TASK', str(multiprocessing.cpu_count()))),
                        help='Number of workers')
    parser.add_argument('--max-records', type=int, default=99999999, help='Max records')
    parser.add_argument('--start-index', type=int, default=0, help='Start index')
    parser.add_argument('--snapshot-freq', type=int, default=10, help='Snapshot frequency')
    
    args = parser.parse_args()
    base_dir = Path(".")
    
    if not os.path.exists(args.input):
        logger.error(f"Input file not found: {args.input}")
        return
    
    print("Simple COI Extraction System")
    print("=" * 60)
    print(f"Configuration:")
    print(f"   Input: {args.input}")
    print(f"   Output: {args.output}")
    print(f"   Workers: {args.workers}")
    print(f"   Max records: {args.max_records:,}")
    print("=" * 60)
    
    # Initialize controller
    controller = SimpleController(
        base_dir=base_dir,
        num_processes=args.workers,
        snapshot_frequency=args.snapshot_freq
    )
    
    # Process data
    results = controller.process_data(
        data_file=args.input,
        start_index=args.start_index,
        max_records=args.max_records,
        snapshot_id=args.snapshot_id
    )
    
    # Save results
    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    
    with open(output_path, 'w') as f:
        json.dump(results, f, indent=2, default=str)
    
    print(f"\nResults saved to: {args.output}")
    print(f"Completed! Total: {len(results)}")
    
    # Statistics
    if results:
        completed = len([r for r in results if r.get('processing_status') == 'completed'])
        failed = len([r for r in results if r.get('processing_status') == 'failed'])
        success_rate = (completed / len(results)) * 100 if results else 0
        
        print(f"Statistics:")
        print(f"   Completed: {completed}")
        print(f"   Failed: {failed}")
        print(f"   Success: {success_rate:.1f}%")

if __name__ == "__main__":
    main()
