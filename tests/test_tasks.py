"""Tests for the Resource Extractor Celery transport adapter."""

import pytest
from adsmsg import ResourceExtractorRequestList
from google.protobuf.json_format import ParseDict

from resourceextractor import tasks


def request(**overrides):
    values = {
        "scix_id": "scix:ABCD-EFGH-IJKL",
        "bibcode": "2026Example...1A",
        "body": "Data: 10.1234/body.",
        "das": "Also 10.5678/das",
        "acknowledgments": "Repeated 10.1234/BODY",
        "aas_data_links": ["https://doi.org/10.9999/ignored"],
        "source_version": "version-1",
        "status": 3,
    }
    values.update(overrides)
    return values


def request_list(*requests, status=2):
    return ParseDict(
        {"resource_requests": list(requests), "status": status},
        ResourceExtractorRequestList(),
    )


def test_registers_extract_resources_queue():
    queue = tasks.app.conf.CELERY_QUEUES[0]

    assert queue.name == "extract-resources"
    assert queue.routing_key == "extract-resources"
    assert tasks.task_extract_resources._get_exec_options()["queue"] == (
        "extract-resources"
    )


def test_extracts_request_list_and_preserves_metadata():
    response = tasks.task_extract_resources(request_list(request()))

    assert response.status == 2
    assert len(response.resource_responses) == 1
    record = response.resource_responses[0]
    assert record.scix_id == "scix:ABCD-EFGH-IJKL"
    assert record.bibcode == "2026Example...1A"
    assert record.source_version == "version-1"
    assert record.status == 3
    assert list(record.resources) == [
        "https://doi.org/10.1234/body",
        "https://doi.org/10.5678/das",
    ]


def test_preserves_batch_order_and_empty_results():
    first = request(
        scix_id="S1",
        bibcode="",
        body="10.1111/first",
        das="",
        acknowledgments="",
    )
    second = request(
        scix_id="",
        bibcode="B2",
        body="",
        das="",
        acknowledgments="",
    )

    response = tasks.task_extract_resources(request_list(first, second))

    assert [item.scix_id or item.bibcode for item in response.resource_responses] == [
        "S1",
        "B2",
    ]
    assert list(response.resource_responses[1].resources) == []


def test_returns_empty_response_list():
    response = tasks.task_extract_resources(request_list(status=1))

    assert response.status == 1
    assert list(response.resource_responses) == []


@pytest.mark.parametrize(
    "invalid_request, message",
    [
        (request(scix_id="", bibcode=""), "scix_id or bibcode"),
        (request(source_version=""), "source_version"),
    ],
)
def test_rejects_invalid_requests(invalid_request, message):
    with pytest.raises(ValueError, match=message):
        tasks.task_extract_resources(request_list(invalid_request))


def test_validates_whole_batch_before_extracting(monkeypatch):
    extracted = []
    monkeypatch.setattr(
        tasks,
        "extract_resources",
        lambda record: extracted.append(record),
    )

    with pytest.raises(ValueError, match="source_version"):
        tasks.task_extract_resources(
            request_list(request(), request(source_version=""))
        )

    assert extracted == []


def test_structured_aas_links_are_not_extracted():
    message = request(
        body="",
        das="",
        acknowledgments="",
        aas_data_links=["https://doi.org/10.9999/structured"],
    )

    response = tasks.task_extract_resources(request_list(message))

    assert list(response.resource_responses[0].resources) == []


def test_logs_safe_summary_for_each_processed_record(monkeypatch):
    logged = []
    monkeypatch.setattr(
        tasks.logger,
        "info",
        lambda *arguments: logged.append(arguments),
    )
    first = request(scix_id="S1", body="Secret 10.1111/first")
    second = request(
        scix_id="",
        bibcode="B2",
        body="Secret text with no match",
        das="",
        acknowledgments="",
    )

    tasks.task_extract_resources(request_list(first, second))

    assert len(logged) == 2
    assert logged[0][1:] == ("S1", "version-1", "matched", 3)
    assert logged[1][1:] == ("B2", "version-1", "no_match", 0)
    assert "Secret" not in repr(logged)


def test_logs_safe_summary_for_validation_failure(monkeypatch):
    logged = []
    monkeypatch.setattr(
        tasks.logger,
        "info",
        lambda *arguments: logged.append(arguments),
    )
    invalid = request(
        scix_id="",
        bibcode="B2",
        source_version="",
        body="Secret request body",
    )

    with pytest.raises(ValueError, match="source_version"):
        tasks.task_extract_resources(request_list(request(), invalid))

    assert len(logged) == 1
    assert logged[0][1:] == ("B2", "<missing>")
    assert "validation_failed" in logged[0][0]
    assert "Secret" not in repr(logged)
