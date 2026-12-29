package killswitch

import (
	"errors"
	"io/fs"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/Artyom099/trading-bot/trader/internal/model"
)

func TestExistingFileRemainsCompatible(t *testing.T) {
	file := filepath.Join(t.TempDir(), "killswitch.json")
	// Формат, который записывался до выделения репозитория.
	data := `{
  "stopped": true,
  "reason": "вручную",
  "since": "2026-12-30T15:00:00+03:00"
}`
	if err := os.WriteFile(file, []byte(data), 0o600); err != nil {
		t.Fatal(err)
	}
	r := NewRepository(file)
	state, err := r.Get(t.Context())
	if err != nil {
		t.Fatal(err)
	}
	want := model.KillSwitchState{Stopped: true, Reason: "вручную", Since: time.Date(2026, 12, 30, 15, 0, 0, 0, time.FixedZone("", 3*60*60))}
	if state.Stopped != want.Stopped || state.Reason != want.Reason || !state.Since.Equal(want.Since) {
		t.Fatalf("old state not restored: %+v", state)
	}
	if err := r.Save(t.Context(), state); err != nil {
		t.Fatal(err)
	}
	saved, err := os.ReadFile(file)
	if err != nil {
		t.Fatal(err)
	}
	if string(saved) != data {
		t.Fatalf("file format changed: %s", saved)
	}
}

func TestSaveCreatesDirectoriesAndReplacesState(t *testing.T) {
	file := filepath.Join(t.TempDir(), "nested", "killswitch.json")
	r := NewRepository(file)
	state := model.KillSwitchState{Stopped: true, Reason: "signal limit", Since: time.Now().UTC()}
	for _, want := range []model.KillSwitchState{state, {}} {
		if err := r.Save(t.Context(), want); err != nil {
			t.Fatal(err)
		}
		got, err := NewRepository(file).Get(t.Context())
		if err != nil || got.Stopped != want.Stopped || got.Reason != want.Reason || !got.Since.Equal(want.Since) {
			t.Fatalf("round trip: got %+v, want %+v, err=%v", got, want, err)
		}
		if _, err := os.Stat(file + ".tmp"); !errors.Is(err, fs.ErrNotExist) {
			t.Fatalf("temporary file still exists: %v", err)
		}
	}
	info, err := os.Stat(file)
	if err != nil {
		t.Fatal(err)
	}
	if info.Mode().Perm() != 0o600 {
		t.Fatalf("state file permissions changed: %v", info.Mode())
	}
}

func TestMissingFileAndDisabledStorage(t *testing.T) {
	for _, file := range []string{"", filepath.Join(t.TempDir(), "missing", "killswitch.json")} {
		state, err := NewRepository(file).Get(t.Context())
		if err != nil || state != (model.KillSwitchState{}) {
			t.Fatalf("missing state: %+v, err=%v", state, err)
		}
	}
	r := NewRepository("")
	if err := r.Save(t.Context(), model.KillSwitchState{Stopped: true}); err != nil {
		t.Fatal(err)
	}
	state, err := r.Get(t.Context())
	if err != nil || state != (model.KillSwitchState{}) {
		t.Fatal("disabled storage retained state")
	}
}

func TestCorruptFileAndReadErrorAreReturned(t *testing.T) {
	for _, data := range []string{"{not json", "", `{"stopped":"yes"}`, `{"since":"invalid"}`} {
		file := filepath.Join(t.TempDir(), "killswitch.json")
		if err := os.WriteFile(file, []byte(data), 0o600); err != nil {
			t.Fatal(err)
		}
		if _, err := NewRepository(file).Get(t.Context()); err == nil || !strings.Contains(err.Error(), "corrupt state file") {
			t.Fatalf("corruption hidden: %v", err)
		}
	}
	if _, err := NewRepository(t.TempDir()).Get(t.Context()); err == nil || !strings.Contains(err.Error(), "read state file") {
		t.Fatalf("read error hidden: %v", err)
	}
}

func TestFailedWritePreservesExistingFile(t *testing.T) {
	file := filepath.Join(t.TempDir(), "killswitch.json")
	r := NewRepository(file)
	want := model.KillSwitchState{Stopped: true, Reason: "keep previous stop", Since: time.Now().UTC()}
	if err := r.Save(t.Context(), want); err != nil {
		t.Fatal(err)
	}
	if err := os.Mkdir(file+".tmp", 0o750); err != nil {
		t.Fatal(err)
	}
	if err := r.Save(t.Context(), model.KillSwitchState{}); err == nil {
		t.Fatal("expected write error")
	}
	got, err := r.Get(t.Context())
	if err != nil || got.Reason != want.Reason || !got.Stopped || !got.Since.Equal(want.Since) {
		t.Fatalf("failed save changed file: %+v, err=%v", got, err)
	}
}
