package model

import (
	"bytes"
	"encoding/json"
	"errors"
	"fmt"
)

// Decimal сохраняет десятичную запись JSON-числа без преобразования в float64.
// Расчёты выполняются отдельно, по String(), в десятичной арифметике.
type Decimal string

func (d Decimal) String() string {
	return string(d)
}

func (d Decimal) MarshalJSON() ([]byte, error) {
	if d == "" {
		return nil, errors.New("decimal must be a JSON number")
	}

	return json.Marshal(json.Number(d))
}

func (d *Decimal) UnmarshalJSON(data []byte) error {
	data = bytes.TrimSpace(data)
	if len(data) == 0 || data[0] == '"' || bytes.Equal(data, []byte("null")) {
		return errors.New("decimal must be a JSON number")
	}

	var number json.Number
	if err := json.Unmarshal(data, &number); err != nil {
		return fmt.Errorf("decode decimal: %w", err)
	}

	*d = Decimal(number)
	return nil
}
