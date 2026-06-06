#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import mwings as mw


DEFAULT_PORT = "/dev/serial/by-id/usb-MONOWIRELESS_TWELITE-STICK_S1ADTEHO-if00-port0"
JST = ZoneInfo("Asia/Tokyo")


def packet_to_record(packet: mw.parsers.app_aria.ParsedPacket) -> dict[str, object]:
    received_at_utc = datetime.now(timezone.utc)
    return {
        "received_at_utc": received_at_utc.isoformat(),
        "received_at_jst": received_at_utc.astimezone(JST).isoformat(),
        "received_unix_ms": int(received_at_utc.timestamp() * 1000),
        "time_parsed": packet.time_parsed.isoformat() if packet.time_parsed else None,
        "packet_type": packet.packet_type.name,
        "source_serial_id": packet.source_serial_id.hex().upper(),
        "source_logical_id": int(packet.source_logical_id),
        "sequence_number": int(packet.sequence_number)
        if packet.sequence_number is not None
        else None,
        "lqi": int(packet.lqi) if packet.lqi is not None else None,
        "supply_voltage_mv": int(packet.supply_voltage)
        if packet.supply_voltage is not None
        else None,
        "router_serial_id": packet.router_serial_id.hex().upper(),
        "ai1_voltage_mv": int(packet.ai1_voltage),
        "temperature_c": int(packet.temp_100x) / 100,
        "humidity_pct": int(packet.humid_100x) / 100,
        "magnet_state": packet.magnet_state.name,
        "magnet_state_changed": bool(packet.magnet_state_changed),
    }


def bucket_start(dt: datetime, seconds: int) -> datetime:
    unix_seconds = int(dt.timestamp())
    return datetime.fromtimestamp(unix_seconds - (unix_seconds % seconds), timezone.utc)


class DuckDbMinuteWriter:
    def __init__(self, path: Path, bucket_seconds: int) -> None:
        import duckdb

        self.path = path
        self.bucket_seconds = bucket_seconds
        self.duckdb = duckdb
        self.current_key: tuple[datetime, str] | None = None
        self.samples: list[dict[str, object]] = []

    def connect(self):
        conn = self.duckdb.connect(str(self.path))
        conn.execute(
            """
            create table if not exists raw_aria_readings_1m (
                bucket_start_utc timestamp,
                bucket_start_jst varchar,
                bucket_unix_ms bigint,
                source_system varchar,
                sensor_id varchar,
                sample_count integer,
                temperature_c_avg double,
                humidity_pct_avg double,
                supply_voltage_mv_avg double,
                ai1_voltage_mv_avg double,
                lqi_avg double,
                first_sequence_number integer,
                last_sequence_number integer,
                first_received_at_utc timestamp,
                last_received_at_utc timestamp,
                ingested_at_utc timestamp,
                primary key (bucket_start_utc, sensor_id)
            )
            """
        )
        return conn

    def add(self, record: dict[str, object]) -> dict[str, object] | None:
        received_at = datetime.fromisoformat(str(record["received_at_utc"]))
        bucket = bucket_start(received_at, self.bucket_seconds)
        key = (bucket, str(record["source_serial_id"]))
        flushed = None
        if self.current_key is not None and key != self.current_key:
            flushed = self.flush()
        self.current_key = key
        self.samples.append(record)
        return flushed

    def flush(self) -> dict[str, object] | None:
        if not self.samples or self.current_key is None:
            return None

        bucket, sensor_id = self.current_key
        count = len(self.samples)

        def avg(name: str) -> float | None:
            values = [float(sample[name]) for sample in self.samples if sample.get(name) is not None]
            return sum(values) / len(values) if values else None

        received_times = [
            datetime.fromisoformat(str(sample["received_at_utc"])) for sample in self.samples
        ]
        sequences = [
            int(sample["sequence_number"])
            for sample in self.samples
            if sample.get("sequence_number") is not None
        ]
        row = {
            "bucket_start_utc": bucket,
            "bucket_start_jst": bucket.astimezone(JST).isoformat(),
            "bucket_unix_ms": int(bucket.timestamp() * 1000),
            "source_system": "twelite_aria",
            "sensor_id": sensor_id,
            "sample_count": count,
            "temperature_c_avg": avg("temperature_c"),
            "humidity_pct_avg": avg("humidity_pct"),
            "supply_voltage_mv_avg": avg("supply_voltage_mv"),
            "ai1_voltage_mv_avg": avg("ai1_voltage_mv"),
            "lqi_avg": avg("lqi"),
            "first_sequence_number": min(sequences) if sequences else None,
            "last_sequence_number": max(sequences) if sequences else None,
            "first_received_at_utc": min(received_times),
            "last_received_at_utc": max(received_times),
            "ingested_at_utc": datetime.now(timezone.utc),
        }
        conn = self.connect()
        try:
            conn.execute(
                """
                insert or replace into raw_aria_readings_1m
                values (
                    $bucket_start_utc, $bucket_start_jst, $bucket_unix_ms, $source_system,
                    $sensor_id, $sample_count, $temperature_c_avg, $humidity_pct_avg,
                    $supply_voltage_mv_avg, $ai1_voltage_mv_avg, $lqi_avg,
                    $first_sequence_number, $last_sequence_number,
                    $first_received_at_utc, $last_received_at_utc, $ingested_at_utc
                )
                """,
                row,
            )
        finally:
            conn.close()
        self.samples = []
        self.current_key = None
        return {
            key: (value.isoformat() if isinstance(value, datetime) else value)
            for key, value in row.items()
        }

    def flush_if_expired(self, now: datetime | None = None) -> dict[str, object] | None:
        if self.current_key is None:
            return None
        now = now or datetime.now(timezone.utc)
        bucket, _sensor_id = self.current_key
        if now.timestamp() >= bucket.timestamp() + self.bucket_seconds:
            return self.flush()
        return None

    def close(self) -> None:
        self.flush()


def format_packet(packet: mw.parsers.app_aria.ParsedPacket) -> str:
    record = packet_to_record(packet)
    changed = " changed" if record["magnet_state_changed"] else ""
    return (
        f"{record['time_parsed']} source={record['source_serial_id']} "
        f"temp={record['temperature_c']:.2f}C humid={record['humidity_pct']:.2f}% "
        f"voltage={record['supply_voltage_mv']}mV lqi={record['lqi']} "
        f"magnet={record['magnet_state']}{changed}"
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Receive TWELITE ARIA packets.")
    parser.add_argument("--port", default=DEFAULT_PORT, help="Serial port path.")
    parser.add_argument(
        "--log",
        default=str(Path(__file__).resolve().parent / "data" / "aria.jsonl"),
        help="JSON Lines log path.",
    )
    parser.add_argument("--no-log", action="store_true", help="Disable file logging.")
    parser.add_argument(
        "--json-only",
        action="store_true",
        help="Print JSON Lines instead of a compact human-readable line.",
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="Exit after receiving one ARIA packet.",
    )
    parser.add_argument(
        "--duckdb",
        default=None,
        help="DuckDB path for one-bucket-per-minute records.",
    )
    parser.add_argument(
        "--bucket-seconds",
        type=int,
        default=60,
        help="Aggregation bucket size for DuckDB output.",
    )
    parser.add_argument(
        "--print-flushed-only",
        action="store_true",
        help="Only print records after an aggregation bucket is written.",
    )
    parser.add_argument(
        "--poll-sleep-seconds",
        type=float,
        default=0.01,
        help="Sleep between serial receive polls to avoid a busy loop.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    log_file = None
    duckdb_writer = None
    received = 0

    if not Path(args.port).exists():
        print(f"Serial port not found: {args.port}", file=sys.stderr)
        return 2

    if not args.no_log:
        log_path = Path(args.log)
        log_path.parent.mkdir(parents=True, exist_ok=True)
        log_file = log_path.open("a", encoding="utf-8", buffering=1)

    if args.duckdb:
        duckdb_path = Path(args.duckdb)
        duckdb_path.parent.mkdir(parents=True, exist_ok=True)
        duckdb_writer = DuckDbMinuteWriter(duckdb_path, args.bucket_seconds)

    twelite = mw.Twelite(args.port)

    @twelite.on(mw.common.PacketType.APP_ARIA)
    def on_app_aria(packet: mw.parsers.app_aria.ParsedPacket) -> None:
        nonlocal received
        received += 1
        record = packet_to_record(packet)
        flushed_record = duckdb_writer.add(record) if duckdb_writer is not None else None
        json_line = json.dumps(record, ensure_ascii=True, separators=(",", ":"))
        if log_file is not None:
            log_file.write(json_line + "\n")
        if not args.print_flushed_only or flushed_record is not None:
            output_record = flushed_record if flushed_record is not None else record
            print(
                json.dumps(output_record, ensure_ascii=True, separators=(",", ":"))
                if args.json_only
                else format_packet(packet),
                flush=True,
            )
        if args.once:
            raise KeyboardInterrupt

    print(f"Listening for TWELITE ARIA packets on {args.port}", flush=True)
    try:
        while True:
            twelite.update()
            if duckdb_writer is not None:
                flushed_record = duckdb_writer.flush_if_expired()
                if flushed_record is not None:
                    print(
                        json.dumps(flushed_record, ensure_ascii=True, separators=(",", ":")),
                        flush=True,
                    )
            if args.poll_sleep_seconds > 0:
                time.sleep(args.poll_sleep_seconds)
    except KeyboardInterrupt:
        print(f"\nStopped. ARIA packets received: {received}", file=sys.stderr)
        return 0
    finally:
        twelite.close()
        if duckdb_writer is not None:
            duckdb_writer.close()
        if log_file is not None:
            log_file.close()


if __name__ == "__main__":
    raise SystemExit(main())
