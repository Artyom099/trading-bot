package model

import "github.com/google/uuid"

type SLChange struct {
	OperationID uuid.UUID
	StorageID   uuid.UUID
	Account     Account
	Ticket      int64
	PositionID  int64
	SL          float64
	ExpectedSL  float64
}

type OperationState struct {
	Status  OperationStatus
	Code    ErrorCode
	Message string
	Retcode *int64
	Comment *string
}

type OperationSnapshot struct {
	OperationID uuid.UUID
	StorageID   uuid.UUID
	Account     Account
	Ticket      int64
	PositionID  int64
	State       OperationState
}

// SLOperation.State=nil означает, что состояние операции у адаптера не установлено.
type SLOperation struct {
	Change SLChange
	State  *OperationState
}

type OperationStatus string

const (
	OperationPending   OperationStatus = "pending"
	OperationSucceeded OperationStatus = "succeeded"
	OperationFailed    OperationStatus = "failed"
	OperationUnknown   OperationStatus = "unknown"
)
