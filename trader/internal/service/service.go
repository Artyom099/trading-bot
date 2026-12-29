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

type IKillSwitchService interface {
	Stopped() (bool, string)
	Stop(ctx context.Context, reason string) error
	Resume(ctx context.Context) (wasStopped bool, err error)
	AllowSignal(ctx context.Context) (allowed, stoppedNow bool, err error)
	RecordTradeResult(ctx context.Context, tradeErr error) (stoppedNow bool, err error)
	Status() model.TradingStatus
}
