package app

import (
	"fmt"

	"github.com/go-telegram/bot"

	mt5adapter "github.com/Artyom099/trading-bot/trader/internal/client/http/mt5adapter"
	telegramClient "github.com/Artyom099/trading-bot/trader/internal/client/telegram"
	"github.com/Artyom099/trading-bot/trader/internal/config"
	"github.com/Artyom099/trading-bot/trader/internal/killswitch"
	"github.com/Artyom099/trading-bot/trader/internal/service"
	traderService "github.com/Artyom099/trading-bot/trader/internal/service/trader"
)

type diContainer struct {
	traderService service.ITraderService
	telegramBot   *bot.Bot
	killSwitch    *killswitch.Switch
}

func NewDiContainer() *diContainer {
	return &diContainer{}
}

// InitTraderService создаёт сервис после инициализации стоп-крана;
// TelegramBot() обеспечивает готовность бота для уведомлений.
func (d *diContainer) InitTraderService() {
	var (
		cfg    = config.AppConfig()
		chatID = cfg.Telegram.ChatID()
	)

	d.traderService = traderService.NewService(
		mt5adapter.NewClient(cfg.MT5.AdapterURL()),
		cfg.Trade.Volumes(),
		cfg.Trade.MaxSignalAge(),
		d.killSwitch,
		telegramClient.NewNotifier(d.TelegramBot(), chatID),
	)
}

func (d *diContainer) TraderService() service.ITraderService {
	return d.traderService
}

// InitKillSwitch читает сохранённое состояние стоп-крана. Вызывать до InitTraderService().
func (d *diContainer) InitKillSwitch() error {
	ks, err := killswitch.New(killswitch.Config{
		MaxConsecutiveErrors: config.AppConfig().KillSwitch.MaxConsecutiveErrors(),
		MaxSignalsPerDay:     config.AppConfig().KillSwitch.MaxSignalsPerDay(),
		StateFile:            config.AppConfig().KillSwitch.StateFile(),
	})
	if err != nil {
		return err
	}

	d.killSwitch = ks

	return nil
}

func (d *diContainer) TelegramBot() *bot.Bot {
	if d.telegramBot == nil {
		b, err := bot.New(
			config.AppConfig().Telegram.Token(),
			bot.WithAllowedUpdates(bot.AllowedUpdates{"message", "channel_post"}),
		)
		if err != nil {
			panic(fmt.Sprintf("failed to create telegram bot: %s\n", err.Error()))
		}

		d.telegramBot = b
	}

	return d.telegramBot
}
