import pathlib

from sqlalchemy import create_engine

from csearch.api.config import Settings
from csearch.audit.log import PostgresAuditLog
from csearch.auth.service import AuthService
from csearch.auth.store import PostgresApiKeyStore
from csearch.events.service import EventService
from csearch.events.store import PostgresEventStore
from csearch.experience.registry import default_registry
from csearch.experience.repository import PageRepository
from csearch.experience.service import PageService
from csearch.experience.store import PostgresPageStore
from csearch.feed.service import IngestService
from csearch.fragments.precedence import PrecedenceConfig
from csearch.fragments.store import FragmentStore
from csearch.index.solr import SolrAdapter
from csearch.model.enums import Domain
from csearch.observe.querylog import PostgresQueryLog
from csearch.observe.ratelimit import RateLimiter
from csearch.query.attributes import discover
from csearch.query.runner import PipelineRunner
from csearch.query.spell import Vocabulary
from csearch.query.stages.attributes import AttributeResolveStage
from csearch.query.stages.constraints import ConstraintStage
from csearch.query.stages.navigate import NavigateStage
from csearch.query.stages.page import PageStage
from csearch.query.stages.parse import ParseStage
from csearch.query.stages.present import PresentStage
from csearch.query.stages.rerank import RerankStage
from csearch.query.stages.retrieve import RetrieveStage
from csearch.query.stages.rules import RulesStage
from csearch.query.stages.spell import SpellStage
from csearch.query.stages.synonyms import SynonymStage
from csearch.registry.store import AttributeRegistryStore
from csearch.rules.store import RuleStore, SynonymStore

_INSTANCE: "Services | None" = None


def get_services() -> "Services":
    """The one Services for this process.

    Lives here rather than in api/app.py because there are now TWO front ends in
    the same process -- FastAPI and the mounted Wagtail workbench -- and each
    keeping its own singleton would mean two SQLAlchemy engines, two connection
    pools and two 450 MB ONNX sessions. The workbench calls this through
    workbench/services.py; app.py calls it through its own `services()`.

    Lazy rather than at import, so `manage.py migrate` and `collectstatic` do not
    need Solr or the model directory to exist.
    """
    global _INSTANCE
    if _INSTANCE is None:
        _INSTANCE = Services(Settings())
    return _INSTANCE


def set_services(services: "Services | None") -> None:
    """Replace the process-wide Services. For TESTS and nothing else.

    An explicit function rather than letting callers assign a module attribute:
    when the singleton moved here from api/app.py, `tests/api/conftest.py` went
    on setting `app_module._services`, which nothing read any more. The suite
    stayed green because the ambient Services happened to be built from the same
    dev defaults the fixture asked for -- so the tests were not exercising the
    fixture's configuration at all, and would not have noticed if it were wrong.

    tests/api/test_services_override.py fails if this stops taking effect.
    """
    global _INSTANCE
    _INSTANCE = services


def reset_services() -> None:
    """Drop the override so the next caller builds from the environment again."""
    set_services(None)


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
        self.adapter = SolrAdapter(
            self.settings.solr_url,
            user=self.settings.solr_user,
            password=self.settings.solr_password,
        )
        self.audit = PostgresAuditLog(self.engine)
        # Telemetry, deliberately separate from the audit trail: best effort,
        # and never allowed to fail a shopper's search.
        self.query_log = PostgresQueryLog(self.engine)
        self.events = EventService(
            PostgresEventStore(self.engine), pepper=self.settings.event_pepper
        )
        self.rate_limiter = RateLimiter(
            default_per_minute=self.settings.rate_limit_per_minute
        )
        self.registry = AttributeRegistryStore(self.engine, audit=self.audit)
        self.rules = RuleStore(self.engine, audit=self.audit)
        self.synonyms = SynonymStore(self.engine, audit=self.audit)
        # Typed as the Protocol, not the class, so replacing the backing store
        # is a one-line change here and nothing downstream moves.
        self.pages: PageRepository = PostgresPageStore(self.engine, audit=self.audit)
        # The ONE validated write path. Every writer -- the API and the
        # workbench -- goes through this rather than touching `pages` directly.
        self.page_service = PageService(self.pages, default_registry())
        # Credential verification. Every API request goes through this; the
        # workbench uses its Django session instead (spec D2).
        self.auth = AuthService(PostgresApiKeyStore(self.engine, audit=self.audit))

        self._ingest: IngestService | None = None
        self.embedder = None
        self.reranker = None
        if self.settings.semantic:
            model_dir = pathlib.Path(self.settings.model_dir)
            if (model_dir / "model.onnx").exists():
                from csearch.enrich.embedder import TextEmbedder

                self.embedder = TextEmbedder(model_dir)

        # Loaded only if the model is on disk, the same arrangement as the
        # embedder: a deployment that does not want to pay ~9x latency simply
        # does not ship the model, and the service still starts.
        rerank_dir = pathlib.Path(self.settings.reranker_dir)
        if (rerank_dir / "model.onnx").exists():
            from csearch.enrich.reranker import CrossEncoderReranker

            self.reranker = CrossEncoderReranker(rerank_dir)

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
        # The ONE place that knows both the registry store and the preparer.
        # enrich/ may not import sqlalchemy, so this callable is the seam.
        from csearch.enrich.prepare import DocumentPreparer

        classifier = None
        if self.embedder is not None:
            from csearch.enrich.classify import ZeroShotClassifier

            classifier = ZeroShotClassifier(self.embedder)

        preparer = DocumentPreparer(
            policy_resolver=lambda tenant_id, product_type, category_paths:
                self.registry.policy_for(tenant_id, product_type, category_paths),
            classifier=classifier,
        )
        self._ingest = IngestService(
            store=FragmentStore(self.engine),
            adapter=self.adapter,
            collection=self.settings.collection,
            precedence=precedence,
            enrichers=enrichers,
            preparer=preparer,
        )
        return self._ingest

    def fast_lane(self, tenant_id: str):
        """Lane B, per tenant.

        Built per request rather than cached, because the watermark namespace is
        the tenant and a cached lane would carry another tenant's. The
        underlying store and adapter are shared, so this costs an object.
        """
        from csearch.feed.fast_lane import FastLane
        from csearch.feed.watermark import WatermarkStore

        return FastLane(self.adapter, self.settings.collection,
                        WatermarkStore(self.engine), tenant_id)

    def relation_lane(self, tenant_id: str):
        """Cached per tenant: the boundary rule needs the PREVIOUS side of the
        boundary, and a lane rebuilt per request is permanently unseeded, so it
        would never patch anything."""
        from csearch.feed.bundles import BundleDependencyStore
        from csearch.feed.relations import RelationLane

        if not hasattr(self, "_relation_lanes"):
            self._relation_lanes: dict = {}
        if tenant_id not in self._relation_lanes:
            self._relation_lanes[tenant_id] = RelationLane(
                self.adapter, self.settings.collection,
                BundleDependencyStore(self.engine), tenant_id)
        return self._relation_lanes[tenant_id]

    def capability_contract(self, tenant_id: str):
        """What this deployment can do, for THIS tenant.

        Built per request rather than cached: the facet list comes from the
        tenant's registry, and a cached contract would advertise one tenant's
        facets to another. The schema fetch behind it is cached on the adapter.
        """
        from csearch.capability.contract import build_contract

        parts = self.adapter._field_flags(self.settings.collection)
        try:
            facets = self.registry.policy_for(tenant_id).facet_fields or None
        except Exception:  # noqa: BLE001 -- a registry outage must not 500 this
            facets = None
        return build_contract(*parts, facet_fields=facets)

    def recommender(self, tenant_id: str, limit: int = 2000):
        """Built from Postgres, like the readiness report.

        ⚠️ Loads the catalogue into memory, which is fine at 5,000 products and
        wrong at a million -- at which point this becomes a similarity table
        precomputed during Lane A. Bounded and honest rather than silently slow.
        """
        from csearch.recommend.engine import Recommender

        svc = self.ingest()
        keys = svc._store.resolution_keys(tenant_id)[:limit]
        docs = [d for k in keys if (d := svc.assemble_one(tenant_id, k)) is not None]
        return Recommender(docs)

    def readiness_report(self, tenant_id: str, limit: int = 500) -> dict:
        """Which governed attributes the catalogue is missing, and where.

        Assembles from Postgres rather than reading Solr: the question is what
        the CANONICAL document lacks, and a projection that dropped a field
        would make the catalogue look complete when it is not.

        Bounded by `limit` because this is a merchandiser report, not a shopper
        path -- and a report that silently scans a million products is a report
        that times out. The bound is REPORTED, so a partial answer never reads
        as a whole one.
        """
        from csearch.registry.readiness import catalogue_gaps, readiness_for

        svc = self.ingest()
        keys = svc._store.resolution_keys(tenant_id)[:limit]
        policy = self.registry.policy_for(tenant_id)

        reports = []
        for key in keys:
            doc = svc.assemble_one(tenant_id, key)
            if doc is not None:
                reports.append(readiness_for(doc, policy))

        gaps = catalogue_gaps(reports)
        return {
            "products_examined": len(reports),
            "products_total": len(svc._store.resolution_keys(tenant_id)),
            "truncated": len(keys) < len(svc._store.resolution_keys(tenant_id)),
            "ready": sum(1 for r in reports if r.ready),
            "gaps": [{"attribute": g.key, "missing_from": g.missing_from,
                      "share": g.share} for g in gaps],
            "worst_products": [
                {"doc_id": r.doc_id, "missing": r.missing}
                for r in sorted(reports, key=lambda r: len(r.missing),
                                reverse=True)[:20]
                if r.missing
            ],
        }

    def agent_tools(self, tenant_id: str):
        from csearch.capability.tools import tool_definitions

        return tool_definitions(self.capability_contract(tenant_id))

    def suggester(self):
        """Uncached: it holds no state, and the adapter it wraps is shared."""
        from csearch.query.suggest import Suggester

        return Suggester(self.adapter, self.settings.collection)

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

    # Facet fields worth resolving query words against. Colour and brand are
    # what this catalogue carries; a feed bringing size or material needs only
    # the field name added here, NOT a list of values -- those are discovered.
    RESOLVABLE = ("attr_s_color", "brand_exact", "attr_s_size", "attr_s_material")

    def vocabularies(self):
        return discover(self.adapter, self.settings.collection, list(self.RESOLVABLE))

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
        vocab = self.vocabulary()
        return PipelineRunner(
            [
                ParseStage(),
                SynonymStage(self.synonyms),
                # Pages BEFORE rules: a page is the baseline layout and rules
                # layer on top. Reversed, a page would append after a rule and a
                # merchandiser's override would sit below the thing it was meant
                # to override.
                PageStage(self.pages),
                RulesStage(self.rules),
                RetrieveStage(self.adapter, self.settings.collection),
                # AFTER retrieve, so it reorders what was found rather than
                # changing what was found -- facet counts, `total` and guided
                # navigation all describe the match set and survive untouched.
                RerankStage(self.reranker, depth=self.settings.rerank_depth),
                NavigateStage(),
                # Before the speller: "blackish" is a spelling variant of a
                # catalogue VALUE, not a typo, and the speller would suggest
                # "blackest" (2 edits) over "black" (3).
                AttributeResolveStage(
                    self.adapter, self.settings.collection, self.embedder,
                    self.vocabularies(), set(vocab.terms),
                ),
                SpellStage(vocab),
                # Diagnoses an EMPTY result set, so it sits beside the speller
                # and fires on the same trigger. The speller answers "did you
                # mean something else?"; this answers "which of your
                # constraints emptied it?" -- and only one of those helps an
                # agent that filtered on size 10.
                ConstraintStage(self.adapter, self.settings.collection),
                PresentStage(),
            ]
        )
