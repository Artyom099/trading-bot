package app

import (
	"context"
	"time"

	"github.com/go-telegram/bot"
	"github.com/go-telegram/bot/models"
	"go.uber.org/zap"

	"github.com/Artyom099/trading-bot/platform/pkg/closer"
	"github.com/Artyom099/trading-bot/platform/pkg/logger"
	"github.com/Artyom099/trading-bot/trader/internal/config"
)

type App struct {
	diContainer *diContainer
}

func New(ctx context.Context) (*App, error) {
	a := &App{}

	err := a.initDeps(ctx)
	if err != nil {
		return nil, err
	}

	return a, nil
}

func (a *App) Run(ctx context.Context) error {
	go a.runTelegramBot(ctx)

	<-ctx.Done()
	logger.Info(ctx, "Shutdown signal received")
	return nil
}

func (a *App) initDeps(ctx context.Context) error {
	inits := []func(context.Context) error{
		a.initDI,
		a.initLogger,
		a.initCloser,
		a.initKillSwitch,
		a.initTelegramBot,
	}

	for _, f := range inits {
		err := f(ctx)
		if err != nil {
			return err
		}
	}

	a.diContainer.InitTraderService()

	return nil
}

func (a *App) initDI(_ context.Context) error {
	a.diContainer = NewDiContainer()
	return nil
}

func (a *App) initLogger(ctx context.Context) error {
	return logger.Init(
		ctx,
		config.AppConfig().Logger.Level(),
		config.AppConfig().Logger.AsJson(),
		config.AppConfig().Logger.EnableOTLP(),
	)
}

func (a *App) initCloser(_ context.Context) error {
	closer.SetLogger(logger.Logger())
	return nil
}

func (a *App) initKillSwitch(ctx context.Context) error {
	err := a.diContainer.InitKillSwitch()
	if err != nil {
		return err
	}

	if stopped, reason := a.diContainer.killSwitch.Stopped(); stopped {
		logger.Warn(ctx, "trading is STOPPED (state restored from file), send /start to resume", zap.String("reason", reason))
	}

	return nil
}

func (a *App) initTelegramBot(_ context.Context) error {
	telegramBot := a.diContainer.TelegramBot()

	telegramBot.RegisterHandlerMatchFunc(func(_ *models.Update) bool {
		return true
	}, a.handleTelegramUpdate)

	return nil
}

func (a *App) handleTelegramUpdate(ctx context.Context, b *bot.Bot, update *models.Update) {
	msg := update.Message // новое сообщение в личном чате с ботом, группе или супергруппе
	if msg == nil {
		msg = update.ChannelPost // новая публикация в Telegram-канале
	}
	if msg == nil {
		logger.Debug(ctx, "no message or channel post found in update")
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

	if a.handleTelegramCommand(ctx, b, msg, sentAt) {
		return
	}

	err := a.diContainer.TraderService().HandleMessage(ctx, msg.Chat.ID, text, sentAt)
	if err != nil {
		logger.Error(ctx, "failed to handle telegram message", zap.Error(err))
	}
}

func (a *App) handleTelegramCommand(ctx context.Context, b *bot.Bot, msg *models.Message, sentAt time.Time) bool {
	// Команды управления принимаем только из Text, подпись — источник сигнала.
	if msg.Text == "" {
		return false
	}

	reply, handled := a.diContainer.TraderService().HandleCommand(ctx, msg.Chat.ID, msg.Text, sentAt)
	if !handled || reply == "" {
		return handled
	}

	_, err := b.SendMessage(ctx, &bot.SendMessageParams{ChatID: msg.Chat.ID, Text: reply})
	if err != nil {
		logger.Error(ctx, "failed to send command reply", zap.Error(err))
	}

	return true
}

func (a *App) runTelegramBot(ctx context.Context) {
	logger.Info(ctx, "🚀 Telegram bot running")
	a.diContainer.TelegramBot().Start(ctx)
}
