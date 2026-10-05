from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

_QUESTION_STARTS = {
    "how", "does", "do", "can", "is", "are", "what", "which",
    "will", "fit", "compatible", "compare", "size", "why", "where",
}

_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+")


@dataclass(frozen=True)
class SmartSnippet:
    answer: str
    source_doc_id: str
    confidence: float
    evidence_text: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "answer": self.answer,
            "source_doc_id": self.source_doc_id,
            "confidence": round(self.confidence, 2),
            "evidence": self.evidence_text,
        }


class ExtractiveQAReader:
    """Extracts direct answer snippets for technical specifications and question-intent queries.

    Zero Hallucination: The answer is strictly an exact, verified substring extracted
    directly from the candidate document's catalogue text.
    """

    def __init__(self, min_query_tokens: int = 2, min_confidence: float = 0.40) -> None:
        self._min_tokens = min_query_tokens
        self._min_conf = min_confidence

    def is_question_intent(self, query: str) -> bool:
        q = (query or "").strip().lower()
        tokens = q.split()
        if len(tokens) < self._min_tokens:
            return False
        if "?" in q:
            return True
        first_token = tokens[0].rstrip("?!,.:;")
        if first_token in _QUESTION_STARTS:
            return True
        return any(t in tokens for t in ("compatible", "compatibility", "fits"))

    def extract_snippet(
        self,
        query: str,
        candidate_doc_id: str,
        document_text: str,
    ) -> SmartSnippet | None:
        if not self.is_question_intent(query) or not document_text:
            return None

        # Clean query tokens for keyword overlap scoring
        stopwords = {
            "a", "an", "the", "is", "are", "does", "do", "can",
            "how", "to", "what", "for", "in", "on", "of", "with",
        }
        query_words = {
            w.lower()
            for w in re.findall(r"\w+", query)
            if w.lower() not in stopwords
        }
        if not query_words:
            return None

        sentences = _SENTENCE_SPLIT.split(document_text.strip())
        best_sentence = ""
        best_score = 0.0

        for sentence in sentences:
            s_clean = sentence.strip()
            if len(s_clean) < 15:
                continue
            s_words = {w.lower() for w in re.findall(r"\w+", s_clean)}
            matches = query_words.intersection(s_words)
            if not matches:
                continue

            # Jaccard / token overlap
            score = len(matches) / (len(query_words) + 0.5)
            # Favor concise informative sentences under 250 characters
            if len(s_clean) > 250:
                score *= 0.8

            if score > best_score:
                best_score = score
                best_sentence = s_clean

        if best_score < self._min_conf or not best_sentence:
            return None

        return SmartSnippet(
            answer=best_sentence,
            source_doc_id=candidate_doc_id,
            confidence=min(1.0, best_score),
            evidence_text=best_sentence,
        )
