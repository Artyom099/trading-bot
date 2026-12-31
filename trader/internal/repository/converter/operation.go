package converter

import (
	"fmt"

	"github.com/google/uuid"

	servModel "github.com/Artyom099/trading-bot/trader/internal/model"
	repoModel "github.com/Artyom099/trading-bot/trader/internal/repository/model"
)

// ToRepoSLOperation принимает HTTP-метаданные отдельно от бизнес-модели.
// nil не заменяется HTTP 200: статус GET не является результатом исходного PATCH.
func ToRepoSLOperation(operation servModel.SLOperation, httpStatus *int) repoModel.RepoSLOperation {
	change := operation.Change
	record := repoModel.RepoSLOperation{
		OperationID: change.OperationID.String(),
		StorageID:   change.StorageID.String(),
		Server:      change.Account.Server,
		Login:       change.Account.Login,
		Ticket:      change.Ticket,
		PositionID:  change.PositionID,
		SL:          change.SL,
		ExpectedSL:  change.ExpectedSL,
		HTTPStatus:  copyPointer(httpStatus),
	}
	if state := operation.State; state != nil {
		status := string(state.Status)
		record.Status = &status
		record.Code = string(state.Code)
		record.Message = state.Message
		record.Retcode = copyPointer(state.Retcode)
		record.Comment = copyPointer(state.Comment)
	}
	return record
}

func ToModelSLOperation(record repoModel.RepoSLOperation) (servModel.SLOperation, error) {
	operationID, err := uuid.Parse(record.OperationID)
	if err != nil {
		return servModel.SLOperation{}, fmt.Errorf("decode stored operation_id: %w", err)
	}

	storageID, err := uuid.Parse(record.StorageID)
	if err != nil {
		return servModel.SLOperation{}, fmt.Errorf("decode stored storage_id: %w", err)
	}

	operation := servModel.SLOperation{
		Change: servModel.SLChange{
			OperationID: operationID,
			StorageID:   storageID,
			Account:     servModel.Account{Server: record.Server, Login: record.Login},
			Ticket:      record.Ticket,
			PositionID:  record.PositionID,
			SL:          record.SL,
			ExpectedSL:  record.ExpectedSL,
		},
	}
	if record.Status != nil {
		status := servModel.OperationStatus(*record.Status)
		switch status {
		case servModel.OperationPending, servModel.OperationSucceeded, servModel.OperationFailed, servModel.OperationUnknown:
		default:
			return servModel.SLOperation{}, fmt.Errorf("unknown stored operation status: %q", status)
		}

		operation.State = &servModel.OperationState{
			Status:  status,
			Code:    servModel.ErrorCode(record.Code),
			Message: record.Message,
			Retcode: copyPointer(record.Retcode),
			Comment: copyPointer(record.Comment),
		}
	}
	return operation, nil
}

func copyPointer[T any](source *T) *T {
	if source == nil {
		return nil
	}
	value := *source
	return &value
}
