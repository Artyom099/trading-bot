package model

type Position struct {
	Ticket     int64
	PositionID int64
	Magic      int64
	Symbol     string
	Side       Side
	PriceOpen  float64
	SL         float64
	TP         float64
	TimeMSC    int64
}

type PositionsSnapshot struct {
	Account   Account
	Positions []Position
}
