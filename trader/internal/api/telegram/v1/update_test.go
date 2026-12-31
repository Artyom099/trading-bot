package v1

import (
	"context"
	"errors"
	"io"
	"net/http"
	"reflect"
	"strings"
	"testing"
	"time"

	"github.com/go-telegram/bot"
	"github.com/go-telegram/bot/models"

	"github.com/Artyom099/trading-bot/trader/internal/model"
	killSwitchRepository "github.com/Artyom099/trading-bot/trader/internal/repository/killswitch"
	"github.com/Artyom099/trading-bot/trader/internal/service"
	"github.com/Artyom099/trading-bot/trader/internal/service/killswitch"
	traderService "github.com/Artyom099/trading-bot/trader/internal/service/trader"
)

const (
	testChatID    int64 = -100123
	captionSignal       = "ЛОНГ\n\nGOLD | ЗОЛОТО | XAUUSD\nЗона входа: 100\n→ TP1: 110\n→ TP2: 120\n→ TP3: 130\nСтоп: 90\n\n#тест"
)

type traderServiceSpy struct {
	signals  []model.ReceivedSignal
	commands []string
	sentAt   time.Time
	ignored  bool
}

func (s *traderServiceSpy) HandleSignal(_ context.Context, signal model.ReceivedSignal) error {
	s.signals = append(s.signals, signal)
	return nil
}

func (s *traderServiceSpy) StopTrading(_ context.Context) model.TradingStateChange {
	s.commands = append(s.commands, "stop")
	return model.TradingStateChange{Changed: true, Status: model.TradingStatus{Stopped: true}}
}

func (s *traderServiceSpy) ResumeTrading(_ context.Context, sentAt time.Time) model.TradingStateChange {
	s.commands = append(s.commands, "resume")
	s.sentAt = sentAt
	return model.TradingStateChange{Changed: true, Ignored: s.ignored}
}

func (s *traderServiceSpy) TradingStatus() model.TradingStatus {
	s.commands = append(s.commands, "status")
	return model.TradingStatus{MaxConsecutiveErrors: 5, MaxSignalsPerDay: 20}
}

func telegramUpdate(msg *models.Message, channel bool) *models.Update {
	if channel {
		return &models.Update{ChannelPost: msg}
	}
	return &models.Update{Message: msg}
}

func TestSignalSourcesAreConvertedBeforeCallingService(t *testing.T) {
	cases := []struct {
		name    string
		message *models.Message
		want    bool
	}{
		{"text", &models.Message{Text: captionSignal}, true},
		{"photo caption", &models.Message{Caption: captionSignal, Photo: []models.PhotoSize{{FileID: "photo"}}}, true},
		{"video caption", &models.Message{Caption: captionSignal, Video: &models.Video{FileID: "video"}}, true},
		{"document caption", &models.Message{Caption: captionSignal, Document: &models.Document{FileID: "document"}}, true},
		{"caption without media", &models.Message{Caption: captionSignal}, true},
		{"text priority", &models.Message{Text: captionSignal, Caption: "invalid caption"}, true},
		{"unknown command followed by signal", &models.Message{Text: "/unknown\n" + captionSignal}, true},
		{"photo without caption", &models.Message{Photo: []models.PhotoSize{{FileID: "photo"}}}, false},
		{"invalid text", &models.Message{Text: "ordinary chat message"}, false},
		{"unknown command", &models.Message{Text: "/unknown"}, false},
		{"command without slash", &models.Message{Text: "stop"}, false},
		{"command inside text", &models.Message{Text: "please /stop"}, false},
		{"invalid text masks caption", &models.Message{Text: "invalid", Caption: captionSignal}, false},
		{"empty", &models.Message{}, false},
		{"missing", nil, false},
	}
	for _, channel := range []bool{false, true} {
		for _, tc := range cases {
			t.Run(tc.name+"/"+map[bool]string{false: "message", true: "channel_post"}[channel], func(t *testing.T) {
				spy := &traderServiceSpy{}
				handler := NewAPI(spy, testChatID)
				date := int(time.Now().Unix())
				if tc.message != nil {
					tc.message.Chat.ID, tc.message.Date = testChatID, date
				}
				handler.HandleUpdate(t.Context(), nil, telegramUpdate(tc.message, channel))
				wantCalls := 0
				if tc.want {
					wantCalls = 1
				}
				if len(spy.signals) != wantCalls || len(spy.commands) != 0 {
					t.Fatalf("incorrect routing: signals=%d commands=%v", len(spy.signals), spy.commands)
				}
				if tc.want {
					got := spy.signals[0]
					want := model.Signal{Side: model.SideBuy, Symbol: "GOLD", Entry: 100, SL: 90, TP: 110, TP2: 120, TP3: 130}
					if got.Signal != want || !got.SentAt.Equal(time.Unix(int64(date), 0)) {
						t.Fatalf("conversion changed signal or timestamp: %+v", got)
					}
				}
			})
		}
	}
}

type replyClient struct {
	calls int
	text  string
	chat  string
	err   error
}

func (c *replyClient) Do(req *http.Request) (*http.Response, error) {
	if err := req.ParseMultipartForm(1 << 20); err != nil {
		return nil, err
	}
	c.calls++
	c.text, c.chat = req.FormValue("text"), req.FormValue("chat_id")
	if c.err != nil {
		return nil, c.err
	}
	return &http.Response{StatusCode: http.StatusOK, Body: io.NopCloser(strings.NewReader(`{"ok":true,"result":{"message_id":1}}`))}, nil
}

func testBot(t *testing.T, client *replyClient) *bot.Bot {
	t.Helper()
	b, err := bot.New("123:test-token", bot.WithSkipGetMe(), bot.WithHTTPClient(time.Second, client))
	if err != nil {
		t.Fatal(err)
	}
	return b
}

func TestTextCommandsHavePriorityAndKeepReplies(t *testing.T) {
	cases := []struct {
		text string
		call string
		want string
	}{
		{"/stop", "stop", "⛔ Торговля остановлена. Новые сделки не открываются, открытые позиции не тронуты. Включить: /start"},
		{"/STOP", "stop", "⛔ Торговля остановлена. Новые сделки не открываются, открытые позиции не тронуты. Включить: /start"},
		{"  /stop  ", "stop", "⛔ Торговля остановлена. Новые сделки не открываются, открытые позиции не тронуты. Включить: /start"},
		{"/stop@trading_adapter_bot", "stop", "⛔ Торговля остановлена. Новые сделки не открываются, открытые позиции не тронуты. Включить: /start"},
		{"/stop now", "stop", "⛔ Торговля остановлена. Новые сделки не открываются, открытые позиции не тронуты. Включить: /start"},
		{"/start", "resume", "✅ Торговля включена."},
		{"/status", "status", "Торговля: ✅ включена\nОшибок подряд: 0/5\nСигналов за 24 ч: 0/20"},
	}
	for _, tc := range cases {
		t.Run(tc.text, func(t *testing.T) {
			client := &replyClient{}
			spy := &traderServiceSpy{}
			handler := NewAPI(spy, testChatID)
			msg := &models.Message{Text: tc.text, Caption: captionSignal, Chat: models.Chat{ID: testChatID}, Date: int(time.Now().Unix())}
			handler.HandleUpdate(t.Context(), testBot(t, client), &models.Update{Message: msg})
			if !reflect.DeepEqual(spy.commands, []string{tc.call}) || len(spy.signals) != 0 {
				t.Fatal("command fell through to signal parsing")
			}
			if client.calls != 1 || client.text != tc.want || client.chat != "-100123" {
				t.Fatalf("reply changed: %+v", client)
			}
			if tc.call == "resume" && !spy.sentAt.Equal(time.Unix(int64(msg.Date), 0)) {
				t.Fatal("resume lost original timestamp")
			}
		})
	}
}

func TestIgnoredResumeAndReplyFailureDoNotStartSignals(t *testing.T) {
	for _, ignored := range []bool{true, false} {
		client := &replyClient{err: errors.New("reply unavailable")}
		spy := &traderServiceSpy{ignored: ignored}
		msg := &models.Message{Text: "/start", Caption: captionSignal, Chat: models.Chat{ID: testChatID}, Date: int(time.Now().Unix())}
		NewAPI(spy, testChatID).HandleUpdate(t.Context(), testBot(t, client), &models.Update{Message: msg})
		if len(spy.signals) != 0 || !reflect.DeepEqual(spy.commands, []string{"resume"}) {
			t.Fatal("resume was also processed as a signal")
		}
		if ignored && client.calls != 0 {
			t.Fatal("ignored resume sent a reply")
		}
	}
}

func TestForeignChatsCaptionsAlbumsAndEdits(t *testing.T) {
	spy := &traderServiceSpy{}
	handler := NewAPI(spy, testChatID)
	for _, text := range []string{captionSignal, "/stop", "/start", "/status"} {
		msg := &models.Message{Text: text, Chat: models.Chat{ID: testChatID - 1}}
		for _, channel := range []bool{false, true} {
			handler.HandleUpdate(t.Context(), nil, telegramUpdate(msg, channel))
		}
	}
	for _, caption := range []string{"/stop", "/start", "/status", captionSignal, "", ""} {
		msg := &models.Message{Caption: caption, Chat: models.Chat{ID: testChatID}, MediaGroupID: "album"}
		handler.HandleUpdate(t.Context(), nil, &models.Update{Message: msg})
	}
	msg := &models.Message{Text: captionSignal, Chat: models.Chat{ID: testChatID}}
	handler.HandleUpdate(t.Context(), nil, &models.Update{EditedMessage: msg})
	handler.HandleUpdate(t.Context(), nil, &models.Update{EditedChannelPost: msg})
	if len(spy.signals) != 1 || len(spy.commands) != 0 {
		t.Fatalf("chat, caption, album or edit filtering changed: signals=%d commands=%v", len(spy.signals), spy.commands)
	}
}

type recordingMT5Adapter struct{ signals []model.Signal }

func (a *recordingMT5Adapter) OpenOrder(_ context.Context, signal model.Signal) error {
	a.signals = append(a.signals, signal)
	return nil
}

func TestCaptionSignalsKeepTradingRules(t *testing.T) {
	cases := []struct {
		name       string
		caption    string
		chatID     int64
		age        time.Duration
		stopped    bool
		zeroVolume bool
		wantTrades int
	}{
		{name: "valid", caption: captionSignal, chatID: testChatID, wantTrades: 3},
		{name: "foreign chat", caption: captionSignal, chatID: testChatID - 1},
		{name: "stale", caption: captionSignal, chatID: testChatID, age: 2 * time.Minute},
		{name: "stopped", caption: captionSignal, chatID: testChatID, stopped: true},
		{name: "zero volume", caption: captionSignal, chatID: testChatID, zeroVolume: true},
		{name: "no targets", caption: "ЛОНГ\nGOLD | XAUUSD\nСтоп: 90", chatID: testChatID},
		{name: "invalid signal", caption: "ordinary chat message", chatID: testChatID},
		{name: "caption stop", caption: "/stop", chatID: testChatID},
		{name: "caption start", caption: "/start", chatID: testChatID, stopped: true},
	}
	for _, channel := range []bool{false, true} {
		for _, tc := range cases {
			t.Run(tc.name+"/"+map[bool]string{false: "message", true: "channel_post"}[channel], func(t *testing.T) {
				ks := newKillSwitch(t)
				if tc.stopped {
					if err := ks.Stop(t.Context(), model.KillSwitchReasonManual); err != nil {
						t.Fatal(err)
					}
				}
				volumes := model.TPVolumes{TP1: .01, TP2: .02, TP3: .03}
				if tc.zeroVolume {
					volumes = model.TPVolumes{}
				}
				adapter := &recordingMT5Adapter{}
				svc := traderService.NewService(adapter, volumes, time.Minute, ks, nil)
				msg := &models.Message{Caption: tc.caption, Chat: models.Chat{ID: tc.chatID}, Date: int(time.Now().Add(-tc.age).Unix())}
				NewAPI(svc, testChatID).HandleUpdate(t.Context(), nil, telegramUpdate(msg, channel))
				if len(adapter.signals) != tc.wantTrades {
					t.Fatalf("trade count: got %d, want %d", len(adapter.signals), tc.wantTrades)
				}
				if stopped, _ := ks.Stopped(); stopped != tc.stopped {
					t.Fatal("caption changed control state")
				}
				for i, signal := range adapter.signals {
					if signal.Side != model.SideBuy || signal.Symbol != "GOLD" || signal.SL != 90 || signal.TP != float64(110+i*10) || signal.Volume != []float64{.01, .02, .03}[i] {
						t.Fatalf("trade parameters changed: %+v", signal)
					}
				}
			})
		}
	}
}

func TestStaleStopAndResumeKeepControlPolicy(t *testing.T) {
	ks := newKillSwitch(t)
	svc := traderService.NewService(&recordingMT5Adapter{}, model.TPVolumes{}, time.Minute, ks, nil)
	handler := NewAPI(svc, testChatID)
	client := &replyClient{}
	b := testBot(t, client)
	msg := &models.Message{Text: "/stop", Chat: models.Chat{ID: testChatID}, Date: int(time.Now().Add(-time.Hour).Unix())}
	handler.HandleUpdate(t.Context(), b, &models.Update{Message: msg})
	if !svc.TradingStatus().Stopped || client.calls != 1 {
		t.Fatal("stale stop was ignored")
	}
	msg.Text = "/start"
	handler.HandleUpdate(t.Context(), b, &models.Update{Message: msg})
	if !svc.TradingStatus().Stopped || client.calls != 1 {
		t.Fatal("stale start resumed trading or sent a reply")
	}
}

func newKillSwitch(t *testing.T) service.IKillSwitchService {
	t.Helper()
	ks, err := killswitch.NewService(model.KillSwitchConfig{}, killSwitchRepository.NewRepository(""))
	if err != nil {
		t.Fatal(err)
	}
	if err := ks.Restore(t.Context()); err != nil {
		t.Fatal(err)
	}
	return ks
}
