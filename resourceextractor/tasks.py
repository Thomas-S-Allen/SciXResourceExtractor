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


class RequestValidationError(ValueError):
    """Expected validation failure for one resource request."""

    def __init__(self, message, request):
        super().__init__(message)
        self.request = request


def _validated_request(request):
    """Return domain input and response metadata for one protobuf request."""
    scix_id = request.scix_id
    bibcode = request.bibcode
    source_version = request.source_version

    if not scix_id.strip() and not bibcode.strip():
        raise RequestValidationError(
            "a resource request requires scix_id or bibcode",
            request,
        )
    if not source_version.strip():
        raise RequestValidationError(
            "a resource request requires source_version",
            request,
        )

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


def process_request_list(message):
    """Validate and process one ``ResourceExtractorRequestList`` message."""
    validated = [_validated_request(request) for request in message.resource_requests]
    responses = []

    for record, metadata in validated:
        resources = extract_resources(record)
        responses.append(dict(metadata, resources=resources))

    return _build_response_list(responses, message.status)


def _log_response(response):
    outcome = "matched" if response.resources else "no_match"
    logger.info(
        "Resource extraction record identifier=%s source_version=%s "
        "outcome=%s resource_count=%d",
        response.scix_id or response.bibcode,
        response.source_version,
        outcome,
        len(response.resources),
    )


def _log_invalid_request(request):
    logger.info(
        "Resource extraction record identifier=%s source_version=%s "
        "outcome=validation_failed resource_count=0",
        request.scix_id or request.bibcode or "<missing>",
        request.source_version or "<missing>",
    )


@app.task(queue="extract-resources")
def task_extract_resources(message):
    """Extract resources from a ``ResourceExtractorRequestList`` message.

    The task intentionally returns its response without forwarding or writing
    it. Those side effects belong to later pipeline stages.
    """
    try:
        response = process_request_list(message)
    except RequestValidationError as error:
        _log_invalid_request(error.request)
        raise

    for record in response.resource_responses:
        _log_response(record)
    return response


if __name__ == "__main__":  # pragma: no cover
    app.start()

