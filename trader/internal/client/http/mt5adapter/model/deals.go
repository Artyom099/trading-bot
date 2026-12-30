package model

import (
	"bytes"
	"encoding/json"
	"errors"
	"fmt"
	"strings"

	domain "github.com/Artyom099/trading-bot/trader/internal/model"
)

// DecodeDeals читает объёмы через Decimal, не через float64 генератора ogen.
func DecodeDeals(body []byte, byPosition bool) (PositionDealsResponse, error) {
	var result PositionDealsResponse
	envelope, err := requiredFields(body, "account", "deals")
	if err != nil {
		return result, err
	}

	if _, err := requiredFields(envelope["account"], "server", "login"); err != nil {
		return result, fmt.Errorf("decode deals account: %w", err)
	}

	_, present := envelope["opening_complete"]
	if present != byPosition {
		return result, errors.New("opening_complete must be present only for position history")
	}

	var rows []json.RawMessage
	if err := json.Unmarshal(envelope["deals"], &rows); err != nil {
		return result, fmt.Errorf("decode deals list: %w", err)
	}

	for i, row := range rows {
		if _, err := requiredFields(row, "ticket", "order", "position_id", "magic", "symbol", "type", "entry", "reason", "volume", "time_msc"); err != nil {
			return result, fmt.Errorf("decode deal %d: %w", i, err)
		}
	}

	if err := json.Unmarshal(body, &result); err != nil {
		return PositionDealsResponse{}, fmt.Errorf("decode deals response: %w", err)
	}

	if strings.TrimSpace(result.Account.Server) == "" || result.Account.Login <= 0 {
		return PositionDealsResponse{}, errors.New("invalid deals account")
	}

	for i, deal := range result.Deals {
		if err := validateDealEnums(deal); err != nil {
			return PositionDealsResponse{}, fmt.Errorf("decode deal %d: %w", i, err)
		}
	}

	return result, nil
}

func requiredFields(data []byte, fields ...string) (map[string]json.RawMessage, error) {
	var object map[string]json.RawMessage
	if err := json.Unmarshal(data, &object); err != nil {
		return nil, fmt.Errorf("decode object: %w", err)
	}

	for _, field := range fields {
		value, present := object[field]
		if !present || bytes.Equal(value, []byte("null")) {
			return nil, fmt.Errorf("missing or null field %s", field)
		}
	}

	return object, nil
}

func validateDealEnums(deal Deal) error {
	switch domain.DealType(deal.Type) {
	case domain.DealTypeBuy, domain.DealTypeSell, domain.DealTypeBalance, domain.DealTypeCredit,
		domain.DealTypeCharge, domain.DealTypeCorrection, domain.DealTypeBonus, domain.DealTypeCommission,
		domain.DealTypeCommissionDaily, domain.DealTypeCommissionMonthly, domain.DealTypeCommissionAgentDaily,
		domain.DealTypeCommissionAgentMonthly, domain.DealTypeInterest, domain.DealTypeBuyCanceled,
		domain.DealTypeSellCanceled, domain.DealTypeDividend, domain.DealTypeDividendFranked, domain.DealTypeTax:
	default:
		return fmt.Errorf("unknown deal type %q", deal.Type)
	}

	switch domain.DealEntry(deal.Entry) {
	case domain.DealEntryIn, domain.DealEntryOut, domain.DealEntryInOut, domain.DealEntryOutBy:
	default:
		return fmt.Errorf("unknown deal entry %q", deal.Entry)
	}

	switch domain.DealReason(deal.Reason) {
	case domain.DealReasonClient, domain.DealReasonMobile, domain.DealReasonWeb, domain.DealReasonExpert,
		domain.DealReasonSL, domain.DealReasonTP, domain.DealReasonStopOut, domain.DealReasonRollover,
		domain.DealReasonVariationMargin, domain.DealReasonSplit, domain.DealReasonCorporateAction:
	default:
		return fmt.Errorf("unknown deal reason %q", deal.Reason)
	}

	return nil
}
