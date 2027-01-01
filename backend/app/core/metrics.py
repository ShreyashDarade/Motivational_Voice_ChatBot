from prometheus_client import Counter, Gauge, Histogram

LATENCY = (0.2, 0.4, 0.6, 0.8, 1, 1.5, 2, 3, 5, 10)

http_requests = Counter("http_requests_total", "HTTP requests", ["route", "status"])
live_active = Gauge("live_calls_active", "Voice calls open on this instance", ["provider"])
live_capacity = Gauge("live_calls_capacity", "Voice calls this instance accepts")
live_calls = Counter("live_calls_total", "Voice calls finished", ["provider", "outcome"])
live_connect = Histogram("live_connect_seconds", "Time to open the provider's live session", ["provider"], buckets=LATENCY)
voice_latency = Histogram("voice_latency_seconds", "End of speech to first audible reply, measured in the browser", ["provider"], buckets=LATENCY)
provider_errors = Counter("provider_errors_total", "Errors by provider and code", ["provider", "code"])
audio_dropped = Counter("audio_chunks_dropped_total", "Mic chunks dropped because the provider fell behind", ["provider"])
guardrail_actions = Counter("guardrail_actions_total", "Times a guardrail stepped in", ["channel", "action"])
guardrail_unavailable = Counter("guardrail_unavailable_total", "Safety checks that failed or timed out", ["provider"])
tokens = Counter("tokens_total", "Tokens reported by providers", ["provider", "direction"])
usage_dropped = Counter("usage_events_dropped_total", "Usage events dropped because the queue was full")
