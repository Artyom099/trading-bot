package v1

import (
	"context"
	"strings"
	"time"

	"github.com/go-telegram/bot"
	"github.com/go-telegram/bot/models"
	"go.uber.org/zap"

	"github.com/Artyom099/trading-bot/platform/pkg/logger"
	telegramV1 "github.com/Artyom099/trading-bot/shared/pkg/telegram/v1"
	"github.com/Artyom099/trading-bot/trader/internal/api/converter"
)

func (a *api) HandleUpdate(ctx context.Context, b *bot.Bot, update *models.Update) {
	msg := update.Message
	if msg == nil {
		msg = update.ChannelPost
	}
	if msg == nil {
		logger.Debug(ctx, "no message or channel post found in update")
		return
	}

	if msg.Chat.ID != a.chatID {
		return
	}

	text := msg.Text
	if text == "" {
		text = msg.Caption
	}
	if text == "" {
		logger.Debug(ctx, "no text or caption found in message")
		return
	}

	sentAt := time.Unix(int64(msg.Date), 0)
	// Подпись является источником сигнала, но не команд управления.
	if msg.Text != "" && a.handleCommand(ctx, b, msg, sentAt) {
		return
	}

	in, err := telegramV1.Decode(text)
	if err != nil {
		logger.Warn(ctx, "skip telegram message", zap.String("text", text), zap.Error(err))
		return
	}

	if err := a.traderService.HandleSignal(ctx, converter.ToModelSignal(in, sentAt)); err != nil {
		logger.Error(ctx, "failed to handle trading signal", zap.Error(err))
	}
}

func (a *api) handleCommand(ctx context.Context, b *bot.Bot, msg *models.Message, sentAt time.Time) bool {
	var reply string
	switch parseCommand(msg.Text) {
	case "/stop":
		reply = converter.ToTelegramStopReply(a.traderService.StopTrading(ctx))
	case "/start":
		reply = converter.ToTelegramResumeReply(a.traderService.ResumeTrading(ctx, sentAt))
	case "/status":
		reply = converter.ToTelegramStatusReply(a.traderService.TradingStatus())
	default:
		return false
	}

	if reply != "" {
		if _, err := b.SendMessage(ctx, &bot.SendMessageParams{ChatID: msg.Chat.ID, Text: reply}); err != nil {
			logger.Error(ctx, "failed to send command reply", zap.Error(err))
		}
	}

	return true
}

func parseCommand(text string) string {
	fields := strings.Fields(text)
	if len(fields) == 0 || !strings.HasPrefix(fields[0], "/") {
		return ""
	}

	command, _, _ := strings.Cut(strings.ToLower(fields[0]), "@")
	return command
}
