package model

import "github.com/google/uuid"

type AdapterFailure struct {
	Code      ErrorCode
	Message   string
	Retcode   *int64
	Comment   *string
	StorageID *uuid.UUID
}

type ErrorCode string

const (
	CodeInvalidRequest         ErrorCode = "invalid_request"
	CodeAccountModeNotAllowed  ErrorCode = "account_mode_not_allowed"
	CodePositionClosed         ErrorCode = "position_closed"
	CodePositionNotFound       ErrorCode = "position_not_found"
	CodeOperationNotFound      ErrorCode = "operation_not_found"
	CodeUnknownSymbol          ErrorCode = "unknown_symbol"
	CodeAccountChanged         ErrorCode = "account_changed"
	CodeSLChanged              ErrorCode = "sl_changed"
	CodeOperationPending       ErrorCode = "operation_pending"
	CodeOperationUnknown       ErrorCode = "operation_unknown"
	CodeOperationConflict      ErrorCode = "operation_conflict"
	CodeStorageChanged         ErrorCode = "storage_changed"
	CodeUnsupportedFillingMode ErrorCode = "unsupported_filling_mode"
	CodeMT5Rejected            ErrorCode = "mt5_rejected"
	CodeExecutionUnknown       ErrorCode = "execution_unknown"
	CodeInternalError          ErrorCode = "internal_error"
	CodeMT5Unavailable         ErrorCode = "mt5_unavailable"
	CodeOperationInterrupted   ErrorCode = "operation_interrupted"
)
