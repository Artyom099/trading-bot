package env

import (
	"fmt"
	"path/filepath"
	"strings"

	env "github.com/caarlos0/env/v11"
)

type sqliteEnvConfig struct {
	Path string `env:"TRADER_SQLITE_PATH" envDefault:"data/trader-operations.sqlite3"`
}

type sqliteConfig struct {
	raw sqliteEnvConfig
}

// NewSQLiteConfig разрешает относительный путь от каталога конфигурации.
// Чтение и создание БД выполняются отдельно при инициализации хранилища.
func NewSQLiteConfig(configDir string) (*sqliteConfig, error) {
	var raw sqliteEnvConfig
	if err := env.Parse(&raw); err != nil {
		return nil, err
	}
	raw.Path = strings.TrimSpace(raw.Path)
	if raw.Path == "" || raw.Path == ":memory:" || strings.HasPrefix(strings.ToLower(raw.Path), "file:") {
		return nil, fmt.Errorf("TRADER_SQLITE_PATH must be a non-empty file path, got %q", raw.Path)
	}
	if !filepath.IsAbs(raw.Path) {
		raw.Path = filepath.Join(configDir, raw.Path)
	}
	resolved, err := filepath.Abs(raw.Path)
	if err != nil {
		return nil, fmt.Errorf("TRADER_SQLITE_PATH: %w", err)
	}
	raw.Path = resolved
	return &sqliteConfig{raw: raw}, nil
}

func (cfg *sqliteConfig) Path() string {
	return cfg.raw.Path
}
