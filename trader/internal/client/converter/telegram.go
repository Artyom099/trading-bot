package converter

import (
	"fmt"

	"github.com/Artyom099/trading-bot/trader/internal/model"
)

const maxErrorNoteLen = 300

func ToTelegramAutoStopText(notification model.AutoStopNotification) string {
	text := fmt.Sprintf("⛔ Автостоп: %s.\nНовые сделки не открываются, открытые позиции не тронуты.", notification.Reason)
	if notification.SignalSkipped {
		text += "\nЭтот сигнал пропущен."
	}

	if notification.LastError != "" {
		detail := notification.LastError
		if runes := []rune(detail); len(runes) > maxErrorNoteLen {
			detail = string(runes[:maxErrorNoteLen]) + "…"
		}
		text += "\nПоследняя ошибка: " + detail
	}

	return text + "\nВключить: /start"
}
