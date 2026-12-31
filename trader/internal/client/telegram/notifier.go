package telegram

import (
	"context"
	"time"

	"github.com/go-telegram/bot"

	"github.com/Artyom099/trading-bot/trader/internal/client/converter"
	"github.com/Artyom099/trading-bot/trader/internal/model"
)

const sendTimeout = 5 * time.Second

type notifier struct {
	bot    *bot.Bot
	chatID int64
}

func NewNotifier(b *bot.Bot, chatID int64) *notifier {
	return &notifier{bot: b, chatID: chatID}
}

func (n *notifier) NotifyAutoStop(ctx context.Context, notification model.AutoStopNotification) error {
	ctx, cancel := context.WithTimeout(ctx, sendTimeout)
	defer cancel()

	_, err := n.bot.SendMessage(ctx, &bot.SendMessageParams{ChatID: n.chatID, Text: converter.ToTelegramAutoStopText(notification)})

	return err
}
