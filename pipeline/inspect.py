"""Summarize actual persisted rows and run history."""
from pipeline.config import Settings
from pipeline.load import open_db


def main():
    settings = Settings.from_env()
    conn = open_db(settings)
    try:
        conn.execute("SET TimeZone = 'UTC'")
        row_count, min_ts, max_ts = conn.execute(
            "SELECT COUNT(*), MIN(ts_utc), MAX(ts_utc) FROM weather_hourly"
        ).fetchone()
        print(f"Database: {settings.db_path}")
        print(f"Unique weather rows: {row_count}")
        print(f"Timestamp range (UTC): {min_ts} to {max_ts}")
        print("Drift events: " + str(conn.execute("SELECT COUNT(*) FROM drift_events").fetchone()[0]))
        print("Quarantined payloads: " + str(len(list((settings.data_dir / "quarantine").rglob("*.reason.json")))))
        print("Validated healing records: " + str(conn.execute("SELECT COUNT(*) FROM healing_attempts").fetchone()[0]))
        print("Latest runs:")
        for row in conn.execute(
            "SELECT status, rows_processed, left(run_id, 8), "
            "error_message FROM pipeline_runs ORDER BY started_at DESC LIMIT 5"
        ).fetchall():
            print(f"  {row}")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
