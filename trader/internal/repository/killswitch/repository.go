package killswitch

import def "github.com/Artyom099/trading-bot/trader/internal/repository"

var _ def.IKillSwitchRepository = (*repository)(nil)

type repository struct {
	stateFile string
}

// NewRepository при пустом пути отключает хранение на диске.
func NewRepository(stateFile string) *repository {
	return &repository{stateFile: stateFile}
}
