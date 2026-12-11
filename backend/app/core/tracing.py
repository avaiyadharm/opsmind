"""Optional OTLP/HTTP tracing. Only internal W3C trace context crosses job boundaries."""

from collections.abc import Iterator
from contextlib import contextmanager


def configure(endpoint: str, service: str, sample_ratio: float):
    if not endpoint:
        return None
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor
    from opentelemetry.sdk.trace.sampling import ParentBased, TraceIdRatioBased

    provider = TracerProvider(resource=Resource.create({"service.name": service}),
                              sampler=ParentBased(TraceIdRatioBased(sample_ratio)))
    provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=endpoint, timeout=3),
                                                   max_queue_size=1024, max_export_batch_size=128))
    return provider


@contextmanager
def span(provider, name: str, traceparent: str | None = None) -> Iterator[str | None]:
    if provider is None:
        yield None
        return
    from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator

    propagator = TraceContextTextMapPropagator()
    parent = propagator.extract({"traceparent": traceparent}) if traceparent else None
    tracer = provider.get_tracer("opsmind")
    with tracer.start_as_current_span(name, context=parent, record_exception=False) as current:
        carrier: dict[str, str] = {}
        propagator.inject(carrier)
        try:
            yield carrier.get("traceparent")
        except Exception:
            from opentelemetry.trace import StatusCode

            current.set_status(StatusCode.ERROR)
            raise
