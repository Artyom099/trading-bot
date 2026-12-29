package v1

import "github.com/Artyom099/trading-bot/trader/internal/service"

type api struct {
	traderService service.ITraderService
	chatID        int64
}

func NewAPI(traderService service.ITraderService, chatID int64) *api {
	return &api{traderService: traderService, chatID: chatID}
}
