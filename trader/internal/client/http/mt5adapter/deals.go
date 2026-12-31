package mt5adapter

import (
	"context"
	"errors"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"strconv"

	"github.com/Artyom099/trading-bot/trader/internal/client/converter"
	clientHTTP "github.com/Artyom099/trading-bot/trader/internal/client/http"
	clientModel "github.com/Artyom099/trading-bot/trader/internal/client/http/mt5adapter/model"
	"github.com/Artyom099/trading-bot/trader/internal/model"
)

var _ clientHTTP.IMT5DealsClient = (*client)(nil)

func (c *client) GetDeals(ctx context.Context, period model.DealsPeriod) (model.DealsSnapshot, error) {
	if period.From.IsZero() || period.To.IsZero() || period.From.After(period.To) {
		return model.DealsSnapshot{}, errors.New("deals period requires from <= to and both boundaries")
	}

	query := converter.ToMT5DealsPeriodQuery(period)
	response, err := c.readDeals(ctx, url.Values{"from": {query.From}, "to": {query.To}}, false)
	if err != nil {
		return model.DealsSnapshot{}, err
	}

	return converter.ToModelDeals(response.DealsResponse), nil
}

func (c *client) GetPositionDeals(ctx context.Context, positionID int64) (model.PositionHistory, error) {
	if positionID <= 0 {
		return model.PositionHistory{}, errors.New("position_id must be positive")
	}

	response, err := c.readDeals(ctx, url.Values{"position_id": {strconv.FormatInt(positionID, 10)}}, true)
	if err != nil {
		return model.PositionHistory{}, err
	}

	return converter.ToModelPositionHistory(response), nil
}

func (c *client) readDeals(ctx context.Context, query url.Values, byPosition bool) (result clientModel.PositionDealsResponse, err error) {
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, c.baseURL+"/v1/deals?"+query.Encode(), nil)
	if err != nil {
		return result, fmt.Errorf("create deals request: %w", err)
	}

	req.Header.Set("Accept", "application/json")
	response, err := c.httpClient.Do(req)
	if err != nil {
		return result, fmt.Errorf("mt5 adapter deals request: %w", err)
	}

	defer func() {
		if closeErr := response.Body.Close(); err == nil {
			err = closeErr
		}
	}()

	body, err := io.ReadAll(response.Body)
	if err != nil {
		return result, fmt.Errorf("read deals response: %w", err)
	}

	if response.StatusCode != http.StatusOK {
		return result, fmt.Errorf("mt5 adapter http %d: %s", response.StatusCode, body)
	}

	return clientModel.DecodeDeals(body, byPosition)
}
