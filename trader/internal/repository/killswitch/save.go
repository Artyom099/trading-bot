package killswitch

import (
	"context"
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"

	"github.com/Artyom099/trading-bot/trader/internal/model"
	"github.com/Artyom099/trading-bot/trader/internal/repository/converter"
)

// Save заменяет файл переименованием, чтобы читатель не увидел частичную запись.
func (r *repository) Save(_ context.Context, state model.KillSwitchState) error {
	if r.stateFile == "" {
		return nil
	}

	data, err := json.MarshalIndent(converter.ToRepoKillSwitchState(state), "", "  ")
	if err != nil {
		return fmt.Errorf("killswitch: encode state: %w", err)
	}

	if err := os.MkdirAll(filepath.Dir(r.stateFile), 0o750); err != nil {
		return fmt.Errorf("killswitch: create state dir: %w", err)
	}

	tmp := r.stateFile + ".tmp"
	if err := os.WriteFile(tmp, data, 0o600); err != nil {
		return fmt.Errorf("killswitch: write state file: %w", err)
	}

	if err := os.Rename(tmp, r.stateFile); err != nil {
		return fmt.Errorf("killswitch: replace state file: %w", err)
	}

	return nil
}
