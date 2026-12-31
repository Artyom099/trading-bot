package converter

import (
	"fmt"
	"time"

	"github.com/google/uuid"

	clientModel "github.com/Artyom099/trading-bot/trader/internal/client/http/mt5adapter/model"
	servModel "github.com/Artyom099/trading-bot/trader/internal/model"
)

func ToMT5OrderRequest(signal servModel.Signal) clientModel.OrderRequest {
	return clientModel.OrderRequest{
		Side:    string(signal.Side),
		Symbol:  signal.Symbol,
		Volume:  signal.Volume,
		SL:      signal.SL,
		TP:      signal.TP,
		Comment: signal.Comment,
	}
}

func ToModelOrderResult(response clientModel.OrderResponse) servModel.OrderResult {
	return servModel.OrderResult{
		Mode:    servModel.ExecutionMode(response.Mode),
		Outcome: servModel.OrderOutcome(response.Outcome),
		Code:    servModel.ErrorCode(response.Code),
		Message: response.Error,
		Retcode: copyPointer(response.Retcode),
		Comment: copyPointer(response.Comment),
		Order:   copyPointer(response.Order),
		Deal:    copyPointer(response.Deal),
	}
}

func ToModelAdapterState(response clientModel.HealthResponse) (servModel.AdapterState, error) {
	storageID, err := uuid.Parse(response.StorageID)
	if err != nil {
		return servModel.AdapterState{}, fmt.Errorf("decode storage_id: %w", err)
	}

	state := servModel.AdapterState{
		Status:             response.Status,
		Live:               response.Live,
		StorageID:          storageID,
		AllowedAccountMode: servModel.AccountMode(response.AllowedAccountMode),
	}
	if account := response.Account; account != nil {
		state.Account = &servModel.AccountInfo{
			Account:    ToModelAccount(account.Account),
			Mode:       servModel.AccountMode(account.Mode),
			MarginMode: servModel.MarginMode(account.MarginMode),
		}
	}
	return state, nil
}

func ToModelAccount(account clientModel.Account) servModel.Account {
	return servModel.Account{Server: account.Server, Login: account.Login}
}

func ToModelPositions(response clientModel.PositionsResponse) servModel.PositionsSnapshot {
	var positions []servModel.Position
	if response.Positions != nil {
		positions = make([]servModel.Position, len(response.Positions))
		for i, position := range response.Positions {
			positions[i] = servModel.Position{
				Ticket:     position.Ticket,
				PositionID: position.PositionID,
				Magic:      position.Magic,
				Symbol:     position.Symbol,
				Side:       servModel.Side(position.Side),
				PriceOpen:  position.PriceOpen,
				SL:         position.SL,
				TP:         position.TP,
				TimeMSC:    position.TimeMSC,
			}
		}
	}
	return servModel.PositionsSnapshot{Account: ToModelAccount(response.Account), Positions: positions}
}

func ToMT5DealsPeriodQuery(period servModel.DealsPeriod) clientModel.DealsPeriodQuery {
	return clientModel.DealsPeriodQuery{
		From: period.From.UTC().Format(time.RFC3339Nano),
		To:   period.To.UTC().Format(time.RFC3339Nano),
	}
}

func ToModelDeals(response clientModel.DealsResponse) servModel.DealsSnapshot {
	var deals []servModel.Deal
	if response.Deals != nil {
		deals = make([]servModel.Deal, len(response.Deals))
		for i, deal := range response.Deals {
			deals[i] = servModel.Deal{
				Ticket:     deal.Ticket,
				Order:      deal.Order,
				PositionID: deal.PositionID,
				Magic:      deal.Magic,
				Symbol:     deal.Symbol,
				Type:       servModel.DealType(deal.Type),
				Entry:      servModel.DealEntry(deal.Entry),
				Reason:     servModel.DealReason(deal.Reason),
				Volume:     servModel.Decimal(deal.Volume.String()),
				TimeMSC:    deal.TimeMSC,
			}
		}
	}
	return servModel.DealsSnapshot{Account: ToModelAccount(response.Account), Deals: deals}
}

func ToModelPositionHistory(response clientModel.PositionDealsResponse) servModel.PositionHistory {
	return servModel.PositionHistory{
		DealsSnapshot:   ToModelDeals(response.DealsResponse),
		OpeningComplete: copyPointer(response.OpeningComplete),
	}
}

func ToMT5ChangeSLRequest(change servModel.SLChange) clientModel.ChangeSLRequest {
	return clientModel.ChangeSLRequest{
		OperationID:        change.OperationID.String(),
		StorageID:          change.StorageID.String(),
		Account:            clientModel.Account{Server: change.Account.Server, Login: change.Account.Login},
		ExpectedPositionID: change.PositionID,
		SL:                 change.SL,
		ExpectedSL:         change.ExpectedSL,
	}
}

func ToModelOperationState(state clientModel.OperationState) servModel.OperationState {
	return servModel.OperationState{
		Status:  servModel.OperationStatus(state.Status),
		Code:    servModel.ErrorCode(state.Code),
		Message: state.Error,
		Retcode: copyPointer(state.Retcode),
		Comment: copyPointer(state.Comment),
	}
}

func ToModelOperation(response clientModel.OperationResponse) (servModel.OperationSnapshot, error) {
	operationID, err := uuid.Parse(response.OperationID)
	if err != nil {
		return servModel.OperationSnapshot{}, fmt.Errorf("decode operation_id: %w", err)
	}

	storageID, err := uuid.Parse(response.StorageID)
	if err != nil {
		return servModel.OperationSnapshot{}, fmt.Errorf("decode storage_id: %w", err)
	}

	return servModel.OperationSnapshot{
		OperationID: operationID,
		StorageID:   storageID,
		Account:     ToModelAccount(response.Account),
		Ticket:      response.Ticket,
		PositionID:  response.ExpectedPositionID,
		State:       ToModelOperationState(response.OperationState),
	}, nil
}

func ToModelAdapterFailure(response clientModel.ErrorResponse) (servModel.AdapterFailure, error) {
	failure := servModel.AdapterFailure{
		Code:    servModel.ErrorCode(response.Code),
		Message: response.Error,
		Retcode: copyPointer(response.Retcode),
		Comment: copyPointer(response.Comment),
	}
	if response.StorageID != nil {
		storageID, err := uuid.Parse(*response.StorageID)
		if err != nil {
			return servModel.AdapterFailure{}, fmt.Errorf("decode error storage_id: %w", err)
		}
		failure.StorageID = &storageID
	}
	return failure, nil
}

func copyPointer[T any](source *T) *T {
	if source == nil {
		return nil
	}
	value := *source
	return &value
}
