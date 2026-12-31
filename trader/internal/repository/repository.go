package repository

import (
	"context"

	"github.com/Artyom099/trading-bot/trader/internal/model"
)

type IKillSwitchRepository interface {
	Get(ctx context.Context) (model.KillSwitchState, error)
	Save(ctx context.Context, state model.KillSwitchState) error
}
