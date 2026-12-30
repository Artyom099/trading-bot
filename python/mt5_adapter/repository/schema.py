SCHEMA_VERSION = 1

SCHEMA = (
    """
    CREATE TABLE storage_metadata (
        singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
        storage_id TEXT NOT NULL CHECK (length(storage_id) = 36)
    ) STRICT
    """,
    """
    CREATE TABLE operations (
        operation_id TEXT PRIMARY KEY NOT NULL CHECK (length(operation_id) = 36),
        storage_id TEXT NOT NULL CHECK (length(storage_id) = 36),
        account_server TEXT NOT NULL CHECK (length(account_server) > 0),
        account_login INTEGER NOT NULL CHECK (account_login > 0),
        ticket INTEGER NOT NULL CHECK (ticket > 0),
        expected_position_id INTEGER NOT NULL CHECK (expected_position_id > 0),
        sl REAL NOT NULL,
        expected_sl REAL NOT NULL,
        status TEXT NOT NULL CHECK (status IN ('pending', 'succeeded', 'failed', 'unknown')),
        code TEXT,
        error TEXT,
        retcode INTEGER,
        comment TEXT,
        mt5_call_started INTEGER NOT NULL CHECK (mt5_call_started IN (0, 1)),
        http_status INTEGER CHECK (http_status BETWEEN 100 AND 599),
        http_body BLOB,
        CHECK ((http_status IS NULL AND http_body IS NULL)
            OR (http_status IS NOT NULL AND http_body IS NOT NULL))
    ) STRICT
    """,
    "CREATE INDEX operations_status_idx ON operations (status)",
)
