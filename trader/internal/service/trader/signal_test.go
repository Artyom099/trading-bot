package trader

import (
	"context"
	"errors"
	"reflect"
	"testing"
	"time"

	"github.com/Artyom099/trading-bot/trader/internal/model"
	killSwitchRepository "github.com/Artyom099/trading-bot/trader/internal/repository/killswitch"
	def "github.com/Artyom099/trading-bot/trader/internal/service"
	"github.com/Artyom099/trading-bot/trader/internal/service/killswitch"
)

var testVolumes = model.TPVolumes{TP1: 0.01, TP2: 0.02, TP3: 0.03}

const testMaxAge = time.Minute

func validSignal() model.Signal {
	return model.Signal{
		Side: model.SideSell, Symbol: "GOLD", Entry: 4167.55, SL: 4175.89,
		TP: 4163.38, TP2: 4159.21, TP3: 4155.05,
	}
}

func newKillSwitch(t *testing.T, cfg model.KillSwitchConfig) def.IKillSwitchService {
	t.Helper()
	ks, err := killswitch.NewService(cfg, killSwitchRepository.NewRepository(""))
	if err != nil {
		t.Fatal(err)
	}
	if err := ks.Restore(t.Context()); err != nil {
		t.Fatal(err)
	}
	return ks
}

type mt5AdapterStub struct {
	signals []model.Signal
	err     error
}

func (m *mt5AdapterStub) OpenOrder(_ context.Context, signal model.Signal) error {
	m.signals = append(m.signals, signal)
	return m.err
}

func TestHandleSignalBuildsTrades(t *testing.T) {
	signal := validSignal()
	onlyTP1, noTP1, noTP2, noTargets := signal, signal, signal, signal
	onlyTP1.TP2, onlyTP1.TP3 = 0, 0
	noTP1.TP = 0
	noTP2.TP2 = 0
	noTargets.TP, noTargets.TP2, noTargets.TP3 = 0, 0, 0
	trade := func(tp, volume float64, comment string) model.Signal {
		return model.Signal{Side: signal.Side, Symbol: signal.Symbol, Entry: signal.Entry, SL: signal.SL, TP: tp, Volume: volume, Comment: comment}
	}
	cases := []struct {
		name    string
		signal  model.Signal
		volumes model.TPVolumes
		want    []model.Signal
	}{
		{"all targets", signal, testVolumes, []model.Signal{trade(signal.TP, .01, "tp1"), trade(signal.TP2, .02, "tp2"), trade(signal.TP3, .03, "tp3")}},
		{"single target", onlyTP1, testVolumes, []model.Signal{trade(signal.TP, .01, "tp1")}},
		{"missing TP1", noTP1, testVolumes, []model.Signal{trade(signal.TP2, .02, "tp2"), trade(signal.TP3, .03, "tp3")}},
		{"missing TP2", noTP2, testVolumes, []model.Signal{trade(signal.TP, .01, "tp1"), trade(signal.TP3, .03, "tp3")}},
		{"zero TP2 volume", signal, model.TPVolumes{TP1: .01, TP3: .03}, []model.Signal{trade(signal.TP, .01, "tp1"), trade(signal.TP3, .03, "tp3")}},
		{"zero volumes", signal, model.TPVolumes{}, nil},
		{"no targets", noTargets, testVolumes, nil},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			adapter := &mt5AdapterStub{}
			ks := newKillSwitch(t, model.KillSwitchConfig{})
			svc := NewService(adapter, tc.volumes, testMaxAge, ks, nil)
			if err := svc.HandleSignal(t.Context(), model.ReceivedSignal{Signal: tc.signal, SentAt: time.Now()}); err != nil {
				t.Fatal(err)
			}
			if !reflect.DeepEqual(adapter.signals, tc.want) {
				t.Fatalf("trades: got %+v, want %+v", adapter.signals, tc.want)
			}
			wantSignals := 1
			if len(tc.want) == 0 {
				wantSignals = 0
			}
			if got := ks.Status().SignalsLast24h; got != wantSignals {
				t.Fatalf("accepted signals: got %d, want %d", got, wantSignals)
			}
		})
	}
}

func TestHandleSignalContinuesAfterOpeningFailure(t *testing.T) {
	openErr := errors.New("mt5 adapter down")
	adapter := &mt5AdapterStub{err: openErr}
	svc := NewService(adapter, testVolumes, testMaxAge, newKillSwitch(t, model.KillSwitchConfig{}), nil)
	err := svc.HandleSignal(t.Context(), model.ReceivedSignal{Signal: validSignal(), SentAt: time.Now()})
	if !errors.Is(err, openErr) || len(adapter.signals) != 3 {
		t.Fatalf("opening failure changed processing: err=%v, calls=%d", err, len(adapter.signals))
	}
}

func TestHandleSignalAgePolicy(t *testing.T) {
	for _, maxAge := range []time.Duration{testMaxAge, 0} {
		t.Run(maxAge.String(), func(t *testing.T) {
			adapter := &mt5AdapterStub{}
			ks := newKillSwitch(t, model.KillSwitchConfig{})
			svc := NewService(adapter, testVolumes, maxAge, ks, nil)
			err := svc.HandleSignal(t.Context(), model.ReceivedSignal{Signal: validSignal(), SentAt: time.Now().Add(-24 * time.Hour)})
			if err != nil {
				t.Fatal(err)
			}
			want := 0
			if maxAge == 0 {
				want = 3
			}
			if len(adapter.signals) != want {
				t.Fatalf("opening calls: got %d, want %d", len(adapter.signals), want)
			}
			if maxAge != 0 && ks.Status().SignalsLast24h != 0 {
				t.Fatal("stale signal consumed the daily limit")
			}
		})
	}
}

func TestNoTradesReason(t *testing.T) {
	if got := noTradesMessage(model.Signal{}); got != msgNoTargets {
		t.Fatal(got)
	}
	if got := noTradesMessage(validSignal()); got != msgZeroVolume {
		t.Fatal(got)
	}
}
