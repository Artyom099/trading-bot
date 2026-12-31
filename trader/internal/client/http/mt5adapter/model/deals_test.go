package model

import (
	"encoding/json"
	"maps"
	"strings"
	"testing"
)

const historyJSON = `{"account":{"server":"Broker-Demo","login":123},"deals":[{"ticket":1,"order":2,"position_id":3,"magic":5001,"symbol":"GOLD","type":"buy","entry":"out","reason":"tp","volume":1.234567890123456789e-9,"time_msc":1798624800000}]}`

func TestDecodeDealsExponentAndEmptyHistory(t *testing.T) {
	response, err := DecodeDeals([]byte(historyJSON), false)
	if err != nil || response.Deals[0].Volume.String() != "1.234567890123456789e-9" {
		t.Fatalf("volume not preserved: %+v / %v", response, err)
	}
	empty := []byte(`{"account":{"server":"Broker-Demo","login":123},"deals":[]}`)
	response, err = DecodeDeals(empty, false)
	if err != nil || response.Deals == nil || len(response.Deals) != 0 {
		t.Fatalf("expected empty non-null history: %+v / %v", response, err)
	}
}

func TestDecodeDealsRejectsIncompleteRecords(t *testing.T) {
	var envelope map[string]json.RawMessage
	if err := json.Unmarshal([]byte(historyJSON), &envelope); err != nil {
		t.Fatal(err)
	}
	var rows []map[string]json.RawMessage
	if err := json.Unmarshal(envelope["deals"], &rows); err != nil {
		t.Fatal(err)
	}
	for key := range rows[0] {
		for _, value := range []json.RawMessage{nil, json.RawMessage("null")} {
			t.Run(key+"="+string(value), func(t *testing.T) {
				row := maps.Clone(rows[0])
				row[key] = value
				if value == nil {
					delete(row, key)
				}
				data, err := json.Marshal([]map[string]json.RawMessage{row})
				if err != nil {
					t.Fatal(err)
				}
				envelope["deals"] = data
				data, err = json.Marshal(envelope)
				if err != nil {
					t.Fatal(err)
				}
				if _, err := DecodeDeals(data, false); err == nil {
					t.Fatal("incomplete deal accepted")
				}
			})
		}
	}
}

func TestDecodeDealsRejectsWrongTypesAndEnums(t *testing.T) {
	for _, change := range [][2]string{
		{`"volume":1.234567890123456789e-9`, `"volume":"0.1"`},
		{`"volume":1.234567890123456789e-9`, `"volume":true`},
		{`"volume":1.234567890123456789e-9`, `"volume":NaN`},
		{`"ticket":1`, `"ticket":1.0`},
		{`"ticket":1`, `"ticket":9223372036854775808`},
		{`"type":"buy"`, `"type":"buy|sell"`},
		{`"entry":"out"`, `"entry":"unknown"`},
		{`"reason":"tp"`, `"reason":1`},
		{`"reason":"tp"`, `"reason":"unknown"`},
		{`"server":"Broker-Demo"`, `"server":" "`},
		{`"login":123`, `"login":0`},
	} {
		t.Run(change[1], func(t *testing.T) {
			if _, err := DecodeDeals([]byte(strings.Replace(historyJSON, change[0], change[1], 1)), false); err == nil {
				t.Fatal("invalid history accepted")
			}
		})
	}
	for _, body := range []string{`null`, `{}`, `{"account":null,"deals":[]}`, `{"account":{"server":"Broker-Demo","login":123},"deals":null}`, historyJSON + `{}`} {
		if _, err := DecodeDeals([]byte(body), false); err == nil {
			t.Fatalf("invalid body accepted: %s", body)
		}
	}
	if _, err := DecodeDeals([]byte(historyJSON), true); err == nil {
		t.Fatal("missing opening_complete accepted")
	}
	withOpening := strings.TrimSuffix(historyJSON, "}") + `,"opening_complete":null}`
	if _, err := DecodeDeals([]byte(withOpening), false); err == nil {
		t.Fatal("unexpected opening_complete accepted")
	}
}
