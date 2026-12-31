package converter

import (
	"github.com/Artyom099/trading-bot/trader/internal/model"
	repoModel "github.com/Artyom099/trading-bot/trader/internal/repository/model"
)

func ToModelKillSwitchState(state repoModel.RepoKillSwitchState) model.KillSwitchState {
	return model.KillSwitchState{Stopped: state.Stopped, Reason: state.Reason, Since: state.Since}
}

func ToRepoKillSwitchState(state model.KillSwitchState) repoModel.RepoKillSwitchState {
	return repoModel.RepoKillSwitchState{Stopped: state.Stopped, Reason: state.Reason, Since: state.Since}
}
