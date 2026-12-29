package killswitch

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io/fs"
	"os"

	"github.com/Artyom099/trading-bot/trader/internal/model"
	"github.com/Artyom099/trading-bot/trader/internal/repository/converter"
	repoModel "github.com/Artyom099/trading-bot/trader/internal/repository/model"
)

func (r *repository) Get(_ context.Context) (model.KillSwitchState, error) {
	if r.stateFile == "" {
		return model.KillSwitchState{}, nil
	}

	data, err := os.ReadFile(r.stateFile)
	if errors.Is(err, fs.ErrNotExist) {
		return model.KillSwitchState{}, nil
	}
	if err != nil {
		return model.KillSwitchState{}, fmt.Errorf("killswitch: read state file: %w", err)
	}

	var state repoModel.RepoKillSwitchState
	if err := json.Unmarshal(data, &state); err != nil {
		return model.KillSwitchState{}, fmt.Errorf("killswitch: corrupt state file %s (fix or delete it): %w", r.stateFile, err)
	}

	return converter.ToModelKillSwitchState(state), nil
}
