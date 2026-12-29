package app

import (
	"context"

	"github.com/go-telegram/bot/models"
	"go.uber.org/zap"

	"github.com/Artyom099/trading-bot/platform/pkg/closer"
	"github.com/Artyom099/trading-bot/platform/pkg/logger"
	telegramV1 "github.com/Artyom099/trading-bot/trader/internal/api/telegram/v1"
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
		a.initTraderService,
		a.initTelegramBot,
	}

	for _, f := range inits {
		err := f(ctx)
		if err != nil {
			return err
		}
	}

	return nil
}

func (a *App) initTraderService(_ context.Context) error {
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
	err := a.diContainer.InitKillSwitch(ctx)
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
	handler := telegramV1.NewAPI(a.diContainer.TraderService(), config.AppConfig().Telegram.ChatID())

	telegramBot.RegisterHandlerMatchFunc(func(_ *models.Update) bool {
		return true
	}, handler.HandleUpdate)

	return nil
}

func (a *App) runTelegramBot(ctx context.Context) {
	logger.Info(ctx, "🚀 Telegram bot running")
	a.diContainer.TelegramBot().Start(ctx)
}
