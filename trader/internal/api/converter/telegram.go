package converter

import (
	"fmt"
	"strings"
	"time"

	telegram_v1 "github.com/Artyom099/trading-bot/shared/pkg/telegram/v1"
	"github.com/Artyom099/trading-bot/trader/internal/model"
)

func ToModelSignal(in telegram_v1.Signal, sentAt time.Time) model.ReceivedSignal {
	return model.ReceivedSignal{
		SentAt: sentAt,
		Signal: model.Signal{
			Side:   model.Side(in.Side),
			Symbol: in.Symbol,
			SL:     in.SL,
			TP:     in.TP1,
			TP2:    in.TP2,
			TP3:    in.TP3,
			Entry:  in.Entry,
		},
	}
}

func ToTelegramStopReply(change model.TradingStateChange) string {
	if !change.Changed {
		return fmt.Sprintf("⛔ Торговля уже остановлена (%s). Включить: /start", change.Status.Reason)
	}
	return "⛔ Торговля остановлена. Новые сделки не открываются, открытые позиции не тронуты. Включить: /start"
}

func ToTelegramResumeReply(change model.TradingStateChange) string {
	if change.Ignored {
		return ""
	}
	if !change.Changed {
		return "✅ Торговля уже включена."
	}
	return "✅ Торговля включена."
}

func ToTelegramStatusReply(status model.TradingStatus) string {
	var text strings.Builder
	if status.Stopped {
		fmt.Fprintf(&text, "Торговля: ⛔ остановлена (%s, с %s)\n", status.Reason, status.Since.Local().Format("2006-01-02 15:04:05"))
	} else {
		text.WriteString("Торговля: ✅ включена\n")
	}
	fmt.Fprintf(&text, "Ошибок подряд: %s\n", counter(status.ConsecutiveErrors, status.MaxConsecutiveErrors))
	fmt.Fprintf(&text, "Сигналов за 24 ч: %s", counter(status.SignalsLast24h, status.MaxSignalsPerDay))
	return text.String()
}

func counter(current, limit int) string {
	if limit == 0 {
		return fmt.Sprintf("%d (без лимита)", current)
	}
	return fmt.Sprintf("%d/%d", current, limit)
}
