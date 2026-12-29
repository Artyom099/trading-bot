package converter

import (
	"reflect"
	"testing"

	"github.com/google/uuid"

	servModel "github.com/Artyom099/trading-bot/trader/internal/model"
)

func TestOperationStorageRoundTrip(t *testing.T) {
	operation := servModel.SLOperation{
		Change: servModel.SLChange{
			OperationID: uuid.MustParse("00000000-0000-4000-8000-000000000002"),
			StorageID:   uuid.MustParse("00000000-0000-4000-8000-000000000001"),
			Account:     servModel.Account{Server: "Broker-Demo", Login: 123},
			Ticket:      9007199254740993,
			PositionID:  9007199254740995,
			SL:          2000,
			ExpectedSL:  0,
		},
	}
	for _, state := range []*servModel.OperationState{
		nil,
		{Status: servModel.OperationPending},
		{Status: servModel.OperationSucceeded, Retcode: pointer(int64(10009))},
		{Status: servModel.OperationFailed, Code: servModel.CodeMT5Rejected, Message: "rejected", Retcode: pointer(int64(10016))},
		{Status: servModel.OperationUnknown, Code: servModel.CodeExecutionUnknown, Message: "no result", Retcode: pointer(int64(0)), Comment: pointer("")},
	} {
		operation.State = state
		httpStatuses := []*int{nil}
		if state != nil && state.Status == servModel.OperationSucceeded {
			httpStatuses = append(httpStatuses, pointer(204))
		}
		if state != nil && (state.Status == servModel.OperationFailed || state.Status == servModel.OperationUnknown) {
			httpStatuses = append(httpStatuses, pointer(502))
		}
		for _, httpStatus := range httpStatuses {
			record := ToRepoSLOperation(operation, httpStatus)
			if !reflect.DeepEqual(record.HTTPStatus, httpStatus) {
				t.Fatal("original PATCH HTTP status changed")
			}
			restored, err := ToModelSLOperation(record)
			if err != nil {
				t.Fatal(err)
			}
			if !reflect.DeepEqual(restored, operation) {
				t.Fatalf("operation data changed: got %+v, want %+v", restored, operation)
			}
			if got := ToRepoSLOperation(restored, record.HTTPStatus); !reflect.DeepEqual(got, record) {
				t.Fatal("stored operation was changed by conversion")
			}
		}
	}
}

func TestCorruptStoredOperationIsRejected(t *testing.T) {
	operation := servModel.SLOperation{
		Change: servModel.SLChange{
			OperationID: uuid.MustParse("00000000-0000-4000-8000-000000000002"),
			StorageID:   uuid.MustParse("00000000-0000-4000-8000-000000000001"),
		},
	}
	for _, field := range []string{"operation_id", "storage_id", "status"} {
		t.Run(field, func(t *testing.T) {
			record := ToRepoSLOperation(operation, nil)
			switch field {
			case "operation_id":
				record.OperationID = "invalid"
			case "storage_id":
				record.StorageID = "invalid"
			case "status":
				record.Status = pointer("unsupported")
			}
			if _, err := ToModelSLOperation(record); err == nil {
				t.Fatal("corrupt journal data was accepted")
			}
		})
	}
}

func pointer[T any](value T) *T {
	return &value
}
