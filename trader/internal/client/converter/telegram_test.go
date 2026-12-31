package converter

import (
	"strings"
	"testing"

	"github.com/Artyom099/trading-bot/trader/internal/model"
)

func TestAutoStopTextKeepsOperatorMessage(t *testing.T) {
	cases := []struct {
		event model.AutoStopNotification
		want  string
	}{
		{model.AutoStopNotification{Reason: "ошибок подряд: 2", LastError: "adapter down"}, "⛔ Автостоп: ошибок подряд: 2.\nНовые сделки не открываются, открытые позиции не тронуты.\nПоследняя ошибка: adapter down\nВключить: /start"},
		{model.AutoStopNotification{Reason: "лимит сигналов за 24 ч: 1", SignalSkipped: true}, "⛔ Автостоп: лимит сигналов за 24 ч: 1.\nНовые сделки не открываются, открытые позиции не тронуты.\nЭтот сигнал пропущен.\nВключить: /start"},
	}
	for _, tc := range cases {
		if got := ToTelegramAutoStopText(tc.event); got != tc.want {
			t.Fatalf("notification changed:\ngot %q\nwant %q", got, tc.want)
		}
	}
	text := ToTelegramAutoStopText(model.AutoStopNotification{Reason: "test", LastError: strings.Repeat("я", 1000)})
	if !strings.Contains(text, strings.Repeat("я", 300)+"…") || strings.Contains(text, strings.Repeat("я", 301)) || !strings.HasSuffix(text, "Включить: /start") {
		t.Fatal("error truncation lost Unicode boundaries or resume instruction")
	}
}
