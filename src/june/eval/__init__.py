"""June-owned evaluation helpers (optional suites, not production gates)."""

from june.eval.eal_memory import MemoryDriftClass, evaluate_memory_authority_drift
from june.eval.workflow_compare import (
    WorkflowManifest,
    compare_recipes,
    run_adaptive_parallel,
    run_fixed_linear,
)

__all__ = [
    "MemoryDriftClass",
    "WorkflowManifest",
    "compare_recipes",
    "evaluate_memory_authority_drift",
    "run_adaptive_parallel",
    "run_fixed_linear",
]
