package model

import "time"

type TradingStatus struct {
	Stopped              bool
	Reason               string
	Since                time.Time
	ConsecutiveErrors    int
	SignalsLast24h       int
	MaxConsecutiveErrors int
	MaxSignalsPerDay     int
}

type TradingStateChange struct {
	Status  TradingStatus
	Changed bool
	Ignored bool
}

type AutoStopNotification struct {
	Reason        string
	SignalSkipped bool
	LastError     string
}
