package killswitch

import "context"

// Restore загружает состояние при запуске, до подключения сервиса к обработчику.
// Ошибка чтения не позволяет запустить обработку сигналов.
func (s *service) Restore(ctx context.Context) error {
	state, err := s.killSwitchRepository.Get(ctx)
	if err != nil {
		return err
	}

	s.mu.Lock()
	defer s.mu.Unlock()

	s.st = state
	return nil
}
