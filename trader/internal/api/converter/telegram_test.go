package converter

import (
	"strings"
	"testing"
	"time"

	"github.com/Artyom099/trading-bot/trader/internal/model"
)

func TestRepeatedControlRepliesAndStatus(t *testing.T) {
	if got := ToTelegramStopReply(model.TradingStateChange{Status: model.TradingStatus{Reason: "вручную"}}); got != "⛔ Торговля уже остановлена (вручную). Включить: /start" {
		t.Fatal(got)
	}
	if got := ToTelegramResumeReply(model.TradingStateChange{}); got != "✅ Торговля уже включена." {
		t.Fatal(got)
	}
	if got := ToTelegramResumeReply(model.TradingStateChange{Ignored: true}); got != "" {
		t.Fatal("ignored resume produced a reply")
	}
	status := model.TradingStatus{Stopped: true, Reason: "вручную", Since: time.Date(2026, 12, 30, 10, 0, 0, 0, time.Local), SignalsLast24h: 1}
	text := ToTelegramStatusReply(status)
	for _, want := range []string{"остановлена (вручную, с 2026-12-30 10:00:00)", "0 (без лимита)", "1 (без лимита)"} {
		if !strings.Contains(text, want) {
			t.Fatalf("status %q must contain %q", text, want)
		}
	}
}
