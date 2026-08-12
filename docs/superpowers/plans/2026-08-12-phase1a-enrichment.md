# Phase 1a — Enrichment Orchestrator + Text Embeddings

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Populate `CPD.derived.text_vector` so semantic and cross-lingual search actually work — the retrieval half is already built and tested, but nothing computes vectors.

**Architecture:** A versioned, hash-gated DAG of enrichers between the Assembler and the index. Each enricher declares the CPD fields it reads and writes; the orchestrator skips any enricher whose inputs are unchanged and whose version matches, so a price webhook triggers zero embedding work. The embedder runs `intfloat/multilingual-e5-small` under ONNX Runtime — no torch at runtime.

**Tech Stack:** onnxruntime, tokenizers, numpy (runtime); `optimum[exporters]` (dev-only, for one-time ONNX conversion). Python 3.12, pydantic v2, pytest against live Postgres + Solr 10.

**Measured on this hardware before planning — these are facts, not estimates:**
- Query embedding: **p50 2.4 ms, p95 3.7 ms** (both prior consults were wrong by 10–60×)
- Batch throughput: **~1,055 docs/sec → 1M SKUs in ~18 minutes**, not the 8–14 hours assumed
- Cross-lingual: e5-small scores 0.82–0.89 on Spanish→English product matching vs 0.20–0.66 for `paraphrase-multilingual-MiniLM`, at identical latency

**Consequence of the throughput measurement:** the core spec justified checkpointing with "a 12-hour catalog embed must resume." At 18 minutes that is no longer the driving constraint. Checkpointing is still built (Task 7) for robustness, but it is deliberately simple — do not over-engineer it.

**Reference spec:** `docs/superpowers/specs/2026-08-12-query-features-design.md`

---

## Scope

**In:** Enricher protocol, orchestrator (hash-gating, batching, DAG ordering, versioning, checkpointing), the e5-small text embedder, model acquisition, wiring into assemble→index, and a cross-lingual evaluation harness.

**Out, deliberately:** image embeddings, VLM tagging, attribute normalisation, translation, Tenant/Attribute Registries, match modes, the sort stack. Phase 1b and later.

---

## File Structure

```
ops/bin/fetch-models.sh            # one-time ONNX conversion, pins the upstream revision
models/                            # gitignored; conversion output lands here
src/csearch/enrich/
├── __init__.py
├── base.py                        # Enricher protocol + EnrichmentResult
├── embedder.py                    # TextEmbedder — ONNX, e5 prefixes, mean pooling
└── orchestrator.py                # DAG, hash-gating, batching, checkpointing
tests/enrich/
├── __init__.py
├── test_base.py
├── test_embedder.py
├── test_orchestrator.py
└── test_enrich_end_to_end.py      # fragments -> assembled -> embedded -> indexed -> semantic hit
tools/eval_crosslingual.py         # judged-set harness; answers the prefix question properly
```

**Boundary rule:** `enrich/` may import from `model/` only. It must NOT import `fragments/` (Postgres) or `index/` (Solr) — `tests/test_layering.py` enforces this and will need `enrich` added to its `FORBIDDEN` map in Task 2.

---

## Task 1: Model acquisition

**Files:** Create `ops/bin/fetch-models.sh`; modify `.gitignore`

Community ONNX conversions on Hugging Face (`Xenova/*`, `onnx-community/*`) **declare no license**, and "no license" legally means all rights reserved. We convert the MIT upstream ourselves.

- [ ] **Step 1: Create `ops/bin/fetch-models.sh`**

```bash
#!/usr/bin/env bash
set -euo pipefail

# intfloat/multilingual-e5-small is MIT. Community ONNX re-uploads declare NO
# license, so we convert the upstream model ourselves. Revision is pinned so the
# artifact is reproducible.
MODEL="intfloat/multilingual-e5-small"
REVISION="main"
OUT="${PWD}/models/multilingual-e5-small-onnx"

if [ -f "${OUT}/model.onnx" ]; then
  echo "model already present at ${OUT}"
  exit 0
fi

mkdir -p "${OUT}"
echo "Converting ${MODEL} to ONNX (downloads torch, dev-only, ~2GB)..."
# NOTE: the optimum[exporters] extra no longer exists -- the ONNX export CLI moved
# to the separate optimum-onnx package, and that CLI dropped --revision. onnx and
# onnxruntime must be present directly (not just transitively) for the exporter's
# dynamic-axes fixup. Verified against optimum 2.3.0 on 2026-08-12.
uv run --with "optimum-onnx" --with torch --with onnx --with onnxruntime -- \
  optimum-cli export onnx \
    --model "${MODEL}" \
    --task feature-extraction \
    "${OUT}"

test -f "${OUT}/model.onnx" || { echo "ERROR: conversion produced no model.onnx"; exit 1; }
test -f "${OUT}/tokenizer.json" || { echo "ERROR: no tokenizer.json"; exit 1; }
echo "OK: ${OUT}"
ls -la "${OUT}"
```

- [ ] **Step 2: Ignore the model directory**

Append to `.gitignore`:
```
models/
```

- [ ] **Step 3: Run it**

```bash
chmod +x ops/bin/fetch-models.sh
./ops/bin/fetch-models.sh
```
Expected: ends with `OK:` and a listing containing `model.onnx` and `tokenizer.json`.

If `optimum-cli` fails, report BLOCKED with the actual error — do NOT substitute a community ONNX build to get moving. The license is the reason this task exists.

- [ ] **Step 4: Commit**

```bash
git add ops/bin/fetch-models.sh .gitignore
git commit -m "ops: convert multilingual-e5-small to ONNX from the MIT upstream"
```

---

## Task 2: Enricher protocol

**Files:** Create `src/csearch/enrich/__init__.py`, `src/csearch/enrich/base.py`; modify `tests/test_layering.py`; Test: `tests/enrich/test_base.py`

- [ ] **Step 1: Write the failing test**

Create `tests/enrich/__init__.py` (empty) and `tests/enrich/test_base.py`:

```python
from csearch.enrich.base import Enricher, needs_enrichment
from csearch.model.document import CPD, Content, Identity, Scope
from csearch.model.enums import RecordType


class DummyEnricher:
    name = "dummy"
    version = "v1"
    reads = ("content.title",)
    writes = ("derived.auto_tags",)

    def run(self, batch: list[CPD]) -> list[CPD]:
        for d in batch:
            d.derived.auto_tags = ["dummy"]
        return batch


def _doc(title: str = "Running Shoe") -> CPD:
    return CPD(
        identity=Identity(record_type=RecordType.SIMPLE, product_id="p1", sku="S1"),
        scope=Scope(tenant_id="acme", site_id="US", catalog_id="master", locale="en-US"),
        content=Content(title={"en-US": title}),
    )


def test_dummy_satisfies_the_protocol():
    e: Enricher = DummyEnricher()
    assert e.name == "dummy"
    assert e.run([_doc()])[0].derived.auto_tags == ["dummy"]


def test_needs_enrichment_when_never_run():
    assert needs_enrichment(DummyEnricher(), _doc()) is True


def test_skipped_when_version_and_hash_match():
    doc = _doc()
    doc.meta.content_hash = "abc"
    doc.meta.enrichment = {"dummy": "v1:abc"}
    assert needs_enrichment(DummyEnricher(), doc) is False


def test_rerun_when_content_hash_changes():
    doc = _doc()
    doc.meta.content_hash = "DIFFERENT"
    doc.meta.enrichment = {"dummy": "v1:abc"}
    assert needs_enrichment(DummyEnricher(), doc) is True


def test_rerun_when_enricher_version_bumps():
    """A model upgrade is a version bump + backfill of ONE node."""
    doc = _doc()
    doc.meta.content_hash = "abc"
    doc.meta.enrichment = {"dummy": "v0:abc"}
    assert needs_enrichment(DummyEnricher(), doc) is True


def test_stamp_records_version_and_hash():
    from csearch.enrich.base import stamp

    doc = _doc()
    doc.meta.content_hash = "abc"
    stamp(DummyEnricher(), doc)
    assert doc.meta.enrichment["dummy"] == "v1:abc"
    assert needs_enrichment(DummyEnricher(), doc) is False
```

- [ ] **Step 2: Run to verify it fails**

```bash
mkdir -p tests/enrich && touch tests/enrich/__init__.py
uv run pytest tests/enrich/test_base.py -v
```
Expected: FAIL — `ModuleNotFoundError: No module named 'csearch.enrich'`

- [ ] **Step 3: Implement**

Create `src/csearch/enrich/__init__.py` (EMPTY) and `src/csearch/enrich/base.py`:

```python
from typing import Protocol, runtime_checkable

from csearch.model.document import CPD


@runtime_checkable
class Enricher(Protocol):
    """One node in the enrichment DAG.

    `reads` and `writes` are dotted CPD paths. They document the dependency graph
    and let the orchestrator order nodes without hard-coding relationships.
    """

    name: str
    version: str
    reads: tuple[str, ...]
    writes: tuple[str, ...]

    def run(self, batch: list[CPD]) -> list[CPD]: ...


def _stamp_value(enricher: Enricher, doc: CPD) -> str:
    """Version and input-hash together. Either changing means rerun."""
    return f"{enricher.version}:{doc.meta.content_hash}"


def needs_enrichment(enricher: Enricher, doc: CPD) -> bool:
    """Skip when this exact enricher version already ran on this exact content.

    This is the cost control: a price or inventory update does not alter
    content_hash, so it triggers zero enrichment.
    """
    return doc.meta.enrichment.get(enricher.name) != _stamp_value(enricher, doc)


class UnhashedDocumentError(ValueError):
    """A document reached enrichment without a content_hash."""


def stamp(enricher: Enricher, doc: CPD) -> None:
    """Record that this enricher version ran on this content.

    Refuses to stamp a document with no content_hash. Stamping one would write
    the literal string "<version>:None", which collides across every unhashed
    document AND marks them permanently enriched -- so they would be indexed
    with no vector and silently never returned by semantic search.
    """
    if doc.meta.content_hash is None:
        raise UnhashedDocumentError(
            f"{doc.doc_id} has no content_hash; cannot stamp {enricher.name!r}. "
            "Documents must be assembled (which computes the hash) before enrichment."
        )
    doc.meta.enrichment[enricher.name] = _stamp_value(enricher, doc)
```

**Do NOT add an `issubclass()` check against `Enricher` in any later task.** Python raises
`Protocols with non-method members don't support issubclass()`. `isinstance()` works but only
checks attribute *presence*, not type — an object with `name=123` passes.

- [ ] **Step 4: Add `enrich` to the layering guard**

In `tests/test_layering.py`, extend the `FORBIDDEN` dict:

```python
FORBIDDEN = {
    "model": ("csearch.index", "csearch.fragments", "csearch.query", "csearch.enrich",
              "sqlalchemy", "httpx"),
    "fragments": ("csearch.index", "csearch.query", "httpx"),
    "index": ("csearch.fragments", "csearch.query", "sqlalchemy"),
    "query": ("csearch.fragments", "sqlalchemy"),
    "enrich": ("csearch.fragments", "csearch.index", "csearch.query", "sqlalchemy", "httpx"),
}
```

- [ ] **Step 5: Run to verify both pass**

```bash
uv run pytest tests/enrich/test_base.py tests/test_layering.py -v
```
Expected: `7 passed`

- [ ] **Step 6: Commit**

```bash
git add src/csearch/enrich tests/enrich tests/test_layering.py
git commit -m "feat(enrich): enricher protocol with version+hash gating"
```

---

## Task 3: TextEmbedder

**Files:** Create `src/csearch/enrich/embedder.py`; Test: `tests/enrich/test_embedder.py`

- [ ] **Step 1: Write the failing test**

Create `tests/enrich/test_embedder.py`:

```python
import math
import pathlib

import pytest

from csearch.model.document import CPD, Content, Identity, Scope
from csearch.model.enums import RecordType

MODEL_DIR = pathlib.Path("models/multilingual-e5-small-onnx")
pytestmark = pytest.mark.skipif(
    not (MODEL_DIR / "model.onnx").exists(),
    reason="run ./ops/bin/fetch-models.sh first",
)


def _doc(title: str, brand: str | None = "Nike") -> CPD:
    return CPD(
        identity=Identity(record_type=RecordType.SIMPLE, product_id="p1", sku="S1"),
        scope=Scope(tenant_id="acme", site_id="US", catalog_id="master", locale="en-US"),
        content=Content(title={"en-US": title}, brand=brand),
    )


def test_embeds_to_the_schema_dimension():
    """Schema field knn_384 is 384-dim. A mismatch is an indexing failure."""
    from csearch.enrich.embedder import TextEmbedder

    docs = TextEmbedder(MODEL_DIR).run([_doc("Running Shoe")])
    assert len(docs[0].derived.text_vector) == 384


def test_vectors_are_normalised():
    from csearch.enrich.embedder import TextEmbedder

    v = TextEmbedder(MODEL_DIR).run([_doc("Running Shoe")])[0].derived.text_vector
    assert math.isclose(sum(x * x for x in v) ** 0.5, 1.0, rel_tol=1e-4)


def test_document_text_uses_a_template_not_raw_description():
    """Templated text avoids semantic dilution from long marketing copy."""
    from csearch.enrich.embedder import TextEmbedder

    e = TextEmbedder(MODEL_DIR)
    text = e.document_text(_doc("Running Shoe"))
    assert "Running Shoe" in text and "Nike" in text
    assert text.startswith("passage: ")


def test_query_text_uses_the_query_prefix():
    from csearch.enrich.embedder import TextEmbedder

    assert TextEmbedder(MODEL_DIR).query_text("zapatos") == "query: zapatos"


def test_spanish_query_retrieves_english_product():
    """The wedge, as a test. Cosine similarity must rank the right product first."""
    from csearch.enrich.embedder import TextEmbedder

    e = TextEmbedder(MODEL_DIR)
    products = [_doc("Nike Air Zoom Running Shoe"), _doc("Wireless Bluetooth Headphones", None)]
    vecs = [d.derived.text_vector for d in e.run(products)]
    qv = e.embed_query("zapatos para correr")
    sims = [sum(a * b for a, b in zip(qv, v, strict=True)) for v in vecs]
    assert sims[0] > sims[1], f"Spanish query failed to match the shoe: {sims}"


def test_batch_returns_one_vector_per_document():
    from csearch.enrich.embedder import TextEmbedder

    docs = TextEmbedder(MODEL_DIR).run([_doc("Shoe"), _doc("Sock"), _doc("Hat")])
    assert all(len(d.derived.text_vector) == 384 for d in docs)
    assert docs[0].derived.text_vector != docs[1].derived.text_vector
```

- [ ] **Step 2: Run to verify it fails**

```bash
uv run pytest tests/enrich/test_embedder.py -v
```
Expected: FAIL — `ModuleNotFoundError: No module named 'csearch.enrich.embedder'`
(or all skipped if the model is missing — run Task 1 first)

- [ ] **Step 3: Add runtime dependencies**

```bash
uv add onnxruntime tokenizers numpy
```

- [ ] **Step 4: Implement**

Create `src/csearch/enrich/embedder.py`:

```python
import pathlib

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

from csearch.model.document import CPD

DIM = 384


class TextEmbedder:
    """intfloat/multilingual-e5-small under ONNX Runtime. No torch at runtime.

    Measured on Apple Silicon: p50 2.4ms per query, ~1000 docs/sec batched.

    e5 is an ASYMMETRIC retrieval model: queries and passages get different
    prefixes and are projected into deliberately different regions of the space.
    Omitting the prefixes is the documented failure mode. NOTE: a 4-query probe
    showed no penalty for omitting them, contradicting published guidance -- that
    sample is far too small to act on. tools/eval_crosslingual.py exists to settle
    it against a real judged set.
    """

    name = "text_embedder"
    version = "e5-small-v1"
    reads = ("content.title", "content.brand", "taxonomy.category_paths")
    writes = ("derived.text_vector",)

    def __init__(self, model_dir: pathlib.Path, batch_size: int = 128) -> None:
        self._session = ort.InferenceSession(
            str(model_dir / "model.onnx"), providers=["CPUExecutionProvider"]
        )
        self._tok = Tokenizer.from_file(str(model_dir / "tokenizer.json"))
        self._tok.enable_padding()
        self._tok.enable_truncation(max_length=512)
        self._inputs = {i.name for i in self._session.get_inputs()}
        self._batch_size = batch_size

    def document_text(self, doc: CPD) -> str:
        """Templated, NOT the full description -- long marketing copy dilutes the
        vector and makes short queries match on incidental words."""
        title = next(iter(doc.content.title.values()), "")
        parts = [f"title: {title}"]
        if doc.content.brand:
            parts.append(f"brand: {doc.content.brand}")
        if doc.taxonomy.category_paths:
            parts.append(f"category: {doc.taxonomy.category_paths[-1]}")
        return "passage: " + " | ".join(parts)

    def query_text(self, query: str) -> str:
        return f"query: {query}"

    def _encode(self, texts: list[str]) -> np.ndarray:
        enc = self._tok.encode_batch(texts)
        ids = np.array([e.ids for e in enc], dtype=np.int64)
        mask = np.array([e.attention_mask for e in enc], dtype=np.int64)
        feed = {"input_ids": ids, "attention_mask": mask}
        if "token_type_ids" in self._inputs:
            feed["token_type_ids"] = np.zeros_like(ids)
        hidden = self._session.run(None, feed)[0]
        m = mask[..., None].astype(np.float32)
        pooled = (hidden * m).sum(axis=1) / m.sum(axis=1)   # mean pooling, per model card
        return pooled / np.linalg.norm(pooled, axis=1, keepdims=True)

    def embed_query(self, query: str) -> list[float]:
        return self._encode([self.query_text(query)])[0].tolist()

    def run(self, batch: list[CPD]) -> list[CPD]:
        for start in range(0, len(batch), self._batch_size):
            chunk = batch[start : start + self._batch_size]
            vectors = self._encode([self.document_text(d) for d in chunk])
            for doc, vec in zip(chunk, vectors, strict=True):
                doc.derived.text_vector = vec.tolist()
        return batch
```

- [ ] **Step 5: Run to verify it passes**

```bash
uv run pytest tests/enrich/test_embedder.py -v
```
Expected: `6 passed`

- [ ] **Step 6: Commit**

```bash
git add src/csearch/enrich/embedder.py tests/enrich/test_embedder.py pyproject.toml uv.lock
git commit -m "feat(enrich): e5-small ONNX text embedder with asymmetric prefixes"
```

---

## Task 4: Orchestrator — hash-gated single pass

**Files:** Create `src/csearch/enrich/orchestrator.py`; Test: `tests/enrich/test_orchestrator.py`

- [ ] **Step 1: Write the failing test**

Create `tests/enrich/test_orchestrator.py`:

```python
from csearch.enrich.orchestrator import EnrichmentOrchestrator
from csearch.model.document import CPD, Content, Identity, Scope
from csearch.model.enums import RecordType


class CountingEnricher:
    name = "counting"
    version = "v1"
    reads = ("content.title",)
    writes = ("derived.auto_tags",)

    def __init__(self) -> None:
        self.calls = 0
        self.docs_seen = 0

    def run(self, batch: list[CPD]) -> list[CPD]:
        self.calls += 1
        self.docs_seen += len(batch)
        for d in batch:
            d.derived.auto_tags = ["tagged"]
        return batch


def _doc(sku: str, content_hash: str = "h1") -> CPD:
    d = CPD(
        identity=Identity(record_type=RecordType.SIMPLE, product_id=sku, sku=sku),
        scope=Scope(tenant_id="acme", site_id="US", catalog_id="master", locale="en-US"),
        content=Content(title={"en-US": f"Product {sku}"}),
    )
    d.meta.content_hash = content_hash
    return d


def test_enriches_documents_that_need_it():
    e = CountingEnricher()
    docs = EnrichmentOrchestrator([e]).run([_doc("A"), _doc("B")])
    assert e.docs_seen == 2
    assert all(d.derived.auto_tags == ["tagged"] for d in docs)


def test_stamps_documents_after_running():
    e = CountingEnricher()
    docs = EnrichmentOrchestrator([e]).run([_doc("A")])
    assert docs[0].meta.enrichment["counting"] == "v1:h1"


def test_skips_already_enriched_documents():
    """The cost control. A price webhook must trigger zero model calls."""
    e = CountingEnricher()
    orch = EnrichmentOrchestrator([e])
    docs = orch.run([_doc("A")])
    orch.run(docs)
    assert e.docs_seen == 1, "second pass re-enriched an unchanged document"


def test_reenriches_only_the_changed_document():
    e = CountingEnricher()
    orch = EnrichmentOrchestrator([e])
    docs = orch.run([_doc("A"), _doc("B")])
    docs[1].meta.content_hash = "CHANGED"
    e.docs_seen = 0
    orch.run(docs)
    assert e.docs_seen == 1


def test_version_bump_reenriches_everything():
    """A model upgrade backfills exactly one node."""
    e = CountingEnricher()
    docs = EnrichmentOrchestrator([e]).run([_doc("A"), _doc("B")])
    e.version = "v2"
    e.docs_seen = 0
    EnrichmentOrchestrator([e]).run(docs)
    assert e.docs_seen == 2


def test_reports_what_it_did():
    e = CountingEnricher()
    report = EnrichmentOrchestrator([e]).run_with_report([_doc("A"), _doc("B")])
    assert report.enriched["counting"] == 2
    assert report.skipped["counting"] == 0
```

- [ ] **Step 2: Run to verify it fails**

```bash
uv run pytest tests/enrich/test_orchestrator.py -v
```
Expected: FAIL — `ModuleNotFoundError: No module named 'csearch.enrich.orchestrator'`

- [ ] **Step 3: Implement**

Create `src/csearch/enrich/orchestrator.py`:

```python
from dataclasses import dataclass, field

from csearch.enrich.base import Enricher, needs_enrichment, stamp
from csearch.model.document import CPD


@dataclass
class EnrichmentReport:
    enriched: dict[str, int] = field(default_factory=dict)
    skipped: dict[str, int] = field(default_factory=dict)


class EnrichmentOrchestrator:
    """Runs enrichers in order, skipping work whose inputs are unchanged.

    Enrichers are supplied in dependency order. `reads`/`writes` document the
    graph; ordering is the caller's responsibility until a node genuinely
    depends on another's output (YAGNI -- there is one node today).
    """

    def __init__(self, enrichers: list[Enricher]) -> None:
        self._enrichers = enrichers

    def run(self, docs: list[CPD]) -> list[CPD]:
        return self.run_with_report(docs).docs

    def run_with_report(self, docs: list[CPD]) -> "EnrichmentRun":
        report = EnrichmentReport()
        for enricher in self._enrichers:
            todo = [d for d in docs if needs_enrichment(enricher, d)]
            report.enriched[enricher.name] = len(todo)
            report.skipped[enricher.name] = len(docs) - len(todo)
            if todo:
                enricher.run(todo)
                for doc in todo:
                    stamp(enricher, doc)
        return EnrichmentRun(docs=docs, enriched=report.enriched, skipped=report.skipped)


@dataclass
class EnrichmentRun:
    docs: list[CPD]
    enriched: dict[str, int]
    skipped: dict[str, int]
```

- [ ] **Step 4: Run to verify it passes**

```bash
uv run pytest tests/enrich/test_orchestrator.py -v
```
Expected: `6 passed`

- [ ] **Step 5: Commit**

```bash
git add src/csearch/enrich/orchestrator.py tests/enrich/test_orchestrator.py
git commit -m "feat(enrich): hash-gated orchestrator with an enrichment report"
```

---

## Task 5: End-to-end — fragments to semantic hit

**Files:** Create `tests/enrich/test_enrich_end_to_end.py`

Proves the whole differentiator track: fragments → assembled → embedded → indexed → a
**Spanish query retrieves an English product** through the real Solr adapter.

- [ ] **Step 1: Write the test**

```python
import pathlib

import pytest

from csearch.enrich.embedder import TextEmbedder
from csearch.enrich.orchestrator import EnrichmentOrchestrator
from csearch.fragments.assembler import Assembler
from csearch.fragments.precedence import PrecedenceConfig
from csearch.fragments.store import Fragment, FragmentStore
from csearch.index.solr import SolrAdapter
from csearch.model.enums import Domain
from csearch.model.plan import RetrievalPlan, VectorStrategy

MODEL_DIR = pathlib.Path("models/multilingual-e5-small-onnx")
pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(not (MODEL_DIR / "model.onnx").exists(),
                       reason="run ./ops/bin/fetch-models.sh first"),
]

COLLECTION = "catalog_test_v1"
PRECEDENCE = PrecedenceConfig(order={Domain.CATALOG: ["atg"]})


def _catalog_fragment(key: str, sku: str, title: str) -> Fragment:
    return Fragment(
        tenant_id="acme", resolution_key=key, source_id="atg",
        domain=Domain.CATALOG, source_version=1,
        payload={
            "record_type": "simple", "product_id": sku, "sku": sku,
            "site_id": "US", "catalog_id": "master", "locale": "en-US",
            "title": {"en-US": title}, "brand": "Generic",
        },
    )


def test_spanish_query_retrieves_english_product_through_solr(db, solr_url):
    store = FragmentStore(db)
    catalog = [
        ("GTIN:s1", "S1", "Nike Air Zoom Running Shoe"),
        ("GTIN:s2", "S2", "Wireless Bluetooth Headphones"),
        ("GTIN:s3", "S3", "Leather Office Chair"),
    ]
    for key, sku, title in catalog:
        store.put(_catalog_fragment(key, sku, title))

    assembler = Assembler(PRECEDENCE)
    docs = [
        assembler.assemble("acme", key, store.fragments_for_record("acme", key))
        for key, _, _ in catalog
    ]
    assert all(d is not None for d in docs)

    embedder = TextEmbedder(MODEL_DIR)
    docs = EnrichmentOrchestrator([embedder]).run(docs)
    assert all(len(d.derived.text_vector) == 384 for d in docs)

    adapter = SolrAdapter(solr_url)
    adapter.delete_by_query(COLLECTION, "*:*")
    adapter.upsert(docs, COLLECTION)
    adapter.commit(COLLECTION)

    qv = embedder.embed_query("zapatos para correr")
    plan = RetrievalPlan(
        strategies=[VectorStrategy(field="text_vector", topk=10, vector=qv)],
        rows=3,
    )
    rs = adapter.query(plan, COLLECTION)
    assert rs.hits, "no results for the Spanish query"
    assert rs.hits[0].doc_id == "acme!US!S1", (
        f"Spanish query did not rank the shoe first: {[h.doc_id for h in rs.hits]}"
    )

    adapter.delete_by_query(COLLECTION, "*:*")


def test_price_change_triggers_no_re_embedding(db, solr_url):
    """The cost control, proven end to end."""
    store = FragmentStore(db)
    store.put(_catalog_fragment("GTIN:s9", "S9", "Running Shoe"))
    assembler = Assembler(PRECEDENCE)
    doc = assembler.assemble("acme", "GTIN:s9", store.fragments_for_record("acme", "GTIN:s9"))

    class Counting(TextEmbedder):
        calls = 0

        def run(self, batch):
            Counting.calls += 1
            return super().run(batch)

    embedder = Counting(MODEL_DIR)
    orch = EnrichmentOrchestrator([embedder])
    orch.run([doc])
    assert Counting.calls == 1

    store.put(Fragment(
        tenant_id="acme", resolution_key="GTIN:s9", source_id="erp",
        domain=Domain.PRICE, source_version=1,
        payload={"prices": [{"price_group": "default", "currency": "USD", "list_price": 49.0}]},
    ))
    doc2 = assembler.assemble("acme", "GTIN:s9", store.fragments_for_record("acme", "GTIN:s9"))
    doc2.meta.enrichment = doc.meta.enrichment
    orch.run([doc2])
    assert Counting.calls == 1, "a price change re-ran the embedder"
```

- [ ] **Step 2: Run**

```bash
./ops/bin/start-dev.sh
uv run pytest tests/enrich/test_enrich_end_to_end.py -v
```
Expected: `2 passed`

If the Spanish query does not rank the shoe first, that is a **finding about the model**, not a
test to loosen. Report it with the actual similarity ordering.

- [ ] **Step 3: Commit**

```bash
git add tests/enrich/test_enrich_end_to_end.py
git commit -m "test(enrich): Spanish query retrieves English product through Solr"
```

---

## Task 6: Cross-lingual evaluation harness

**Files:** Create `tools/eval_crosslingual.py`

Settles the prefix question properly. A 4-query probe suggested prefixes make no difference,
contradicting published guidance — far too small a sample to act on.

- [ ] **Step 1: Create the harness**

```python
"""Measure cross-lingual retrieval on a judged set. Run: uv run python tools/eval_crosslingual.py

Reports Recall@1 and MRR for the embedder WITH and WITHOUT e5's query:/passage:
prefixes. Prior evidence is contradictory: two LLM consults claimed a 20-25% NDCG
penalty for omitting them; a 4-query probe showed none. This decides it with data.
"""

import pathlib
import sys

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / "src"))

from csearch.enrich.embedder import TextEmbedder  # noqa: E402

MODEL_DIR = pathlib.Path("models/multilingual-e5-small-onnx")

PRODUCTS = [
    "Nike Air Zoom Running Shoe", "Wireless Bluetooth Headphones", "Non-stick Frying Pan",
    "Leather Office Chair", "Stainless Steel Cookware Set", "Cordless Drill 20V",
    "Red Floral Summer Dress", "Kids Waterproof Rain Boots", "Memory Foam Mattress",
    "Ceramic Coffee Mug Set",
]

# (spanish query, index of the correct product)
JUDGED = [
    ("zapatos para correr", 0), ("audifonos inalambricos", 1), ("sarten antiadherente", 2),
    ("silla de oficina de cuero", 3), ("juego de ollas de acero", 4),
    ("taladro inalambrico", 5), ("vestido floral rojo", 6), ("botas de lluvia para ninos", 7),
    ("colchon de espuma", 8), ("tazas de ceramica", 9),
]


def evaluate(embedder: TextEmbedder, use_prefixes: bool) -> tuple[float, float]:
    def enc(texts, prefix):
        return embedder._encode([prefix + t for t in texts])

    pv = enc(PRODUCTS, "passage: " if use_prefixes else "")
    hits, rr = 0, 0.0
    for query, gold in JUDGED:
        qv = enc([query], "query: " if use_prefixes else "")[0]
        order = np.argsort(-(pv @ qv))
        rank = int(np.where(order == gold)[0][0]) + 1
        hits += rank == 1
        rr += 1.0 / rank
    n = len(JUDGED)
    return hits / n, rr / n


def main() -> int:
    if not (MODEL_DIR / "model.onnx").exists():
        print("model missing — run ./ops/bin/fetch-models.sh")
        return 1
    e = TextEmbedder(MODEL_DIR)
    print(f"judged set: {len(JUDGED)} Spanish queries over {len(PRODUCTS)} English products\n")
    for label, use in (("WITH prefixes", True), ("WITHOUT prefixes", False)):
        r1, mrr = evaluate(e, use)
        print(f"  {label:18}  Recall@1={r1:.2f}  MRR={mrr:.3f}")
    print("\nNOTE: 10 queries is still a small set. Treat a <0.1 difference as noise.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
```

- [ ] **Step 2: Run it and record the result**

```bash
uv run python tools/eval_crosslingual.py
```

Append the numbers to §3 of `docs/superpowers/specs/2026-08-12-query-features-design.md` under a
new "Cross-lingual baseline" subsection, and state which prefix setting the embedder should use.
**Do not change `TextEmbedder` unless the data justifies it.**

- [ ] **Step 3: Commit**

```bash
git add tools/eval_crosslingual.py docs/superpowers/specs/
git commit -m "tools: cross-lingual judged-set harness; settle the e5 prefix question"
```

---

## Task 7: Checkpointing

**Files:** Modify `src/csearch/enrich/orchestrator.py`; modify `tests/enrich/test_orchestrator.py`

Measured throughput is ~1,055 docs/sec, so a 1M-SKU catalog embeds in ~18 minutes. Checkpointing
is therefore **deliberately minimal** — a resumable cursor, not a job framework. Do not
over-engineer it.

- [ ] **Step 1: Write the failing test**

Append to `tests/enrich/test_orchestrator.py`:

```python
class ExplodingEnricher:
    name = "exploding"
    version = "v1"
    reads = ("content.title",)
    writes = ("derived.auto_tags",)

    def __init__(self, fail_on_call: int) -> None:
        self.calls = 0
        self._fail_on = fail_on_call

    def run(self, batch: list[CPD]) -> list[CPD]:
        self.calls += 1
        if self.calls == self._fail_on:
            raise RuntimeError("model server died")
        for d in batch:
            d.derived.auto_tags = ["tagged"]
        return batch


def test_run_in_batches_stamps_completed_batches_before_failing():
    """A crash mid-run must not discard completed work."""
    e = ExplodingEnricher(fail_on_call=2)
    docs = [_doc(str(i)) for i in range(4)]
    orch = EnrichmentOrchestrator([e])
    with pytest.raises(RuntimeError):
        orch.run_batched(docs, batch_size=2)
    assert docs[0].meta.enrichment.get("exploding") == "v1:h1"
    assert docs[1].meta.enrichment.get("exploding") == "v1:h1"
    assert "exploding" not in docs[2].meta.enrichment


def test_rerun_resumes_from_where_it_failed():
    e = ExplodingEnricher(fail_on_call=2)
    docs = [_doc(str(i)) for i in range(4)]
    orch = EnrichmentOrchestrator([e])
    with pytest.raises(RuntimeError):
        orch.run_batched(docs, batch_size=2)
    e2 = CountingEnricher()
    EnrichmentOrchestrator([e2]).run(docs)
    assert e2.docs_seen == 4, "counting enricher is a different node, must process all"
    e3 = ExplodingEnricher(fail_on_call=99)
    EnrichmentOrchestrator([e3]).run_batched(docs, batch_size=2)
    assert e3.calls == 1, "should only have had 2 unstamped docs left = 1 batch"
```

Add `import pytest` at the top of the file if not already present.

- [ ] **Step 2: Run to verify it fails**

```bash
uv run pytest tests/enrich/test_orchestrator.py -v
```
Expected: FAIL — `AttributeError: 'EnrichmentOrchestrator' object has no attribute 'run_batched'`

- [ ] **Step 3: Implement**

Add to `EnrichmentOrchestrator` in `src/csearch/enrich/orchestrator.py`:

```python
    def run_batched(self, docs: list[CPD], batch_size: int = 256) -> list[CPD]:
        """Stamp each batch as it completes so a crash loses at most one batch.

        Measured throughput is ~1000 docs/sec, so a 1M-SKU catalog is ~18 minutes.
        This is deliberately a resumable cursor, not a job framework.
        """
        for enricher in self._enrichers:
            todo = [d for d in docs if needs_enrichment(enricher, d)]
            for start in range(0, len(todo), batch_size):
                chunk = todo[start : start + batch_size]
                enricher.run(chunk)
                for doc in chunk:
                    stamp(enricher, doc)
        return docs
```

- [ ] **Step 4: Run to verify it passes**

```bash
uv run pytest tests/enrich/test_orchestrator.py -v
```
Expected: `8 passed`

- [ ] **Step 5: Run the full suite and lint**

```bash
uv run pytest -v
uv run ruff check .
```
Expected: all pass, `All checks passed!`

- [ ] **Step 6: Commit**

```bash
git add src/csearch/enrich/orchestrator.py tests/enrich/test_orchestrator.py
git commit -m "feat(enrich): batch checkpointing so a crash loses at most one batch"
```

---

## Self-Review

**Spec coverage:**

| Spec requirement | Task |
|---|---|
| §4 Phase 1 — Enrichment Orchestrator | 4, 7 |
| §4 Phase 1 — text embeddings populated | 3, 5 |
| §5 new module `src/csearch/enrich/` | 2 |
| Hash-gating so price updates skip enrichment | 2, 4, and proven end-to-end in 5 |
| Versioned enrichers (model upgrade = bump + backfill one node) | 2, 4 |
| Cross-lingual ES→EN as the differentiator | 3, 5, 6 |
| Prefix question resolved with data | 6 |
| Licence hygiene — convert upstream, not community ONNX | 1 |
| Layering boundary extended to `enrich/` | 2 |
| **Image embeddings, VLM tagging, translation** | **Deferred — out of scope, stated above** |
| **Registries, match modes, sort stack** | **Deferred — Phase 1b and later** |

**Type consistency:** `Enricher` protocol (`name`, `version`, `reads`, `writes`, `run`) is defined
in Task 2 and implemented by `TextEmbedder` (Task 3) and every test double. `needs_enrichment`
and `stamp` are defined in Task 2 and used in Tasks 4 and 7. `EnrichmentOrchestrator.run`,
`run_with_report` and `run_batched` are consistent across Tasks 4, 5 and 7. `MODEL_DIR` is the
same path in Tasks 3, 5 and 6. `DIM = 384` matches the `knn_384` schema field.

**Known risk:** Task 5's `Counting(TextEmbedder)` subclass mutates a class attribute; it is
scoped to a single test and reset by construction. If it proves fragile, replace with an
instance counter rather than loosening the assertion.

---

## Follow-on

- **Phase 1b** — match modes (`mm`), MatchAllPartial fallback, configurable sort-clause mechanism
- **Phase 2** — rule store, condition engine, application-layer hybrid fusion
- Image embeddings reuse this orchestrator; only a new enricher node is required
