import pathlib

import numpy as np
from tokenizers import Tokenizer

from csearch.enrich.onnx import build_session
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

    def __init__(
        self,
        model_dir: pathlib.Path,
        batch_size: int = 128,
        intra_op_threads: int | None = None,
    ) -> None:
        self._session, self.session_options = build_session(
            model_dir / "model.onnx", intra_op_threads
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
        pooled = (hidden * m).sum(axis=1) / m.sum(axis=1)  # mean pooling, per model card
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
