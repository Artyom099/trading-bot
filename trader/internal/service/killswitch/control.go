package killswitch

import (
	"context"
	"fmt"
	"time"

	"github.com/Artyom099/trading-bot/trader/internal/model"
)

// Stopped сообщает, остановлена ли торговля, и причину.
func (s *service) Stopped() (bool, string) {
	s.mu.Lock()
	defer s.mu.Unlock()

	return s.st.Stopped, s.st.Reason
}

// Stop останавливает торговлю. Если уже остановлена, причина остаётся первой.
// При ошибке сохранения торговля всё равно остановлена (в памяти).
func (s *service) Stop(ctx context.Context, reason string) error {
	s.mu.Lock()
	defer s.mu.Unlock()

	_, err := s.stopLocked(ctx, reason)

	return err
}

// Resume включает торговлю и обнуляет счётчики ошибок и сигналов.
// wasStopped — была ли торговля остановлена до вызова.
func (s *service) Resume(ctx context.Context) (wasStopped bool, err error) {
	s.mu.Lock()
	defer s.mu.Unlock()

	wasStopped = s.st.Stopped
	s.st = model.KillSwitchState{}
	s.consecutiveErrors = 0
	s.signals = nil

	return wasStopped, s.killSwitchRepository.Save(ctx, s.st)
}

// AllowSignal вызывается один раз на каждый принятый сигнал. Возвращает false,
// если торговля остановлена или лимит сигналов за 24 часа исчерпан (тогда
// выключатель срабатывает, stoppedNow=true).
func (s *service) AllowSignal(ctx context.Context) (allowed, stoppedNow bool, err error) {
	s.mu.Lock()
	defer s.mu.Unlock()

	if s.st.Stopped {
		return false, false, nil
	}

	now := s.now()
	s.pruneSignals(now)

	if s.cfg.MaxSignalsPerDay > 0 && len(s.signals) >= s.cfg.MaxSignalsPerDay {
		stoppedNow, err = s.stopLocked(ctx, fmt.Sprintf("лимит сигналов за 24 ч: %d", s.cfg.MaxSignalsPerDay))
		return false, stoppedNow, err
	}

	s.signals = append(s.signals, now)

	return true, false, nil
}

// RecordTradeResult учитывает результат открытия сделки: успех сбрасывает счётчик
// ошибок подряд, неудача увеличивает его и может остановить торговлю.
func (s *service) RecordTradeResult(ctx context.Context, tradeErr error) (stoppedNow bool, err error) {
	s.mu.Lock()
	defer s.mu.Unlock()

	if tradeErr == nil {
		s.consecutiveErrors = 0
		return false, nil
	}

	s.consecutiveErrors++
	if s.cfg.MaxConsecutiveErrors > 0 && s.consecutiveErrors >= s.cfg.MaxConsecutiveErrors {
		return s.stopLocked(ctx, fmt.Sprintf("ошибок подряд: %d", s.consecutiveErrors))
	}

	return false, nil
}

func (s *service) Status() model.TradingStatus {
	s.mu.Lock()
	defer s.mu.Unlock()

	s.pruneSignals(s.now())

	return model.TradingStatus{
		Stopped:              s.st.Stopped,
		Reason:               s.st.Reason,
		Since:                s.st.Since,
		ConsecutiveErrors:    s.consecutiveErrors,
		SignalsLast24h:       len(s.signals),
		MaxConsecutiveErrors: s.cfg.MaxConsecutiveErrors,
		MaxSignalsPerDay:     s.cfg.MaxSignalsPerDay,
	}
}

func (s *service) stopLocked(ctx context.Context, reason string) (stoppedNow bool, err error) {
	if s.st.Stopped {
		return false, nil
	}

	s.st = model.KillSwitchState{Stopped: true, Reason: reason, Since: s.now()}

	return true, s.killSwitchRepository.Save(ctx, s.st)
}

func (s *service) pruneSignals(now time.Time) {
	cutoff := now.Add(-signalsWindow)
	i := 0
	for i < len(s.signals) && s.signals[i].Before(cutoff) {
		i++
	}
	s.signals = s.signals[i:]
}
