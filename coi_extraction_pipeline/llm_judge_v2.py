"""
LLM-First Judge: LLM makes ALL canonicalization decisions.
Given: mention, API results, existing DB canonicals
Returns: index of matching entity (API or DB) OR "new" with evidence
"""

import hashlib
import json
import sqlite3
from openai import OpenAI
from typing import Dict, List, Optional, Tuple
from dataclasses import dataclass
from datetime import datetime
from rapidfuzz import fuzz, distance
from sentence_transformers import SentenceTransformer
import numpy as np

from normalize import normalize_legal, normalize_display


@dataclass
class APIResult:
    """API result from cache."""
    namespace: str  # 'LEI', 'House', 'Wikidata', etc.
    external_id: str
    legal_name: str
    display_name: str  # cleanco-normalized
    country: Optional[str]
    legal_form: Optional[str]
    similarity_score: float
    source: str
    description: Optional[str] = None  # Short description from API
    snippet: Optional[str] = None  # Longer snippet/abstract from API


@dataclass
class DBCandidate:
    """Existing canonical from database."""
    canonical_id: int
    legal_name: str
    display_name: str
    entity_type: Optional[str]
    primary_namespace: Optional[str]
    primary_id: Optional[str]
    variant_count: int  # How many aliases it has
    profit_score: float = 0.5  # Default to uncertain if not available


@dataclass
class LLMDecision:
    """LLM canonicalization decision."""
    decision: str  # 'api', 'db', or 'new'
    index: Optional[int]  # Index in api_results or db_candidates (0-based)
    canonical_id: Optional[int]  # If decision='db'
    namespace: Optional[str]  # If decision='api'
    external_id: Optional[str]  # If decision='api'
    legal_name: Optional[str]
    canonical_name: Optional[str]  # Cleaned canonical name from LLM
    evidence: str
    confidence: float
    cached: bool = False
    profit_score: Optional[float] = 0.5  # For backwards compatibility
    profit_evidence: Optional[str] = ''
    for_profit_score: Optional[float] = 0.5  # 0.0-1.0 likelihood of being for-profit
    non_profit_score: Optional[float] = 0.5  # 0.0-1.0 likelihood of being non-profit
    for_profit_evidence: Optional[str] = ''  # Evidence supporting for-profit classification
    non_profit_evidence: Optional[str] = ''  # Evidence supporting non-profit classification


class LLMJudgeV2:
    """
    LLM-first canonicalization judge.
    Makes ALL decisions by comparing mention against API results + DB canonicals.
    """
    
    def __init__(self, canonical_db_path: str, cache_db_path: str, 
                 api_url: str, api_key: str, model: str = "gpt-oss-120b"):
        """
        Initialize LLM judge.
        
        Args:
            canonical_db_path: Path to canonical output database
            cache_db_path: Path to pre-enrichment cache database
            api_url: Jetstream API URL (can be full path or base URL)
            api_key: Jetstream API key
            model: Model name
        """
        self.canonical_db = sqlite3.connect(canonical_db_path)
        self.canonical_db.row_factory = sqlite3.Row
        
        self.cache_db = sqlite3.connect(cache_db_path)
        self.cache_db.row_factory = sqlite3.Row
        
        # Initialize OpenAI client with Jetstream endpoint
        # Extract base URL if full endpoint is provided
        if '/chat/completions' in api_url:
            base_url = api_url.replace('/chat/completions', '')
        elif '/v1' in api_url:
            base_url = api_url  # Keep as is if ends with /v1
        else:
            base_url = api_url
            
        self.client = OpenAI(
            base_url=base_url,
            api_key=api_key,
            timeout=120.0
        )
        self.model = model
        
        # Lazy-load sentence transformer for semantic similarity (only if needed)
        self._semantic_model = None
    
    @property
    def semantic_model(self):
        """Lazy-load sentence transformer model (only when needed)"""
        if self._semantic_model is None:
            # Use a fast, lightweight model optimized for short texts
            # 'all-MiniLM-L6-v2' is only 80MB and very fast
            self._semantic_model = SentenceTransformer('all-MiniLM-L6-v2')
        return self._semantic_model
    
    def get_api_results(self, mention_normalized: str, top_k: int = 10) -> List[APIResult]:
        """
        Get API results from cache, normalized with cleanco.
        Gets at least one result from each available API source for maximum diversity.
        
        Args:
            mention_normalized: Normalized mention
            top_k: Max results to return
            
        Returns:
            List of APIResult objects
        """
        # Strategy: Get best result from each source (ensures we get snippets from all sources)
        cursor = self.cache_db.execute(
            """
            SELECT api_source, external_id, result_name, similarity_score, full_data, result_rank
            FROM (
                SELECT 
                    api_source, external_id, result_name, similarity_score, full_data, result_rank,
                    ROW_NUMBER() OVER (PARTITION BY api_source ORDER BY similarity_score DESC, result_rank ASC) as rn
                FROM company_api_results
                WHERE normalized_name = ?
            )
            WHERE rn = 1  -- Best result from each source
            ORDER BY 
                CASE api_source 
                    WHEN 'gleif' THEN 1 
                    WHEN 'gleif_search' THEN 1
                    WHEN 'google_kg' THEN 2 
                    WHEN 'duckduckgo' THEN 3
                    WHEN 'wikidata' THEN 4
                    WHEN 'ror' THEN 5
                    WHEN 'crossref' THEN 6
                    ELSE 7 
                END,
                similarity_score DESC
            LIMIT ?
            """,
            (mention_normalized, top_k)
        )
        
        results = []
        for row in cursor.fetchall():
            try:
                full_data = json.loads(row['full_data'] or '{}')
                
                # Normalize result_name with cleanco
                legal_name = row['result_name']
                legal_norm = normalize_legal(legal_name)
                display_norm = normalize_display(legal_name)
                
                # Extract description/snippet from different API sources
                description = None
                snippet = None
                
                if row['api_source'] == 'google_kg':
                    # Google Knowledge Graph has 'description' and 'detailedDescription'
                    description = full_data.get('description')
                    if 'detailedDescription' in full_data:
                        detail = full_data['detailedDescription']
                        snippet = detail.get('articleBody')
                elif row['api_source'] == 'duckduckgo':
                    # DuckDuckGo has 'body' (snippet), 'title', and sometimes 'Abstract'
                    snippet = full_data.get('body') or full_data.get('Abstract') or full_data.get('Text')
                    description = full_data.get('title') or full_data.get('Heading')
                elif row['api_source'] == 'wikidata':
                    # Wikidata has 'description'
                    description = full_data.get('description')
                elif row['api_source'] == 'ror':
                    # ROR has types and acronyms
                    types = full_data.get('types', [])
                    if types:
                        description = f"Type: {', '.join(types)}"
                    acronyms = full_data.get('acronyms', [])
                    if acronyms:
                        description = (description or '') + f" (aka {', '.join(acronyms)})"
                elif row['api_source'] == 'crossref':
                    # Crossref has alt-names and location
                    alt_names = full_data.get('alt-names', [])
                    location = full_data.get('location')
                    if alt_names:
                        description = f"Also known as: {', '.join(alt_names)}"
                    if location:
                        description = (description or '') + f" ({location})"
                elif row['api_source'] in ['gleif', 'gleif_search']:
                    # GLEIF has legal_form in some cases
                    legal_form = full_data.get('entity', {}).get('legalForm', {}).get('id')
                    if legal_form:
                        description = f"Legal Form: {legal_form}"
                
                results.append(APIResult(
                    namespace=row['api_source'],
                    external_id=row['external_id'],
                    legal_name=legal_name,
                    display_name=display_norm,
                    country=full_data.get('country'),
                    legal_form=full_data.get('legal_form'),
                    similarity_score=row['similarity_score'] or 0.0,
                    source=row['api_source'],
                    description=description,
                    snippet=snippet
                ))
            except Exception as e:
                print(f"Warning: Error parsing API result: {e}")
                continue
        
        return results
    
    def get_db_candidates(self, mention_normalized: str, top_k: int = 10) -> List[DBCandidate]:
        """
        Query database for existing canonicals that might match the mention.
        Uses multiple strategies: exact FTS5, token-based FTS5, and LIKE wildcard.
        
        Args:
            mention_normalized: Normalized mention (display form)
            top_k: Max candidates to return
            
        Returns:
            List of DBCandidate objects
        """
        candidates_dict = {}  # Use dict to deduplicate by canonical_id
        
        # Strategy 1: Exact FTS5 match
        try:
            cursor = self.canonical_db.execute(
                """
                SELECT DISTINCT cc.id, cc.legal_name, cc.display_name,
                       cc.namespace as primary_namespace, cc.external_id as primary_id,
                       cc.profit_score,
                       COUNT(cv.variant_name) as variant_count
                FROM company_variants_fts cvf
                JOIN company_variants cv ON cv.variant_name = cvf.variant_name
                JOIN canonical_companies cc ON cc.id = cv.canonical_id
                WHERE company_variants_fts MATCH ?
                GROUP BY cc.id
                ORDER BY rank, variant_count DESC
                LIMIT ?
                """,
                (mention_normalized, top_k)
            )
            
            for row in cursor.fetchall():
                candidates_dict[row['id']] = DBCandidate(
                    canonical_id=row['id'],
                    legal_name=row['legal_name'],
                    display_name=row['display_name'],
                    entity_type=None,
                    primary_namespace=row['primary_namespace'],
                    primary_id=row['primary_id'],
                    variant_count=row['variant_count'],
                    profit_score=row['profit_score'] if row['profit_score'] is not None else 0.5
                )
        except:
            pass  # FTS5 syntax error, continue with other strategies
        
        # Strategy 2: Token-based FTS5 (for "astra zeneca" to find "astrazeneca")
        # Split mention into tokens and search for each
        tokens = mention_normalized.split()
        if len(tokens) > 1:
            try:
                # Search for concatenated version (remove spaces)
                concatenated = ''.join(tokens)
                cursor = self.canonical_db.execute(
                    """
                    SELECT DISTINCT cc.id, cc.legal_name, cc.display_name,
                           cc.namespace as primary_namespace, cc.external_id as primary_id,
                           cc.profit_score,
                           COUNT(cv.variant_name) as variant_count
                    FROM company_variants_fts cvf
                    JOIN company_variants cv ON cv.variant_name = cvf.variant_name
                    JOIN canonical_companies cc ON cc.id = cv.canonical_id
                    WHERE company_variants_fts MATCH ?
                    GROUP BY cc.id
                    ORDER BY rank, variant_count DESC
                    LIMIT ?
                    """,
                    (concatenated, top_k)
                )
                
                for row in cursor.fetchall():
                    if row['id'] not in candidates_dict:
                        candidates_dict[row['id']] = DBCandidate(
                            canonical_id=row['id'],
                            legal_name=row['legal_name'],
                            display_name=row['display_name'],
                            entity_type=None,
                            primary_namespace=row['primary_namespace'],
                            primary_id=row['primary_id'],
                            variant_count=row['variant_count'],
                            profit_score=row['profit_score'] if row['profit_score'] is not None else 0.5
                        )
            except:
                pass
        
        # Strategy 3: LIKE wildcard search (for substring matching, case-insensitive)
        if len(candidates_dict) < top_k:
            try:
                # Remove spaces for LIKE search
                search_term = mention_normalized.replace(' ', '')
                cursor = self.canonical_db.execute(
                    """
                    SELECT DISTINCT cc.id, cc.legal_name, cc.display_name,
                           cc.namespace as primary_namespace, cc.external_id as primary_id,
                           cc.profit_score,
                           1 as variant_count
                    FROM canonical_companies cc
                    WHERE REPLACE(LOWER(cc.display_name), ' ', '') LIKE LOWER(?)
                    LIMIT ?
                    """,
                    (f'%{search_term}%', top_k)
                )
                
                for row in cursor.fetchall():
                    if row['id'] not in candidates_dict:
                        candidates_dict[row['id']] = DBCandidate(
                            canonical_id=row['id'],
                            legal_name=row['legal_name'],
                            display_name=row['display_name'],
                            entity_type=None,
                            primary_namespace=row['primary_namespace'],
                            primary_id=row['primary_id'],
                            variant_count=row['variant_count'],
                            profit_score=row['profit_score'] if row['profit_score'] is not None else 0.5
                        )
            except:
                pass
        
        # Strategy 4: Reverse substring match (for "Lilly" to match "Eli Lilly")
        # Check if any canonical display names END with the search term
        if len(candidates_dict) < top_k and len(mention_normalized) >= 4:  # Min 4 chars to avoid false matches
            try:
                search_term = mention_normalized.replace(' ', '')
                cursor = self.canonical_db.execute(
                    """
                    SELECT DISTINCT cc.id, cc.legal_name, cc.display_name,
                           cc.namespace as primary_namespace, cc.external_id as primary_id,
                           cc.profit_score,
                           1 as variant_count
                    FROM canonical_companies cc
                    WHERE REPLACE(LOWER(cc.display_name), ' ', '') LIKE LOWER(?)
                       OR REPLACE(LOWER(cc.legal_name), ' ', '') LIKE LOWER(?)
                    LIMIT ?
                    """,
                    (f'%{search_term}', f'%{search_term}', top_k)
                )
                
                for row in cursor.fetchall():
                    if row['id'] not in candidates_dict:
                        candidates_dict[row['id']] = DBCandidate(
                            canonical_id=row['id'],
                            legal_name=row['legal_name'],
                            display_name=row['display_name'],
                            entity_type=None,
                            primary_namespace=row['primary_namespace'],
                            primary_id=row['primary_id'],
                            variant_count=row['variant_count'],
                            profit_score=row['profit_score'] if row['profit_score'] is not None else 0.5
                        )
            except:
                pass
        
        # Strategy 5: Forward substring match (for "Alexion Pharmaceuticals" to match "Alexion")
        # Check if any canonical is CONTAINED IN the search term (the reverse direction)
        if len(candidates_dict) < top_k and len(mention_normalized) >= 4:
            try:
                search_term_no_spaces = mention_normalized.replace(' ', '')
                
                # Get all canonicals and check if they're substrings of the search term
                cursor = self.canonical_db.execute(
                    """
                    SELECT DISTINCT cc.id, cc.legal_name, cc.display_name,
                           cc.namespace as primary_namespace, cc.external_id as primary_id,
                           cc.profit_score,
                           1 as variant_count
                    FROM canonical_companies cc
                    WHERE LENGTH(REPLACE(LOWER(cc.display_name), ' ', '')) >= 4
                    LIMIT 100
                    """
                )
                
                for row in cursor.fetchall():
                    if row['id'] not in candidates_dict:
                        canonical_no_spaces = row['display_name'].replace(' ', '').lower()
                        # Check if canonical is a substring of search term
                        if canonical_no_spaces in search_term_no_spaces and len(canonical_no_spaces) >= 4:
                            candidates_dict[row['id']] = DBCandidate(
                                canonical_id=row['id'],
                                legal_name=row['legal_name'],
                                display_name=row['display_name'],
                                entity_type=None,
                                primary_namespace=row['primary_namespace'],
                                primary_id=row['primary_id'],
                                variant_count=row['variant_count'],
                                profit_score=row['profit_score'] if row['profit_score'] is not None else 0.5
                            )
                        
                        if len(candidates_dict) >= top_k:
                            break
            except:
                pass
        
        # Strategy 6: Fuzzy match for typos using rapidfuzz (optimized string distance)
        # Uses Levenshtein distance to catch common typos like "AstraZenca" vs "AstraZeneca"
        if len(candidates_dict) < top_k and len(mention_normalized) >= 8:
            try:
                search_term_normalized = mention_normalized.replace(' ', '').lower()
                
                # Only check against existing canonicals (limit search space)
                cursor = self.canonical_db.execute(
                    """
                    SELECT DISTINCT cc.id, cc.legal_name, cc.display_name,
                           cc.namespace as primary_namespace, cc.external_id as primary_id,
                           cc.profit_score,
                           1 as variant_count
                    FROM canonical_companies cc
                    WHERE LENGTH(REPLACE(LOWER(cc.display_name), ' ', '')) >= 8
                    LIMIT 200
                    """
                )
                
                # Collect candidates with similarity scores
                fuzzy_matches = []
                for row in cursor.fetchall():
                    if row['id'] not in candidates_dict:
                        canonical_normalized = row['display_name'].replace(' ', '').lower()
                        
                        # Use rapidfuzz for fast Levenshtein distance
                        # Returns number of edits needed (insertions, deletions, substitutions)
                        edit_distance = distance.Levenshtein.distance(
                            search_term_normalized, 
                            canonical_normalized
                        )
                        
                        # Calculate similarity ratio (0-100) for ranking
                        similarity_ratio = fuzz.ratio(
                            search_term_normalized,
                            canonical_normalized
                        )
                        
                        # Allow 1-2 character differences for typos
                        # Shorter names (8-11 chars): max 1 edit
                        # Longer names (12+ chars): max 2 edits
                        max_distance = 1 if len(search_term_normalized) < 12 else 2
                        
                        # Accept if edit distance is small AND similarity is high (>80%)
                        if edit_distance <= max_distance and similarity_ratio >= 80:
                            fuzzy_matches.append((
                                similarity_ratio,
                                row,
                                edit_distance
                            ))
                
                # Sort by similarity ratio (best matches first)
                fuzzy_matches.sort(reverse=True, key=lambda x: x[0])
                
                # Add best fuzzy matches
                for similarity_ratio, row, edit_distance in fuzzy_matches:
                    if len(candidates_dict) >= top_k:
                        break
                    
                    candidates_dict[row['id']] = DBCandidate(
                        canonical_id=row['id'],
                        legal_name=row['legal_name'],
                        display_name=row['display_name'],
                        entity_type=None,
                        primary_namespace=row['primary_namespace'],
                        primary_id=row['primary_id'],
                        variant_count=row['variant_count'],
                        profit_score=row['profit_score'] if row['profit_score'] is not None else 0.5
                    )
                    
            except Exception as e:
                # Fuzzy matching is optional - don't fail if it errors
                pass
        
        # Strategy 7: Semantic similarity using sentence transformers (OPTIONAL/EXPERIMENTAL)
        # Catches semantic equivalents beyond just typos, but USE CONSERVATIVELY
        # because short company names don't work well with general sentence transformers.
        # This is a fallback strategy when other methods fail.
        # TODO: Consider training a custom model on company names for better results.
        if len(candidates_dict) < top_k and len(mention_normalized) >= 8:
            try:
                # Get all canonicals (limited to reasonable search space)
                cursor = self.canonical_db.execute(
                    """
                    SELECT DISTINCT cc.id, cc.legal_name, cc.display_name,
                           cc.namespace as primary_namespace, cc.external_id as primary_id,
                           cc.profit_score,
                           1 as variant_count
                    FROM canonical_companies cc
                    WHERE LENGTH(cc.display_name) >= 8
                    LIMIT 300
                    """
                )
                
                all_canonicals = cursor.fetchall()
                if all_canonicals and len(all_canonicals) < 300:  # Only if DB is small enough
                    # Get embeddings for mention and all canonicals
                    mention_text = mention_normalized
                    canonical_texts = [row['display_name'] for row in all_canonicals]
                    
                    # Encode all texts at once (batch processing is faster)
                    all_texts = [mention_text] + canonical_texts
                    embeddings = self.semantic_model.encode(all_texts, convert_to_numpy=True)
                    
                    # Normalize embeddings for cosine similarity
                    embeddings = embeddings / np.linalg.norm(embeddings, axis=1, keepdims=True)
                    
                    # First embedding is the mention, rest are canonicals
                    mention_embedding = embeddings[0]
                    canonical_embeddings = embeddings[1:]
                    
                    # Calculate cosine similarities
                    similarities = np.dot(canonical_embeddings, mention_embedding)
                    
                    # Find high-similarity matches (>0.85 = very high confidence)
                    # Use conservative threshold to avoid false positives
                    semantic_matches = []
                    for idx, similarity in enumerate(similarities):
                        if similarity >= 0.85:  # Conservative threshold
                            row = all_canonicals[idx]
                            if row['id'] not in candidates_dict:
                                semantic_matches.append((similarity, row))
                    
                    # Sort by similarity (highest first)
                    semantic_matches.sort(reverse=True, key=lambda x: x[0])
                    
                    # Add best semantic matches
                    for similarity, row in semantic_matches:
                        if len(candidates_dict) >= top_k:
                            break
                        
                        candidates_dict[row['id']] = DBCandidate(
                            canonical_id=row['id'],
                            legal_name=row['legal_name'],
                            display_name=row['display_name'],
                            entity_type=None,
                            primary_namespace=row['primary_namespace'],
                            primary_id=row['primary_id'],
                            variant_count=row['variant_count'],
                            profit_score=row['profit_score'] if row['profit_score'] is not None else 0.5
                        )
                    
            except Exception as e:
                # Semantic matching is optional - don't fail if model loading fails
                pass
        
        return list(candidates_dict.values())[:top_k]
    
    def compute_cache_key(self, mention_raw: str, api_results: List[APIResult], 
                          db_candidates: List[DBCandidate]) -> str:
        """
        Compute stable cache key for LLM judgment.
        
        Args:
            mention_raw: Raw mention text
            api_results: API results
            db_candidates: DB candidates
            
        Returns:
            SHA256 hash
        """
        api_ids = sorted([f"{r.namespace}:{r.external_id}" for r in api_results])
        db_ids = sorted([str(c.canonical_id) for c in db_candidates])
        
        cache_obj = {
            'mention': mention_raw,
            'api': api_ids,
            'db': db_ids
        }
        
        cache_str = json.dumps(cache_obj, sort_keys=True)
        return hashlib.sha256(cache_str.encode()).hexdigest()
    
    def check_cache(self, cache_key: str) -> Optional[LLMDecision]:
        """
        Check if LLM decision is cached.
        
        Args:
            cache_key: Cache key hash
            
        Returns:
            Cached LLMDecision or None
        """
        cursor = self.canonical_db.execute(
            """
            SELECT answer_id, reason FROM llm_canonical_cache
            WHERE prompt_hash = ?
            """,
            (cache_key,)
        )
        row = cursor.fetchone()
        
        if row:
            answer_id = row['answer_id']
            evidence = row['reason']
            
            # Parse answer_id: "api:0", "db:2", "new"
            if answer_id.startswith('api:'):
                index = int(answer_id.split(':')[1])
                return LLMDecision(
                    decision='api',
                    index=index,
                    canonical_id=None,
                    namespace=None,
                    external_id=None,
                    legal_name=None,
                    canonical_name=None,  # Not stored in old cache
                    evidence=evidence,
                    confidence=0.9,
                    cached=True,
                    profit_score=0.5,  # Not stored in old cache
                    profit_evidence='From cache'
                )
            elif answer_id.startswith('db:'):
                index = int(answer_id.split(':')[1])
                return LLMDecision(
                    decision='db',
                    index=index,
                    canonical_id=None,  # Will be resolved by caller
                    namespace=None,
                    external_id=None,
                    legal_name=None,
                    canonical_name=None,  # Not stored in old cache
                    evidence=evidence,
                    confidence=0.9,
                    cached=True,
                    profit_score=0.5,  # Not stored in old cache
                    profit_evidence='From cache'
                )
            elif answer_id == 'new':
                return LLMDecision(
                    decision='new',
                    index=None,
                    canonical_id=None,
                    namespace=None,
                    external_id=None,
                    legal_name=None,
                    canonical_name=None,  # Not stored in old cache
                    evidence=evidence,
                    confidence=0.6,
                    cached=True,
                    profit_score=0.5,  # Not stored in old cache
                    profit_evidence='From cache'
                )
        
        return None
    
    def save_cache(self, cache_key: str, decision: LLMDecision, mention_normalized: str):
        """
        Save LLM decision to cache.
        
        Args:
            cache_key: Cache key hash
            decision: LLM decision
            mention_normalized: Normalized mention
        """
        # Convert decision to answer_id format
        if decision.decision == 'api':
            answer_id = f"api:{decision.index}"
        elif decision.decision == 'db':
            answer_id = f"db:{decision.index}"
        else:
            answer_id = "new"
        
        self.canonical_db.execute(
            """
            INSERT OR REPLACE INTO llm_canonical_cache
            (prompt_hash, normalized_name, answer_id, reason, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (cache_key, mention_normalized, answer_id, decision.evidence,
             datetime.now().isoformat())
        )
        self.canonical_db.commit()
    
    def call_llm(self, mention_raw: str, mention_normalized: str,
                 api_results: List[APIResult], db_candidates: List[DBCandidate]) -> LLMDecision:
        """
        Call LLM to make canonicalization decision.
        
        Args:
            mention_raw: Raw mention text
            mention_normalized: Normalized mention
            api_results: API results
            db_candidates: Existing DB canonicals
            
        Returns:
            LLMDecision
        """
        # Build prompt
        prompt = self._build_prompt(mention_raw, mention_normalized, api_results, db_candidates)
        
        # Call Jetstream API using OpenAI SDK
        try:
            response = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": "You are a JSON API. Respond ONLY with valid JSON. Never include explanations, thinking, or any text outside the JSON object."},
                    {"role": "user", "content": prompt}
                ],
                temperature=0,
                response_format={"type": "json_object"}  # Force JSON response
            )
            
            # Extract content
            content = response.choices[0].message.content
            
            # Parse JSON response
            try:
                judgment = json.loads(content)
                
                # Debug: Log API match decisions
                if api_results and judgment.get('decision') != 'api':
                    # Check if we had high-similarity API results but LLM chose not to match
                    high_sim_results = [r for r in api_results if r.similarity_score >= 0.90]
                    if high_sim_results:
                        print(f"\nHIGH-SIM API IGNORED: '{mention_raw}' (norm: '{mention_normalized}')")
                        print(f"   LLM chose: {judgment.get('decision')} (index: {judgment.get('index')})")
                        print(f"   Best API: {high_sim_results[0].namespace}:{high_sim_results[0].external_id} (sim={high_sim_results[0].similarity_score:.2f})")
                        print(f"   LLM canonical: '{judgment.get('canonical_name')}'")
                        print(f"   Evidence: {judgment.get('evidence', 'N/A')[:150]}")
                        
                        # Show what DB candidates exist
                        if db_candidates:
                            print(f"   DB candidates: {len(db_candidates)} (first: {db_candidates[0].display_name if db_candidates else 'none'})")
                        
            except:
                # Try to extract JSON from markdown or text
                import re
                json_match = re.search(r'\{[^{}]*"decision"[^{}]*\}', content, re.DOTALL)
                if json_match:
                    judgment = json.loads(json_match.group(0))
                else:
                    print(f"Could not parse LLM response as JSON: {content[:200]}")
                    return self._fallback_decision()
            
            # Parse judgment
            return self._parse_judgment(judgment, api_results, db_candidates)
        
        except Exception as e:
            print(f"LLM call failed: {e}")
            return self._fallback_decision()
    
    def _build_prompt(self, mention_raw: str, mention_normalized: str,
                     api_results: List[APIResult], db_candidates: List[DBCandidate]) -> str:
        """Build LLM prompt with all options."""
        
        prompt = f"""You are a company name canonicalization expert. Your task is to determine if a company mention matches any existing entity (from external APIs or our database), or if it's a new entity.

**Mention to Canonicalize:**
- Raw: "{mention_raw}"
- Normalized: "{mention_normalized}"

**Option A: External API Results (authoritative registries)**
"""
        
        if api_results:
            prompt += "\n**Similarity Score Guide:**\n"
            prompt += "- 1.00-0.95: Excellent match - very likely same entity\n"
            prompt += "- 0.94-0.85: Good match - probably same entity, check context\n"
            prompt += "- 0.84-0.70: Fair match - may be same if other evidence supports\n"
            prompt += "- Below 0.70: Weak match - likely different entity\n\n"
            
            for i, api in enumerate(api_results):
                prompt += f"""
{i}. [{api.namespace}:{api.external_id}]
   Legal Name: {api.legal_name}
   Display Name: {api.display_name}
   Country: {api.country or 'N/A'}
   Legal Form: {api.legal_form or 'N/A'}
   Similarity: {api.similarity_score:.2f}"""
                
                # Add description if available
                if api.description:
                    prompt += f"\n   Description: {api.description}"
                
                # Add snippet if available (truncate to 300 chars)
                if api.snippet:
                    snippet_truncated = api.snippet[:300] + "..." if len(api.snippet) > 300 else api.snippet
                    prompt += f"\n   Details: {snippet_truncated}"
                
                prompt += "\n"
        else:
            prompt += "\nNo API results found.\n"
        
        prompt += "\n**Option B: Existing Database Canonicals (already processed)**\n"
        prompt += "**IMPORTANT: Check these FIRST. If a clear match exists here, choose 'db' to avoid duplicates.**\n"
        prompt += "**DB matches prevent duplicate companies and maintain consistency.**\n\n"
        
        if db_candidates:
            for i, db in enumerate(db_candidates):
                prompt += f"""
{i}. [DB Canonical #{db.canonical_id}]
   Legal Name: {db.legal_name}
   Display Name: {db.display_name}
   Entity Type: {db.entity_type or 'N/A'}
   Primary ID: {db.primary_namespace}:{db.primary_id} (if external ID exists)
   Aliases: {db.variant_count} known variants
"""
        else:
            prompt += "\nNo existing database canonicals found.\n"
        
        prompt += r"""
        *Your Task:*
        Normalize organization/company mentions into a single canonical_name.
        BE AGGRESSIVE WITH DEDUPLICATION: prefer merging to existing DB/API entities rather than creating duplicates.
        Optimize canonical_name to maximize the chance of matching ROR (Research Organization Registry) when possible.

        ============================================================
        MATCHING PRIORITY (STRICT ORDER)
        ============================================================
        1) Option B (Database) FIRST: avoid duplicates at all costs.
        2) Option A (API) SECOND: prefer ROR matches when available (including ROR aliases/acronyms).
        3) "new" ONLY if no DB match AND no good API match.

        Default bias: MERGE > ENRICH > CREATE
        Priority: DB match > API (ROR) match > other API match > new

        ============================================================
        NORMALIZATION PIPELINE (APPLY BEFORE ANY MATCHING)
        ============================================================
        Always normalize names by:
        - Unicode normalize (NFKC recommended); normalize quotes to ASCII where possible.
        - Unify all dashes: "-" "–" "—" "−" → "-"
        - Remove extra spaces; remove spaces around punctuation:
        "3 billion , Inc." → "3billion, Inc."
        - Standardize separators for detection (do not finalize canonical yet):
        Treat "/", "\", "&", "+", " and " as separators for MULTI-ENTITY detection (see below).
        - Standardize minor syntactic discrepancies:
        "23andMe" == "23andMe, Inc."
        "28/7 Therapeutics" == "28-7 Therapeutics" == "28–7 Therapeutics"
        - Remove research-unit tags when they are syntactic decorations (not standalone orgs):
        "Genentech (inst)" / "Genentech Institute" / "Genentech Research Institute" → "Genentech"
        (Unless that institute/unit is independently present in DB or has a distinct ROR/Wikidata/LEI identity.)
        - Expand common abbreviations WHEN unambiguous and helpful for ROR matching:
        Example: "BMS" → "Bristol-Myers Squibb"
        Keep globally well-known abbreviations like NIH/CDC/FDA; expand less common ones.

        ------------------------------------------------------------
        Geography / country qualifiers handling (DO NOT blindly strip)
        ------------------------------------------------------------
        Country/region tokens are sometimes part of an official legal entity name, but often just a trailing location tail.
        Therefore, for matching, generate TWO candidates whenever a GEO-TAIL pattern is detected:

        GEO-TAIL patterns (removable candidates):
        - Parentheses at the end: "X (Germany)", "X (New Zealand)"
        - Trailing after comma/dash: "X, Canada" / "X - USA"
        - Trailing standalone tail tokens: "... UK", "... USA", "... France" ONLY when clearly a tail qualifier

        Candidate generation:
        - geo_stripped: remove the GEO-TAIL
        - geo_kept: keep the original geography

        Matching order:
        1) Always try geo_stripped FIRST (better dedup + often better ROR hit rate)
        2) If no DB/API match: try geo_kept (to preserve full legal names when needed)

        Canonical choice:
        - If matched to DB or ROR: use DB canonical or ROR PRIMARY NAME (even if match came from geo_kept)
        - If no match found and the country term is NOT a tail qualifier (embedded brand), keep it:
        e.g., "Bank of China", "China Mobile" (country is integral, not a trailing geography)

        Examples:
        "Vertex Pharmaceuticals (Germany)" → try "Vertex Pharmaceuticals" first; fallback keep if needed
        "Aroa Biosurgery Limited (New Zealand)" → try stripped first; fallback keep if needed
        "X, Canada" → try stripped first; fallback keep if needed

        ============================================================
        LEGAL FORMS / SUFFIXES (REMOVE FOR canonical_name)
        ============================================================
        Legal forms are irrelevant for identity. Strip them for canonical_name
        (unless the legal form is the ONLY distinguishing token).

        Strip case-insensitively, including punctuation variants, trailing commas, and periods:
        Inc, Incorporated, Corp, Corporation, Co, Company, Ltd, Limited,
        LLC, L.L.C., LLP, L.L.P., LP, L.P., PLC, p.l.c.,
        GmbH, gGmbH, UG, AG, KG, KGaA, OHG,
        S.A., SA, S.A.S., SAS, SARL, Sàrl, SRL, S.r.l., SL, S.L.,
        B.V., BV, N.V., NV, AB, AS, A/S, Oy, Oyj,
        Pty, Pty Ltd, Pte, Pte Ltd,
        KK, K.K., GK, G.K., SPC, DAC, SE,
        Sdn Bhd, Berhad, CV, VOF, EURL, GmbH & Co. KG,
        Stiftung (when used as a legal-form suffix), Foundation (ONLY when legal wrapper, not when it defines a true non-profit)

        Also strip generic trailing tokens ONLY when they are clearly just wrappers (not the brand):
        "Holdings", "Holding", "Group", "International", "Global"

        ============================================================
        MULTI-ENTITY (MULTI-COMPANY / MULTI-ORG) NAMES — MUST USE SLASH
        ============================================================
        If a mention contains 2+ distinct companies/orgs, represent it as a composite canonical name
        using "/" and ORDER COMPONENTS ALPHABETICALLY (case-insensitive).

        Detection signals (any of these):
        - Explicit separators: "/", "&", "+", " and ", ";", "," (when joining peer orgs)
        - Parenthetical second org: "Novartis (AveXis)" → two entities
        - Two brand-like tokens that each look like an org/company and appear jointly (e.g., "Genentech Roche")

        Canonical composite construction:
        - Extract each component name
        - Normalize each component (full normalization pipeline + remove legal forms + fix spacing/punct)
        - Deduplicate identical cores
        - Sort components alphabetically by normalized core (case-insensitive)
        - Join with "/"

        Examples:
        "Genentech Roche" == "Genentech/Roche" == "Roche Genentech" → "Genentech/Roche"
        "Novartis (AveXis)" → "AveXis/Novartis"

        Matching behavior for multi-entity:
        - First: try DB match against the composite (after same normalization + alphabetical ordering).
        - If no composite in DB: try API (prefer ROR for each component; if both have ROR, use their ROR primary names and join with "/").
        - Only if composite fails in DB and API: create "new" with the composite canonical_name.
        Important: Do NOT collapse composites into only the first name.

        ============================================================
        SUBSIDIARY vs DIVISION/DEPARTMENT (CRITICAL)
        ============================================================
        Goal: keep true subsidiaries as independent entities; merge mere departments into the parent.

        A) KEEP subsidiary (do NOT merge) if ANY holds:
        - Mention explicitly indicates a subsidiary/acquired/spinout/brand-level company entity:
        keywords: "subsidiary", "a subsidiary of", "wholly owned", "acquired", "acquisition", "formerly", "spin-off", "acquired by"
        - The subsidiary name exists independently in DB, OR
        - API returns a distinct external identity for it (ROR/Wikidata/LEI/GLEIF) as a standalone org.
        Rule: If API provides a distinct ROR org record for the subsidiary name, KEEP it.

        B) MERGE into parent (treat as non-independent) if it looks like a department/division/site and NOT standalone:
        - Patterns: "Company + Oncology/Research/Pharmaceuticals/Medical/Nutrition"
        - Keywords: "division", "department", "unit", "group", "program", "center/centre",
                    "laboratory/lab", "institute" (when used as internal unit),
                    "R&D", "research", "site", "campus"
        Examples (merge):
        "Pfizer Oncology" → "Pfizer"
        "Abbott Medical" → "Abbott"
        "Genentech (inst)" → "Genentech" (unless institute has its own ROR record)

        ROR alignment rule of thumb:
        - If the unit does NOT appear as a separate ROR org (or DB entity), MERGE to parent.
        - If it DOES appear as a separate ROR org (or DB entity), KEEP it.

        ============================================================
        ROR ALIAS / ACRONYM MATCHING (API ENRICHMENT)
        ============================================================
        If API provides ROR:
        - Treat a mention as a ROR match if (after normalization) it matches ANY of:
        - ror.primary_name
        - ror.aliases / alternative names
        - ror.acronyms / short forms
        - other ROR label/name fields your API provides
        - Canonical rule is strict:
        canonical_name MUST be ror.primary_name exactly (even when matched via alias/acronym).
        - Evidence must state alias-match when relevant:
        e.g., "Matched ROR via alias/acronym; canonical uses ROR primary name"

        ============================================================
        CANONICAL NAME SELECTION (ROR-ALIGNED)
        ============================================================
        - If matched to DB: canonical_name should be the DB canonical (optionally suggest a cleaner version if DB is longer).
        - If matched to ROR: canonical_name MUST be ROR primary_name (exact string), minimal punctuation cleanup only.
        - Otherwise: canonical_name = shortest, cleanest, correctly spelled core name after:
        removing legal suffixes, removing GEO-TAIL when it is only a tail qualifier, removing internal unit words (if division),
        collapsing extra punctuation/spaces.

        Examples:
        "nanozoo GmbH" → "nanozoo"
        "Janssen Pharmaceuticals Inc." / "Janssen Canada" → "Janssen"
        "AstraZeneca UK" / "AstraZeneca Pharmaceuticals Corp" → "AstraZeneca"
        Keep well-known abbreviations (NIH/CDC/FDA); expand less common ones if it improves ROR hit rate.

        ============================================================
        DECISION RULES (FINAL)
        ============================================================
        *Check Option B (Database) FIRST*:
        - Any core name match (including punctuation/spacing/legal forms/typos/word order) → "db"
        - For multi-entity composites: match the composite first; if DB stores components separately, do NOT invent a new composite unless required by your DB policy.

        *Check Option A (API) if no DB match*:
        - Prefer ROR matches (including alias/acronym) → "api"
        - Otherwise, API match with similarity >= 0.90 OR external ID present → "api"

        *Create "new" only if truly unique*:
        - No DB match AND no good API match → "new"
        - Default bias: prefer existing entities over creating new ones

        ============================================================
        PROFIT CLASSIFICATION (EVIDENCE-BASED ONLY)
        ============================================================
        Return BOTH scores independently:
        - for_profit_score: likelihood commercial/for-profit entity (0.0..1.0)
        - non_profit_score: likelihood non-profit/public entity (0.0..1.0)

        Evidence to use (ONLY if present from data provided):
        FOR-PROFIT indicators:
        - Company/legal forms; biotech/pharma/device company terms; LEI/GLEIF presence
        NON-PROFIT indicators:
        - University/hospital/government/research institute terms; ROR public org types; "Foundation/Charity/Trust" when truly non-profit

        Scores can be low for both (uncertain), or moderate for both (hybrid).
        Do NOT assume without evidence.

        ============================================================
        OUTPUT FORMAT (JSON ONLY)
        ============================================================
        Respond with ONLY valid JSON (no explanation, no extra text):
        {
        "decision": "api" | "db" | "new",
        "index": <integer index from Option A or B, or null if new>,
        "evidence": "<=200 chars: why this matches or why it's new; mention ROR alias or geo-keep/strip when relevant>",
        "canonical_name": "<cleaned canonical name; ROR-aligned; multi-entity uses A/B sorted with '/' >",
        "for_profit_score": <float between 0.0 and 1.0>,
        "for_profit_evidence": "<=150 chars evidence supporting for-profit classification>",
        "non_profit_score": <float between 0.0 and 1.0>,
        "non_profit_evidence": "<=150 chars evidence supporting non-profit classification>"
        }
        """
        return prompt
    
    def _parse_judgment(self, judgment: Dict, api_results: List[APIResult],
                       db_candidates: List[DBCandidate]) -> LLMDecision:
        """Parse LLM judgment JSON."""
        
        decision_type = judgment.get('decision', 'new')
        index = judgment.get('index')
        evidence = judgment.get('evidence', 'No evidence provided')[:200]
        canonical_name = judgment.get('canonical_name', '')[:100]  # LLM-provided cleaned name
        
        # New dual-score system
        for_profit_score = judgment.get('for_profit_score', 0.5)
        non_profit_score = judgment.get('non_profit_score', 0.5)
        for_profit_evidence = judgment.get('for_profit_evidence', 'Not provided')[:150]
        non_profit_evidence = judgment.get('non_profit_evidence', 'Not provided')[:150]
        
        # Backwards compatibility: if old profit_score exists, use it
        if 'profit_score' in judgment and 'for_profit_score' not in judgment:
            old_profit = judgment.get('profit_score', 0.5)
            for_profit_score = old_profit
            non_profit_score = 1.0 - old_profit
            for_profit_evidence = judgment.get('profit_evidence', 'Legacy score')[:150]
            non_profit_evidence = f"Inverse of profit score: {1.0 - old_profit:.2f}"
        
        # Validate scores are between 0 and 1
        try:
            for_profit_score = float(for_profit_score)
            for_profit_score = max(0.0, min(1.0, for_profit_score))
        except:
            for_profit_score = 0.5
            
        try:
            non_profit_score = float(non_profit_score)
            non_profit_score = max(0.0, min(1.0, non_profit_score))
        except:
            non_profit_score = 0.5
        
        # Calculate legacy profit_score for backwards compatibility (for-profit bias)
        profit_score = for_profit_score
        
        if decision_type == 'api' and index is not None and 0 <= index < len(api_results):
            api = api_results[index]
            return LLMDecision(
                decision='api',
                index=index,
                canonical_id=None,
                namespace=api.namespace,
                external_id=api.external_id,
                legal_name=api.legal_name,
                canonical_name=canonical_name or api.display_name,  # Use LLM name or fallback
                evidence=evidence,
                confidence=0.9,
                cached=False,
                profit_score=profit_score,
                profit_evidence=for_profit_evidence,
                for_profit_score=for_profit_score,
                non_profit_score=non_profit_score,
                for_profit_evidence=for_profit_evidence,
                non_profit_evidence=non_profit_evidence
            )
        
        elif decision_type == 'db' and index is not None and 0 <= index < len(db_candidates):
            db = db_candidates[index]
            return LLMDecision(
                decision='db',
                index=index,
                canonical_id=db.canonical_id,
                namespace=db.primary_namespace,
                external_id=db.primary_id,
                legal_name=db.legal_name,
                canonical_name=canonical_name or db.display_name,  # Use LLM name or fallback
                evidence=evidence,
                confidence=0.9,
                cached=False,
                profit_score=profit_score,
                profit_evidence=for_profit_evidence,
                for_profit_score=for_profit_score,
                non_profit_score=non_profit_score,
                for_profit_evidence=for_profit_evidence,
                non_profit_evidence=non_profit_evidence
            )
        
        else:  # new or invalid
            return LLMDecision(
                decision='new',
                index=None,
                canonical_id=None,
                namespace=None,
                external_id=None,
                legal_name=None,
                canonical_name=canonical_name,  # LLM-provided cleaned name for new entity
                evidence=evidence,
                confidence=0.6,
                cached=False,
                profit_score=profit_score,
                profit_evidence=for_profit_evidence,
                for_profit_score=for_profit_score,
                non_profit_score=non_profit_score,
                for_profit_evidence=for_profit_evidence,
                non_profit_evidence=non_profit_evidence
            )
    
    def _fallback_decision(self) -> LLMDecision:
        """Fallback decision if LLM fails."""
        return LLMDecision(
            decision='new',
            index=None,
            canonical_id=None,
            namespace=None,
            external_id=None,
            legal_name=None,
            canonical_name=None,  # No cleaned name available on failure
            evidence='LLM call failed - creating new canonical as safety fallback',
            confidence=0.3,
            cached=False,
            profit_score=0.5,  # Uncertain
            profit_evidence='LLM call failed'
        )
    
    def judge(self, mention_raw: str, mention_normalized: str,
              top_k: int = 10) -> LLMDecision:
        """
        Main entry point: make canonicalization decision for a mention.
        
        Args:
            mention_raw: Raw mention text
            mention_normalized: Normalized mention (display form)
            top_k: Max candidates to consider from APIs and DB
            
        Returns:
            LLMDecision
        """
        # Get options
        api_results = self.get_api_results(mention_normalized, top_k=top_k)
        db_candidates = self.get_db_candidates(mention_normalized, top_k=top_k)
        
        # Check cache
        cache_key = self.compute_cache_key(mention_raw, api_results, db_candidates)
        cached_decision = self.check_cache(cache_key)
        
        if cached_decision:
            # Resolve indices from cache
            if cached_decision.decision == 'api' and cached_decision.index is not None:
                api = api_results[cached_decision.index]
                cached_decision.namespace = api.namespace
                cached_decision.external_id = api.external_id
                cached_decision.legal_name = api.legal_name
            elif cached_decision.decision == 'db' and cached_decision.index is not None:
                db = db_candidates[cached_decision.index]
                cached_decision.canonical_id = db.canonical_id
                cached_decision.namespace = db.primary_namespace
                cached_decision.external_id = db.primary_id
                cached_decision.legal_name = db.legal_name
                # Use profit_score from the existing canonical company
                cached_decision.profit_score = db.profit_score
                cached_decision.profit_evidence = f"From existing canonical #{db.canonical_id}"
            
            return cached_decision
        
        # Call LLM
        decision = self.call_llm(mention_raw, mention_normalized, api_results, db_candidates)
        
        # Cache decision
        self.save_cache(cache_key, decision, mention_normalized)
        
        return decision
    
    def close(self):
        """Close database connections."""
        self.canonical_db.close()
        self.cache_db.close()
