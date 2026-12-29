package telegram

import (
	"context"

	"github.com/Artyom099/trading-bot/trader/internal/model"
)

// INotifier — отправка служебных сообщений в рабочий Telegram-чат.
type INotifier interface {
	NotifyAutoStop(ctx context.Context, notification model.AutoStopNotification) error
}
