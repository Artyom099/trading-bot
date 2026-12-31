package mt5adapter

import (
	"context"
	"errors"
	"io"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"

	"github.com/Artyom099/trading-bot/trader/internal/model"
)

func TestDealsReadPreciseNumbersAndBothQueries(t *testing.T) {
	const account = `"account":{"server":"Broker-Demo","login":9223372036854775807}`
	const deal = `{"ticket":9223372036854775807,"order":9223372036854775806,"position_id":9223372036854775805,"magic":5001,"symbol":"GOLD","type":"buy","entry":"out","reason":"tp","volume":0.123456789012345678901234567890,"time_msc":1798624800000}`
	for _, opening := range []string{"", "true", "false", "null"} {
		t.Run("opening="+opening, func(t *testing.T) {
			calls := 0
			server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
				calls++
				if r.Method != http.MethodGet || r.URL.Path != "/v1/deals" {
					t.Errorf("unexpected request %s %s", r.Method, r.URL)
				}
				query := r.URL.Query()
				if opening == "" {
					if len(query) != 2 || query.Get("from") != "2026-12-30T10:00:00Z" || query.Get("to") != "2026-12-30T10:02:00Z" {
						t.Errorf("unexpected period query: %v", query)
					}
				} else if len(query) != 1 || query.Get("position_id") != "9223372036854775805" {
					t.Errorf("unexpected position query: %v", query)
				}
				body := "{" + account + `,"deals":[` + deal + "]"
				if opening != "" {
					body += `,"opening_complete":` + opening
				}
				_, _ = io.WriteString(w, body+"}")
			}))
			t.Cleanup(server.Close)
			client := NewClient(server.URL + "/")
			var snapshot model.DealsSnapshot
			if opening == "" {
				zone := time.FixedZone("test", 3*60*60)
				from := time.Date(2026, 12, 30, 13, 0, 0, 0, zone)
				result, err := client.GetDeals(context.Background(), model.DealsPeriod{From: from, To: from.Add(2 * time.Minute)})
				if err != nil {
					t.Fatal(err)
				}
				snapshot = result
			} else {
				result, err := client.GetPositionDeals(context.Background(), 9223372036854775805)
				if err != nil {
					t.Fatal(err)
				}
				if (result.OpeningComplete == nil) != (opening == "null") || (result.OpeningComplete != nil && *result.OpeningComplete != (opening == "true")) {
					t.Fatalf("wrong opening_complete: %v", result.OpeningComplete)
				}
				snapshot = result.DealsSnapshot
			}
			if calls != 1 || len(snapshot.Deals) != 1 || snapshot.Account.Login != 9223372036854775807 {
				t.Fatalf("unexpected snapshot/calls: %+v / %d", snapshot, calls)
			}
			got := snapshot.Deals[0]
			if got.Volume.String() != "0.123456789012345678901234567890" || got.Ticket != 9223372036854775807 || got.Order != 9223372036854775806 || got.PositionID != 9223372036854775805 {
				t.Fatalf("precision lost: %+v", got)
			}
		})
	}
}

func TestDealsHTTPErrorIsNotEmptyHistory(t *testing.T) {
	calls := 0
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		calls++
		w.WriteHeader(http.StatusServiceUnavailable)
		_, _ = io.WriteString(w, `{"code":"mt5_unavailable","error":"history unavailable"}`)
	}))
	t.Cleanup(server.Close)
	_, err := NewClient(server.URL).GetPositionDeals(context.Background(), 1)
	if err == nil || !strings.Contains(err.Error(), "503") || !strings.Contains(err.Error(), "mt5_unavailable") || calls != 1 {
		t.Fatalf("unexpected error/calls: %v / %d", err, calls)
	}
}

func TestDealsValidationAndCancellation(t *testing.T) {
	client := NewClient(":invalid")
	now := time.Now()
	for _, period := range []model.DealsPeriod{{}, {From: now}, {To: now}, {From: now, To: now.Add(-time.Second)}} {
		if _, err := client.GetDeals(context.Background(), period); err == nil {
			t.Fatal("expected invalid period error")
		}
	}
	for _, positionID := range []int64{0, -1} {
		if _, err := client.GetPositionDeals(context.Background(), positionID); err == nil {
			t.Fatal("expected invalid position error")
		}
	}
	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	_, err := NewClient("http://127.0.0.1:1").GetPositionDeals(ctx, 1)
	if !errors.Is(err, context.Canceled) {
		t.Fatalf("expected canceled request, got %v", err)
	}
}
