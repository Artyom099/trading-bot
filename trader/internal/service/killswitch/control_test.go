package killswitch

import (
	"context"
	"errors"
	"sync"
	"testing"
	"time"

	"github.com/Artyom099/trading-bot/trader/internal/model"
)

var errTrade = errors.New("trade failed")

func mustNew(t *testing.T, cfg model.KillSwitchConfig) *service {
	t.Helper()

	s, err := NewService(cfg, &repositoryStub{})
	if err != nil {
		t.Fatalf("New: %v", err)
	}

	if err := s.Restore(t.Context()); err != nil {
		t.Fatal(err)
	}
	return s
}

func mustRecordTradeResult(t *testing.T, s *service, tradeErr error) bool {
	t.Helper()

	stoppedNow, err := s.RecordTradeResult(t.Context(), tradeErr)
	if err != nil {
		t.Fatalf("RecordTradeResult: %v", err)
	}
	return stoppedNow
}

func mustAllowSignal(t *testing.T, s *service) (allowed, stoppedNow bool) {
	t.Helper()

	allowed, stoppedNow, err := s.AllowSignal(t.Context())
	if err != nil {
		t.Fatalf("AllowSignal: %v", err)
	}
	return allowed, stoppedNow
}

func TestStopAndResume(t *testing.T) {
	s := mustNew(t, model.KillSwitchConfig{})

	if stopped, _ := s.Stopped(); stopped {
		t.Fatal("must be running by default")
	}
	if err := s.Stop(t.Context(), model.KillSwitchReasonManual); err != nil {
		t.Fatalf("Stop: %v", err)
	}
	if stopped, reason := s.Stopped(); !stopped || reason != model.KillSwitchReasonManual {
		t.Fatalf("got stopped=%v reason=%q", stopped, reason)
	}

	// повторный Stop не затирает первую причину
	if err := s.Stop(t.Context(), "другая причина"); err != nil {
		t.Fatalf("Stop: %v", err)
	}
	if _, reason := s.Stopped(); reason != model.KillSwitchReasonManual {
		t.Fatalf("reason overwritten: %q", reason)
	}

	was, err := s.Resume(t.Context())
	if err != nil || !was {
		t.Fatalf("Resume: was=%v err=%v", was, err)
	}
	if stopped, _ := s.Stopped(); stopped {
		t.Fatal("must be running after Resume")
	}
	if was, _ := s.Resume(t.Context()); was {
		t.Fatal("second Resume must report wasStopped=false")
	}
}

func TestNegativeLimitsRejected(t *testing.T) {
	if _, err := NewService(model.KillSwitchConfig{MaxConsecutiveErrors: -1}, &repositoryStub{}); err == nil {
		t.Fatal("expected error")
	}
	if _, err := NewService(model.KillSwitchConfig{MaxSignalsPerDay: -1}, &repositoryStub{}); err == nil {
		t.Fatal("expected error")
	}
}

func TestConsecutiveErrorsStop(t *testing.T) {
	s := mustNew(t, model.KillSwitchConfig{MaxConsecutiveErrors: 3})

	for i := 1; i <= 2; i++ {
		if mustRecordTradeResult(t, s, errTrade) {
			t.Fatalf("stopped too early at error %d", i)
		}
	}
	if !mustRecordTradeResult(t, s, errTrade) {
		t.Fatal("must stop at the 3rd consecutive error")
	}
	if stopped, reason := s.Stopped(); !stopped || reason == "" {
		t.Fatalf("stopped=%v reason=%q", stopped, reason)
	}
}

func TestSuccessResetsConsecutiveErrors(t *testing.T) {
	s := mustNew(t, model.KillSwitchConfig{MaxConsecutiveErrors: 3})

	mustRecordTradeResult(t, s, errTrade)
	mustRecordTradeResult(t, s, errTrade)
	mustRecordTradeResult(t, s, nil)
	mustRecordTradeResult(t, s, errTrade)
	mustRecordTradeResult(t, s, errTrade)

	if stopped, _ := s.Stopped(); stopped {
		t.Fatal("success in the middle must reset the counter")
	}
}

func TestZeroLimitsDisableChecks(t *testing.T) {
	s := mustNew(t, model.KillSwitchConfig{})

	for i := 0; i < 100; i++ {
		mustRecordTradeResult(t, s, errTrade)
		if allowed, _ := mustAllowSignal(t, s); !allowed {
			t.Fatal("limits are disabled, signal must be allowed")
		}
	}
	if stopped, _ := s.Stopped(); stopped {
		t.Fatal("must not stop when limits are 0")
	}
}

func TestSignalsPerDayLimit(t *testing.T) {
	s := mustNew(t, model.KillSwitchConfig{MaxSignalsPerDay: 2})

	for i := 0; i < 2; i++ {
		if allowed, _ := mustAllowSignal(t, s); !allowed {
			t.Fatalf("signal %d must be allowed", i+1)
		}
	}

	allowed, stoppedNow := mustAllowSignal(t, s)
	if allowed || !stoppedNow {
		t.Fatalf("3rd signal: allowed=%v stoppedNow=%v, want false/true", allowed, stoppedNow)
	}
	if stopped, _ := s.Stopped(); !stopped {
		t.Fatal("must be stopped after exceeding the limit")
	}

	// пока остановлено — сигналы блокируются, но «stoppedNow» уже не срабатывает
	allowed, stoppedNow = mustAllowSignal(t, s)
	if allowed || stoppedNow {
		t.Fatalf("while stopped: allowed=%v stoppedNow=%v, want false/false", allowed, stoppedNow)
	}
}

func TestSignalsWindowExpires(t *testing.T) {
	s := mustNew(t, model.KillSwitchConfig{MaxSignalsPerDay: 2})
	now := time.Date(2026, 11, 19, 12, 0, 0, 0, time.UTC)
	s.now = func() time.Time { return now }

	mustAllowSignal(t, s)
	mustAllowSignal(t, s)

	now = now.Add(25 * time.Hour) // старые сигналы вышли из окна

	if allowed, _ := mustAllowSignal(t, s); !allowed {
		t.Fatal("signals older than 24h must not count")
	}
	if got := s.Status().SignalsLast24h; got != 1 {
		t.Fatalf("SignalsLast24h: got %d, want 1", got)
	}
}

func TestResumeResetsCounters(t *testing.T) {
	s := mustNew(t, model.KillSwitchConfig{MaxConsecutiveErrors: 2, MaxSignalsPerDay: 1})

	mustAllowSignal(t, s)
	mustRecordTradeResult(t, s, errTrade)
	mustRecordTradeResult(t, s, errTrade) // стоп по ошибкам

	if _, err := s.Resume(t.Context()); err != nil {
		t.Fatal(err)
	}

	st := s.Status()
	if st.ConsecutiveErrors != 0 || st.SignalsLast24h != 0 {
		t.Fatalf("counters must be reset: %+v", st)
	}
	if allowed, _ := mustAllowSignal(t, s); !allowed {
		t.Fatal("after Resume the next signal must be allowed, not re-stopped by old counters")
	}
}

func TestStopInMemoryEvenIfSaveFails(t *testing.T) {
	s := mustNew(t, model.KillSwitchConfig{})
	saveErr := errors.New("storage unavailable")
	s.killSwitchRepository.(*repositoryStub).saveErr = saveErr

	if err := s.Stop(t.Context(), model.KillSwitchReasonManual); !errors.Is(err, saveErr) {
		t.Fatalf("expected save error, got %v", err)
	}
	if stopped, _ := s.Stopped(); !stopped {
		t.Fatal("safety first: must be stopped in memory even when persisting fails")
	}
}

func TestConcurrentUse(t *testing.T) {
	s := mustNew(t, model.KillSwitchConfig{MaxConsecutiveErrors: 1000, MaxSignalsPerDay: 1000})

	var wg sync.WaitGroup
	for i := 0; i < 50; i++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			if _, _, err := s.AllowSignal(t.Context()); err != nil {
				t.Errorf("AllowSignal: %v", err)
			}
			if _, err := s.RecordTradeResult(t.Context(), errTrade); err != nil {
				t.Errorf("RecordTradeResult: %v", err)
			}
			s.Status()
			s.Stopped()
		}()
	}
	wg.Wait()
}

func TestConcurrentStateChangesKeepRepositoryInSync(t *testing.T) {
	s := mustNew(t, model.KillSwitchConfig{})
	var wg sync.WaitGroup
	for i := 0; i < 50; i++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			if err := s.Stop(t.Context(), model.KillSwitchReasonManual); err != nil {
				t.Errorf("Stop: %v", err)
			}
			if _, err := s.Resume(t.Context()); err != nil {
				t.Errorf("Resume: %v", err)
			}
		}()
	}
	wg.Wait()
	status := s.Status()
	saved := s.killSwitchRepository.(*repositoryStub).state
	if saved.Stopped != status.Stopped || saved.Reason != status.Reason || !saved.Since.Equal(status.Since) {
		t.Fatalf("concurrent saves reordered state: saved=%+v, current=%+v", saved, status)
	}
}

type repositoryStub struct {
	state   model.KillSwitchState
	getErr  error
	saveErr error
	gets    int
	saves   int
}

func (r *repositoryStub) Get(_ context.Context) (model.KillSwitchState, error) {
	r.gets++
	return r.state, r.getErr
}

func (r *repositoryStub) Save(_ context.Context, state model.KillSwitchState) error {
	r.saves++
	if r.saveErr != nil {
		return r.saveErr
	}
	r.state = state
	return nil
}

func TestRestoreUsesRepository(t *testing.T) {
	want := model.KillSwitchState{Stopped: true, Reason: "saved stop", Since: time.Date(2026, 12, 30, 12, 0, 0, 0, time.UTC)}
	repo := &repositoryStub{state: want}
	s, err := NewService(model.KillSwitchConfig{MaxSignalsPerDay: 20}, repo)
	if err != nil {
		t.Fatal(err)
	}
	if repo.gets != 0 || repo.saves != 0 {
		t.Fatal("constructor accessed storage")
	}
	if err := s.Restore(t.Context()); err != nil {
		t.Fatal(err)
	}
	status := s.Status()
	if !status.Stopped || status.Reason != want.Reason || !status.Since.Equal(want.Since) || status.ConsecutiveErrors != 0 || status.SignalsLast24h != 0 || repo.gets != 1 || repo.saves != 0 {
		t.Fatalf("restored status: %+v, repository: %+v", status, repo)
	}
}

func TestRestoreReturnsRepositoryError(t *testing.T) {
	loadErr := errors.New("invalid saved state")
	s := mustNew(t, model.KillSwitchConfig{})
	s.killSwitchRepository.(*repositoryStub).getErr = loadErr
	if err := s.Restore(t.Context()); !errors.Is(err, loadErr) {
		t.Fatalf("load error lost: %v", err)
	}
}

func TestOnlyStateTransitionsWriteToRepository(t *testing.T) {
	s := mustNew(t, model.KillSwitchConfig{})
	repo := s.killSwitchRepository.(*repositoryStub)
	mustAllowSignal(t, s)
	mustRecordTradeResult(t, s, errTrade)
	s.Status()
	s.Stopped()
	if repo.saves != 0 {
		t.Fatal("counters or reads wrote to storage")
	}
	if err := s.Stop(t.Context(), model.KillSwitchReasonManual); err != nil {
		t.Fatal(err)
	}
	first := repo.state
	if !first.Stopped || first.Reason != model.KillSwitchReasonManual || first.Since.IsZero() {
		t.Fatalf("stop not persisted: %+v", first)
	}
	if err := s.Stop(t.Context(), "second reason"); err != nil {
		t.Fatal(err)
	}
	if repo.saves != 1 || repo.state != first {
		t.Fatal("repeated stop changed persisted state")
	}
	if _, err := s.Resume(t.Context()); err != nil {
		t.Fatal(err)
	}
	if repo.saves != 2 || repo.state != (model.KillSwitchState{}) {
		t.Fatal("resume not persisted")
	}
}

func TestAutoStopReturnsSaveError(t *testing.T) {
	for _, bySignals := range []bool{false, true} {
		s := mustNew(t, model.KillSwitchConfig{MaxSignalsPerDay: 1, MaxConsecutiveErrors: 1})
		saveErr := errors.New("cannot save")
		s.killSwitchRepository.(*repositoryStub).saveErr = saveErr
		var stoppedNow bool
		var err error
		if bySignals {
			mustAllowSignal(t, s)
			var allowed bool
			allowed, stoppedNow, err = s.AllowSignal(t.Context())
			if allowed {
				t.Fatal("over-limit signal accepted")
			}
		} else {
			stoppedNow, err = s.RecordTradeResult(t.Context(), errTrade)
		}
		if !stoppedNow || !errors.Is(err, saveErr) || !s.Status().Stopped {
			t.Fatalf("failed save changed auto-stop: stopped=%v, err=%v", stoppedNow, err)
		}
	}
}

func TestResumeReturnsSaveErrorAndKeepsMemoryState(t *testing.T) {
	s := mustNew(t, model.KillSwitchConfig{})
	if err := s.Stop(t.Context(), model.KillSwitchReasonManual); err != nil {
		t.Fatal(err)
	}
	saveErr := errors.New("cannot save resume")
	s.killSwitchRepository.(*repositoryStub).saveErr = saveErr
	wasStopped, err := s.Resume(t.Context())
	if !wasStopped || !errors.Is(err, saveErr) || s.Status().Stopped {
		t.Fatalf("resume behavior changed: stopped=%v, err=%v", wasStopped, err)
	}
}
