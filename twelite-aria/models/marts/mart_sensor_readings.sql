with aria as (
    select * from {{ ref('stg_aria_readings') }}
)

select
    observed_at_utc,
    observed_at_jst,
    observed_unix_ms,
    sensor_id,
    'twelite_aria' as sensor_type,
    'temperature' as metric_name,
    temperature_c_avg as metric_value,
    'celsius' as unit,
    sample_count,
    ingested_at_utc
from aria
where temperature_c_avg is not null

union all

select
    observed_at_utc,
    observed_at_jst,
    observed_unix_ms,
    sensor_id,
    'twelite_aria' as sensor_type,
    'humidity' as metric_name,
    humidity_pct_avg as metric_value,
    'percent' as unit,
    sample_count,
    ingested_at_utc
from aria
where humidity_pct_avg is not null

union all

select
    observed_at_utc,
    observed_at_jst,
    observed_unix_ms,
    sensor_id,
    'twelite_aria' as sensor_type,
    'supply_voltage' as metric_name,
    supply_voltage_mv_avg as metric_value,
    'millivolt' as unit,
    sample_count,
    ingested_at_utc
from aria
where supply_voltage_mv_avg is not null

union all

select
    observed_at_utc,
    observed_at_jst,
    observed_unix_ms,
    sensor_id,
    'twelite_aria' as sensor_type,
    'lqi' as metric_name,
    lqi_avg as metric_value,
    'score' as unit,
    sample_count,
    ingested_at_utc
from aria
where lqi_avg is not null
