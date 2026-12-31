package converter

import (
	"encoding/json"
	"os"
	"reflect"
	"testing"
	"time"

	"github.com/google/uuid"

	clientModel "github.com/Artyom099/trading-bot/trader/internal/client/http/mt5adapter/model"
	servModel "github.com/Artyom099/trading-bot/trader/internal/model"
)

func contractExamples(t *testing.T) map[string]json.RawMessage {
	t.Helper()
	data, err := os.ReadFile("../../../../docs/features/1-breakeven-after-tp1/examples.json")
	if err != nil {
		t.Fatal(err)
	}
	var examples map[string]json.RawMessage
	if err := json.Unmarshal(data, &examples); err != nil {
		t.Fatal(err)
	}
	return examples
}

func TestHealthAndPositionsToBusinessModels(t *testing.T) {
	examples := contractExamples(t)
	var healthDTO clientModel.HealthResponse
	if err := json.Unmarshal(examples["health"], &healthDTO); err != nil {
		t.Fatal(err)
	}
	health, err := ToModelAdapterState(healthDTO)
	if err != nil {
		t.Fatal(err)
	}
	if health.StorageID.String() != healthDTO.StorageID || health.Account == nil || health.Account.MarginMode != servModel.MarginModeHedging {
		t.Fatalf("health metadata changed: %+v", health)
	}
	var positionsDTO clientModel.PositionsResponse
	if err := json.Unmarshal(examples["positions"], &positionsDTO); err != nil {
		t.Fatal(err)
	}
	positions := ToModelPositions(positionsDTO)
	if positions.Account != health.Account.Account || len(positions.Positions) != 1 {
		t.Fatalf("position account changed: %+v", positions)
	}
	position := positions.Positions[0]
	if position.Ticket != 7002 || position.PositionID != 7002 || position.Magic != 5002 || position.Side != servModel.SideBuy || position.PriceOpen != 2000 || position.SL != 1980 || position.TP != 2020 || position.TimeMSC != 1798624800000 {
		t.Fatalf("position data changed: %+v", position)
	}
	healthDTO.Account = nil
	health, err = ToModelAdapterState(healthDTO)
	if err != nil || health.Account != nil {
		t.Fatalf("missing account was replaced: %+v, %v", health, err)
	}
}

func TestDealConversionPreservesPrecisionAndClosureEvidence(t *testing.T) {
	var response clientModel.PositionDealsResponse
	if err := json.Unmarshal(contractExamples(t)["position_deals"], &response); err != nil {
		t.Fatal(err)
	}
	response.Deals[0].Ticket = 9007199254740993
	response.Deals[0].Volume = clientModel.Decimal("0.123456789012345678901234567890")
	for _, complete := range []*bool{nil, new(bool), pointer(true)} {
		response.OpeningComplete = complete
		history := ToModelPositionHistory(response)
		if !reflect.DeepEqual(history.OpeningComplete, complete) {
			t.Fatalf("opening_complete changed: got %v, want %v", history.OpeningComplete, complete)
		}
		deal := history.Deals[0]
		if deal.Ticket != 9007199254740993 || deal.Volume.String() != "0.123456789012345678901234567890" {
			t.Fatalf("deal precision lost: %+v", deal)
		}
		closing := history.Deals[1]
		if closing.Entry != servModel.DealEntryOut || closing.Type != servModel.DealTypeSell || closing.Reason != servModel.DealReasonTP || closing.PositionID != deal.PositionID {
			t.Fatalf("closure evidence changed: %+v", closing)
		}
	}
	if ToModelDeals(clientModel.DealsResponse{}).Deals != nil {
		t.Fatal("missing deals were replaced with a successful empty result")
	}
	if ToModelDeals(clientModel.DealsResponse{Deals: []clientModel.Deal{}}).Deals == nil {
		t.Fatal("successful empty result was replaced with missing deals")
	}
}

func TestOperationToBusinessModelAndBackToRequest(t *testing.T) {
	examples := contractExamples(t)
	for _, name := range []string{"operation_pending", "operation_succeeded", "operation_failed", "operation_unknown"} {
		t.Run(name, func(t *testing.T) {
			var response clientModel.OperationResponse
			if err := json.Unmarshal(examples[name], &response); err != nil {
				t.Fatal(err)
			}
			operation, err := ToModelOperation(response)
			if err != nil {
				t.Fatal(err)
			}
			if string(operation.State.Status) != response.Status || string(operation.State.Code) != response.Code || operation.State.Message != response.Error || !reflect.DeepEqual(operation.State.Retcode, response.Retcode) || !reflect.DeepEqual(operation.State.Comment, response.Comment) {
				t.Fatalf("operation result changed: %+v", operation)
			}
			change := servModel.SLChange{
				OperationID: operation.OperationID,
				StorageID:   operation.StorageID,
				Account:     operation.Account,
				Ticket:      operation.Ticket,
				PositionID:  operation.PositionID,
				SL:          2000,
				ExpectedSL:  1980,
			}
			var want clientModel.ChangeSLRequest
			if err := json.Unmarshal(examples["change_sl"], &want); err != nil {
				t.Fatal(err)
			}
			if got := ToMT5ChangeSLRequest(change); !reflect.DeepEqual(got, want) {
				t.Fatalf("PATCH parameters changed: got %+v, want %+v", got, want)
			}
			change.ExpectedSL = 0
			if got := ToMT5ChangeSLRequest(change); got.ExpectedSL != 0 {
				t.Fatal("missing stop was changed during conversion")
			}
		})
	}
}

func TestFailuresAndOrderResultsToBusinessModels(t *testing.T) {
	examples := contractExamples(t)
	for _, name := range []string{"change_sl_error", "operation_not_found"} {
		var response clientModel.ErrorResponse
		if err := json.Unmarshal(examples[name], &response); err != nil {
			t.Fatal(err)
		}
		failure, err := ToModelAdapterFailure(response)
		if err != nil {
			t.Fatal(err)
		}
		if string(failure.Code) != response.Code || failure.Message != response.Error || !reflect.DeepEqual(failure.Retcode, response.Retcode) || !reflect.DeepEqual(failure.Comment, response.Comment) {
			t.Fatalf("failure details changed: %+v", failure)
		}
		if response.StorageID != nil && (failure.StorageID == nil || failure.StorageID.String() != *response.StorageID) {
			t.Fatal("storage identity lost from operation_not_found")
		}
	}
	var response clientModel.OrderResponse
	if err := json.Unmarshal(examples["open_order"], &response); err != nil {
		t.Fatal(err)
	}
	result := ToModelOrderResult(response)
	if result.Outcome != servModel.OrderOutcomeFilled || result.Mode != servModel.ExecutionModeLive || result.Retcode == nil || *result.Retcode != 10009 || result.Order == nil || *result.Order != 7001 || result.Deal == nil || *result.Deal != 8001 {
		t.Fatalf("execution evidence changed: %+v", result)
	}
}

func TestInvalidUUIDsAreNotReplacedWithNewIdentities(t *testing.T) {
	if _, err := ToModelAdapterState(clientModel.HealthResponse{StorageID: "invalid"}); err == nil {
		t.Fatal("accepted invalid storage_id")
	}
	valid := uuid.MustParse("00000000-0000-4000-8000-000000000001").String()
	for _, response := range []clientModel.OperationResponse{
		{OperationID: "invalid", StorageID: valid},
		{OperationID: valid, StorageID: "invalid"},
	} {
		if _, err := ToModelOperation(response); err == nil {
			t.Fatal("accepted invalid operation identity")
		}
	}
	if _, err := ToModelAdapterFailure(clientModel.ErrorResponse{StorageID: pointer("invalid")}); err == nil {
		t.Fatal("accepted invalid error storage_id")
	}
}

func TestDealsPeriodQueryPreservesTimeInUTC(t *testing.T) {
	from := time.Date(2026, 12, 30, 12, 58, 0, 123000000, time.FixedZone("test", 3*60*60))
	query := ToMT5DealsPeriodQuery(servModel.DealsPeriod{From: from, To: from.Add(4 * time.Minute)})
	if query.From != "2026-12-30T09:58:00.123Z" || query.To != "2026-12-30T10:02:00.123Z" {
		t.Fatalf("period lost precision or timezone: %+v", query)
	}
}

func pointer[T any](value T) *T {
	return &value
}
