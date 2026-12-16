"""Tests for the manual Resource Extractor CLI producer."""

import json
import subprocess
import sys
from types import SimpleNamespace

import pytest

import run


def test_source_version_is_canonical():
    first = run.content_source_version({"body": "text", "das": "value"})
    second = run.content_source_version({"das": "value", "body": "text"})

    assert first == second
    assert first.startswith("sha256:")
    assert len(first) == len("sha256:") + 64


def test_builds_one_record_message_with_identifier_precedence():
    record = {
        "scix_id": "old-scix-id",
        "bibcode": "2026Example...1A",
        "body": "Body",
        "das": None,
        "acknowledgements": "Acknowledgements",
        "aas_data_links": ["https://doi.org/10.9999/structured"],
    }

    message = run.build_request_message(
        record,
        scix_id="new-scix-id",
        source_version="authoritative-version",
    )

    assert message.status == 0
    assert len(message.resource_requests) == 1
    request = message.resource_requests[0]
    assert request.scix_id == "new-scix-id"
    assert request.bibcode == "2026Example...1A"
    assert request.body == "Body"
    assert request.das == ""
    assert request.acknowledgments == "Acknowledgements"
    assert list(request.aas_data_links) == ["https://doi.org/10.9999/structured"]
    assert request.source_version == "authoritative-version"
    assert request.status == 0


def test_accepts_wire_spelling_for_acknowledgments():
    message = run.build_request_message(
        {"acknowledgments": "Wire spelling"},
        bibcode="B",
    )

    assert message.resource_requests[0].acknowledgments == "Wire spelling"


def test_queue_test_record_submits_fixture(monkeypatch):
    submitted = []
    monkeypatch.setattr(
        run.task_extract_resources,
        "delay",
        lambda message: submitted.append(message) or "queued",
    )

    result = run.queue_test_record(
        "tests/stubdata/aj_171_3_191_fulltext_blob.json",
        scix_id="scix:ABCD-EFGH-IJKL",
    )

    assert result == "queued"
    assert len(submitted) == 1
    request = submitted[0].resource_requests[0]
    assert request.scix_id == "scix:ABCD-EFGH-IJKL"
    assert request.bibcode == "2026AJ....171..191M"
    assert request.acknowledgments
    assert request.source_version.startswith("sha256:")


def test_main_requires_cli_identifier(tmp_path, capsys):
    input_file = tmp_path / "record.json"
    input_file.write_text(json.dumps({"bibcode": "from-file"}), encoding="utf-8")

    with pytest.raises(SystemExit) as error:
        run.main(["--input-file", str(input_file)])

    captured = capsys.readouterr()
    assert error.value.code == 2
    assert captured.out == ""
    assert "at least one of --scix-id or --bibcode is required" in captured.err


def test_main_allows_both_identifiers(monkeypatch, tmp_path, capsys):
    submitted = []
    monkeypatch.setattr(
        run.task_extract_resources,
        "delay",
        lambda message: submitted.append(message) or SimpleNamespace(id="task-1"),
    )
    input_file = tmp_path / "record.json"
    input_file.write_text(json.dumps({"body": "10.1234/test"}), encoding="utf-8")

    result = run.main(
        [
            "--scix-id",
            "S",
            "--bibcode",
            "B",
            "--input-file",
            str(input_file),
        ]
    )

    assert result == 0
    request = submitted[0].resource_requests[0]
    assert (request.scix_id, request.bibcode) == ("S", "B")
    assert "Submitted task: task-1" in capsys.readouterr().out


def test_local_mode_emits_response_without_dispatch(monkeypatch, capsys):
    def unexpected_dispatch(message):
        raise AssertionError("local mode must not dispatch through Celery")

    monkeypatch.setattr(run.task_extract_resources, "delay", unexpected_dispatch)

    result = run.main(
        [
            "--scix-id",
            "scix:ABCD-EFGH-IJKL",
            "--source-version",
            "local-version",
            "--input-file",
            "tests/stubdata/aj_171_3_191_fulltext_blob.json",
            "--local",
        ]
    )

    captured = capsys.readouterr()
    response = json.loads(captured.out)
    record = response["resource_responses"][0]
    assert result == 0
    assert captured.err == ""
    assert record["source_version"] == "local-version"
    assert record["resources"] == [
        "https://doi.org/10.5281/zenodo.17585287",
        "https://doi.org/10.17909/qk5z-7p30",
    ]


def test_local_mode_preserves_empty_resources(tmp_path, capsys):
    input_file = tmp_path / "record.json"
    input_file.write_text(json.dumps({"body": "No DOI here"}), encoding="utf-8")

    result = run.main(
        [
            "--bibcode",
            "B",
            "--input-file",
            str(input_file),
            "--local",
        ]
    )

    captured = capsys.readouterr()
    response = json.loads(captured.out)
    assert result == 0
    assert response["resource_responses"][0]["resources"] == []


@pytest.mark.parametrize(
    "contents",
    [
        "{",
        "[]",
        json.dumps({"body": []}),
    ],
)
def test_local_mode_reports_input_errors(contents, tmp_path, capsys):
    input_file = tmp_path / "record.json"
    input_file.write_text(contents, encoding="utf-8")

    result = run.main(
        [
            "--bibcode",
            "B",
            "--input-file",
            str(input_file),
            "--local",
        ]
    )

    captured = capsys.readouterr()
    assert result == 1
    assert captured.out == ""
    assert captured.err.startswith("Error: ")


def test_local_mode_reports_unreadable_file(tmp_path, capsys):
    missing_file = tmp_path / "missing.json"

    result = run.main(
        [
            "--bibcode",
            "B",
            "--input-file",
            str(missing_file),
            "--local",
        ]
    )

    captured = capsys.readouterr()
    assert result == 1
    assert captured.out == ""
    assert captured.err.startswith("Error: ")


def test_local_mode_reports_task_validation_errors(monkeypatch, tmp_path, capsys):
    input_file = tmp_path / "record.json"
    input_file.write_text(json.dumps({"body": "Text"}), encoding="utf-8")

    def reject(message):
        raise run.RequestValidationError(
            "invalid request",
            message.resource_requests[0],
        )

    monkeypatch.setattr(
        run,
        "process_request_list",
        reject,
    )

    result = run.main(
        [
            "--bibcode",
            "B",
            "--input-file",
            str(input_file),
            "--local",
        ]
    )

    captured = capsys.readouterr()
    assert result == 1
    assert captured.out == ""
    assert captured.err == "Error: invalid request\n"


def test_local_mode_does_not_hide_processing_errors(monkeypatch, tmp_path):
    input_file = tmp_path / "record.json"
    input_file.write_text(json.dumps({"body": "Text"}), encoding="utf-8")

    def fail(message):
        raise ValueError("unexpected extraction failure")

    monkeypatch.setattr(run, "process_request_list", fail)

    with pytest.raises(ValueError, match="unexpected extraction failure"):
        run.main(
            [
                "--bibcode",
                "B",
                "--input-file",
                str(input_file),
                "--local",
            ]
        )


def test_local_cli_processes_real_fixture():
    completed = subprocess.run(
        [
            sys.executable,
            "run.py",
            "--scix-id",
            "scix:ABCD-EFGH-IJKL",
            "--input-file",
            "tests/stubdata/aj_171_3_191_fulltext_blob.json",
            "--local",
        ],
        check=False,
        capture_output=True,
        text=True,
    )

    response = json.loads(completed.stdout)
    record = response["resource_responses"][0]
    assert completed.returncode == 0
    assert completed.stderr == ""
    assert record["scix_id"] == "scix:ABCD-EFGH-IJKL"
    assert record["bibcode"] == "2026AJ....171..191M"
    assert record["source_version"].startswith("sha256:")
    assert record["resources"] == [
        "https://doi.org/10.5281/zenodo.17585287",
        "https://doi.org/10.17909/qk5z-7p30",
    ]


@pytest.mark.parametrize(
    "record, message",
    [
        ({"body": []}, "body must be a string"),
        ({"aas_data_links": "not-a-list"}, "aas_data_links"),
    ],
)
def test_rejects_invalid_blob_fields(record, message):
    with pytest.raises(ValueError, match=message):
        run.build_request_message(record, bibcode="B")


def test_rejects_non_object_json(tmp_path):
    input_file = tmp_path / "record.json"
    input_file.write_text("[]", encoding="utf-8")

    with pytest.raises(ValueError, match="one JSON object"):
        run.load_fulltext_record(str(input_file))
