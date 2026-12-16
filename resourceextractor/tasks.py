"""Celery transport adapters for Resource Extractor processing."""

import os

from adsmsg import ResourceExtractorResponseList
from google.protobuf.json_format import ParseDict
from kombu import Queue

from resourceextractor import app as app_module
from resourceextractor.extraction import extract_resources


proj_home = os.path.realpath(os.path.join(os.path.dirname(__file__), "../"))
app = app_module.ResourceExtractorCelery(
    "resource-extractor",
    proj_home=proj_home,
    local_config=globals().get("local_config", {}),
)
logger = app.logger

app.conf.CELERY_QUEUES = (
    Queue("extract-resources", app.exchange, routing_key="extract-resources"),
)


def _validated_request(request):
    """Return domain input and response metadata for one protobuf request."""
    scix_id = request.scix_id
    bibcode = request.bibcode
    source_version = request.source_version

    if not scix_id.strip() and not bibcode.strip():
        raise ValueError("a resource request requires scix_id or bibcode")
    if not source_version.strip():
        raise ValueError("a resource request requires source_version")

    record = {
        "body": request.body,
        "das": request.das,
        "acknowledgements": request.acknowledgments,
    }
    metadata = {
        "scix_id": scix_id,
        "bibcode": bibcode,
        "source_version": source_version,
        "status": request.status,
    }
    return record, metadata


def _build_response_list(responses, status):
    message = ResourceExtractorResponseList()
    return ParseDict(
        {"resource_responses": responses, "status": status},
        message,
    )


@app.task(queue="extract-resources")
def task_extract_resources(message):
    """Extract resources from a ``ResourceExtractorRequestList`` message.

    The task intentionally returns its response without forwarding or writing
    it. Those side effects belong to later pipeline stages.
    """
    validated = [_validated_request(request) for request in message.resource_requests]
    responses = []

    for record, metadata in validated:
        resources = extract_resources(record)
        responses.append(dict(metadata, resources=resources))

    logger.info("Extracted resources for %d record(s)", len(responses))
    return _build_response_list(responses, message.status)


if __name__ == "__main__":  # pragma: no cover
    app.start()

