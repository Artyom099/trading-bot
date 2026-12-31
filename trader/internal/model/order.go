package model

type OrderResult struct {
	Mode    ExecutionMode
	Outcome OrderOutcome
	Code    ErrorCode
	Message string
	Retcode *int64
	Comment *string
	Order   *int64
	Deal    *int64
}

type ExecutionMode string

const (
	ExecutionModeLive   ExecutionMode = "live"
	ExecutionModeDryRun ExecutionMode = "dry-run"
)

type OrderOutcome string

const (
	OrderOutcomeFilled   OrderOutcome = "filled"
	OrderOutcomePartial  OrderOutcome = "partial"
	OrderOutcomeRejected OrderOutcome = "rejected"
	OrderOutcomeUnknown  OrderOutcome = "unknown"
	OrderOutcomeDryRun   OrderOutcome = "dry_run"
)
