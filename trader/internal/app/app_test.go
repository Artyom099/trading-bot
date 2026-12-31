package app

import (
	"fmt"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/Artyom099/trading-bot/trader/internal/config"
)

type telegramStartupTransport struct{ calls int }

func (t *telegramStartupTransport) RoundTrip(req *http.Request) (*http.Response, error) {
	t.calls++
	if req.URL.Path != "/bot123:test-token/getMe" {
		return nil, fmt.Errorf("unexpected startup request: %s", req.URL.Path)
	}
	return &http.Response{
		StatusCode: http.StatusOK,
		Body:       io.NopCloser(strings.NewReader(`{"ok":true,"result":{"id":123,"is_bot":true,"first_name":"Trader"}}`)),
	}, nil
}

func configureStartup(t *testing.T) string {
	t.Helper()
	dir := t.TempDir()
	for key, value := range map[string]string{
		"LOGGER_LEVEL":                      "error",
		"LOGGER_AS_JSON":                    "false",
		"LOGGER_ENABLE_OTLP":                "false",
		"TELEGRAM_BOT_TOKEN":                "123:test-token",
		"TELEGRAM_BOT_CHAT_ID":              "-100123",
		"MT5_ADAPTER_URL":                   "http://127.0.0.1:8080",
		"TRADE_VOLUME_TP1":                  "0.01",
		"TRADE_VOLUME_TP2":                  "0.01",
		"TRADE_VOLUME_TP3":                  "0.01",
		"TRADE_MAX_SIGNAL_AGE":              "60s",
		"KILLSWITCH_MAX_CONSECUTIVE_ERRORS": "5",
		"KILLSWITCH_MAX_SIGNALS_PER_DAY":    "20",
		"KILLSWITCH_STATE_FILE":             filepath.Join(dir, "killswitch.json"),
	} {
		t.Setenv(key, value)
	}
	if err := config.Load(filepath.Join(dir, ".env")); err != nil {
		t.Fatal(err)
	}
	return filepath.Join(dir, "killswitch.json")
}

func stubTelegramStartup(t *testing.T) *telegramStartupTransport {
	t.Helper()
	transport := http.DefaultTransport
	t.Cleanup(func() { http.DefaultTransport = transport })
	stub := &telegramStartupTransport{}
	http.DefaultTransport = stub
	return stub
}

func TestNewInitializesTraderService(t *testing.T) {
	configureStartup(t)
	stubTelegramStartup(t)
	a, err := New(t.Context())
	if err != nil {
		t.Fatal(err)
	}
	if a.diContainer.traderService == nil {
		t.Fatal("trader service was not initialized during app startup")
	}
}

func TestNewRestoresSavedStop(t *testing.T) {
	file := configureStartup(t)
	stubTelegramStartup(t)
	if err := os.WriteFile(file, []byte(`{"stopped":true,"reason":"saved stop","since":"2026-12-30T12:00:00Z"}`), 0o600); err != nil {
		t.Fatal(err)
	}
	a, err := New(t.Context())
	if err != nil {
		t.Fatal(err)
	}
	status := a.diContainer.TraderService().TradingStatus()
	if !status.Stopped || status.Reason != "saved stop" || status.Since.IsZero() {
		t.Fatalf("trader started without saved stop: %+v", status)
	}
}

func TestNewRejectsCorruptStateBeforeStartingTelegram(t *testing.T) {
	file := configureStartup(t)
	transport := stubTelegramStartup(t)
	if err := os.WriteFile(file, []byte("{not json"), 0o600); err != nil {
		t.Fatal(err)
	}
	a, err := New(t.Context())
	if err == nil || !strings.Contains(err.Error(), "corrupt state file") || a != nil {
		t.Fatalf("corrupt state allowed startup: app=%v, err=%v", a, err)
	}
	if transport.calls != 0 {
		t.Fatal("Telegram initialized before restoring kill switch")
	}
}
