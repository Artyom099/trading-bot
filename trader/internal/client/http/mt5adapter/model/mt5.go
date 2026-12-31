package model

type Account struct {
	Server string `json:"server"`
	Login  int64  `json:"login"`
}

type AccountInfo struct {
	Account
	Mode       string `json:"mode"`
	MarginMode string `json:"margin_mode"`
}

type HealthResponse struct {
	Status             string       `json:"status"`
	Live               bool         `json:"live"`
	StorageID          string       `json:"storage_id"`
	Account            *AccountInfo `json:"account"`
	AllowedAccountMode string       `json:"allowed_account_mode"`
}

type OrderRequest struct {
	Side    string  `json:"side"`
	Symbol  string  `json:"symbol"`
	Volume  float64 `json:"volume"`
	SL      float64 `json:"sl,omitempty"`
	TP      float64 `json:"tp,omitempty"`
	Comment string  `json:"comment,omitempty"`
	Magic   *int64  `json:"magic,omitempty"`
}

type OrderResponse struct {
	OK      bool    `json:"ok"`
	Mode    string  `json:"mode"`
	Outcome string  `json:"outcome"`
	Code    string  `json:"code,omitempty"`
	Error   string  `json:"error,omitempty"`
	Retcode *int64  `json:"retcode,omitempty"`
	Comment *string `json:"comment,omitempty"`
	Order   *int64  `json:"order,omitempty"`
	Deal    *int64  `json:"deal,omitempty"`
}

type Position struct {
	Ticket     int64   `json:"ticket"`
	PositionID int64   `json:"position_id"`
	Magic      int64   `json:"magic"`
	Symbol     string  `json:"symbol"`
	Side       string  `json:"side"`
	PriceOpen  float64 `json:"price_open"`
	SL         float64 `json:"sl"`
	TP         float64 `json:"tp"`
	TimeMSC    int64   `json:"time_msc"`
}

type PositionsResponse struct {
	Account   Account    `json:"account"`
	Positions []Position `json:"positions"`
}

type Deal struct {
	Ticket     int64   `json:"ticket"`
	Order      int64   `json:"order"`
	PositionID int64   `json:"position_id"`
	Magic      int64   `json:"magic"`
	Symbol     string  `json:"symbol"`
	Type       string  `json:"type"`
	Entry      string  `json:"entry"`
	Reason     string  `json:"reason"`
	Volume     Decimal `json:"volume"`
	TimeMSC    int64   `json:"time_msc"`
}

// DealsPeriodQuery задаёт параметры URL, не тело GET-запроса.
type DealsPeriodQuery struct {
	From string
	To   string
}

type PositionDealsQuery struct {
	PositionID int64
}

// DealsResponse используется только для интервального запроса истории.
type DealsResponse struct {
	Account Account `json:"account"`
	Deals   []Deal  `json:"deals"`
}

// PositionDealsResponse всегда содержит opening_complete: true, false либо null.
type PositionDealsResponse struct {
	DealsResponse
	OpeningComplete *bool `json:"opening_complete"`
}

type ChangeSLRequest struct {
	OperationID        string  `json:"operation_id"`
	StorageID          string  `json:"storage_id"`
	Account            Account `json:"account"`
	ExpectedPositionID int64   `json:"expected_position_id"`
	SL                 float64 `json:"sl"`
	ExpectedSL         float64 `json:"expected_sl"`
}

type OperationQuery struct {
	OperationID string
}

type OperationState struct {
	Status  string  `json:"status"`
	Code    string  `json:"code,omitempty"`
	Error   string  `json:"error,omitempty"`
	Retcode *int64  `json:"retcode,omitempty"`
	Comment *string `json:"comment,omitempty"`
}

type OperationResponse struct {
	OperationState
	StorageID          string  `json:"storage_id"`
	OperationID        string  `json:"operation_id"`
	Account            Account `json:"account"`
	Ticket             int64   `json:"ticket"`
	ExpectedPositionID int64   `json:"expected_position_id"`
}

type ErrorResponse struct {
	Code      string  `json:"code"`
	Error     string  `json:"error"`
	Retcode   *int64  `json:"retcode,omitempty"`
	Comment   *string `json:"comment,omitempty"`
	StorageID *string `json:"storage_id,omitempty"`
}
