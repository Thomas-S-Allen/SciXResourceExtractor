#!/usr/bin/env python
"""Submit stored Fulltext JSON to the Resource Extractor test entry point."""

import argparse
import hashlib
import json
import os
import sys

from adsmsg import ResourceExtractorRequestList
from adsputils import load_config, setup_logging
from google.protobuf.json_format import ParseDict

from resourceextractor.tasks import (
    RequestValidationError,
    process_request_list,
    task_extract_resources,
)


proj_home = os.path.realpath(os.path.dirname(__file__))
config = load_config(proj_home=proj_home)
logger = setup_logging(
    "run.py",
    proj_home=proj_home,
    level=config.get("LOGGING_LEVEL", "INFO"),
    attach_stdout=config.get("LOG_STDOUT", False),
)


def load_fulltext_record(path):
    """Load one stored Fulltext JSON object from ``path``."""
    with open(path, "r", encoding="utf-8") as input_file:
        record = json.load(input_file)
    if not isinstance(record, dict):
        raise ValueError("input file must contain one JSON object")
    return record


def content_source_version(record):
    """Return a stable version for semantically equivalent JSON content."""
    canonical = json.dumps(
        record,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return "sha256:" + hashlib.sha256(canonical).hexdigest()


def _optional_text(record, key):
    value = record.get(key)
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ValueError("{} must be a string or null".format(key))
    return value


def _acknowledgments(record):
    if "acknowledgements" in record:
        return _optional_text(record, "acknowledgements")
    return _optional_text(record, "acknowledgments")


def _aas_data_links(record):
    values = record.get("aas_data_links")
    if values is None:
        return []
    if not isinstance(values, list) or not all(
        isinstance(value, str) for value in values
    ):
        raise ValueError("aas_data_links must be a list of strings or null")
    return values


def build_request_message(record, scix_id=None, bibcode=None, source_version=None):
    """Build a one-record request list for manual pipeline testing."""
    resolved_scix_id = scix_id if scix_id is not None else record.get("scix_id", "")
    resolved_bibcode = bibcode if bibcode is not None else record.get("bibcode", "")

    if not isinstance(resolved_scix_id, str) or not isinstance(resolved_bibcode, str):
        raise ValueError("scix_id and bibcode must be strings")
    if not resolved_scix_id.strip() and not resolved_bibcode.strip():
        raise ValueError("scix_id or bibcode is required")

    request = {
        "scix_id": resolved_scix_id,
        "bibcode": resolved_bibcode,
        "body": _optional_text(record, "body"),
        "das": _optional_text(record, "das"),
        "acknowledgments": _acknowledgments(record),
        "aas_data_links": _aas_data_links(record),
        "source_version": source_version or content_source_version(record),
        "status": 0,
    }
    message = ResourceExtractorRequestList()
    return ParseDict(
        {"resource_requests": [request], "status": 0},
        message,
    )


def request_message_from_file(
    input_file,
    scix_id=None,
    bibcode=None,
    source_version=None,
):
    """Load one stored Fulltext record and build its request message."""
    record = load_fulltext_record(input_file)
    return build_request_message(
        record,
        scix_id=scix_id,
        bibcode=bibcode,
        source_version=source_version,
    )


def queue_test_record(input_file, scix_id=None, bibcode=None, source_version=None):
    """Load and enqueue one test record, returning the Celery async result."""
    message = request_message_from_file(
        input_file,
        scix_id=scix_id,
        bibcode=bibcode,
        source_version=source_version,
    )
    return _queue_request_message(message)


def _queue_request_message(message):
    """Enqueue an already constructed request message."""
    request = message.resource_requests[0]
    primary_identifier = request.scix_id or request.bibcode
    logger.info("Submitting Resource Extractor test record: %s", primary_identifier)
    return task_extract_resources.delay(message)


def process_local_record(input_file, scix_id=None, bibcode=None, source_version=None):
    """Process one test record synchronously without Celery dispatch."""
    message = request_message_from_file(
        input_file,
        scix_id=scix_id,
        bibcode=bibcode,
        source_version=source_version,
    )
    return process_request_list(message)


def response_json(response):
    """Return deterministic JSON for a Resource Extractor response message."""
    response_dict = response.toJSON(including_default_value_fields=True)
    return json.dumps(response_dict, ensure_ascii=False, sort_keys=True)


def build_parser():
    parser = argparse.ArgumentParser(
        description="Submit stored Fulltext JSON to the Resource Extractor pipeline."
    )
    parser.add_argument("--scix-id", help="Primary SciX record identifier")
    parser.add_argument("--bibcode", help="Backward-compatible ADS bibcode")
    parser.add_argument(
        "--input-file",
        required=True,
        help="Path to a UTF-8 JSON object containing stored Fulltext fields",
    )
    parser.add_argument(
        "--source-version",
        help="Authoritative source version; defaults to a canonical JSON SHA-256",
    )
    parser.add_argument(
        "--local",
        action="store_true",
        help="Process synchronously without a broker and print response JSON",
    )
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.scix_id and not args.bibcode:
        parser.error("at least one of --scix-id or --bibcode is required")

    try:
        message = request_message_from_file(
            args.input_file,
            scix_id=args.scix_id,
            bibcode=args.bibcode,
            source_version=args.source_version,
        )
    except (OSError, ValueError) as error:
        print("Error: {}".format(error), file=sys.stderr)
        return 1

    if args.local:
        try:
            response = process_request_list(message)
        except RequestValidationError as error:
            print("Error: {}".format(error), file=sys.stderr)
            return 1
        print(response_json(response))
    else:
        result = _queue_request_message(message)
        print("Submitted task: {}".format(result.id))
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
