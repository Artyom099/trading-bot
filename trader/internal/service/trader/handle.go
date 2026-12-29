package trader

import (
	"context"
	"errors"
	"fmt"
	"time"

	"go.uber.org/zap"

	"github.com/Artyom099/trading-bot/platform/pkg/logger"
	"github.com/Artyom099/trading-bot/trader/internal/model"
)

func (s *service) HandleSignal(ctx context.Context, received model.ReceivedSignal) error {
	if age := time.Since(received.SentAt); s.maxSignalAge > 0 && age > s.maxSignalAge {
		logger.Warn(ctx, "skip stale trading signal",
			zap.String("symbol", received.Signal.Symbol),
			zap.Duration("age", age.Round(time.Second)),
			zap.Duration("max_age", s.maxSignalAge),
		)
		return nil
	}

	signal := received.Signal

	trades := s.buildTrades(signal)
	if len(trades) == 0 {
		logger.Warn(ctx, noTradesMessage(signal), zap.String("symbol", signal.Symbol))
		return nil
	}

	allowed, stoppedNow, err := s.killSwitch.AllowSignal(ctx)
	if err != nil {
		logger.Error(ctx, "failed to persist kill switch state", zap.Error(err))
	}
	if stoppedNow {
		s.onAutoStop(ctx, true, nil)
	}
	if !allowed {
		_, reason := s.killSwitch.Stopped()
		logger.Warn(ctx, "trading is stopped, signal skipped", zap.String("reason", reason))
		return nil
	}

	// Сделки открываем по очереди. Сбой одной не отменяет остальные, повторов нет:
	// после таймаута неизвестно, открылась ли сделка, и повтор может дать дубль.
	var errs []error
	for _, trade := range trades {
		if stopped, reason := s.killSwitch.Stopped(); stopped {
			logger.Warn(ctx, "trading stopped, remaining trades skipped",
				zap.String("target", trade.Comment), zap.String("reason", reason))
			break
		}

		logger.Info(ctx, "opening trade",
			zap.String("target", trade.Comment),
			zap.String("side", string(trade.Side)),
			zap.String("symbol", trade.Symbol),
			zap.Float64("volume", trade.Volume),
			zap.Float64("entry", trade.Entry),
			zap.Float64("sl", trade.SL),
			zap.Float64("tp", trade.TP),
		)

		openErr := s.mt5Adapter.OpenOrder(ctx, trade)
		if openErr != nil {
			logger.Error(ctx, "failed to open trade", zap.String("target", trade.Comment), zap.Error(openErr))
			errs = append(errs, fmt.Errorf("%s: %w", trade.Comment, openErr))
		}

		stoppedNow, saveErr := s.killSwitch.RecordTradeResult(ctx, openErr)
		if saveErr != nil {
			logger.Error(ctx, "failed to persist kill switch state", zap.Error(saveErr))
		}
		if stoppedNow {
			s.onAutoStop(ctx, false, openErr)
		}
	}

	return errors.Join(errs...)
}

const (
	msgNoTargets  = "no trades to open: no targets in signal"
	msgZeroVolume = "no trades to open: zero volume (TRADE_VOLUME_TP*) for all targets in signal"
)

// noTradesMessage объясняет, почему по разобранному сигналу не открыто ни одной сделки:
// в нём нет целей или у всех его целей нулевой объём.
func noTradesMessage(signal model.Signal) string {
	if signal.TP <= 0 && signal.TP2 <= 0 && signal.TP3 <= 0 {
		return msgNoTargets
	}

	return msgZeroVolume
}

// buildTrades делает по одной сделке на каждую цель сигнала (TP1, TP2, TP3) с её объёмом.
// Цель, которой нет в сигнале, или с нулевым объёмом пропускается.
// Если в сигнале нет ни одной цели, ничего не открывается.
func (s *service) buildTrades(signal model.Signal) []model.Signal {
	targets := []struct {
		name   string
		price  float64
		volume float64
	}{
		{"tp1", signal.TP, s.volumes.TP1},
		{"tp2", signal.TP2, s.volumes.TP2},
		{"tp3", signal.TP3, s.volumes.TP3},
	}

	var trades []model.Signal
	for _, t := range targets {
		if t.price <= 0 || t.volume <= 0 {
			continue
		}

		trades = append(trades, tradeFor(signal, t.name, t.price, t.volume))
	}

	return trades
}

func tradeFor(signal model.Signal, name string, tp, volume float64) model.Signal {
	signal.TP = tp
	signal.TP2 = 0
	signal.TP3 = 0
	signal.Volume = volume
	signal.Comment = name

	return signal
}

func (s *service) onAutoStop(ctx context.Context, signalSkipped bool, openErr error) {
	_, reason := s.killSwitch.Stopped()
	logger.Error(ctx, "kill switch triggered: trading stopped", zap.String("reason", reason))

	if s.notifier == nil {
		return
	}

	notification := model.AutoStopNotification{Reason: reason, SignalSkipped: signalSkipped}
	if openErr != nil {
		notification.LastError = openErr.Error()
	}
	if err := s.notifier.NotifyAutoStop(ctx, notification); err != nil {
		logger.Error(ctx, "failed to send kill switch notification", zap.Error(err))
	}
}
