package config

import (
	"errors"
	"io/fs"
	"os"
	"path/filepath"
	"testing"
)

func prepareConfig(t *testing.T) string {
	t.Helper()
	for key, value := range map[string]string{
		"LOGGER_LEVEL": "error", "LOGGER_AS_JSON": "false", "LOGGER_ENABLE_OTLP": "false",
		"TELEGRAM_BOT_TOKEN": "123:test-token", "TELEGRAM_BOT_CHAT_ID": "-100123",
		"MT5_ADAPTER_URL":  "http://127.0.0.1:8080",
		"TRADE_VOLUME_TP1": "0.01", "TRADE_VOLUME_TP2": "0.01", "TRADE_VOLUME_TP3": "0.01",
		"TRADE_MAX_SIGNAL_AGE":              "60s",
		"KILLSWITCH_MAX_CONSECUTIVE_ERRORS": "5", "KILLSWITCH_MAX_SIGNALS_PER_DAY": "20",
	} {
		t.Setenv(key, value)
	}
	for _, key := range []string{"TRADE_BREAKEVEN_AFTER_TP1", "TRADER_SQLITE_PATH"} {
		t.Setenv(key, "")
		if err := os.Unsetenv(key); err != nil {
			t.Fatal(err)
		}
	}
	previous := appConfig
	t.Cleanup(func() { appConfig = previous })
	return filepath.Join(t.TempDir(), ".env")
}

func TestBreakevenDefaultsAndSQLitePath(t *testing.T) {
	file := prepareConfig(t)
	// Каталог процесса отличается от каталога .env.
	t.Chdir(t.TempDir())
	if err := Load(file); err != nil {
		t.Fatal(err)
	}
	want := filepath.Join(filepath.Dir(file), "data", "trader-operations.sqlite3")
	if AppConfig().Trade.BreakevenAfterTP1() || AppConfig().SQLite.Path() != want {
		t.Fatalf("incorrect defaults: flag=%v path=%q", AppConfig().Trade.BreakevenAfterTP1(), AppConfig().SQLite.Path())
	}
	if _, err := os.Stat(filepath.Dir(want)); !errors.Is(err, fs.ErrNotExist) {
		t.Fatalf("configuration created storage: %v", err)
	}
}

func TestBreakevenAndSQLiteFromDotenvWithEnvironmentOverride(t *testing.T) {
	file := prepareConfig(t)
	if err := os.WriteFile(file, []byte("TRADE_BREAKEVEN_AFTER_TP1=true\nTRADER_SQLITE_PATH=data/from-file.sqlite3\n"), 0o600); err != nil {
		t.Fatal(err)
	}
	if err := Load(file); err != nil {
		t.Fatal(err)
	}
	if !AppConfig().Trade.BreakevenAfterTP1() || AppConfig().SQLite.Path() != filepath.Join(filepath.Dir(file), "data", "from-file.sqlite3") {
		t.Fatal("settings were not loaded from .env")
	}
	absolute := filepath.Join(t.TempDir(), "from-process.sqlite3")
	t.Setenv("TRADE_BREAKEVEN_AFTER_TP1", "false")
	t.Setenv("TRADER_SQLITE_PATH", absolute)
	if err := Load(file); err != nil {
		t.Fatal(err)
	}
	if AppConfig().Trade.BreakevenAfterTP1() || AppConfig().SQLite.Path() != absolute {
		t.Fatal("environment did not override .env or absolute path changed")
	}
}

func TestInvalidBreakevenAndSQLiteSettingsFailLoad(t *testing.T) {
	cases := []struct{ key, value string }{
		{"TRADE_BREAKEVEN_AFTER_TP1", "sometimes"},
		{"TRADER_SQLITE_PATH", " \t "},
		{"TRADER_SQLITE_PATH", ":memory:"},
		{"TRADER_SQLITE_PATH", "file:operations.sqlite3?mode=memory&cache=shared"},
	}
	for _, tc := range cases {
		t.Run(tc.key+"/"+tc.value, func(t *testing.T) {
			file := prepareConfig(t)
			t.Setenv(tc.key, tc.value)
			if err := Load(file); err == nil {
				t.Fatalf("invalid setting accepted: %s=%q, err=%v", tc.key, tc.value, err)
			}
		})
	}
}
