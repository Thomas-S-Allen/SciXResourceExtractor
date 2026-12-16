"""Tests for cleanup, matching, normalization, and deduplication."""

import json
from pathlib import Path

import pytest

from resourceextractor.extraction import extract_doi_links, extract_resources


STUBDATA = Path(__file__).parent / "stubdata"


def test_supported_plaintext_forms_are_normalized_and_deduplicated():
    text = (
        "10.1234/ABC.def, doi:10.2345/UPPER; "
        "https://doi.org/10.3456/url. "
        "http://dx.doi.org/10.4567/legacy(ONE). "
        "10 .17909 / qk5z–7p30 and 10.1234/abc.DEF "
        "１０．６７８９／fullwidth"
    )

    assert extract_doi_links(text) == [
        "https://doi.org/10.1234/ABC.def",
        "https://doi.org/10.2345/UPPER",
        "https://doi.org/10.3456/url",
        "https://doi.org/10.4567/legacy(ONE)",
        "https://doi.org/10.17909/qk5z-7p30",
        "https://doi.org/10.6789/fullwidth",
    ]


def test_sentence_parentheses_and_malformed_values():
    text = (
        "(10.1234/surrounded). 10.1234/kept(two); "
        "10.123/nope https://example.org/not-a-doi"
    )

    assert extract_doi_links(text) == [
        "https://doi.org/10.1234/surrounded",
        "https://doi.org/10.1234/kept(two)",
    ]


def test_record_fields_are_searched_and_deduplicated_in_contract_order():
    record = {
        "body": "Body 10.1234/BODY and 10.2345/shared.",
        "das": "DAS 10.3456/data and 10.2345/SHARED.",
        "acknowledgements": "Ack 10.4567/credit and 10.3456/DATA.",
        "dataset": ["https://doi.org/10.9999/ignored"],
        "facility": ["Example"],
    }

    assert extract_resources(record) == [
        "https://doi.org/10.1234/BODY",
        "https://doi.org/10.2345/shared",
        "https://doi.org/10.3456/data",
        "https://doi.org/10.4567/credit",
    ]


@pytest.mark.parametrize(
    "record",
    [
        {},
        {"body": "", "das": None, "acknowledgements": ""},
        {"bibcode": "example", "dataset": ["10.1234/ignored"]},
    ],
)
def test_missing_empty_null_and_unrelated_fields_produce_no_resources(record):
    assert extract_resources(record) == []


@pytest.mark.parametrize("value", [[], {}, 123, b"10.1234/bytes"])
@pytest.mark.parametrize("field", ["body", "das", "acknowledgements"])
def test_non_string_text_fields_are_rejected(field, value):
    with pytest.raises(TypeError, match=field):
        extract_resources({field: value})


def test_non_mapping_record_is_rejected():
    with pytest.raises(TypeError, match="mapping"):
        extract_resources("10.1234/not-a-record")


def test_real_fulltext_blob_produces_expected_resources():
    with (STUBDATA / "aj_171_3_191_fulltext_blob.json").open(encoding="utf-8") as stream:
        record = json.load(stream)

    assert extract_resources(record) == [
        "https://doi.org/10.5281/zenodo.17585287",
        "https://doi.org/10.17909/qk5z-7p30",
    ]

