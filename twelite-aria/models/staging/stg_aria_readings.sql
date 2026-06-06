select
    cast(bucket_start_utc as timestamp) as observed_at_utc,
    bucket_start_jst as observed_at_jst,
    bucket_unix_ms as observed_unix_ms,
    source_system,
    sensor_id,
    sample_count,
    temperature_c_avg,
    humidity_pct_avg,
    supply_voltage_mv_avg,
    ai1_voltage_mv_avg,
    lqi_avg,
    first_sequence_number,
    last_sequence_number,
    cast(first_received_at_utc as timestamp) as first_received_at_utc,
    cast(last_received_at_utc as timestamp) as last_received_at_utc,
    cast(ingested_at_utc as timestamp) as ingested_at_utc
from {{ source('raw', 'raw_aria_readings_1m') }}
