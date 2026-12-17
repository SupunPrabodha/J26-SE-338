"""Authoritative v1 wire contracts. Generated artifacts must never be edited directly."""

from datetime import UTC, datetime
from enum import StrEnum
from typing import Annotated, Literal
from uuid import UUID, uuid4

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StrictBool, field_validator

VERSION = "1.0.0"
PURPOSE = "synthetic-wellbeing-screening"
FIXTURES = {
    "english": "SYNTHETIC: My practice timetable feels busy this week.",
    "sinhala": "SYNTHETIC: මේ සතියේ මගේ පුහුණු කාලසටහන කාර්යබහුලයි.",
    "romanized": "SYNTHETIC: Me sathiye mage practice kalasatahana busy.",
    "mixed": "SYNTHETIC: මේ සතියේ practice timetable එක busy.",
}


def now() -> datetime:
    return datetime.now(UTC)


class ConsentState(StrEnum):
    PENDING = "PENDING"
    ACTIVE = "ACTIVE"
    EXPIRED = "EXPIRED"
    WITHDRAWN = "WITHDRAWN"
    REJECTED = "REJECTED"
    INVALID = "INVALID"


class WorkflowState(StrEnum):
    RECEIVED = "RECEIVED"
    CONSENT_VERIFIED = "CONSENT_VERIFIED"
    PREPROCESSING = "PREPROCESSING"
    INFERENCE = "INFERENCE"
    EXPLANATION = "EXPLANATION"
    READY_FOR_REVIEW = "READY_FOR_REVIEW"
    UNDER_REVIEW = "UNDER_REVIEW"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    WITHDRAWAL_REQUESTED = "WITHDRAWAL_REQUESTED"
    WITHDRAWN = "WITHDRAWN"


class Role(StrEnum):
    STUDENT = "STUDENT"
    COUNSELLOR = "COUNSELLOR"
    ADMIN = "ADMIN"
    RESEARCHER = "RESEARCHER"
    SERVICE = "SERVICE"


class ErrorCode(StrEnum):
    AUTH_REQUIRED = "AUTH_REQUIRED"
    AUTH_INVALID = "AUTH_INVALID"
    FORBIDDEN = "FORBIDDEN"
    NOT_FOUND = "NOT_FOUND"
    CONSENT_REQUIRED = "CONSENT_REQUIRED"
    CONSENT_INVALID = "CONSENT_INVALID"
    CONTRACT_INVALID = "CONTRACT_INVALID"
    CONFLICT = "CONFLICT"
    RATE_LIMITED = "RATE_LIMITED"
    DEPENDENCY_UNAVAILABLE = "DEPENDENCY_UNAVAILABLE"
    DOWNSTREAM_FAILED = "DOWNSTREAM_FAILED"
    DOWNSTREAM_TIMEOUT = "DOWNSTREAM_TIMEOUT"
    RETRY_EXHAUSTED = "RETRY_EXHAUSTED"
    INTERNAL_ERROR = "INTERNAL_ERROR"


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_default=True)
    schema_version: Literal["1.0.0"] = VERSION
    synthetic: Literal[True] = True
    development_only: Literal[True] = True

    @field_validator("*", mode="after")
    @classmethod
    def utc_dates(cls, value):
        if isinstance(value, datetime):
            return value.astimezone(UTC)
        return value


class ConsentDecision(Contract):
    consent_status: Literal[ConsentState.ACTIVE, ConsentState.REJECTED]
    consent_version: Literal["dev-notice-1"] = "dev-notice-1"
    purpose: Literal["synthetic-wellbeing-screening"] = PURPOSE


class ConsentRecord(Contract):
    consent_id: UUID
    consent_status: ConsentState
    consent_version: str
    purpose: str
    created_at: AwareDatetime
    expires_at: AwareDatetime


class SubmissionSession(Contract):
    session_id: UUID
    role: Role
    expires_at: AwareDatetime


class WorkflowRequest(Contract):
    consent_id: UUID
    idempotency_key: UUID
    fixture_id: Literal["english", "sinhala", "romanized", "mixed"]
    text: Annotated[str, Field(min_length=1, max_length=1000)]

    @field_validator("text")
    @classmethod
    def fixture_only(cls, value):
        if value not in FIXTURES.values():
            raise ValueError("Only built-in synthetic fixtures are accepted")
        return value


class PseudonymousCase(Contract):
    case_id: UUID
    correlation_id: UUID
    processing_status: WorkflowState
    created_at: AwareDatetime
    updated_at: AwareDatetime
    error_code: ErrorCode | None = None


class WorkflowExecution(PseudonymousCase):
    idempotency_key: UUID
    attempts: Annotated[int, Field(ge=0, le=3)] = 0


class ConsentLifecycle(Contract):
    consent: ConsentRecord
    case: PseudonymousCase | None = None
    explicitly_withdrawn_at: AwareDatetime | None = None
    disposal_reason: Literal["RETENTION", "OWNER_WITHDRAWAL", "LEGACY_DISPOSAL"] | None = None


class ServiceContext(Contract):
    case_id: UUID
    correlation_id: UUID
    idempotency_key: UUID
    consent_status: Literal[ConsentState.ACTIVE] = ConsentState.ACTIVE
    consent_version: Literal["dev-notice-1"] = "dev-notice-1"
    purpose: Literal["synthetic-wellbeing-screening"] = PURPOSE


class PreprocessRequest(ServiceContext):
    text: Annotated[str, Field(min_length=1, max_length=1000)]


class PreprocessResponse(ServiceContext):
    service_name: Literal["preprocessing"] = "preprocessing"
    service_version: Literal["0.1.0"] = "0.1.0"
    pipeline_version: Literal["mock-1"] = "mock-1"
    dataset_version: Literal["synthetic-fixtures-1"] = "synthetic-fixtures-1"
    anonymized_text: str
    normalized_text: str
    language: Literal["en", "si", "romanized-si", "mixed", "uncertain"]
    tokens: list[str]
    token_offsets: list[tuple[int, int]]
    transformations: list[str]


class InferenceRequest(ServiceContext):
    preprocessing: PreprocessResponse


class InferenceResponse(ServiceContext):
    service_name: Literal["nlp"] = "nlp"
    service_version: Literal["0.1.0"] = "0.1.0"
    model_version: str = "mock-1"
    dataset_version: str = "synthetic-fixtures-1"
    wellbeing_indicator: Literal[
        "synthetic-academic-pressure",
        "No concern",
        "Mild strain",
        "Significant strain",
        "Needs attention",
    ] = "synthetic-academic-pressure"
    emotional_tone: Literal[
        "synthetic-neutral",
        "Happy",
        "Calm",
        "Sad",
        "Anxious",
        "Angry",
        "Neutral",
    ] = "synthetic-neutral"
    stress_language_signals: list[str]
    confidence: Annotated[float, Field(ge=0, le=1)]
    wellbeing_confidence: Annotated[float, Field(ge=0, le=1)] | None = None
    emotional_tone_confidence: Annotated[float, Field(ge=0, le=1)] | None = None
    calibrated: bool = False
    review_priority: Literal[
        "HUMAN_REVIEW_REQUIRED",
        "Low",
        "Medium-low",
        "Medium-high",
        "High",
    ] = "HUMAN_REVIEW_REQUIRED"


class ExplanationRequest(ServiceContext):
    preprocessing: PreprocessResponse
    inference: InferenceResponse


class ExplanationResponse(ServiceContext):
    service_name: Literal["xai"] = "xai"
    service_version: Literal["0.1.0"] = "0.1.0"
    explainer_version: Literal["mock-1"] = "mock-1"
    method: Literal["MOCK_FIXED_FIXTURE"] = "MOCK_FIXED_FIXTURE"
    evidence: list[str]
    reliability_status: Literal["NOT_EVALUATED"] = "NOT_EVALUATED"
    faithfulness: None = None
    stability: None = None
    counterfactual: None = None


class ReviewTask(Contract):
    task_id: UUID
    case: PseudonymousCase
    inference: InferenceResponse
    explanation: ExplanationResponse
    human_review_required: Literal[True] = True


class HumanReviewAction(Contract):
    action: Literal["START_REVIEW", "COMPLETE_REVIEW"]
    idempotency_key: UUID


class ReviewRecordRequest(Contract):
    interpretation: Annotated[str, Field(min_length=1, max_length=2000)]
    follow_up: Literal["NO_FOLLOW_UP_PLANNED", "DISCUSSION_OFFERED", "FOLLOW_UP_REQUESTED"]
    idempotency_key: UUID

    @field_validator("interpretation")
    @classmethod
    def synthetic_interpretation(cls, value):
        value = value.strip()
        if not value.startswith("SYNTHETIC:") or not value[len("SYNTHETIC:") :].strip():
            raise ValueError("A synthetic interpretation is required")
        return value


class CounsellorReviewRecord(Contract):
    task_id: UUID
    interpretation: Annotated[str, Field(min_length=1, max_length=2000)]
    follow_up: Literal["NO_FOLLOW_UP_PLANNED", "DISCUSSION_OFFERED", "FOLLOW_UP_REQUESTED"]
    saved_at: AwareDatetime


class WithdrawalRequest(Contract):
    idempotency_key: UUID


class RetentionAction(Contract):
    action_id: UUID
    case_id: UUID
    action: Literal["DELETE_DERIVED_EVIDENCE", "EXPIRE_ACCESS"]
    status: Literal["PENDING", "COMPLETED", "FAILED"]
    created_at: AwareDatetime


class AuditEvent(Contract):
    event_id: UUID = Field(default_factory=uuid4)
    case_id: UUID | None = None
    correlation_id: UUID
    event_type: Literal[
        "AUTH_LOGIN",
        "AUTH_FAILURE",
        "AUTH_LOGOUT",
        "CONSENT_RECORDED",
        "WORKFLOW_TRANSITION",
        "HUMAN_REVIEW",
        "WITHDRAWAL",
        "RETENTION",
        "ASSIGNMENT",
    ]
    status: str
    created_at: AwareDatetime = Field(default_factory=now)
    service_name: Literal["orchestrator"] = "orchestrator"
    service_version: Literal["0.1.0"] = "0.1.0"


class LifecycleAuditEvent(AuditEvent):
    event_type: Literal[
        "AUTH_LOGIN",
        "AUTH_FAILURE",
        "AUTH_LOGOUT",
        "AUTH_REFRESH",
        "SESSION_REVOKED",
        "CONSENT_RECORDED",
        "CONSENT_EXPIRED",
        "OPERATION_BLOCKED",
        "SUBMISSION",
        "SUBMISSION_REPLAY",
        "WORKFLOW_TRANSITION",
        "JOB_RETRY",
        "JOB_TERMINAL",
        "JOB_CLAIM",
        "HUMAN_REVIEW",
        "WITHDRAWAL",
        "RETENTION",
        "ASSIGNMENT",
        "ADMIN_EVIDENCE_ACCESS",
        "STAFF_ADMINISTRATION",
    ]
    policy_expires_at: AwareDatetime | None = None
    trace_id: UUID | None = None


class ServiceProvenance(Contract):
    correlation_id: UUID
    preprocessing_service_version: Literal["0.1.0"]
    pipeline_version: Literal["mock-1"]
    preprocessing_dataset_version: Literal["synthetic-fixtures-1"]
    nlp_service_version: Literal["0.1.0"]
    model_version: Literal["mock-1"]
    model_dataset_version: Literal["synthetic-fixtures-1"]
    xai_service_version: Literal["0.1.0"]
    explainer_version: Literal["mock-1"]


class ServiceError(Contract):
    error_code: ErrorCode
    correlation_id: UUID
    message: Literal["Request could not be completed safely."] = (
        "Request could not be completed safely."
    )


class ReviewQueueItem(Contract):
    task_id: UUID
    case: PseudonymousCase
    assignment: Literal["ASSIGNED_TO_YOU"] = "ASSIGNED_TO_YOU"
    review_started_at: AwareDatetime | None = None
    review_completed_at: AwareDatetime | None = None
    review_record_saved_at: AwareDatetime | None = None


class ReviewQueuePage(Contract):
    items: Annotated[list[ReviewQueueItem], Field(max_length=20)]
    next_offset: int | None = None
    observed_at: AwareDatetime


class AdminEventType(StrEnum):
    AUTH_LOGIN = "AUTH_LOGIN"
    AUTH_FAILURE = "AUTH_FAILURE"
    AUTH_LOGOUT = "AUTH_LOGOUT"
    AUTH_REFRESH = "AUTH_REFRESH"
    SESSION_REVOKED = "SESSION_REVOKED"
    CONSENT_RECORDED = "CONSENT_RECORDED"
    CONSENT_EXPIRED = "CONSENT_EXPIRED"
    OPERATION_BLOCKED = "OPERATION_BLOCKED"
    SUBMISSION = "SUBMISSION"
    SUBMISSION_REPLAY = "SUBMISSION_REPLAY"
    WORKFLOW_TRANSITION = "WORKFLOW_TRANSITION"
    JOB_RETRY = "JOB_RETRY"
    JOB_TERMINAL = "JOB_TERMINAL"
    JOB_CLAIM = "JOB_CLAIM"
    HUMAN_REVIEW = "HUMAN_REVIEW"
    WITHDRAWAL = "WITHDRAWAL"
    RETENTION = "RETENTION"
    ASSIGNMENT = "ASSIGNMENT"
    ADMIN_EVIDENCE_ACCESS = "ADMIN_EVIDENCE_ACCESS"
    STAFF_ADMINISTRATION = "STAFF_ADMINISTRATION"


class AdminAuditItem(Contract):
    event_id: UUID
    event_type: AdminEventType
    outcome: str
    occurred_at: AwareDatetime
    policy_expires_at: AwareDatetime | None = None
    case_id: UUID | None = None
    correlation_id: UUID
    service_version: Literal["0.1.0"] = "0.1.0"


class AdminCaseOperations(Contract):
    case_id: UUID
    processing_status: WorkflowState
    failure_code: ErrorCode | None = None
    retention_reason: Literal["RETENTION", "OWNER_WITHDRAWAL", "LEGACY_DISPOSAL"] | None = None
    provenance: ServiceProvenance | None = None


class AdminAuditPage(Contract):
    items: Annotated[list[AdminAuditItem], Field(max_length=50)]
    next_cursor: Annotated[str, Field(max_length=160)] | None = None
    observed_at: AwareDatetime
    case_operations: AdminCaseOperations | None = None
    provider: Literal["MOCK_SYNTHETIC_DEVELOPMENT_ONLY"] = "MOCK_SYNTHETIC_DEVELOPMENT_ONLY"


class StaffSummary(Contract):
    account_id: UUID
    display_name: Annotated[str, Field(max_length=60)]
    role: Literal["ADMIN", "COUNSELLOR", "RESEARCHER"]
    enabled: bool
    usable: bool
    created_at: AwareDatetime
    updated_at: AwareDatetime
    expires_at: AwareDatetime | None = None
    is_current_account: bool = False


class StaffPage(Contract):
    items: Annotated[list[StaffSummary], Field(max_length=20)]
    next_offset: int | None = None
    observed_at: AwareDatetime


class StaffUpdateRequest(Contract):
    role: Literal["ADMIN", "COUNSELLOR", "RESEARCHER"]
    enabled: StrictBool
    expected_updated_at: AwareDatetime


class AssignmentChangeRequest(Contract):
    counsellor_id: UUID | None
    expected_version: Annotated[str, Field(pattern="^[0-9a-f]{64}$")]


class AdminCaseSummary(Contract):
    case_id: UUID
    processing_status: WorkflowState
    created_at: AwareDatetime
    updated_at: AwareDatetime
    expires_at: AwareDatetime
    assignment_eligible: bool
    assignment_state: Literal["AWAITING_ASSIGNMENT", "ASSIGNED", "NOT_ELIGIBLE"]
    assignment_version: Annotated[str, Field(pattern="^[0-9a-f]{64}$")]
    assignment_count: int
    counsellors: Annotated[list[StaffSummary], Field(max_length=20)]
    last_assignment_at: AwareDatetime | None = None
    human_review_status: Literal["AWAITING_REVIEW", "IN_PROGRESS", "COMPLETED", "UNAVAILABLE"] = (
        "UNAVAILABLE"
    )
    job_status: Literal["QUEUED", "RUNNING", "DONE", "CANCELLED", "DEAD_LETTER"] | None = None
    attempts: Annotated[int, Field(ge=0, le=3)] = 0
    failure_code: ErrorCode | None = None
    disposal_reason: Literal["RETENTION", "OWNER_WITHDRAWAL", "LEGACY_DISPOSAL"] | None = None


class AdminCasePage(Contract):
    items: Annotated[list[AdminCaseSummary], Field(max_length=20)]
    next_offset: int | None = None
    observed_at: AwareDatetime


class AdminOverview(Contract):
    eligible_cases: int
    awaiting_assignment: int
    assigned_cases: int
    active_counsellors: int
    enabled_staff: int
    pending_jobs: int
    failed_cases: int
    disposed_cases: int
    assignment_policy: Literal["DESIGNATED_DEVELOPMENT", "MANUAL"]
    designated_counsellor_available: bool
    retention_hours: int
    observed_at: AwareDatetime


class CaseStatusCount(Contract):
    state: WorkflowState
    cases: Annotated[int, Field(ge=0)]


class SubmissionCount(Contract):
    bucket_start: AwareDatetime
    cases: Annotated[int, Field(ge=0)]


class WorkloadCount(Contract):
    counsellor_id: UUID | None
    display_name: Annotated[str, Field(max_length=60)]
    cases: Annotated[int, Field(ge=0)]


class AdminAnalytics(Contract):
    since: AwareDatetime
    until: AwareDatetime
    timezone: Literal["UTC"] = "UTC"
    interval: Literal["day", "week"]
    total_cases: Annotated[int, Field(ge=0)]
    statuses: Annotated[list[CaseStatusCount], Field(max_length=11)]
    submissions: Annotated[list[SubmissionCount], Field(max_length=367)]
    workload: Annotated[list[WorkloadCount], Field(max_length=21)]
    workload_assignment_pairs: Annotated[int, Field(ge=0)]
    observed_at: AwareDatetime


class ComponentRoute(Contract):
    component: Literal["C2", "C3", "C4"]
    function: Literal["PREPROCESSING", "INFERENCE", "EXPLANATION"]
    provider: Literal["MOCK_SYNTHETIC_DEVELOPMENT_ONLY"]
    route_status: Literal["INTERNAL_SERVICE_ONLY"] = "INTERNAL_SERVICE_ONLY"
    web_path: None = None


class ComponentDirectory(Contract):
    items: Annotated[list[ComponentRoute], Field(min_length=3, max_length=3)]
    observed_at: AwareDatetime


class HealthResponse(Contract):
    service_name: str
    status: Literal["ok", "unavailable"]


class VersionResponse(Contract):
    service_name: str
    service_version: Literal["0.1.0"] = "0.1.0"
    mode: Literal["MOCK_SYNTHETIC_DEVELOPMENT_ONLY", "SYNTHETIC_DEVELOPMENT_ONLY"]


class LoginRequest(Contract):
    username: Annotated[str, Field(min_length=1, max_length=100)]
    password: Annotated[str, Field(min_length=1, max_length=256)]
    remember_me: StrictBool = False


class AssignmentRequest(Contract):
    counsellor_id: UUID


class AccountResponse(Contract):
    account_id: UUID
    role: Role


class StaffProfile(Contract):
    account_id: UUID
    role: Literal[Role.ADMIN, Role.COUNSELLOR, Role.RESEARCHER]
    enabled: StrictBool
    created_at: AwareDatetime
    account_expires_at: AwareDatetime | None = None
    session_expires_at: AwareDatetime
    remember_me: StrictBool


class FixturesResponse(Contract):
    fixtures: dict[str, str]


class DemoRun(Contract):
    run_id: UUID
    created_at: AwareDatetime
    consent_status: ConsentState
    case_id: UUID | None = None
    processing_status: WorkflowState | None = None


class DemoRunPage(Contract):
    runs: Annotated[list[DemoRun], Field(max_length=20)]
    next_offset: int | None = None


class DemoReceipt(Contract):
    event: Literal[
        "CONSENT_RECORDED",
        "CONSENT_EXPIRED",
        "OPERATION_BLOCKED",
        "SUBMISSION_REPLAY",
        "WORKFLOW_TRANSITION",
        "JOB_RETRY",
        "JOB_TERMINAL",
        "HUMAN_REVIEW",
        "WITHDRAWAL",
        "RETENTION",
    ]
    occurred_at: AwareDatetime


class DemoEvidence(Contract):
    run: DemoRun
    observed_at: AwareDatetime
    receipt_only: bool
    consent_recorded: bool
    consent_policy_valid: bool
    blocking_observed: bool
    replay_observed: bool
    failure_observed: bool
    provenance_validated: bool
    review_task_authorized: bool
    review_started_at: AwareDatetime | None = None
    review_completed_at: AwareDatetime | None = None
    review_record_saved_at: AwareDatetime | None = None
    withdrawn_at: AwareDatetime | None = None
    disposal_confirmed: bool
    receipts: Annotated[list[DemoReceipt], Field(max_length=50)]
    receipts_truncated: bool
    provider: Literal["MOCK_SYNTHETIC_DEVELOPMENT_ONLY"] = "MOCK_SYNTHETIC_DEVELOPMENT_ONLY"
