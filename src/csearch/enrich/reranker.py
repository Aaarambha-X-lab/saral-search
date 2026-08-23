import pathlib

import numpy as np
from tokenizers import Tokenizer

from csearch.enrich.onnx import build_session


class CrossEncoderReranker:
    """Reads query and document TOGETHER and emits one relevance score.

    Unlike the bi-encoder in `embedder.py`, nothing here can be precomputed:
    the score exists only for that exact (query, document) pair. That is the
    whole trade -- accuracy for reusability -- and it is why this runs over a
    retrieved pool of tens, never over the corpus.

    Cost is LINEAR in pool size, so pool depth is a latency dial, not a detail.
    Measured on this corpus (spec 3.9): depth 50 holds an Exact document for
    84.8% of queries and depth 10 already holds one for 79.6%, so going deeper
    buys +5.2pp for 5x the inference. Rerank shallow.
    """

    name = "cross_encoder"
    version = "ms-marco-MiniLM-L6-v2"

    def __init__(self, model_dir: pathlib.Path, batch_size: int = 32,
                 max_length: int = 256,
                 intra_op_threads: int | None = None) -> None:
        self._session, self.session_options = build_session(
            model_dir / "model.onnx", intra_op_threads
        )
        self._tok = Tokenizer.from_file(str(model_dir / "tokenizer.json"))
        self._tok.enable_padding()
        self._tok.enable_truncation(max_length=max_length)
        self._inputs = {i.name for i in self._session.get_inputs()}
        self._batch_size = batch_size

    def score(self, query: str, documents: list[str]) -> list[float]:
        """Relevance of each document to this query. Higher is better.

        The raw logit is returned, not a probability. Ranking only needs the
        ordering, and squashing through a sigmoid would compress the very
        differences at the top of the list that the ranking depends on.
        """
        if not documents:
            return []

        out: list[float] = []
        for start in range(0, len(documents), self._batch_size):
            chunk = documents[start : start + self._batch_size]
            # encode_batch with pairs: the tokenizer inserts [SEP] and sets
            # token_type_ids, which is what tells the model where the query
            # ends and the document begins.
            enc = self._tok.encode_batch([(query, d) for d in chunk])
            ids = np.array([e.ids for e in enc], dtype=np.int64)
            mask = np.array([e.attention_mask for e in enc], dtype=np.int64)
            feed = {"input_ids": ids, "attention_mask": mask}
            if "token_type_ids" in self._inputs:
                feed["token_type_ids"] = np.array(
                    [e.type_ids for e in enc], dtype=np.int64
                )
            logits = self._session.run(None, feed)[0]
            out.extend(float(x) for x in logits[:, 0])
        return out

    def rerank(self, query: str, documents: list[str]) -> list[int]:
        """Indices of `documents`, best first.

        Returns EVERY index. A reranker that dropped documents would be a
        filter, and would silently shrink a results page.
        """
        scores = self.score(query, documents)
        return sorted(range(len(documents)), key=lambda i: -scores[i])
