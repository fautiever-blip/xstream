import os
import time
from threading import Lock

_cache = {}
_lock = Lock()


def realtime():
    property_id = os.environ.get("XSTREAM_GA4_PROPERTY_ID", "")
    if not property_id.isascii() or not property_id.isdigit():
        return {"state": "unconfigured"}
    with _lock:
        cached = _cache.get(property_id)
        if cached and time.monotonic() < cached[0]:
            return cached[1]
        try:
            import google.auth
            from google.auth.transport.requests import AuthorizedSession

            creds, _ = google.auth.default(
                scopes=["https://www.googleapis.com/auth/analytics.readonly"]
            )
            endpoint = (
                "https://analyticsdata.googleapis.com/v1beta/properties/"
                f"{property_id}:runRealtimeReport"
            )
            with AuthorizedSession(creds) as client:
                response = client.post(endpoint, json={
                    "metrics": [{"name": "activeUsers"}, {"name": "eventCount"}]
                }, timeout=5, max_allowed_time=10)
                response.raise_for_status()
                rows = response.json().get("rows", [])
            values = rows[0]["metricValues"] if rows else [{"value": 0}] * 2
            report = {
                "state": "ok", "windowMinutes": 30,
                "activeUsers": int(values[0]["value"]), "eventCount": int(values[1]["value"]),
            }
        except Exception:
            report = {"state": "unavailable"}
        _cache[property_id] = (time.monotonic() + 30, report)
        return report
