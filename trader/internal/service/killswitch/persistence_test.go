package killswitch_test

import (
	"path/filepath"
	"testing"

	"github.com/Artyom099/trading-bot/trader/internal/model"
	killSwitchRepository "github.com/Artyom099/trading-bot/trader/internal/repository/killswitch"
	"github.com/Artyom099/trading-bot/trader/internal/service"
	"github.com/Artyom099/trading-bot/trader/internal/service/killswitch"
)

func restoredService(t *testing.T, file string) service.IKillSwitchService {
	t.Helper()
	s, err := killswitch.NewService(model.KillSwitchConfig{}, killSwitchRepository.NewRepository(file))
	if err != nil {
		t.Fatal(err)
	}
	if err := s.Restore(t.Context()); err != nil {
		t.Fatal(err)
	}
	return s
}

func TestStatePersistsAcrossRestart(t *testing.T) {
	file := filepath.Join(t.TempDir(), "nested", "killswitch.json")
	first := restoredService(t, file)
	if _, _, err := first.AllowSignal(t.Context()); err != nil {
		t.Fatal(err)
	}
	if err := first.Stop(t.Context(), "saved stop"); err != nil {
		t.Fatal(err)
	}
	second := restoredService(t, file)
	status := second.Status()
	if !status.Stopped || status.Reason != "saved stop" || !status.Since.Equal(first.Status().Since) || status.SignalsLast24h != 0 {
		t.Fatalf("state after restart: %+v", status)
	}
	if allowed, stoppedNow, err := second.AllowSignal(t.Context()); allowed || stoppedNow || err != nil {
		t.Fatal("restored stop allowed trading")
	}
	if _, err := second.Resume(t.Context()); err != nil {
		t.Fatal(err)
	}
	if stopped, _ := restoredService(t, file).Stopped(); stopped {
		t.Fatal("resume lost after restart")
	}
}
