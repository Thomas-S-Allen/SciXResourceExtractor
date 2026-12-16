"""Integration tests for the released ADS message transport."""

from adsmsg import (
    ResourceExtractorRequest,
    ResourceExtractorRequestList,
    ResourceExtractorResponse,
    ResourceExtractorResponseList,
)
from adsmsg.msg import Msg
from kombu import serialization

import run
from resourceextractor.tasks import task_extract_resources


def serializer_round_trip(value):
    content_type, encoding, payload = serialization.dumps(
        value,
        serializer="adsmsg",
    )
    return serialization.loads(payload, content_type, encoding)


def test_adsmsg_exports_all_resource_extractor_wrappers():
    for message_type in (
        ResourceExtractorRequest,
        ResourceExtractorRequestList,
        ResourceExtractorResponse,
        ResourceExtractorResponseList,
    ):
        assert issubclass(message_type, Msg)


def test_request_survives_adsmsg_serializer_round_trip():
    message = run.build_request_message(
        {
            "body": "Data: 10.1234/example",
            "das": "",
            "acknowledgements": "Acknowledgements",
        },
        scix_id="S",
        bibcode="B",
        source_version="V",
    )

    recovered_arguments = serializer_round_trip((message,))
    recovered = recovered_arguments[0]

    assert isinstance(recovered, ResourceExtractorRequestList)
    assert recovered.serialize() == message.serialize()


def test_task_response_survives_adsmsg_serializer_round_trip():
    request = run.build_request_message(
        {"body": "Data: 10.1234/example"},
        scix_id="S",
        source_version="V",
    )
    response = task_extract_resources(request)

    recovered = serializer_round_trip(response)

    assert isinstance(recovered, ResourceExtractorResponseList)
    assert recovered.serialize() == response.serialize()
    assert list(recovered.resource_responses[0].resources) == [
        "https://doi.org/10.1234/example"
    ]
