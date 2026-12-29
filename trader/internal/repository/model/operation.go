package model

// RepoSLOperation — представление записи SQLite, включая результат исходного PATCH.
// Status=nil означает, что подтверждённое состояние у адаптера ещё не получено.
type RepoSLOperation struct {
	OperationID string  `db:"operation_id"`
	StorageID   string  `db:"storage_id"`
	Server      string  `db:"account_server"`
	Login       int64   `db:"account_login"`
	Ticket      int64   `db:"ticket"`
	PositionID  int64   `db:"expected_position_id"`
	SL          float64 `db:"sl"`
	ExpectedSL  float64 `db:"expected_sl"`
	Status      *string `db:"status"`
	Code        string  `db:"code"`
	Message     string  `db:"error"`
	Retcode     *int64  `db:"retcode"`
	Comment     *string `db:"comment"`
	HTTPStatus  *int    `db:"http_status"`
}
