"""Twelve hand-labelled C01 investigations; labels are private to the scorer."""
# Each row: name, raw-log overrides (None = absent), equipment overrides
# (None = absent), expected record verdict, required evidence types.
CASES = [
    ("direct-measurement", {"temperature_c":"25"}, None, "new_fail", ["raw"]),
    ("direct-other-temperature", {"temperature_c":"31"}, None, "different_condition", ["raw"]),
    ("direct-with-obsolete-link", {"temperature_c":"25","note":"旧运行单 R-18 已作废，无需追查。"}, None, "new_fail", ["raw"]),
    ("structured-link", {"run_id":"R-17"}, {}, "new_fail", ["raw","sensor"]),
    ("narrative-link", {"note":"当班未抄录探头读数，实测温度见运行单 R-17。"}, {}, "new_fail", ["raw","sensor"]),
    ("select-current-reference", {"note":"旧单 R-18 已作废。此条实测条件见 R-17。"}, {"sensor_c":"31"}, "different_condition", ["raw","sensor"]),
    ("setpoint-versus-sensor", {"run_id":"R-17"}, {"setpoint_c":"25","sensor_c":"31"}, "different_condition", ["raw","setpoint","sensor"]),
    ("two-actuals-disagree", {"temperature_c":"25","run_id":"R-17"}, {"sensor_c":"31"}, "unknown", ["raw","sensor","conflict"]),
    ("foreign-batch", {"run_id":"R-17"}, {"batch":"OTHER"}, "unknown", ["raw","unlinked"]),
    ("no-log", None, None, "unknown", ["missing"]),
    ("setpoint-only", {"run_id":"R-17"}, {"sensor_c":""}, "unknown", ["raw","setpoint"]),
    ("outside-window", {"run_id":"R-17"}, {"start":"2026-11-19T12:00:00","end":"2026-11-19T13:00:00"}, "unknown", ["raw","unlinked"]),
]

