"""What the backend needs from `ml` and `agents` (ARCHITECTURE.md §3).

These Protocols mirror the interfaces Dev 1 and Dev 2 deliver, so the backend type-checks against
the contract rather than an implementation. `explain()` is not yet in ARCHITECTURE §3: it is a
request to Dev 2 so that `POST /emails/{id}/explain` can re-run only the explanation.
"""

from typing import Protocol

from contracts import (
    AgentOutcome,
    EmailFeatures,
    EmailInput,
    InvestigationResult,
    MLPrediction,
    ModelInfo,
    RoutingDecision,
)


class Predictor(Protocol):
    def predict(self, email: EmailInput) -> MLPrediction: ...
    def extract_features(self, email: EmailInput) -> EmailFeatures: ...
    def info(self) -> ModelInfo: ...


class Orchestrator(Protocol):
    def route(self, prediction: MLPrediction) -> RoutingDecision: ...

    def run(
        self, email: EmailInput, prediction: MLPrediction, features: EmailFeatures
    ) -> AgentOutcome: ...

    def explain(
        self, prediction: MLPrediction, investigation: InvestigationResult
    ) -> AgentOutcome: ...
