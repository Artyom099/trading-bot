package model

// Decimal хранит десятичную запись объёма для расчётов без двоичного округления.
type Decimal string

func (d Decimal) String() string {
	return string(d)
}
