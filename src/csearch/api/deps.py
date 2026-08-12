import pathlib

from sqlalchemy import create_engine

from csearch.api.config import Settings
from csearch.feed.service import IngestService
from csearch.fragments.precedence import PrecedenceConfig
from csearch.fragments.store import FragmentStore
from csearch.index.solr import SolrAdapter
from csearch.model.enums import Domain
from csearch.query.runner import PipelineRunner
from csearch.query.spell import Vocabulary
from csearch.query.stages.navigate import NavigateStage
from csearch.query.stages.parse import ParseStage
from csearch.query.stages.present import PresentStage
from csearch.query.stages.retrieve import RetrieveStage
from csearch.query.stages.rules import RulesStage
from csearch.query.stages.spell import SpellStage
from csearch.query.stages.synonyms import SynonymStage
from csearch.rules.store import RuleStore, SynonymStore


class Services:
    """Process-wide singletons.

    The ONNX session is ~450 MB and takes seconds to load. Building it per
    request would turn every search into a timeout, so it is built once here and
    shared. Everything else is cheap but shares the same lifetime so there is
    one answer to "when does this get created".
    """

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or Settings()
        self.engine = create_engine(self.settings.dsn, future=True, pool_pre_ping=True)
        self.adapter = SolrAdapter(self.settings.solr_url)
        self.rules = RuleStore(self.engine)
        self.synonyms = SynonymStore(self.engine)

        self._ingest: IngestService | None = None
        self.embedder = None
        if self.settings.semantic:
            model_dir = pathlib.Path(self.settings.model_dir)
            if (model_dir / "model.onnx").exists():
                from csearch.enrich.embedder import TextEmbedder

                self.embedder = TextEmbedder(model_dir)

    def ingest(self) -> IngestService:
        """Feed ingestion, sharing this process's adapter and enrichers.

        The precedence order is currently one config for every tenant. That is a
        known simplification: precedence is genuinely per-tenant (whose PIM wins
        against whose ERP is a customer-specific answer), and it belongs in the
        rule store before a second tenant onboards.
        """
        if self._ingest is not None:
            # Cached because batch reports live on the instance. Building a new
            # service per request made GET /feed/status a permanent 404.
            return self._ingest

        precedence = PrecedenceConfig(
            order={d: ["pim", "erp", "wms", "amazon", "academy"] for d in Domain}
        )
        enrichers = []
        if self.embedder is not None:
            from csearch.enrich.orchestrator import EnrichmentOrchestrator

            enrichers = [EnrichmentOrchestrator([self.embedder])]
        self._ingest = IngestService(
            store=FragmentStore(self.engine),
            adapter=self.adapter,
            collection=self.settings.collection,
            precedence=precedence,
            enrichers=enrichers,
        )
        return self._ingest

    def vocabulary(self) -> Vocabulary:
        """Spelling vocabulary, read from the index.

        Deliberately NOT cached. A catalogue update changes the vocabulary, and
        a speller suggesting terms that no longer exist is worse than no speller.
        Measured at 0.9 ms over 40 documents; at catalogue scale this needs an
        explicit TTL -- add one when it shows up in latency, not before.
        """
        return Vocabulary.from_terms(
            self.adapter.terms("title_en", self.settings.collection)
        )

    def pipeline(self) -> PipelineRunner:
        """Stage ORDER is the design, not a list.

        parse    -> normalise before anything matches against it
        synonyms -> expand before rules read the query
        rules    -> shape the plan BEFORE retrieval executes it
        retrieve -> one branch, or two and fused if a vector is present
        navigate -> needs facet counts, so after retrieve
        spell    -> triggers on zero results, so after retrieve
        present  -> builds the layout last
        """
        return PipelineRunner(
            [
                ParseStage(),
                SynonymStage(self.synonyms),
                RulesStage(self.rules),
                RetrieveStage(self.adapter, self.settings.collection),
                NavigateStage(),
                SpellStage(self.vocabulary()),
                PresentStage(),
            ]
        )
