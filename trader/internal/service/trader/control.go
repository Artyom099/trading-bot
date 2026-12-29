package trader

import (
	"context"
	"time"

	"go.uber.org/zap"

	"github.com/Artyom099/trading-bot/platform/pkg/logger"
	"github.com/Artyom099/trading-bot/trader/internal/killswitch"
	"github.com/Artyom099/trading-bot/trader/internal/model"
)

func (s *service) StopTrading(ctx context.Context) model.TradingStateChange {
	stopped, _ := s.killSwitch.Stopped()
	if !stopped {
		if err := s.killSwitch.Stop(killswitch.ReasonManual); err != nil {
			logger.Error(ctx, "failed to persist kill switch state", zap.Error(err))
		}
		logger.Warn(ctx, "trading stopped by command")
	}
	return model.TradingStateChange{Status: s.TradingStatus(), Changed: !stopped}
}

func (s *service) ResumeTrading(ctx context.Context, sentAt time.Time) model.TradingStateChange {
	if age := time.Since(sentAt); s.maxSignalAge > 0 && age > s.maxSignalAge {
		logger.Warn(ctx, "stale resume command ignored", zap.Duration("age", age.Round(time.Second)))
		return model.TradingStateChange{Ignored: true}
	}

	wasStopped, err := s.killSwitch.Resume()
	if err != nil {
		logger.Error(ctx, "failed to persist kill switch state", zap.Error(err))
	}
	if wasStopped {
		logger.Info(ctx, "trading resumed by command")
	}
	return model.TradingStateChange{Status: s.TradingStatus(), Changed: wasStopped}
}

func (s *service) TradingStatus() model.TradingStatus {
	status := s.killSwitch.Status()
	return model.TradingStatus{
		Stopped:              status.Stopped,
		Reason:               status.Reason,
		Since:                status.Since,
		ConsecutiveErrors:    status.ConsecutiveErrors,
		SignalsLast24h:       status.SignalsLast24h,
		MaxConsecutiveErrors: status.MaxConsecutiveErrors,
		MaxSignalsPerDay:     status.MaxSignalsPerDay,
	}
}
