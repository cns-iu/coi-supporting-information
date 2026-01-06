-- LLM-First Canonicalization Database Schema

-- Canonical companies with unique constraints
CREATE TABLE canonical_companies (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    display_name TEXT NOT NULL COLLATE NOCASE UNIQUE,
    legal_name TEXT COLLATE NOCASE UNIQUE,
    namespace TEXT,
    external_id TEXT,
    confidence REAL DEFAULT 0.0,
    profit_score REAL,
    profit_evidence TEXT,
    for_profit_score REAL,
    non_profit_score REAL,
    for_profit_evidence TEXT,
    non_profit_evidence TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Company variants for FTS search
CREATE TABLE company_variants (
    canonical_id INTEGER NOT NULL,
    variant_name TEXT NOT NULL,
    variant_type TEXT,
    PRIMARY KEY (canonical_id, variant_name),
    FOREIGN KEY (canonical_id) REFERENCES canonical_companies(id) ON DELETE CASCADE
);

-- FTS5 index for fast variant search
CREATE VIRTUAL TABLE company_variants_fts USING fts5(
    variant_name,
    canonical_id UNINDEXED,
    tokenize = 'porter'
);

-- Mention to canonical mapping
CREATE TABLE mention_to_canonical (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    doc_id TEXT NOT NULL,
    original_mention TEXT NOT NULL,
    normalized_mention TEXT NOT NULL,
    canonical_id INTEGER NOT NULL,
    decision_type TEXT,
    confidence REAL,
    evidence TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (canonical_id) REFERENCES canonical_companies(id) ON DELETE CASCADE
);

-- LLM canonical cache
CREATE TABLE llm_canonical_cache (
    cache_key TEXT PRIMARY KEY,
    normalized_name TEXT NOT NULL,
    prompt_hash TEXT NOT NULL,
    answer_id TEXT,
    reason TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Indexes for performance
CREATE INDEX idx_mention_normalized ON mention_to_canonical(normalized_mention);
CREATE INDEX idx_canonical_namespace_id ON canonical_companies(namespace, external_id);
