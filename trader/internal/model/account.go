package model

import "github.com/google/uuid"

type Account struct {
	Server string
	Login  int64
}

type AccountInfo struct {
	Account
	Mode       AccountMode
	MarginMode MarginMode
}

type AdapterState struct {
	Status             string
	Live               bool
	StorageID          uuid.UUID
	Account            *AccountInfo
	AllowedAccountMode AccountMode
}

type AccountMode string

const (
	AccountModeDemo    AccountMode = "demo"
	AccountModeReal    AccountMode = "real"
	AccountModeContest AccountMode = "contest"
)

type MarginMode string

const (
	MarginModeHedging  MarginMode = "hedging"
	MarginModeNetting  MarginMode = "netting"
	MarginModeExchange MarginMode = "exchange"
)
