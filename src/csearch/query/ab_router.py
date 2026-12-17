"""Thin public facade re-exporting A/B experiment routing primitives."""

from csearch.query.experiment_engine import (
    Experiment,
    ExperimentRouter,
    Variant,
    hash_bucket,
)

__all__ = ["Experiment", "ExperimentRouter", "Variant", "hash_bucket"]
