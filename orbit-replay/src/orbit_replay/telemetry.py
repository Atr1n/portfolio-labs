import json
import logging
import os
from functools import lru_cache

from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor

log = logging.getLogger("orbit_replay")


@lru_cache(maxsize=1)
def tracer():
    if os.getenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT") and not os.getenv("OTEL_PYTHON_DISTRO"):
        provider = TracerProvider(
            resource=Resource.create(
                {
                    "service.name": os.getenv("OTEL_SERVICE_NAME", "orbit-replay"),
                }
            )
        )
        provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(timeout=2)))
        trace.set_tracer_provider(provider)
    return trace.get_tracer("orbit_replay")


def audit(event: str, **fields) -> None:
    context = trace.get_current_span().get_span_context()
    log.info(
        json.dumps(
            {
                "event": event,
                "trace_id": format(context.trace_id, "032x") if context.is_valid else None,
                **fields,
            },
            separators=(",", ":"),
        )
    )
