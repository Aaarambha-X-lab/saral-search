import os
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Settings:
    """Environment-driven. No I/O here -- constructing settings must not fail,
    so a bad DSN surfaces when something tries to use it and can say so, rather
    than killing the process during import."""

    dsn: str = field(
        default_factory=lambda: os.environ.get(
            "CSEARCH_DSN", "postgresql+psycopg://localhost/csearch_test"
        )
    )
    solr_url: str = field(
        default_factory=lambda: os.environ.get(
            "CSEARCH_SOLR_URL", "http://localhost:8983/solr"
        )
    )
    # Solr basic auth. Absent means no auth, which is correct for a dev machine
    # and a hole in a deployment -- see ops/bin/enable-solr-auth.sh.
    solr_user: str | None = field(
        default_factory=lambda: os.environ.get("CSEARCH_SOLR_USER") or None
    )
    solr_password: str | None = field(
        default_factory=lambda: os.environ.get("CSEARCH_SOLR_PASSWORD") or None
    )
    collection: str = field(
        default_factory=lambda: os.environ.get("CSEARCH_COLLECTION", "catalog_test_v1")
    )
    model_dir: str = field(
        default_factory=lambda: os.environ.get(
            "CSEARCH_MODEL_DIR", "models/multilingual-e5-small-onnx"
        )
    )
    # Semantic search needs the ONNX session. Degrading to lexical-only when the
    # model is absent means the service still starts and still answers queries,
    # instead of refusing to boot over a feature not every deployment wants.
    # Requests per minute per CREDENTIAL. 0 means unlimited, stated explicitly:
    # reading 0 as "block everything" would turn a misconfiguration into a total
    # outage, and 0 is far likelier to be a mistake than an intent to block.
    rate_limit_per_minute: int = field(
        default_factory=lambda: int(os.environ.get("CSEARCH_RATE_LIMIT_PER_MINUTE", "600"))
    )
    allow_anonymous_search: bool = field(
        default_factory=lambda: os.environ.get(
            "CSEARCH_ALLOW_ANONYMOUS_SEARCH", "true"
        ).lower() in ("1", "true", "yes")
    )
    # How long query telemetry is kept. Free-text queries can contain personal
    # data, so this is enforced by ops/bin/purge-query-log.py, not by a policy
    # sentence.
    query_log_retention_days: int = field(
        default_factory=lambda: int(os.environ.get("CSEARCH_QUERY_LOG_DAYS", "90"))
    )
    # Behavioural capture is OFF unless a pepper is set. Deployment-level
    # opt-in: a customer who has not thought about consent must not begin
    # collecting behaviour because they upgraded.
    event_pepper: str = field(
        default_factory=lambda: os.environ.get("CSEARCH_EVENT_PEPPER", "")
    )
    event_retention_days: int = field(
        default_factory=lambda: int(os.environ.get("CSEARCH_EVENT_RETENTION_DAYS", "180"))
    )
    reranker_dir: str = field(
        default_factory=lambda: os.environ.get(
            "CSEARCH_RERANKER_DIR", "models/ms-marco-MiniLM-L6-v2-onnx"
        )
    )
    # Cost is LINEAR in this. 25 is the default because 25 is what was
    # MEASURED (+0.035 nDCG@10); deeper was not, and a number nobody measured is
    # not a default.
    # 0 = let onnxruntime decide, which means "every physical core". Worth
    # capping on a small box that runs background reindexing next to live
    # search, or one shared with other services -- VPS3 is both. Left at 0 by
    # default because the SAME embedder serves embed_query on the request path,
    # so a global cap trades query latency for indexing politeness and nothing
    # has measured that trade.
    onnx_intra_op_threads: int = field(
        default_factory=lambda: int(os.environ.get("CSEARCH_ONNX_THREADS", "0"))
    )
    rerank_depth: int = field(
        default_factory=lambda: int(os.environ.get("CSEARCH_RERANK_DEPTH", "25"))
    )
    semantic: bool = field(
        default_factory=lambda: os.environ.get("CSEARCH_SEMANTIC", "1") != "0"
    )
    capabilities: str | None = field(
        default_factory=lambda: os.environ.get("CSEARCH_CAPABILITIES")
    )
    license_key: str | None = field(
        default_factory=lambda: os.environ.get("CSEARCH_LICENSE_KEY")
    )
    art_rules_path: str | None = field(
        default_factory=lambda: os.environ.get("CSEARCH_ART_RULES_PATH")
    )
    experiment_spec: str | None = field(
        default_factory=lambda: os.environ.get("CSEARCH_EXPERIMENT_SPEC")
    )


def ensure_django_settings_env() -> None:
    """Ensure DJANGO_SETTINGS_MODULE points to the workbench settings."""
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "csearch.workbench.settings")
