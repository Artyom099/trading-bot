// Package killswitch содержит правила остановки торговли и счётчики лимитов.
package killswitch

import (
	"errors"
	"sync"
	"time"

	"github.com/Artyom099/trading-bot/trader/internal/model"
	"github.com/Artyom099/trading-bot/trader/internal/repository"
	def "github.com/Artyom099/trading-bot/trader/internal/service"
)

var _ def.IKillSwitchService = (*service)(nil)

const signalsWindow = 24 * time.Hour

type service struct {
	cfg                  model.KillSwitchConfig
	killSwitchRepository repository.IKillSwitchRepository
	now                  func() time.Time
	mu                   sync.Mutex
	st                   model.KillSwitchState
	consecutiveErrors    int
	signals              []time.Time
}

// NewService создаёт сервис без обращения к хранилищу.
// До обработки сигналов необходимо вызвать Restore.
func NewService(cfg model.KillSwitchConfig, killSwitchRepository repository.IKillSwitchRepository) (*service, error) {
	if cfg.MaxConsecutiveErrors < 0 || cfg.MaxSignalsPerDay < 0 {
		return nil, errors.New("killswitch: limits must be >= 0")
	}

	return &service{cfg: cfg, killSwitchRepository: killSwitchRepository, now: time.Now}, nil
}
