#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import duckdb


DEFAULT_DB = Path(__file__).resolve().parent / "data" / "aria.duckdb"
DEFAULT_HOST = "0.0.0.0"
DEFAULT_PORT = 8080


def rows_as_dicts(db_path: Path, sql: str, params: list[object] | None = None) -> list[dict[str, object]]:
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        result = con.execute(sql, params or [])
        columns = [desc[0] for desc in result.description]
        return [dict(zip(columns, row)) for row in result.fetchall()]
    finally:
        con.close()


def latest_reading(db_path: Path) -> dict[str, object] | None:
    rows = rows_as_dicts(
        db_path,
        """
        select
            observed_at_utc,
            observed_at_jst,
            observed_unix_ms,
            sensor_id,
            sample_count,
            round(temperature_c_avg, 2) as temperature_c,
            round(humidity_pct_avg, 2) as humidity_pct,
            round(supply_voltage_mv_avg, 1) as supply_voltage_mv,
            round(lqi_avg, 1) as lqi,
            ingested_at_utc
        from stg_aria_readings
        order by observed_at_utc desc
        limit 1
        """,
    )
    return rows[0] if rows else None


def recent_readings(db_path: Path, limit: int) -> list[dict[str, object]]:
    return rows_as_dicts(
        db_path,
        """
        select
            observed_at_utc,
            observed_at_jst,
            observed_unix_ms,
            sensor_id,
            sample_count,
            round(temperature_c_avg, 2) as temperature_c,
            round(humidity_pct_avg, 2) as humidity_pct,
            round(supply_voltage_mv_avg, 1) as supply_voltage_mv,
            round(lqi_avg, 1) as lqi,
            ingested_at_utc
        from stg_aria_readings
        order by observed_at_utc desc
        limit ?
        """,
        [limit],
    )


def recent_metrics(db_path: Path, limit: int) -> list[dict[str, object]]:
    return rows_as_dicts(
        db_path,
        """
        select
            observed_at_utc,
            observed_at_jst,
            observed_unix_ms,
            sensor_id,
            sensor_type,
            metric_name,
            round(metric_value, 2) as metric_value,
            unit,
            sample_count,
            ingested_at_utc
        from mart_sensor_readings
        order by observed_at_utc desc, metric_name
        limit ?
        """,
        [limit],
    )


def page() -> bytes:
    return b"""<!doctype html>
<html lang="ja">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>TWELITE ARIA</title>
  <style>
    :root {
      color-scheme: light;
      --bg: #f4f6f8;
      --panel: #ffffff;
      --text: #111827;
      --muted: #667085;
      --line: #d9dee7;
      --accent: #1d4ed8;
      --ok: #047857;
      --warn: #b45309;
      --bad: #b91c1c;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      background: var(--bg);
      color: var(--text);
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    }
    main { width: min(1120px, 100%); margin: 0 auto; padding: 24px; }
    header {
      display: flex;
      align-items: flex-start;
      justify-content: space-between;
      gap: 16px;
      margin-bottom: 18px;
    }
    h1 { margin: 0; font-size: 24px; line-height: 1.2; }
    .subtitle { margin: 6px 0 0; color: var(--muted); font-size: 14px; }
    .pill {
      display: inline-flex;
      align-items: center;
      gap: 8px;
      min-height: 34px;
      border: 1px solid var(--line);
      border-radius: 999px;
      background: var(--panel);
      padding: 7px 12px;
      color: var(--muted);
      font-size: 13px;
      white-space: nowrap;
    }
    .dot { width: 8px; height: 8px; border-radius: 99px; background: var(--warn); }
    .dot.ok { background: var(--ok); }
    .dot.bad { background: var(--bad); }
    .cards {
      display: grid;
      grid-template-columns: repeat(4, minmax(0, 1fr));
      gap: 12px;
      margin-bottom: 12px;
    }
    .card {
      min-width: 0;
      background: var(--panel);
      border: 1px solid var(--line);
      border-radius: 8px;
      padding: 16px;
    }
    .label {
      display: flex;
      justify-content: space-between;
      gap: 8px;
      color: var(--muted);
      font-size: 13px;
      line-height: 1.3;
    }
    .value { margin-top: 8px; font-size: 34px; font-weight: 720; letter-spacing: 0; line-height: 1; }
    .unit { color: var(--muted); font-size: 18px; font-weight: 600; }
    .delta { margin-top: 10px; color: var(--muted); font-size: 13px; }
    .layout {
      display: grid;
      grid-template-columns: 1.7fr 1fr;
      gap: 12px;
      align-items: start;
    }
    .panel {
      min-width: 0;
      background: var(--panel);
      border: 1px solid var(--line);
      border-radius: 8px;
      overflow: hidden;
    }
    .panel-head {
      display: flex;
      justify-content: space-between;
      gap: 12px;
      padding: 14px 16px;
      border-bottom: 1px solid var(--line);
    }
    .panel-title { font-weight: 700; }
    .panel-note { color: var(--muted); font-size: 13px; }
    .table-wrap { overflow-x: auto; }
    table { width: 100%; border-collapse: collapse; min-width: 680px; }
    th, td { border-bottom: 1px solid var(--line); padding: 10px 12px; text-align: left; font-size: 14px; }
    th { color: var(--muted); font-size: 12px; font-weight: 700; text-transform: uppercase; }
    tr:last-child td { border-bottom: 0; }
    .mono { font-variant-numeric: tabular-nums; }
    .side { display: grid; gap: 12px; }
    .kv { display: grid; gap: 10px; padding: 16px; }
    .kv-row { display: flex; justify-content: space-between; gap: 12px; border-bottom: 1px solid var(--line); padding-bottom: 10px; }
    .kv-row:last-child { border-bottom: 0; padding-bottom: 0; }
    .kv-key { color: var(--muted); font-size: 13px; }
    .kv-value { text-align: right; font-size: 13px; font-weight: 650; word-break: break-word; }
    .links { display: grid; gap: 8px; padding: 16px; }
    .links a {
      display: block;
      border: 1px solid var(--line);
      border-radius: 8px;
      padding: 9px 10px;
      color: var(--accent);
      text-decoration: none;
      font-size: 13px;
      overflow-wrap: anywhere;
    }
    .empty { padding: 18px; color: var(--muted); }
    @media (max-width: 860px) {
      main { padding: 16px; }
      header { display: grid; }
      .cards { grid-template-columns: repeat(2, minmax(0, 1fr)); }
      .layout { grid-template-columns: 1fr; }
    }
    @media (max-width: 520px) {
      .cards { grid-template-columns: 1fr; }
      .value { font-size: 30px; }
    }
  </style>
</head>
<body>
<main>
  <header>
    <div>
      <h1>TWELITE ARIA Dashboard</h1>
      <p class="subtitle">One-minute readings transformed by dbt from DuckDB.</p>
    </div>
    <div class="pill"><span class="dot" id="fresh-dot"></span><span id="freshness">Loading</span></div>
  </header>

  <div class="cards">
    <section class="card">
      <div class="label"><span>Temperature</span><span>avg / min</span></div>
      <div class="value"><span id="temp">--</span><span class="unit"> C</span></div>
      <div class="delta" id="temp-delta">--</div>
    </section>
    <section class="card">
      <div class="label"><span>Humidity</span><span>avg / min</span></div>
      <div class="value"><span id="humid">--</span><span class="unit"> %</span></div>
      <div class="delta" id="humid-delta">--</div>
    </section>
    <section class="card">
      <div class="label"><span>Supply Voltage</span><span>avg / min</span></div>
      <div class="value"><span id="voltage">--</span><span class="unit"> mV</span></div>
      <div class="delta" id="voltage-delta">--</div>
    </section>
    <section class="card">
      <div class="label"><span>LQI</span><span>link quality</span></div>
      <div class="value"><span id="lqi">--</span></div>
      <div class="delta" id="lqi-delta">--</div>
    </section>
  </div>

  <div class="layout">
    <section class="panel">
      <div class="panel-head">
        <div>
          <div class="panel-title">Recent Readings</div>
          <div class="panel-note" id="status">Loading latest dbt output...</div>
        </div>
        <div class="panel-note">auto refresh 30s</div>
      </div>
      <div class="table-wrap">
        <table>
          <thead><tr><th>Observed JST</th><th>Temp</th><th>Humidity</th><th>Voltage</th><th>LQI</th><th>Samples</th></tr></thead>
          <tbody id="rows"><tr><td colspan="6" class="empty">Loading...</td></tr></tbody>
        </table>
      </div>
    </section>

    <aside class="side">
      <section class="panel">
        <div class="panel-head"><div class="panel-title">Latest Metadata</div></div>
        <div class="kv">
          <div class="kv-row"><div class="kv-key">Sensor ID</div><div class="kv-value" id="sensor-id">--</div></div>
          <div class="kv-row"><div class="kv-key">Observed</div><div class="kv-value" id="observed">--</div></div>
          <div class="kv-row"><div class="kv-key">Ingested</div><div class="kv-value" id="ingested">--</div></div>
          <div class="kv-row"><div class="kv-key">Unix ms</div><div class="kv-value mono" id="unix-ms">--</div></div>
        </div>
      </section>
      <section class="panel">
        <div class="panel-head"><div class="panel-title">API</div></div>
        <div class="links">
          <a href="/api/latest">/api/latest</a>
          <a href="/api/recent?limit=20">/api/recent?limit=20</a>
          <a href="/api/metrics?limit=20">/api/metrics?limit=20</a>
        </div>
      </section>
    </aside>
  </div>
</main>
<script>
const fmt = (v, digits = 2) => v === null || v === undefined ? "--" : Number(v).toFixed(digits);
const text = (id, value) => document.getElementById(id).textContent = value;
const delta = (current, prev, digits = 2) => {
  if (current === null || current === undefined || prev === null || prev === undefined) return "previous: --";
  const diff = Number(current) - Number(prev);
  const sign = diff > 0 ? "+" : "";
  return `previous: ${fmt(prev, digits)} (${sign}${diff.toFixed(digits)})`;
};
const ageLabel = (observed) => {
  if (!observed) return { label: "No data", state: "bad" };
  const observedMs = Date.parse(String(observed).replace(" ", "T"));
  const minutes = Math.max(0, Math.round((Date.now() - observedMs) / 60000));
  if (minutes <= 10) return { label: `Fresh: ${minutes} min ago`, state: "ok" };
  if (minutes <= 30) return { label: `Delayed: ${minutes} min ago`, state: "warn" };
  return { label: `Stale: ${minutes} min ago`, state: "bad" };
};
async function refresh() {
  let rows = [];
  try {
    const res = await fetch("/api/recent?limit=20", {cache: "no-store"});
    rows = await res.json();
  } catch (err) {
    text("status", `API error: ${err}`);
    text("freshness", "API error");
    document.getElementById("fresh-dot").className = "dot bad";
    return;
  }
  if (!Array.isArray(rows) || rows.length === 0) {
    text("status", "No dbt output yet.");
    text("freshness", "No data");
    document.getElementById("fresh-dot").className = "dot bad";
    document.getElementById("rows").innerHTML = `<tr><td colspan="6" class="empty">No readings available.</td></tr>`;
    return;
  }
  const latest = rows[0];
  const prev = rows[1] || {};
  text("temp", fmt(latest.temperature_c, 2));
  text("humid", fmt(latest.humidity_pct, 2));
  text("voltage", fmt(latest.supply_voltage_mv, 1));
  text("lqi", fmt(latest.lqi, 1));
  text("temp-delta", delta(latest.temperature_c, prev.temperature_c, 2));
  text("humid-delta", delta(latest.humidity_pct, prev.humidity_pct, 2));
  text("voltage-delta", delta(latest.supply_voltage_mv, prev.supply_voltage_mv, 1));
  text("lqi-delta", delta(latest.lqi, prev.lqi, 1));
  text("sensor-id", latest.sensor_id ?? "--");
  text("observed", latest.observed_at_jst ?? "--");
  text("ingested", latest.ingested_at_utc ?? "--");
  text("unix-ms", latest.observed_unix_ms ?? "--");
  const age = ageLabel(latest.observed_at_jst);
  text("freshness", age.label);
  document.getElementById("fresh-dot").className = `dot ${age.state}`;
  text("status", `Last transformed by dbt: ${latest.ingested_at_utc ?? "--"}`);
  document.getElementById("rows").innerHTML = rows.map((r) => `
    <tr>
      <td class="mono">${r.observed_at_jst ?? "--"}</td>
      <td class="mono">${fmt(r.temperature_c, 2)} C</td>
      <td class="mono">${fmt(r.humidity_pct, 2)} %</td>
      <td class="mono">${fmt(r.supply_voltage_mv, 1)} mV</td>
      <td class="mono">${fmt(r.lqi, 1)}</td>
      <td class="mono">${r.sample_count ?? "--"}</td>
    </tr>
  `).join("");
}
refresh();
setInterval(refresh, 30000);
</script>
</body>
</html>
"""


class Handler(BaseHTTPRequestHandler):
    db_path: Path

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        params = parse_qs(parsed.query)
        if parsed.path == "/":
            self.respond_bytes(HTTPStatus.OK, page(), "text/html; charset=utf-8")
            return
        try:
            if parsed.path == "/api/latest":
                self.respond_json(latest_reading(self.db_path))
                return
            if parsed.path == "/api/recent":
                self.respond_json(recent_readings(self.db_path, self.limit(params, 50)))
                return
            if parsed.path == "/api/metrics":
                self.respond_json(recent_metrics(self.db_path, self.limit(params, 100)))
                return
        except Exception as exc:
            self.respond_json({"error": str(exc)}, HTTPStatus.INTERNAL_SERVER_ERROR)
            return
        self.respond_json({"error": "not found"}, HTTPStatus.NOT_FOUND)

    def limit(self, params: dict[str, list[str]], default: int) -> int:
        try:
            return max(1, min(int(params.get("limit", [str(default)])[0]), 500))
        except ValueError:
            return default

    def respond_json(self, data: object, status: HTTPStatus = HTTPStatus.OK) -> None:
        body = json.dumps(data, ensure_ascii=False, default=str, separators=(",", ":")).encode()
        self.respond_bytes(status, body, "application/json; charset=utf-8")

    def respond_bytes(self, status: HTTPStatus, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        return


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default=DEFAULT_HOST)
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--db", default=str(DEFAULT_DB))
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    Handler.db_path = Path(args.db)
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"Serving http://{args.host}:{args.port} from {Handler.db_path}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        return 0
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
