package app

import (
	"fmt"
	"io"
	"net/http"
	"path/filepath"
	"strings"
	"testing"

	"github.com/Artyom099/trading-bot/trader/internal/config"
)

type telegramStartupTransport struct{}

func (telegramStartupTransport) RoundTrip(req *http.Request) (*http.Response, error) {
	if req.URL.Path != "/bot123:test-token/getMe" {
		return nil, fmt.Errorf("unexpected startup request: %s", req.URL.Path)
	}
	return &http.Response{
		StatusCode: http.StatusOK,
		Body:       io.NopCloser(strings.NewReader(`{"ok":true,"result":{"id":123,"is_bot":true,"first_name":"Trader"}}`)),
	}, nil
}

func TestNewInitializesTraderService(t *testing.T) {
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

	transport := http.DefaultTransport
	t.Cleanup(func() { http.DefaultTransport = transport })
	http.DefaultTransport = telegramStartupTransport{}

	a, err := New(t.Context())
	if err != nil {
		t.Fatal(err)
	}
	if a.diContainer.traderService == nil {
		t.Fatal("trader service was not initialized during app startup")
	}
}
