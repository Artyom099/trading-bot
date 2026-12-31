package model

import (
	"encoding/json"
	"os"
	"reflect"
	"testing"
)

func contractExamples(t *testing.T) map[string]json.RawMessage {
	t.Helper()
	data, err := os.ReadFile("../../../../../../docs/features/1-breakeven-after-tp1/examples.json")
	if err != nil {
		t.Fatal(err)
	}
	var examples map[string]json.RawMessage
	if err := json.Unmarshal(data, &examples); err != nil {
		t.Fatal(err)
	}
	return examples
}

func TestMT5ContractExamples(t *testing.T) {
	examples := contractExamples(t)
	models := map[string]any{
		"health":              new(HealthResponse),
		"open_order":          new(OrderResponse),
		"positions":           new(PositionsResponse),
		"period_deals":        new(DealsResponse),
		"position_deals":      new(PositionDealsResponse),
		"change_sl":           new(ChangeSLRequest),
		"change_sl_error":     new(ErrorResponse),
		"operation_pending":   new(OperationResponse),
		"operation_succeeded": new(OperationResponse),
		"operation_failed":    new(OperationResponse),
		"operation_unknown":   new(OperationResponse),
		"operation_not_found": new(ErrorResponse),
	}
	if len(examples) != len(models) {
		t.Fatalf("examples: got %d, want %d", len(examples), len(models))
	}
	for name, destination := range models {
		t.Run(name, func(t *testing.T) {
			data := examples[name]
			if err := json.Unmarshal(data, destination); err != nil {
				t.Fatal(err)
			}
			encoded, err := json.Marshal(destination)
			if err != nil {
				t.Fatal(err)
			}
			var want, got any
			if err := json.Unmarshal(data, &want); err != nil {
				t.Fatal(err)
			}
			if err := json.Unmarshal(encoded, &got); err != nil {
				t.Fatal(err)
			}
			if !reflect.DeepEqual(got, want) {
				t.Fatalf("contract changed during round trip:\ngot  %s\nwant %s", encoded, data)
			}
		})
	}
}

func TestDealPreservesIntegerAndDecimalPrecision(t *testing.T) {
	data := `{"ticket":9007199254740993,"order":9007199254740995,"position_id":9007199254740997,"magic":5001,"symbol":"GOLD","type":"buy","entry":"in","reason":"expert","volume":0.123456789012345678901234567890,"time_msc":1798624799000}`
	var deal Deal
	if err := json.Unmarshal([]byte(data), &deal); err != nil {
		t.Fatal(err)
	}
	if deal.Ticket != 9007199254740993 || deal.Order != 9007199254740995 || deal.PositionID != 9007199254740997 {
		t.Fatalf("identifiers lost precision: %+v", deal)
	}
	if deal.Volume.String() != "0.123456789012345678901234567890" {
		t.Fatalf("volume lost precision: %s", deal.Volume)
	}
	encoded, err := json.Marshal(deal)
	if err != nil {
		t.Fatal(err)
	}
	if string(encoded) != data {
		t.Fatalf("precision changed:\ngot  %s\nwant %s", encoded, data)
	}
}

func TestOpeningCompleteJSONStates(t *testing.T) {
	for _, value := range []string{"true", "false", "null"} {
		t.Run(value, func(t *testing.T) {
			data := `{"account":{"server":"Broker-Demo","login":123},"deals":[],"opening_complete":` + value + `}`
			var response PositionDealsResponse
			if err := json.Unmarshal([]byte(data), &response); err != nil {
				t.Fatal(err)
			}
			encoded, err := json.Marshal(response)
			if err != nil {
				t.Fatal(err)
			}
			if string(encoded) != data {
				t.Fatalf("opening_complete changed: got %s, want %s", encoded, data)
			}
		})
	}
}

func TestOptionalDiagnosticsPreserveZeroAndEmptyString(t *testing.T) {
	data := `{"status":"unknown","code":"execution_unknown","error":"no definitive result","retcode":0,"comment":""}`
	var state OperationState
	if err := json.Unmarshal([]byte(data), &state); err != nil {
		t.Fatal(err)
	}
	encoded, err := json.Marshal(state)
	if err != nil {
		t.Fatal(err)
	}
	if string(encoded) != data {
		t.Fatalf("available diagnostics were omitted: got %s, want %s", encoded, data)
	}
}
