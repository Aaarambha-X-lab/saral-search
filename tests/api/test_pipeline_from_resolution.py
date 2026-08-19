"""The pipeline a request runs is built from THAT TENANT's Resolution.

🔴 The api fixture provisions `rules`, `cms` and `semantic` for its tenants, because
a merchandising test that failed for lack of an entitlement would be reporting the
wrong thing. So the gating itself is proven HERE, against a tenant with no rows at
all -- otherwise "capabilities gate the pipeline" would be an assumption the suite
never tests.
"""

from tests.evidence import spec_assertion

from csearch.capability.resolve import PipelineKey
from csearch.capability.store import TenantCapabilityStore

CORE_ONLY = ["parse", "retrieve", "navigate", "attributes", "spell",
             "constraints", "present"]


@spec_assertion(
    requirement="R16",
    assertion="a tenant with no capability rows gets a CORE-ONLY pipeline",
)
def test_core_only_pipeline_for_an_unconfigured_tenant(services, observations):
    """`tenant_capability` absent means OFF (Plan 2), so an unconfigured tenant runs
    core and nothing else."""
    names = [s.name for s in services.pipeline(PipelineKey("never-configured"))._stages]
    observations["stages"] = names
    assert names == CORE_ONLY


@spec_assertion(
    requirement="R17",
    assertion="a disabled capability leaves NO stage in the pipeline, not a no-op",
)
def test_disabled_capability_leaves_no_stage(services, observations):
    """🔴 Not present-with-zero-ms. ABSENT. A no-op stage reads as "it ran and did
    nothing", which is exactly the silent failure this framework removes."""
    names = [s.name for s in services.pipeline(PipelineKey("never-configured"))._stages]
    observations["absent"] = sorted({"rules", "synonyms", "page", "rerank"} - set(names))
    for slot in ("rules", "synonyms", "page", "rerank"):
        assert slot not in names


@spec_assertion(
    requirement="R16",
    assertion="enabling a capability puts BOTH its slots into that tenant's pipeline",
)
def test_enabling_a_capability_adds_its_stages(services, engine, observations):
    """Without this the builder could be dropping everything and the two tests above
    would still pass -- trap #9."""
    key = PipelineKey("fresh-tenant")
    before = [s.name for s in services.pipeline(key)._stages]
    TenantCapabilityStore(engine).set(key, "rules", True, actor="test")
    after = [s.name for s in services.pipeline(key)._stages]
    observations["before"] = before
    observations["after"] = after
    assert "rules" not in before and "synonyms" not in before
    # ONE capability owns BOTH slots, so enabling it must add both.
    assert "rules" in after and "synonyms" in after


@spec_assertion(
    requirement="R16",
    assertion="two tenants get DIFFERENT pipelines from the same process",
)
def test_two_tenants_get_different_pipelines(services, engine, observations):
    """This is the property the whole framework exists for, and it was impossible
    before: the pipeline was one hardcoded list for the entire deployment."""
    TenantCapabilityStore(engine).set(PipelineKey("tenant-a"), "cms", True, actor="t")
    a = [s.name for s in services.pipeline(PipelineKey("tenant-a"))._stages]
    b = [s.name for s in services.pipeline(PipelineKey("tenant-b"))._stages]
    observations["tenant_a"] = a
    observations["tenant_b"] = b
    assert "page" in a
    assert "page" not in b
    assert a != b


@spec_assertion(
    requirement="R16",
    assertion="the ORDER is preserved whatever subset is enabled",
)
def test_order_is_preserved_for_any_subset(services, engine):
    """A builder that appended in enablement order would put `rules` before
    `synonyms` here, which is the first defect the skeleton was written to prevent."""
    key = PipelineKey("order-tenant")
    store = TenantCapabilityStore(engine)
    store.set(key, "cms", True, actor="t")      # enabled SECOND in skeleton order
    store.set(key, "rules", True, actor="t")    # but written first here
    names = [s.name for s in services.pipeline(key)._stages]
    assert names.index("synonyms") < names.index("page") < names.index("rules")
