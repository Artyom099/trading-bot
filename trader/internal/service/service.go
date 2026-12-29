package service

import (
	"context"
	"time"

	"github.com/Artyom099/trading-bot/trader/internal/model"
)

type ITraderService interface {
	HandleSignal(ctx context.Context, received model.ReceivedSignal) error
	StopTrading(ctx context.Context) model.TradingStateChange
	ResumeTrading(ctx context.Context, sentAt time.Time) model.TradingStateChange
	TradingStatus() model.TradingStatus
}
