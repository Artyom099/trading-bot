package model

import "time"

const KillSwitchReasonManual = "вручную"

type KillSwitchConfig struct {
	MaxConsecutiveErrors int // 0 — не проверять
	MaxSignalsPerDay     int // 0 — не проверять
}

// KillSwitchState переживает перезапуск. Счётчики остаются только в памяти.
type KillSwitchState struct {
	Stopped bool
	Reason  string
	Since   time.Time
}
