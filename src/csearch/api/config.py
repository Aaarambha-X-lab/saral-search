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
    semantic: bool = field(
        default_factory=lambda: os.environ.get("CSEARCH_SEMANTIC", "1") != "0"
    )
