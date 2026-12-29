package app

import (
	"context"
	"fmt"
	"io"
	"net/http"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/go-telegram/bot"
	"github.com/go-telegram/bot/models"

	"github.com/Artyom099/trading-bot/trader/internal/config"
	"github.com/Artyom099/trading-bot/trader/internal/killswitch"
	"github.com/Artyom099/trading-bot/trader/internal/model"
	traderService "github.com/Artyom099/trading-bot/trader/internal/service/trader"
)

const captionSignal = "ЛОНГ\n\nGOLD | ЗОЛОТО | XAUUSD\nЗона входа: 100\n→ TP1: 110\n→ TP2: 120\n→ TP3: 130\nСтоп: 90\n\n#тест"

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

type receivedTelegramText struct {
	chatID int64
	text   string
	sentAt time.Time
}

type traderServiceSpy struct {
	commands []receivedTelegramText
	signals  []receivedTelegramText
	handled  bool
	reply    string
}

func (s *traderServiceSpy) HandleCommand(_ context.Context, chatID int64, text string, sentAt time.Time) (string, bool) {
	s.commands = append(s.commands, receivedTelegramText{chatID: chatID, text: text, sentAt: sentAt})
	return s.reply, s.handled
}

func (s *traderServiceSpy) HandleMessage(_ context.Context, chatID int64, text string, sentAt time.Time) error {
	s.signals = append(s.signals, receivedTelegramText{chatID: chatID, text: text, sentAt: sentAt})
	return nil
}

func telegramUpdate(msg *models.Message, channel bool) *models.Update {
	if channel {
		return &models.Update{ChannelPost: msg}
	}
	return &models.Update{Message: msg}
}

func TestHandleTelegramUpdateSignalSources(t *testing.T) {
	for _, kind := range []string{"message", "channel_post"} {
		t.Run(kind, func(t *testing.T) {
			cases := []struct {
				name        string
				message     *models.Message
				wantText    string
				wantCommand bool
			}{
				{name: "text", message: &models.Message{Text: captionSignal}, wantText: captionSignal, wantCommand: true},
				{name: "photo caption", message: &models.Message{Caption: captionSignal, Photo: []models.PhotoSize{{FileID: "photo"}}}, wantText: captionSignal},
				{name: "video caption", message: &models.Message{Caption: captionSignal, Video: &models.Video{FileID: "video"}}, wantText: captionSignal},
				{name: "document caption", message: &models.Message{Caption: captionSignal, Document: &models.Document{FileID: "document"}}, wantText: captionSignal},
				{name: "caption without media check", message: &models.Message{Caption: captionSignal}, wantText: captionSignal},
				{name: "text has priority", message: &models.Message{Text: captionSignal, Caption: "other caption"}, wantText: captionSignal, wantCommand: true},
				{name: "photo without caption", message: &models.Message{Photo: []models.PhotoSize{{FileID: "photo"}}}},
				{name: "empty message", message: &models.Message{}},
				{name: "no message"},
			}
			for _, tc := range cases {
				t.Run(tc.name, func(t *testing.T) {
					spy := &traderServiceSpy{}
					a := &App{diContainer: &diContainer{traderService: spy}}
					date := int(time.Now().Unix())
					if tc.message != nil {
						tc.message.Chat.ID, tc.message.Date = -100123, date
					}
					a.handleTelegramUpdate(context.Background(), nil, telegramUpdate(tc.message, kind == "channel_post"))
					wantCalls := 0
					if tc.wantText != "" {
						wantCalls = 1
					}
					if len(spy.signals) != wantCalls {
						t.Fatalf("HandleMessage calls: got %d, want %d", len(spy.signals), wantCalls)
					}
					if wantCalls == 1 {
						got := spy.signals[0]
						if got.text != tc.wantText || got.chatID != -100123 || !got.sentAt.Equal(time.Unix(int64(date), 0)) {
							t.Fatalf("message content or metadata changed: %+v", got)
						}
					}
					wantCommands := 0
					if tc.wantCommand {
						wantCommands = 1
					}
					if len(spy.commands) != wantCommands {
						t.Fatalf("HandleCommand calls: got %d, want %d", len(spy.commands), wantCommands)
					}
				})
			}
		})
	}
}

type telegramReplyClient struct {
	calls int
	text  string
	chat  string
}

func (c *telegramReplyClient) Do(req *http.Request) (*http.Response, error) {
	if err := req.ParseMultipartForm(1 << 20); err != nil {
		return nil, err
	}
	c.calls++
	c.text, c.chat = req.FormValue("text"), req.FormValue("chat_id")
	return &http.Response{StatusCode: http.StatusOK, Body: io.NopCloser(strings.NewReader(`{"ok":true,"result":{"message_id":1}}`))}, nil
}

func TestHandleTelegramUpdateTextCommandsKeepReplies(t *testing.T) {
	for _, command := range []string{"/stop", "/start", "/status"} {
		t.Run(command, func(t *testing.T) {
			client := &telegramReplyClient{}
			b, err := bot.New("123:test-token", bot.WithSkipGetMe(), bot.WithHTTPClient(time.Second, client))
			if err != nil {
				t.Fatal(err)
			}
			spy := &traderServiceSpy{handled: true, reply: "command reply"}
			a := &App{diContainer: &diContainer{traderService: spy}}
			msg := &models.Message{Text: command, Caption: captionSignal, Chat: models.Chat{ID: -100123}, Date: int(time.Now().Unix())}
			a.handleTelegramUpdate(context.Background(), b, &models.Update{Message: msg})
			if len(spy.commands) != 1 || spy.commands[0].text != command || len(spy.signals) != 0 {
				t.Fatal("text command must be handled before the signal without using its caption")
			}
			if client.calls != 1 || client.text != spy.reply || client.chat != "-100123" {
				t.Fatalf("command reply changed: %+v", client)
			}
		})
	}
}

func TestHandleTelegramUpdateAlbumAndEdits(t *testing.T) {
	spy := &traderServiceSpy{}
	a := &App{diContainer: &diContainer{traderService: spy}}
	for _, caption := range []string{captionSignal, "", ""} {
		msg := &models.Message{Caption: caption, MediaGroupID: "album", Photo: []models.PhotoSize{{FileID: "photo"}}}
		a.handleTelegramUpdate(context.Background(), nil, &models.Update{Message: msg})
	}
	if len(spy.signals) != 1 || len(spy.commands) != 0 {
		t.Fatal("album caption must be processed only on the message carrying it")
	}
	msg := &models.Message{Caption: captionSignal}
	a.handleTelegramUpdate(context.Background(), nil, &models.Update{EditedMessage: msg})
	a.handleTelegramUpdate(context.Background(), nil, &models.Update{EditedChannelPost: msg})
	if len(spy.signals) != 1 {
		t.Fatal("edits must not start additional signal processing")
	}
}

type recordingMT5Adapter struct{ signals []model.Signal }

func (a *recordingMT5Adapter) OpenOrder(_ context.Context, signal model.Signal) error {
	a.signals = append(a.signals, signal)
	return nil
}

func TestCaptionSignalsKeepTradingFiltersAndControlState(t *testing.T) {
	const chatID int64 = -100123
	volumes := model.TPVolumes{TP1: .01, TP2: .02, TP3: .03}
	cases := []struct {
		name       string
		caption    string
		chatID     int64
		age        time.Duration
		stopped    bool
		zeroVolume bool
		wantTrades int
	}{
		{name: "valid", caption: captionSignal, chatID: chatID, wantTrades: 3},
		{name: "foreign chat", caption: captionSignal, chatID: chatID - 1},
		{name: "stale", caption: captionSignal, chatID: chatID, age: 2 * time.Minute},
		{name: "stopped", caption: captionSignal, chatID: chatID, stopped: true},
		{name: "zero volume", caption: captionSignal, chatID: chatID, zeroVolume: true},
		{name: "no targets", caption: "ЛОНГ\nGOLD | XAUUSD\nСтоп: 90", chatID: chatID},
		{name: "invalid signal", caption: "фотография без сигнала", chatID: chatID},
		{name: "caption stop", caption: "/stop", chatID: chatID},
		{name: "caption start", caption: "/start", chatID: chatID, stopped: true},
		{name: "caption status", caption: "/status", chatID: chatID},
	}
	for _, channel := range []bool{false, true} {
		kind := "message"
		if channel {
			kind = "channel_post"
		}
		for _, tc := range cases {
			t.Run(kind+"/"+tc.name, func(t *testing.T) {
				ks, err := killswitch.New(killswitch.Config{})
				if err != nil {
					t.Fatal(err)
				}
				if tc.stopped {
					if err := ks.Stop(killswitch.ReasonManual); err != nil {
						t.Fatal(err)
					}
				}
				v := volumes
				if tc.zeroVolume {
					v = model.TPVolumes{}
				}
				adapter := &recordingMT5Adapter{}
				svc := traderService.NewService(adapter, chatID, v, time.Minute, ks, nil)
				a := &App{diContainer: &diContainer{traderService: svc}}
				msg := &models.Message{Caption: tc.caption, Chat: models.Chat{ID: tc.chatID}, Date: int(time.Now().Add(-tc.age).Unix()), Photo: []models.PhotoSize{{FileID: "photo"}}}
				a.handleTelegramUpdate(context.Background(), nil, telegramUpdate(msg, channel))
				if len(adapter.signals) != tc.wantTrades {
					t.Fatalf("trade count: got %d, want %d", len(adapter.signals), tc.wantTrades)
				}
				if stopped, _ := ks.Stopped(); stopped != tc.stopped {
					t.Fatal("caption changed control state")
				}
				for i, signal := range adapter.signals {
					if signal.Side != model.SideBuy || signal.Symbol != "GOLD" || signal.SL != 90 || signal.TP != float64(110+i*10) || signal.Volume != []float64{.01, .02, .03}[i] {
						t.Fatalf("caption trade parameters changed: %+v", signal)
					}
				}
			})
		}
	}
}
