"""
utils/opensearch_client.py
Koneksi ke OpenSearch Docker + helper untuk dual-index search.

Index yang dikelola:
  medistock_items      — 1 doc per baris item (item-level detail)
  medistock_aggregates — 1 doc per grup (hospital × category × status)
"""
import os
from opensearchpy import OpenSearch, helpers
from dotenv import load_dotenv

load_dotenv()

# ── Konfigurasi ───────────────────────────────────────────────────────────────
OS_HOST     = os.getenv("OPENSEARCH_HOST",            "localhost")
OS_PORT     = int(os.getenv("OPENSEARCH_PORT",        "9200"))
OS_USER     = os.getenv("OPENSEARCH_USER",            "admin")
OS_PASS     = os.getenv("OPENSEARCH_PASSWORD",        "admin")
IDX_ITEM    = os.getenv("OPENSEARCH_INDEX_ITEM",      "medistock_items")
IDX_AGG     = os.getenv("OPENSEARCH_INDEX_AGGREGATE", "medistock_aggregates")

EMBED_DIM   = 384  # text-embedding-004 output dimension


# ── Client singleton ──────────────────────────────────────────────────────────
def get_client() -> OpenSearch:
    return OpenSearch(
        hosts=[{"host": OS_HOST, "port": OS_PORT}],
        http_auth=(OS_USER, OS_PASS),
        use_ssl=False,
        verify_certs=False,
        ssl_show_warn=False,
        timeout=30,
    )


# ── Index mappings ─────────────────────────────────────────────────────────────
ITEM_MAPPING = {
    "mappings": {
        "properties": {
            # — Vektor embedding (kv_store untuk k-NN search)
            "embedding": {
                "type": "knn_vector",
                "dimension": EMBED_DIM,
                "method": {
                    "name": "hnsw",
                    "space_type": "cosinesimil",
                    "engine": "nmslib",
                },
            },
            # — Teks asli yang diembedding (untuk BM25 hybrid)
            "text_chunk":        {"type": "text",    "analyzer": "standard"},
            # — Metadata terstruktur (untuk filter + display)
            "item_id":           {"type": "keyword"},
            "item_name":         {"type": "text", "fields": {"raw": {"type": "keyword"}}},
            "category":          {"type": "keyword"},
            "hospital":          {"type": "keyword"},
            "province":          {"type": "keyword"},
            "supplier":          {"type": "keyword"},
            "stock_status":      {"type": "keyword"},
            "criticality":       {"type": "keyword"},
            "stock_current":     {"type": "integer"},
            "stock_minimum":     {"type": "integer"},
            "stock_maximum":     {"type": "integer"},
            "avg_daily_usage":   {"type": "float"},
            "lead_time_days":    {"type": "integer"},
            "unit_price":        {"type": "float"},
            "forecast_30_days":  {"type": "float"},
            "days_of_stock":     {"type": "float"},
            "expiry_date":       {"type": "date", "format": "yyyy-MM-dd||strict_date_optional_time"},
            "last_purchase_date":{"type": "date", "format": "yyyy-MM-dd||strict_date_optional_time"},
        }
    },
    "settings": {
        "index": {
            "knn": True,
            "knn.algo_param.ef_search": 100,
        }
    },
}

AGGREGATE_MAPPING = {
    "mappings": {
        "properties": {
            "embedding":          {"type": "knn_vector", "dimension": EMBED_DIM,
                                   "method": {"name": "hnsw", "space_type": "cosinesimil",
                                              "engine": "nmslib"}},
            "text_chunk":         {"type": "text", "analyzer": "standard"},
            "hospital":           {"type": "keyword"},
            "province":           {"type": "keyword"},
            "category":           {"type": "keyword"},
            "stock_status":       {"type": "keyword"},
            "total_items":        {"type": "integer"},
            "total_stock_value":  {"type": "float"},
            "avg_stock_current":  {"type": "float"},
            "avg_daily_usage":    {"type": "float"},
            "critical_count":     {"type": "integer"},
            "high_count":         {"type": "integer"},
            "stockout_items":     {"type": "integer"},
            "low_stock_items":    {"type": "integer"},
        }
    },
    "settings": {
        "index": {
            "knn": True,
            "knn.algo_param.ef_search": 100,
        }
    },
}


def create_indices(client: OpenSearch, recreate: bool = False):
    """Buat kedua index. Jika recreate=True, hapus dulu index yang ada."""
    for idx, mapping in [(IDX_ITEM, ITEM_MAPPING), (IDX_AGG, AGGREGATE_MAPPING)]:
        if client.indices.exists(index=idx):
            if recreate:
                client.indices.delete(index=idx)
                print(f"  Deleted index: {idx}")
            else:
                print(f"  Index sudah ada (skip): {idx}")
                continue
        client.indices.create(index=idx, body=mapping)
        print(f"  Created index: {idx}")


# ── Bulk indexing helper ───────────────────────────────────────────────────────
def bulk_index(client: OpenSearch, index: str, docs: list,
               chunk_size: int = 500) -> tuple:
    actions = [
        {"_index": index,
         "_id":    doc.get("_id") or doc.get("item_id"),
         "_source": {k: v for k, v in doc.items() if k != "_id"}}
        for doc in docs
    ]
    
    success, errors = helpers.bulk(
        client, actions,
        chunk_size=chunk_size,
        raise_on_error=False,
        request_timeout=60,
    )
    
    # Tambahkan ini — print detail error pertama
    if errors:
        print(f"\n    [DEBUG] Sample error: {errors[0]}")
    
    return success, len(errors)


# ── Hybrid search (kNN vector + BM25 keyword) ─────────────────────────────────
def hybrid_search(
    client: OpenSearch,
    index: str,
    query_vector: list[float],
    query_text: str,
    filters: dict | None = None,
    top_k: int = 10,
    knn_weight: float = 0.7,
) -> list[dict]:
    """
    Hybrid search: gabungan kNN (semantic) + BM25 (keyword).
    knn_weight=0.7 artinya 70% bobot dari semantic similarity.
    """
    must_clauses = []
    if filters:
        for field, value in filters.items():
            if isinstance(value, list):
                must_clauses.append({"terms": {field: value}})
            else:
                must_clauses.append({"term": {field: value}})

    body = {
        "size": top_k,
        "query": {
            "bool": {
                "should": [
                    # kNN semantic search
                    {
                        "knn": {
                            "embedding": {
                                "vector": query_vector,
                                "k": top_k,
                                "boost": knn_weight,
                            }
                        }
                    },
                    # BM25 keyword fallback
                    {
                        "match": {
                            "text_chunk": {
                                "query": query_text,
                                "boost": round(1 - knn_weight, 2),
                            }
                        }
                    },
                ],
                "must": must_clauses,
                "minimum_should_match": 1,
            }
        },
        "_source": {"excludes": ["embedding"]},   # jangan kembalikan vektor
    }

    resp = client.search(index=index, body=body)
    return [hit["_source"] for hit in resp["hits"]["hits"]]


def get_index_stats(client: OpenSearch) -> dict:
    """Kembalikan jumlah dokumen di tiap index."""
    stats = {}
    for idx in [IDX_ITEM, IDX_AGG]:
        try:
            if client.indices.exists(index=idx):
                count = client.count(index=idx)["count"]
                stats[idx] = count
            else:
                stats[idx] = -1   # belum dibuat
        except Exception as e:
            stats[idx] = f"error: {e}"
    return stats
