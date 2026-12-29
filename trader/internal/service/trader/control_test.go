package trader

import (
	"context"
	"errors"
	"strings"
	"testing"
	"time"

	"github.com/Artyom099/trading-bot/trader/internal/killswitch"
	"github.com/Artyom099/trading-bot/trader/internal/model"
)

type notifierStub struct {
	notifications []model.AutoStopNotification
	err           error
}

func (n *notifierStub) NotifyAutoStop(_ context.Context, notification model.AutoStopNotification) error {
	n.notifications = append(n.notifications, notification)
	return n.err
}

func TestTradingControlUsesBusinessState(t *testing.T) {
	adapter := &mt5AdapterStub{}
	ks := newKillSwitch(t, killswitch.Config{MaxConsecutiveErrors: 5, MaxSignalsPerDay: 20})
	notifier := &notifierStub{}
	svc := NewService(adapter, testVolumes, testMaxAge, ks, notifier)
	if change := svc.ResumeTrading(t.Context(), time.Now()); change.Changed || change.Ignored || change.Status.Stopped {
		t.Fatalf("running state changed: %+v", change)
	}
	if change := svc.StopTrading(t.Context()); !change.Changed || !change.Status.Stopped || change.Status.Reason != killswitch.ReasonManual {
		t.Fatalf("stop result: %+v", change)
	}
	if change := svc.StopTrading(t.Context()); change.Changed || !change.Status.Stopped {
		t.Fatalf("repeated stop changed state: %+v", change)
	}
	if err := svc.HandleSignal(t.Context(), model.ReceivedSignal{Signal: validSignal(), SentAt: time.Now()}); err != nil || len(adapter.signals) != 0 {
		t.Fatal("stopped trading accepted a signal")
	}
	if change := svc.ResumeTrading(t.Context(), time.Now().Add(-2*testMaxAge)); !change.Ignored {
		t.Fatal("stale resume must be ignored")
	}
	if !svc.TradingStatus().Stopped {
		t.Fatal("stale resume changed control state")
	}
	if change := svc.ResumeTrading(t.Context(), time.Now()); !change.Changed || change.Ignored || change.Status.Stopped {
		t.Fatalf("resume result: %+v", change)
	}
	if err := svc.HandleSignal(t.Context(), model.ReceivedSignal{Signal: validSignal(), SentAt: time.Now()}); err != nil || len(adapter.signals) != 3 {
		t.Fatalf("resumed trading did not accept a signal: %v", err)
	}
	status := svc.TradingStatus()
	if status.Stopped || status.SignalsLast24h != 1 || status.MaxSignalsPerDay != 20 || status.MaxConsecutiveErrors != 5 {
		t.Fatalf("status metadata changed: %+v", status)
	}
	if len(notifier.notifications) != 0 {
		t.Fatal("manual control emitted an auto-stop notification")
	}
}

func TestErrorLimitStopsBetweenTargets(t *testing.T) {
	openErr := errors.New("mt5 adapter down")
	adapter := &mt5AdapterStub{err: openErr}
	notifier := &notifierStub{}
	ks := newKillSwitch(t, killswitch.Config{MaxConsecutiveErrors: 2})
	svc := NewService(adapter, testVolumes, testMaxAge, ks, notifier)
	err := svc.HandleSignal(t.Context(), model.ReceivedSignal{Signal: validSignal(), SentAt: time.Now()})
	if !errors.Is(err, openErr) || len(adapter.signals) != 2 || !svc.TradingStatus().Stopped {
		t.Fatalf("error limit changed: err=%v, calls=%d", err, len(adapter.signals))
	}
	if len(notifier.notifications) != 1 {
		t.Fatal("expected one auto-stop event")
	}
	event := notifier.notifications[0]
	if !strings.Contains(event.Reason, "ошибок подряд: 2") || event.LastError != openErr.Error() || event.SignalSkipped {
		t.Fatalf("incorrect auto-stop data: %+v", event)
	}
	adapter.signals = nil
	_ = svc.HandleSignal(t.Context(), model.ReceivedSignal{Signal: validSignal(), SentAt: time.Now()})
	if len(adapter.signals) != 0 || len(notifier.notifications) != 1 {
		t.Fatal("stopped trading retried or notified twice")
	}
}

func TestSignalLimitAndNotificationFailure(t *testing.T) {
	for _, notifyErr := range []error{nil, errors.New("notification unavailable")} {
		adapter := &mt5AdapterStub{}
		notifier := &notifierStub{err: notifyErr}
		ks := newKillSwitch(t, killswitch.Config{MaxSignalsPerDay: 2})
		svc := NewService(adapter, testVolumes, testMaxAge, ks, notifier)
		for i := 0; i < 3; i++ {
			if err := svc.HandleSignal(t.Context(), model.ReceivedSignal{Signal: validSignal(), SentAt: time.Now()}); err != nil {
				t.Fatal(err)
			}
		}
		if len(adapter.signals) != 6 || !svc.TradingStatus().Stopped || len(notifier.notifications) != 1 {
			t.Fatal("signal limit or notification failure changed stopping behavior")
		}
		event := notifier.notifications[0]
		if !event.SignalSkipped || event.LastError != "" || !strings.Contains(event.Reason, "лимит сигналов") {
			t.Fatalf("incorrect signal-limit event: %+v", event)
		}
	}
}

func TestResumeResetsCountersEvenWhenAlreadyRunning(t *testing.T) {
	svc := NewService(&mt5AdapterStub{}, testVolumes, testMaxAge, newKillSwitch(t, killswitch.Config{}), nil)
	_ = svc.HandleSignal(t.Context(), model.ReceivedSignal{Signal: validSignal(), SentAt: time.Now()})
	change := svc.ResumeTrading(t.Context(), time.Now())
	if change.Changed || change.Status.SignalsLast24h != 0 {
		t.Fatalf("running resume did not reset counters: %+v", change)
	}
}

func TestResumeWithAgeFilterDisabled(t *testing.T) {
	ks := newKillSwitch(t, killswitch.Config{})
	svc := NewService(&mt5AdapterStub{}, testVolumes, 0, ks, nil)
	svc.StopTrading(t.Context())
	change := svc.ResumeTrading(t.Context(), time.Now().Add(-24*time.Hour))
	if !change.Changed || change.Ignored || change.Status.Stopped {
		t.Fatalf("disabled age filter rejected resume: %+v", change)
	}
}

func TestAutoStopWithoutNotifier(t *testing.T) {
	svc := NewService(&mt5AdapterStub{}, testVolumes, testMaxAge, newKillSwitch(t, killswitch.Config{MaxSignalsPerDay: 1}), nil)
	for i := 0; i < 2; i++ {
		if err := svc.HandleSignal(t.Context(), model.ReceivedSignal{Signal: validSignal(), SentAt: time.Now()}); err != nil {
			t.Fatal(err)
		}
	}
	if !svc.TradingStatus().Stopped {
		t.Fatal("missing notifier prevented auto-stop")
	}
}
