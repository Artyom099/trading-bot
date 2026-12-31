package model

import "time"

type Deal struct {
	Ticket     int64
	Order      int64
	PositionID int64
	Magic      int64
	Symbol     string
	Type       DealType
	Entry      DealEntry
	Reason     DealReason
	Volume     Decimal
	TimeMSC    int64
}

type DealsPeriod struct {
	From time.Time
	To   time.Time
}

type DealsSnapshot struct {
	Account Account
	Deals   []Deal
}

type PositionHistory struct {
	DealsSnapshot
	OpeningComplete *bool
}

type DealType string

const (
	DealTypeBuy                    DealType = "buy"
	DealTypeSell                   DealType = "sell"
	DealTypeBalance                DealType = "balance"
	DealTypeCredit                 DealType = "credit"
	DealTypeCharge                 DealType = "charge"
	DealTypeCorrection             DealType = "correction"
	DealTypeBonus                  DealType = "bonus"
	DealTypeCommission             DealType = "commission"
	DealTypeCommissionDaily        DealType = "commission_daily"
	DealTypeCommissionMonthly      DealType = "commission_monthly"
	DealTypeCommissionAgentDaily   DealType = "commission_agent_daily"
	DealTypeCommissionAgentMonthly DealType = "commission_agent_monthly"
	DealTypeInterest               DealType = "interest"
	DealTypeBuyCanceled            DealType = "buy_canceled"
	DealTypeSellCanceled           DealType = "sell_canceled"
	DealTypeDividend               DealType = "dividend"
	DealTypeDividendFranked        DealType = "dividend_franked"
	DealTypeTax                    DealType = "tax"
)

type DealEntry string

const (
	DealEntryIn    DealEntry = "in"
	DealEntryOut   DealEntry = "out"
	DealEntryInOut DealEntry = "inout"
	DealEntryOutBy DealEntry = "out_by"
)

type DealReason string

const (
	DealReasonClient          DealReason = "client"
	DealReasonMobile          DealReason = "mobile"
	DealReasonWeb             DealReason = "web"
	DealReasonExpert          DealReason = "expert"
	DealReasonSL              DealReason = "sl"
	DealReasonTP              DealReason = "tp"
	DealReasonStopOut         DealReason = "so"
	DealReasonRollover        DealReason = "rollover"
	DealReasonVariationMargin DealReason = "vmargin"
	DealReasonSplit           DealReason = "split"
	DealReasonCorporateAction DealReason = "corporate_action"
)
