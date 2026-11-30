from __future__ import annotations

from collections.abc import Iterable

from resolvewhy.model import (
    CoverageStatus,
    EvidenceStateKind,
    ProofQuantifier,
    ProofStatus,
    ProvenanceRecord,
    ReferenceKind,
    Trace,
    VerificationStatus,
)
from resolvewhy.solving.core import verify_unsat_core
from resolvewhy.solving.problem import SemanticProblem
from resolvewhy.solving.semantics import (
    SemanticGap,
    _constraint_packages,
    _constraint_source,
    _validate_constraint_shape,
)
from resolvewhy.solving.solver import SolveStatus, solve
from resolvewhy.trace import LEGACY_SCHEMA, SCHEMA, TraceDecodeError, deserialize_trace
from resolvewhy.validation import validate_trace

from .result import VerificationIssue, VerificationResult

_BLOCKING_EVIDENCE = {
    EvidenceStateKind.INCOMPLETE,
    EvidenceStateKind.MISSING,
    EvidenceStateKind.UNKNOWN,
}


def _issue(
    code: str,
    message: str,
    ref=None,
) -> VerificationIssue:
    return VerificationIssue(code=code, message=message, ref=ref)


def _base_result(
    trace: Trace | None,
    *,
    status: VerificationStatus,
    issues: tuple[VerificationIssue, ...] = (),
    reasons: tuple[str, ...] = (),
    branch_results: tuple[str, ...] = (),
    core_ids: tuple[str, ...] = (),
    core_verified: bool | None = None,
    minimality_verified: bool | None = None,
    independently_verified: bool | None = None,
    explanation_inputs: tuple[SemanticProblem, ...] = (),
) -> VerificationResult:
    claim = trace.proof_claim if trace is not None else None
    evaluation_domain = (
        tuple(str(ref) for ref in trace.evaluation_domain.environment_refs)
        if trace is not None
        else ()
    )
    premise_ids = (
        tuple(str(ref) for ref in claim.premise_refs)
        if claim is not None
        else ()
    )
    if independently_verified is None:
        independently_verified = status in {
            VerificationStatus.VERIFIED_SAT,
            VerificationStatus.VERIFIED_UNSAT,
        }
    return VerificationResult(
        status=status,
        independently_verified=independently_verified,
        _explanation_inputs=explanation_inputs,
        proof_claim_id=str(claim.id) if claim is not None else None,
        quantifier=claim.quantifier if claim is not None else None,
        evaluation_domain=evaluation_domain,
        premise_ids=premise_ids,
        core_ids=core_ids,
        core_verified=core_verified,
        minimality_verified=minimality_verified,
        reasons=reasons,
        issues=issues,
        branch_results=branch_results,
        evaluation_domain_id=(str(trace.evaluation_domain.id) if trace is not None else None),
    )


def _invalid(
    trace: Trace,
    issues: Iterable[VerificationIssue],
) -> VerificationResult:
    values = tuple(issues)
    return _base_result(
        trace,
        status=VerificationStatus.INVALID_TRACE,
        issues=values,
        reasons=tuple(issue.code for issue in values),
        independently_verified=False,
    )


def _insufficient(
    trace: Trace,
    *,
    reason: str,
    message: str,
    ref=None,
) -> VerificationResult:
    return _base_result(
        trace,
        status=VerificationStatus.INSUFFICIENT_EVIDENCE,
        reasons=(reason,),
        issues=(_issue(reason, message, ref),),
        independently_verified=False,
    )


def _blocking_evidence_states(trace: Trace) -> set[str]:
    return {
        str(obs.id)
        for obs in trace.evidence_state.observations
        if obs.state in _BLOCKING_EVIDENCE
    }


def _validate_relevant_evidence(
    trace: Trace,
    constraints,
) -> VerificationResult | None:
    observations = {
        str(obs.id): obs
        for obs in trace.evidence_state.observations
    }
    for constraint in constraints:
        for ref in constraint.source_refs:
            if ref.kind is not ReferenceKind.EVIDENCE:
                continue
            observation = observations.get(str(ref.id))
            if observation is None:
                return _invalid(
                    trace,
                    (
                        _issue(
                            "dangling_reference",
                            f"semantic constraint {constraint.id} references missing evidence {ref.id}",
                            ref,
                        ),
                    ),
                )
            if observation.state in _BLOCKING_EVIDENCE:
                return _insufficient(
                    trace,
                    reason=(
                        "missing_evidence"
                        if observation.state is EvidenceStateKind.MISSING
                        else "incomplete_evidence"
                    ),
                    message=(
                        f"proof-relevant evidence {observation.id} is "
                        f"{observation.state.value}"
                    ),
                    ref=ref,
                )
    return None


def _validate_candidate_coverage(
    trace: Trace,
    constraints,
    contexts,
    problem: SemanticProblem,
) -> VerificationResult | None:
    candidate_by_id = {
        str(candidate.id): candidate
        for candidate in trace.candidates
    }

    try:
        packages = _constraint_packages(problem, constraints)
    except SemanticGap as exc:
        if exc.code.startswith("invalid_"):
            return _invalid(
                trace,
                (_issue(exc.code, str(exc)),),
            )
        return _insufficient(
            trace,
            reason=exc.code,
            message=str(exc),
        )

    observations = {
        str(obs.id): obs
        for obs in trace.evidence_state.observations
    }

    for context in contexts:
        for package in sorted(packages):
            domains = [
                domain
                for domain in trace.candidate_domains
                if domain.identifier == package
                and str(domain.runtime_context_ref) == str(context.id)
            ]
            if not domains:
                return _insufficient(
                    trace,
                    reason="incomplete_candidate_coverage",
                    message=(
                        f"no candidate domain covers package {package!r} "
                        f"in runtime context {context.id}"
                    ),
                )

            for domain in domains:
                if str(domain.resolution_policy_ref) != str(trace.resolution_policy.id):
                    return _invalid(
                        trace,
                        (
                            _issue(
                                "invalid_coverage_reference",
                                (
                                    f"candidate domain {domain.id} uses policy "
                                    f"{domain.resolution_policy_ref}, not the trace policy "
                                    f"{trace.resolution_policy.id}"
                                ),
                            ),
                        ),
                    )
                if domain.coverage.status is not CoverageStatus.COMPLETE:
                    return _insufficient(
                        trace,
                        reason="incomplete_candidate_coverage",
                        message=(
                            f"candidate domain {domain.id} has "
                            f"{domain.coverage.status.value} coverage"
                        ),
                    )

                attestation = domain.coverage.attestation
                if attestation is None:
                    return _invalid(
                        trace,
                        (
                            _issue(
                                "invalid_coverage_attestation",
                                f"complete candidate domain {domain.id} lacks attestation",
                            ),
                        ),
                    )
                for evidence_ref in attestation.evidence_refs:
                    observation = observations.get(str(evidence_ref.id))
                    if observation is None:
                        return _invalid(
                            trace,
                            (
                                _issue(
                                    "invalid_coverage_attestation",
                                    (
                                        f"candidate domain {domain.id} references "
                                        f"missing coverage evidence {evidence_ref.id}"
                                    ),
                                    evidence_ref,
                                ),
                            ),
                        )
                    if observation.state in _BLOCKING_EVIDENCE:
                        return _insufficient(
                            trace,
                            reason="incomplete_candidate_coverage",
                            message=(
                                f"candidate domain {domain.id} has non-authoritative "
                                f"coverage evidence {observation.id}"
                            ),
                            ref=evidence_ref,
                        )
                    if not any(
                        supported.kind is ReferenceKind.CANDIDATE_DOMAIN
                        and str(supported.id) == str(domain.id)
                        for supported in observation.supports_refs
                    ):
                        return _invalid(
                            trace,
                            (
                                _issue(
                                    "invalid_coverage_attestation",
                                    (
                                        f"coverage evidence {observation.id} does not "
                                        f"support candidate domain {domain.id}"
                                    ),
                                    evidence_ref,
                                ),
                            ),
                        )

                for candidate_ref in domain.candidate_refs:
                    candidate = candidate_by_id.get(str(candidate_ref))
                    if candidate is None:
                        return _invalid(
                            trace,
                            (
                                _issue(
                                    "dangling_reference",
                                    f"candidate domain {domain.id} references {candidate_ref}",
                                ),
                            ),
                        )
                    if candidate.package != domain.identifier:
                        return _invalid(
                            trace,
                            (
                                _issue(
                                    "invalid_coverage_reference",
                                    (
                                        f"candidate {candidate.id} belongs to "
                                        f"{candidate.package!r}, not {domain.identifier!r}"
                                    ),
                                ),
                            ),
                        )
                    if domain.scope.sources:
                        if candidate.source_ref is None:
                            return _insufficient(
                                trace,
                                reason="incomplete_candidate_metadata",
                                message=(
                                    f"candidate {candidate.id} has no source identity "
                                    f"for scoped domain {domain.id}"
                                ),
                            )
                        if candidate.source_ref not in domain.scope.sources:
                            return _invalid(
                                trace,
                                (
                                    _issue(
                                        "invalid_coverage_scope",
                                        (
                                            f"candidate {candidate.id} is outside the "
                                            f"declared source scope of domain {domain.id}"
                                        ),
                                    ),
                                ),
                            )
    return None


def _validate_provenance(
    trace: Trace,
    constraints,
) -> VerificationResult | None:
    by_subject: dict[tuple[ReferenceKind, str], list[ProvenanceRecord]] = {}
    for record in trace.provenance:
        by_subject.setdefault(
            (record.subject_ref.kind, str(record.subject_ref.id)),
            [],
        ).append(record)

    for constraint in constraints:
        key = (ReferenceKind.CONSTRAINT, str(constraint.id))
        if key not in by_subject:
            return _invalid(
                trace,
                (
                    _issue(
                        "invalid_provenance",
                        f"proof premise {constraint.id} has no provenance record",
                    ),
                ),
            )

    evidence = {
        str(obs.id): obs
        for obs in trace.evidence_state.observations
    }
    graph: dict[str, set[str]] = {}
    for record in trace.provenance:
        graph[str(record.id)] = set()
        for premise in record.premise_refs:
            if premise.kind is ReferenceKind.EVIDENCE:
                observation = evidence.get(str(premise.id))
                if observation is None:
                    return _invalid(
                        trace,
                        (
                            _issue(
                                "invalid_provenance",
                                (
                                    f"provenance {record.id} references missing "
                                    f"evidence {premise.id}"
                                ),
                                premise,
                            ),
                        ),
                    )
                if observation.state in _BLOCKING_EVIDENCE:
                    return _insufficient(
                        trace,
                        reason="incomplete_evidence",
                        message=(
                            f"provenance evidence {observation.id} is "
                            f"{observation.state.value}"
                        ),
                        ref=premise,
                    )
            nested = by_subject.get((premise.kind, str(premise.id)))
            if nested:
                graph[str(record.id)].update(str(item.id) for item in nested)

    visiting: set[str] = set()
    visited: set[str] = set()

    def visit(node: str) -> bool:
        if node in visiting:
            return True
        if node in visited:
            return False
        visiting.add(node)
        if any(visit(child) for child in graph.get(node, ())):
            return True
        visiting.remove(node)
        visited.add(node)
        return False

    if any(visit(node) for node in graph):
        return _invalid(
            trace,
            (_issue("invalid_provenance", "provenance cycle detected"),),
        )
    return None


def _validate_semantics(
    trace: Trace,
    constraints,
    problem: SemanticProblem,
) -> VerificationResult | None:
    for constraint in constraints:
        try:
            source = _constraint_source(problem, constraint)
            _validate_constraint_shape(problem, constraint, source)
        except SemanticGap as exc:
            if exc.code.startswith("unsupported_") or exc.code.startswith("incomplete_"):
                return _insufficient(
                    trace,
                    reason=exc.code,
                    message=str(exc),
                )
            return _invalid(
                trace,
                (_issue(exc.code, str(exc)),),
            )
    return None


def verify(trace: Trace) -> VerificationResult:
    if not isinstance(trace, Trace):
        raise TypeError("verify expects a resolvewhy.model.Trace")

    if trace.schema not in {LEGACY_SCHEMA, SCHEMA}:
        return _invalid(
            trace,
            (
                _issue(
                    "invalid_schema",
                    f"unsupported production schema {trace.schema!r}; expected "
                    f"{LEGACY_SCHEMA!r} or {SCHEMA!r}",
                ),
            ),
        )

    structural_issues = validate_trace(trace)
    if structural_issues:
        return _invalid(
            trace,
            tuple(VerificationIssue.from_validation(issue) for issue in structural_issues),
        )

    claim = trace.proof_claim
    premises = tuple(
        constraint
        for constraint in trace.semantic_constraints
        if str(constraint.id) in {str(ref) for ref in claim.premise_refs}
    )
    if len(premises) != len(claim.premise_refs):
        return _invalid(
            trace,
            (
                _issue(
                    "invalid_proof_premise",
                    "proof premises do not resolve to the declared semantic constraints",
                ),
            ),
        )

    premise_ids = {str(item.id) for item in premises}
    claimed_core = tuple(str(item) for item in claim.claimed_core_refs)
    if not set(claimed_core).issubset(premise_ids):
        return _invalid(
            trace,
            (
                _issue(
                    "invalid_proof_binding",
                    "claimed core contains constraints outside the proof premises",
                ),
            ),
        )

    if claim.quantifier is ProofQuantifier.BRANCH:
        active_contexts = tuple(
            context
            for context in trace.runtime_contexts
            if str(context.id) == str(claim.branch_ref)
        )
    else:
        active_contexts = tuple(
            context
            for context in trace.runtime_contexts
            if str(context.id) in {str(ref) for ref in trace.evaluation_domain.environment_refs}
        )
    if not active_contexts:
        return _invalid(
            trace,
            (_issue("invalid_proof_binding", "proof claim has no applicable runtime context"),),
        )

    evidence_error = _validate_relevant_evidence(trace, premises)
    if evidence_error is not None:
        return evidence_error

    problem = SemanticProblem.from_trace(
        trace,
        premises,
        active_contexts,
        claim.quantifier,
    )

    semantic_error = _validate_semantics(trace, premises, problem)
    if semantic_error is not None:
        return semantic_error

    coverage_error = _validate_candidate_coverage(trace, premises, active_contexts, problem)
    if coverage_error is not None:
        return coverage_error

    provenance_error = _validate_provenance(trace, premises)
    if provenance_error is not None:
        return provenance_error

    if trace.evidence_state.overall in _BLOCKING_EVIDENCE:
        return _insufficient(
            trace,
            reason="incomplete_evidence",
            message=(
                f"trace evidence state is {trace.evidence_state.overall.value}"
            ),
        )

    solve_result = solve(problem)
    if solve_result.status is SolveStatus.INVALID_PROBLEM:
        return _invalid(
            trace,
            (_issue(
                solve_result.reason or "invalid_semantic_problem",
                solve_result.message or "semantic problem is invalid",
            ),),
        )
    if solve_result.status is SolveStatus.INSUFFICIENT_EVIDENCE:
        return _insufficient(
            trace,
            reason=solve_result.reason or "insufficient_semantic_evidence",
            message=solve_result.message or "the represented proposition cannot be decided from the supported fragment",
        )

    status = (
        VerificationStatus.VERIFIED_SAT
        if solve_result.status is SolveStatus.SAT
        else VerificationStatus.VERIFIED_UNSAT
    )
    reasons: list[str] = []
    if (
        (claim.status_claim is ProofStatus.SAT and status is VerificationStatus.VERIFIED_UNSAT)
        or (claim.status_claim is ProofStatus.UNSAT and status is VerificationStatus.VERIFIED_SAT)
    ):
        reasons.append("claim_mismatch")

    core_ids = tuple(str(item) for item in claim.claimed_core_refs)
    core_verified: bool | None = None
    core_check = None
    if core_ids or claim.subset_minimal_claim:
        core_check = verify_unsat_core(problem, core_ids)
        if core_check.reason == "core_evaluation_limit":
            return _insufficient(
                trace,
                reason="core_evaluation_limit",
                message="the claimed core exceeded the bounded verification budget",
            )
        if core_ids:
            core_verified = core_check.verified
        if core_ids and not core_verified:
            reasons.append("core_not_verified")

    minimality_verified: bool | None = None
    if claim.subset_minimal_claim:
        if core_check is None:
            return _insufficient(
                trace,
                reason="core_evaluation_limit",
                message="the claimed subset-minimal core could not be checked",
            )
        minimality_verified = core_check.verified
        if not minimality_verified:
            reasons.append("minimality_not_verified")

    return _base_result(
        trace,
        status=status,
        reasons=tuple(reasons),
        core_ids=core_ids,
        core_verified=core_verified,
        minimality_verified=minimality_verified,
        branch_results=tuple(result.value for result in solve_result.branch_results),
        independently_verified=True,
        explanation_inputs=(
            problem,
            SemanticProblem.from_trace(trace, trace.semantic_constraints, trace.runtime_contexts, claim.quantifier),
        ),
    )


def verify_serialized(data: str | bytes | bytearray) -> VerificationResult:
    try:
        trace = deserialize_trace(data)
    except TraceDecodeError as exc:
        return VerificationResult(
            status=VerificationStatus.INVALID_TRACE,
            independently_verified=False,
            proof_claim_id=None,
            quantifier=None,
            evaluation_domain=(),
            premise_ids=(),
            core_ids=(),
            core_verified=None,
            minimality_verified=None,
            reasons=("invalid_trace",),
            issues=(_issue("invalid_trace", str(exc)),),
            branch_results=(),
        )
    return verify(trace)


def verify_safe(trace: Trace) -> VerificationResult:
    """Verify a typed trace without exposing unexpected internal details.

    ``verify`` remains the strict API: programmer errors and unexpected
    failures propagate to the caller.  Services processing untrusted input can
    instead use this boundary to receive a typed, non-verified result.  The
    public diagnostic intentionally omits exception text and trace contents.
    """
    try:
        return verify(trace)
    except Exception:  # noqa: BLE001 - this is the explicit safe public boundary.
        return _base_result(
            trace if isinstance(trace, Trace) else None,
            status=VerificationStatus.INTERNAL_ERROR,
            issues=(
                _issue(
                    "internal_error",
                    "verification did not complete due to an internal error",
                ),
            ),
            reasons=("internal_error",),
            independently_verified=False,
        )


def verify_serialized_safe(data: str | bytes | bytearray) -> VerificationResult:
    """Safely verify serialized input, including unexpected internal failures."""
    try:
        return verify_serialized(data)
    except Exception:  # noqa: BLE001 - this is the explicit safe public boundary.
        return _base_result(
            None,
            status=VerificationStatus.INTERNAL_ERROR,
            issues=(
                _issue(
                    "internal_error",
                    "verification did not complete due to an internal error",
                ),
            ),
            reasons=("internal_error",),
            independently_verified=False,
        )
