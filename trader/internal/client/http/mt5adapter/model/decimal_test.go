package model

import (
	"encoding/json"
	"testing"
)

func TestDecimalRejectsNonNumbers(t *testing.T) {
	for _, data := range []string{`"0.03"`, "null", "true", "false", "[]", "{}", "NaN", "Infinity", "-Infinity"} {
		t.Run(data, func(t *testing.T) {
			var value Decimal
			if err := json.Unmarshal([]byte(data), &value); err == nil {
				t.Fatalf("accepted non-numeric volume %s", data)
			}
		})
	}
}

func TestDecimalMarshalRejectsInvalidValues(t *testing.T) {
	for _, value := range []Decimal{"", "NaN", "Infinity", "01", "not a number"} {
		t.Run(value.String(), func(t *testing.T) {
			if data, err := json.Marshal(value); err == nil {
				t.Fatalf("accepted invalid volume %q as %s", value, data)
			}
		})
	}
}

func TestDecimalPreservesExponent(t *testing.T) {
	const data = "1.234567890123456789e-10"
	var value Decimal
	if err := json.Unmarshal([]byte(data), &value); err != nil {
		t.Fatal(err)
	}
	encoded, err := json.Marshal(value)
	if err != nil {
		t.Fatal(err)
	}
	if string(encoded) != data {
		t.Fatalf("volume changed: got %s, want %s", encoded, data)
	}
}
