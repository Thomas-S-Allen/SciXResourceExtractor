# RFC — Resource Extractor Pipeline

| Field | Value |
| --- | --- |
| Status | First draft |
| Authors | TSA |
| Core reviewers | TJ, EH |
| Last updated | 2026-11-02 |

## Top-level summary

### Goal / Problem / Opportunity

Scientific full text contains links and DOI mentions for data, software, and other research resources. These mentions are not cited consistently across disciplines and are therefore not captured reliably by citation-only workflows. Extracting them will make resources more discoverable and will support mentions and credits for data and software products. This capability was specifically requested by the Earth Science community.

The immediate opportunity is to replace the remaining Classic link-extraction script with a maintained pipeline. The longer-term opportunity is to create a durable resource-mention graph that can be re-resolved as the SciX corpus and resource registries evolve.

### Proposed solution

Create a Resource Extractor augment pipeline using the same operational layout as the Fulltext, Reference, and Classifier pipelines: a Python package with an `ADSCelery` application, explicit Celery tasks and queues, protobuf message contracts in `adsmsg`, configuration through `adsputils`, a `run.py` command-line entry point, unit and functional tests, and containerized deployment.

The pipeline will be designed to integrate with the Honeycomb architecture. All core libraries must therefore remain portable between the current Classic/Celery operating model and future Kafka event-based consumers. Phase 1 will not implement Kafka, but transport, scheduling, extraction, normalization, and output logic must be separated so the Celery/cron input can later be replaced without rewriting the extraction domain logic.

The work will be delivered in three phases. All three phases are represented in the Priorities spreadsheet; that spreadsheet remains the source for scheduling and priority.

#### Phase 1 — Extract DOI URLs and produce the Classic flat file

The Fulltext pipeline's DAS extraction work is essentially complete. When Fulltext ingests a record, it extracts the full-text body, DAS, and acknowledgements and forwards them to Master. Master persists that payload as JSON in the `fulltext` field of its `records` table. A Master Pipeline cron job will submit new and changed records through a Resource Extractor-specific protobuf; `run.py` will provide a manual text/file submission path. The Resource Extractor will:

1. Receive the stored fulltext JSON, identified by `bibcode`, `scix_id`, or both.
2. Apply the NFKC and Unicode-dash cleanup proven by the temporary Fulltext DOI implementation to the full-text body, DAS, and acknowledgements.
3. Search the cleaned fields with the DOI regular expression ported from the temporary Fulltext implementation and normalize matches to the agreed DOI URL form. Both DOI URLs and bare DOI forms such as `doi:10.5067/...` and `10.5067/...` are in scope; the reference list is not part of the searched text. Classic differential fixtures remain the production compatibility gate.
4. Deduplicate across `body`, `das`, and `acknowledgements` so each record produces at most one relationship for a normalized DOI.
5. Record processing, publication, quarantine, and replay state in the Phase 1 state table.
6. Append previously unpublished `bibcode<TAB>normalized DOI URL` rows, without a header, to the separate pipeline-owned file `/proj/ads/abstracts/config/links/data/Fulltextdatalinks.tab` for the Classic backoffice process to consume.

The Classic Process will provide the production regular expression and cleanup implementation and will consume the pipeline-owned `.tab` file. The Resource Extractor team owns the pipeline, regression fixtures, deployment, state, and production file generation.

Phase 1 is complete when:

- the existing Fulltext DAS output is verified end to end through persistence in `records.fulltext`, along with any required related-object/named-content data;
- the Resource Extractor is deployed to production and consumes the production message contract;
- the Phase 1 state table and Alembic migrations are deployed, and idempotency, quarantine, and replay state survives restart;
- an idempotent, append-only flat file is created at the agreed path and can be consumed by Classic;
- the complete regression suite passes, including Classic-behavior fixtures and an end-to-end file fixture; and
- the superseded Classic extraction script can be turned off with an agreed rollback procedure.

#### Phase 2 — Store extracted resources in a database

Replace the flat file as the system of record with a Resource Extractor database, fully detaching the long-term pipeline from the Classic process. This domain store is separate from the smaller Phase 1 operational state table. Expand extraction to all in-scope URLs in the full-text body, DAS, and acknowledgements. Store each mention with its source record, source field, extraction method (`regex`, `NER`, or publisher-structured), optional raw/normalized URL, extraction version, timestamps, and processing status so later NER mentions without URLs can use the same model.

Phase 2 also introduces filtering and resource classification. Known resource domains can be matched against the maintained resource list. For unknown DOI targets, the pipeline may query Crossref or another agreed authority for resource type. Exact filtering policy, authority order, caching, retry behavior, and treatment of non-DOI URLs require a separate design decision before implementation.

#### Phase 3 — Resolve mentions and build the mentions/credits graph

Resolve normalized resource mentions against records in the SciX corpus. Following the Reference Pipeline model, retain the extracted mention separately from resolution attempts so that mentions can be re-resolved when the corpus, resolver, or policy changes. The store must represent the source record, mentioned resource, resolution history, result, confidence or status, and the version of the resolver used.

The resolved relationships will generate the data/software mentions and credits graph. When policy requires a resource record that is not yet present, the workflow should trigger automated ingestion in a way comparable to the planned modified citation-capture pipeline. Citation Capture does not yet support mentions/relations or non-bibcode records, and that dependency is not scheduled. Automated ingestion, deduplication, review, and failure handling must be specified before Phase 3 implementation.

### Alternatives

1. **Keep the Classic script.** This has the lowest initial cost but does not provide the standard pipeline lifecycle, testability, observability, or path to a re-resolvable mention store. It also leaves the existing script in service.
2. **Perform all extraction inside Fulltext.** This avoids another service, but couples fulltext parsing to resource policy and resolution. Changes to resource extraction would require Fulltext changes and reprocessing, and Phase 2/3 responsibilities would make Fulltext substantially broader.
3. **Implement the database and resolver immediately.** This could avoid an interim format, but delays the near-term Classic deliverable and combines several unsettled contracts. The phased approach provides a smaller production checkpoint.
4. **Use an external text-mining service as the system of record.** This may improve entity recognition later, but does not remove the need for SciX-owned provenance, reprocessing, operational integration, and resolution state.
5. **Regenerate a complete Classic snapshot instead of appending.** A snapshot would simplify retractions and remove the published-row index, but it would rewrite the full file on every publication and require a replacement/handoff protocol. Phase 1 uses direct atomic append because the meeting confirmed that Classic can consume a separate `.tab` file incrementally; snapshot generation remains a possible later maintenance operation.

### Open questions

- What database change marker, cron frequency, page size, overlap window, and initial backfill cutoff will the Master Pipeline use?
- Will `source_version` come from an authoritative Master revision/timestamp or from a canonical content digest?
- What exact schema, retention, cleanup, and backup policy will the Phase 1 state table use?
- When will the reviewed `adsputils` update that pins wrapper-capable `adsmsg==1.3.21` be published?
- What Master lookup will provide a bibcode for a SciX-ID-only record, using the article DOI when necessary, and where will an unmapped record wait for retry?
- What are the Classic consumer cadence, file permissions, service account, and failure notification path?
- Which exact Classic examples and regression fixtures define the Phase 1 compatibility baseline, and who approves fixture changes?
- How will required publisher related-object/named-content values be represented in `records.fulltext`, and are they inputs to Phase 1 extraction or a later extension?
- How long is the parallel cutover period, and which conditions trigger rollback?
- What are the Phase 2 schema, retention policy, resource taxonomy, useful-URL policy, and authoritative metadata services?
- What are the Phase 3 resolution states, graph publication contract, automated-ingestion policy, and human-review points?

## Appendix: All the Details

### A. Scope and assumptions

This draft makes the following assumptions explicit:

- Phase 1 is an augment pipeline, not a replacement for Fulltext parsing or Master storage.
- Fulltext remains responsible for identifying structured article sections such as DAS and for handling publisher-specific XML, including IOP related-object/named-content structures.
- Fulltext DAS extraction and forwarding are essentially complete and are treated as an existing upstream capability, not a new Resource Extractor development workstream.
- The Resource Extractor consumes the JSON stored in Master's `records.fulltext` field; it does not reopen publisher source files in the normal production path.
- An input may contain a `bibcode`, a `scix_id`, or both. At least one identifier is required.
- The Phase 1 extraction scope is the full-text body, DAS, and acknowledgements. The technical JSON key remains `acknowledgements`, matching `FulltextUpdate`.
- `scix_id` is the primary corpus identifier in pipeline processing. The Classic file is bibcode-based and never contains `scix_id`; when a record lacks a bibcode, the Master submission path must use the article DOI or another authoritative lookup to obtain a Classic-compatible mapping before publication.
- New and changed records are submitted by a Master Pipeline cron job. `run.py` supports manual submission of one stored Fulltext JSON object.
- Resource Extractor requests and responses use dedicated protobuf contracts rather than reusing `FulltextUpdate`.
- Phase 1 output is a headerless, append-only `/proj/ads/abstracts/config/links/data/Fulltextdatalinks.tab` file with one `bibcode<TAB>normalized DOI URL` row per record/DOI relationship and one designated writer. Sorting is not required.
- Phase 1 includes a Resource Extractor operational state table for processing keys, published-row keys, quarantine state, and replay state. It is not the Phase 2 resource-mention system of record.
- Kafka is a future transport target, not part of Phase 1. Core extraction and normalization logic must remain independent of Celery, cron, CLI, and Kafka APIs.
- Phase 1 extracts DOI URLs only. Extraction of arbitrary URLs and resource classification belong to Phase 2.
- The flat file is a compatibility artifact for Classic. It is not intended to become the long-term source of truth.
- A curated evaluation dataset is outside Phase 1 scope. Release confidence comes from extensive regression fixtures, integration tests, and a short differential observation against Classic output.
- No Phase 2 database model or Phase 3 resolver behavior should be built into Phase 1 speculatively.

### B. Context and existing contracts

The current Fulltext flow checks and extracts a source, persists the extracted artifacts, constructs an `adsmsg.FulltextUpdate`, and forwards it to Master. DAS extraction and forwarding are essentially complete. The current message schema contains:

- `bibcode`
- `body`
- `status`
- `acknowledgements`
- `dataset`
- `facility`
- `das`

The Resource Extractor input is the fulltext JSON stored in Master's `records.fulltext` field, not the original `FulltextUpdate` object. Its ingestion layer must accept either identifier used by SciX records: `bibcode`, `scix_id`, or both. If the JSON stored in the fulltext field does not contain the available record identifiers, the Master-side reader must add them from the containing `records` row before submission. It should be possible to add provenance or schema versioning without changing the meaning of existing fields.

The Reference Pipeline provides the relevant Phase 3 precedent: it stores source material, processing history, and resolved results separately, and supports later reprocessing. The Classifier Pipeline provides examples of Master-to-augment-to-Master protobuf messaging and staged Celery tasks. The Resource Extractor should follow those repository conventions while keeping the Phase 1 state model limited to operational idempotency, quarantine, and replay concerns.

### C. Proposed Phase 1 architecture

```mermaid
flowchart TB
    subgraph Upstream[Upstream ingestion]
        direction LR
        S[Publisher source] --> F[Fulltext Pipeline]
        F --> M[(Master database<br/>records.fulltext JSON)]
        M --> CRON[Master Pipeline cron job]
        CRON <-->|read/update| WM[(Watermark store<br/>change marker + compound watermark)]
    end

    subgraph Ingress[Submission, validation, and recovery]
        direction LR
        CLI[run.py<br/>stored Fulltext JSON] -->|ResourceExtractorRequestList| Q[Resource Extractor input queue]
        REPLAY[Replay path<br/>run.py or normal queue] -->|same request contract| Q
        Q --> V[Validate contract, identifiers,<br/>and source_version]
        V -->|identifier mismatch or malformed request| QUAR[Quarantine / failed-record path]
        QUAR --> REPLAY
    end

    CRON -->|ResourceExtractorRequestList| Q
    V -->|valid request| U[Unicode cleanup]
    U --> E[DOI regex matching]
    E --> N[DOI normalization]
    N --> D[Deduplicate and format]
    D -->|ResourceExtractorResponseList| W[Single append-only flat-file writer]
    W --> CLASSIC[Classic backoffice]
    V <-->|processing key| I[(Idempotency store<br/>processing + published-row keys)]
    W <-->|published-row key| I
    E --> X[Metrics and rejected-candidate logs]
```

The stored JSON is the authoritative production input. A cron job in the Master Pipeline selects new and changed records and submits Resource Extractor messages. The selection query, schedule, and durable watermark remain implementation details, but the job must be resumable and must not lose updates made while either pipeline is unavailable. The `run.py` path provides manual and backfill submission without requiring a Master cron run.

#### Repository layout

The initial repository should mirror the common pipeline shape with the minimum files needed for Phase 1:

```text
SciXResourceExtractor/
├── README.md
├── config.py
├── local_config.py.example
├── run.py
├── requirements.txt
├── dev-requirements.txt
├── alembic.ini
├── alembic/
│   ├── env.py
│   ├── script.py.mako
│   └── versions/
├── resourceextractor/
│   ├── __init__.py
│   ├── app.py
│   ├── extraction.py
│   ├── models.py
│   ├── tasks.py
│   └── writer.py
├── tests/
│   ├── test_extraction.py
│   ├── test_models.py
│   ├── test_run.py
│   ├── test_tasks.py
│   ├── test_transport.py
│   ├── test_writer.py
│   └── stubdata/
└── docs/
```

Phase 1 includes a small PostgreSQL-backed operational state table defined in `resourceextractor/models.py` and managed through Alembic migrations. It stores processing and published-row idempotency keys plus the minimum quarantine and replay status required for safe restart and redelivery. This state table does not store extracted-resource occurrences as the long-term source of truth; that domain model remains Phase 2 work.

#### Proposed task boundaries

- `task_extract_resources`: validate a `ResourceExtractorRequestList`, extract and normalize DOI URLs, and produce a `ResourceExtractorResponseList`.
- `task_write_results`: serialize the result to the agreed flat-file representation.

One task could perform both operations if the expected throughput and retry semantics do not justify a second queue. The final choice should favor simple, independently testable behavior and prevent a retried message from duplicating output.

#### Future Kafka migration constraint

The pipeline is expected to move from the initial Master cron/Celery submission model to Kafka events. Phase 1 should create a clear boundary between transport adapters and resource-extraction behavior:

- Celery tasks, the Master cron job, and `run.py` deserialize input and call a shared application function.
- Extraction, Unicode cleanup, normalization, deduplication, and response construction do not import Celery or Kafka clients.
- Protobuf request and response contracts are versioned independently of the transport and can be reused or deliberately evolved for Kafka events.
- Idempotency does not depend on Celery task IDs; it uses stable record, source-version, and resource keys that remain meaningful under at-least-once event delivery.
- Core tests invoke transport-neutral functions directly, while adapter tests cover Celery, CLI, and eventually Kafka behavior separately.
- Output publication is isolated behind a writer/sink interface so a future Kafka sink or database sink does not require changes to extraction logic.

This requirement calls for narrow module boundaries, not a Kafka abstraction framework in Phase 1. Kafka topics, partitions, consumer groups, schema registry, ordering guarantees, and replay policy will be defined when the migration is scheduled.

#### Fields to extract

Phase 1 extracts DOI URLs from three text fields:

- `body`
- `das`
- `acknowledgements`

Each field is optional because not every source provides every section. The extractor applies the same DOI matching and normalization behavior to each field while retaining the source-field name in its internal result. Stored Fulltext JSON uses the British-spelling key `acknowledgements`. The Resource Extractor protobuf uses `acknowledgments`; the transport adapter maps that wire field to the core's British-spelling key.

#### Submission paths

The primary production submission path is a cron job owned by the Master Pipeline. On each run, it selects `records` rows whose `fulltext` JSON is new or changed, adds identifiers and a stable `source_version`, constructs one or more `ResourceExtractorRequestList` batches, and submits them to the Resource Extractor queue.

The preliminary operating model has two modes:

1. **Historical backfill.** Capture a fixed cutoff at the start of the backfill, then page deterministically through all eligible records up to that cutoff. Persist a backfill watermark after each successfully published page. The sort key must include both the selected change marker and a stable record identifier so records sharing the same timestamp cannot be skipped.
2. **Incremental cron processing.** At the beginning of each run, capture a fixed upper bound, select records after the last durable watermark through that upper bound, and publish them in deterministic pages. A configurable overlap window may reread recent rows; downstream idempotency makes this safe. Daily execution is the recommended starting cadence, subject to measured ingest volume and latency requirements.

The watermark advances only through a contiguous range whose messages were confirmed as published. A partial page failure must not advance the watermark beyond the failed record. Processing failures after publication are handled by Resource Extractor replay and do not require the Master cron job to infer worker state.

The exact database change marker, watermark store, initial cutoff, cron frequency, batch size, and overlap interval require approval. The implementation must test boundary cases involving equal timestamps, changes during a run, partial publication, restart after failure, and the transition from backfill to incremental processing.

The Resource Extractor's `run.py` CLI provides a second submission path for manual testing and targeted records. It accepts one stored Fulltext JSON object through required `--input-file`, requires `--scix-id` or `--bibcode` and allows both, and accepts an optional authoritative `--source-version`. It wraps the record in a one-item `ResourceExtractorRequestList` and submits it through the same extraction task used by the future Master producer. When `--source-version` is omitted, the CLI computes a SHA-256 digest over the canonicalized input JSON. General replay and backfill orchestration remain later work.

#### Source version and idempotency identity

Every request and response carries an opaque `source_version` identifying the exact input state that was processed. The preferred source is an authoritative Master revision or fulltext-modification value. If Master has no suitable revision, the producer computes a SHA-256 digest over a documented canonical representation of the identifiers and the three text fields. CLI submissions use the same canonicalization and digest rules.

Two keys serve different purposes:

- **Processing key:** primary record identifier plus `source_version`. Redelivery of the same processing key may rerun safely but must not create additional logical output.
- **Published-row key:** the Classic record identity plus the normalized resource, with any additional fields required by the final Classic schema. It prevents the same logical relationship from being appended more than once across source versions, cron overlap, retries, and manual replay.

Phase 1 will persist both keys in the Resource Extractor state table. The table is defined in `resourceextractor/models.py` and versioned through Alembic migrations. Its exact columns, uniqueness constraints, status values, retention/cleanup rules, and backup policy remain to be finalized, but the design must support concurrent workers, safe recovery, and future at-least-once Kafka delivery without relying on Celery task IDs or full-file scans.

#### Stored JSON input

A provisional logical input is the JSON object read from `records.fulltext`:

```json
{
  "bibcode": "2026Example...1A",
  "scix_id": "scix:48CH-KZKE-B7G4",
  "body": "Full text...",
  "das": "Data availability statement...",
  "acknowledgements": "Acknowledgements..."
}
```

#### Identifier precedence

`scix_id` is the primary identifier because it is the corpus identifier moving forward. `bibcode` remains accepted and retained for backward compatibility with existing systems and files. The pipeline must support SciX-ID-only, bibcode-only, and dual-identifier records.

At least one identifier is required. When both are present, both are retained in processing context and output where the Classic schema permits it, but `scix_id` is used as the primary key for pipeline behavior. A pair known to identify different records must be rejected or quarantined rather than written to Classic output.

#### Resource Extractor protobuf contract

The Resource Extractor will use dedicated request and response protobufs rather than reuse `FulltextUpdate`.

##### Request contract

The approved request schema in `adsmsg` is:

```protobuf
message ResourceExtractorRequest {
  string scix_id = 1;
  string bibcode = 2;
  string body = 3;
  string das = 4;
  string acknowledgments = 5;
  repeated string aas_data_links = 6;
  string source_version = 7;
  Status status = 8;
}

message ResourceExtractorRequestList {
  repeated ResourceExtractorRequest resource_requests = 1;
  Status status = 2;
}
```

##### Return contract

The approved return schema is:

```protobuf
message ResourceExtractorResponse {
  string scix_id = 1;
  string bibcode = 2;
  repeated string resources = 3;
  string source_version = 4;
  Status status = 5;
}

message ResourceExtractorResponseList {
  repeated ResourceExtractorResponse resource_responses = 1;
  Status status = 2;
}
```

The response preserves the available record identifiers, `source_version`, and status but does not repeat `body`, `das`, or acknowledgements. For Phase 1, `resources` is a list of the extracted, normalized resource values. A response with no matches has an empty `resources` list. The current plaintext milestone carries but does not extract `aas_data_links`.

Validation outside protobuf enforces that at least one identifier and a non-empty `source_version` are populated. Request producers may omit any text field that is unavailable; a request with no non-empty text fields returns an empty resource list and does not create output.

The generated definitions and ADS `Msg` wrappers are published in `adsmsg==1.3.21`, which is pinned by the Resource Extractor. The four top-level wrappers import successfully, and request/response list messages pass Kombu `adsmsg` serializer round trips. Published `adsputils==1.5.17` still pins `adsmsg==1.3.20`; commit `f2f801cd4f7f98c829dcc7a5c48a83b4e378e7c5` contains the compatible requirement and must be reviewed and released before clean deployment installation and cluster testing. The initial Celery entry point is `resourceextractor.tasks.task_extract_resources` on the `extract-resources` queue and uses list messages in both directions.

#### DOI extraction and Unicode cleanup

The runnable extraction core ports the regex and cleanup behavior from the temporary Fulltext implementation described in `DOIExtractionHandoff.md`. That behavior is locked with Resource Extractor fixtures before refactoring; Classic differential fixtures remain required before production publication. Tests should cover at least:

- canonical `https://doi.org/...` links;
- legacy `http://dx.doi.org/...` links if the supplied regex supports them;
- mixed-case DOI hosts;
- Unicode dash and punctuation variants addressed by the cleanup code;
- adjacent sentence punctuation, brackets, and XML-derived whitespace;
- multiple and repeated DOI URLs in one field;
- the same DOI appearing in body, DAS, and acknowledgements;
- malformed near-matches that must not be emitted; and
- empty or missing body, DAS, and acknowledgements fields.

Normalization should be intentionally narrow in Phase 1. The exact canonical URL form, case handling for DOI suffixes, percent-decoding behavior, trailing-punctuation rules, and deduplication key must be approved from the Classic Process's existing behavior. The pipeline should not infer resource type in Phase 1.

#### Flat-file filename and row schema

The meeting established the following Phase 1 Classic contract. Remaining operational values, such as service account, permissions, cadence, acknowledgement, and alert routing, must be completed before development deployment.

| Property | Phase 1 decision | Remaining detail |
| --- | --- | --- |
| Location | `/proj/ads/abstracts/config/links/data/Fulltextdatalinks.tab` | Safe development path and production owner/group/mode |
| File relationship | Separate pipeline-owned file; do not append to the legacy Classic-produced file | Cutover command and ownership transfer, if any |
| Row granularity | One row per record-to-normalized-DOI relationship, regardless of how many fields contain the DOI | None |
| Column order | `bibcode<TAB>normalized DOI URL` | Provide a real accepted row fixture from Classic |
| Identifier handling | Do not write `scix_id`; obtain a bibcode mapping before publication, using the article DOI from Master when needed | Authoritative lookup and retry owner for unmapped records |
| Encoding | UTF-8, LF line endings, tab separator, no header | Reject normalized values containing tabs or newlines |
| Ordering | No file sort requirement | None |
| Resource representation | Canonical DOI URL, case-folded for uniqueness while emitted according to Classic normalization | Exact canonicalization behavior is frozen in fixtures |
| Output/readiness | Direct atomic append to the `.tab` file; the extension identifies the file type | Classic polling/consumption cadence and acknowledgement |
| Producer | One designated Resource Extractor writer | Service account, group, mode bits, and ownership |

An illustrative row is:

```text
2026Example...1A<TAB>https://doi.org/10.1234/example
```

The regression suite must include at least one real accepted row from the current Classic process, rejected malformed rows, a repeated DOI across multiple source fields, and a SciX-ID-only input that is mapped to a bibcode or held for retry without writing an incompatible row.

#### Append-only update model

Phase 1 output is append-only for compatibility with the Classic Process. The writer appends only rows whose `(bibcode, case-folded normalized DOI)` key has not already been published. This collapses duplicate mentions within a field and across `body`, `das`, and `acknowledgements`. The Classic process also uniques rows, but the Resource Extractor must not depend on that downstream behavior for retry safety.

One implementation option is to run a deduplication script or function on every update. Before new rows are appended, it would compare their approved published-row keys with previously published rows and with other rows in the same update, then pass only unseen rows to the writer. This could be implemented as part of the writer or as a separate pre-publication step. The design should be evaluated against production file size and update frequency so deduplication does not require an unbounded full-file scan for every update.

Sorting is not required. Corrections and deletions are handled by the existing Classic process outside this DOI-only file contract; Phase 1 does not introduce tombstone or supersession rows. A controlled snapshot/compaction operation may be added later, but is not part of normal Phase 1 publication.

#### File ownership and concurrency

A single designated writer owns the published flat file. Extraction workers may operate concurrently, but they submit formatted results to that writer rather than appending to the destination independently. The writer must:

- serialize append operations and flush complete rows;
- recover safely if interrupted during a write;
- prevent duplicate logical rows during retry or replay;
- record enough context in logs to trace a row to the source record without logging entire fulltext blobs; and
- expose counts for processed records, matches, unique normalized DOIs, no-match records, and failures.

### D. Fulltext pipeline status and remaining integration

Fulltext DAS extraction is essentially complete and should be treated as an available upstream capability. The remaining work is integration verification rather than a new DAS implementation. The target dates below are proposed planning dates as of 2026-10-30; the named role must assign an individual owner before work begins.

| Done | Verification item | Owner | Target date | Sign-off |
| --- | --- | --- | --- | --- |
| [ ] | Confirm the deployed Fulltext and Master versions accept, forward, and persist DAS in `records.fulltext`. | Fulltext lead + Master lead | 2026-11-03 | Name/date: __________ |
| [ ] | Verify compatible `adsmsg`/`adsputils` package versions in the target environments. | Fulltext lead + release/deployment owner | 2026-11-04 | Name/date: __________ |
| [ ] | Complete any still-required IOP Related Object/Named Content extraction, forwarding, and persistence work. **Planning estimate: 3–5 person-days**, after the accepted IOP examples and persistence contract are available. | Fulltext lead + Master lead | 2026-11-10 | Name/date: __________ |
| [ ] | Run the existing Fulltext unit and functional tests as regression coverage. | Fulltext test owner | 2026-11-11 | Name/date: __________ |
| [ ] | Confirm the production container and deployment state before Resource Extractor integration testing. | Fulltext release/deployment owner | 2026-11-12 | Name/date: __________ |

The IOP estimate assumes the existing generic named-content extraction and Fulltext forwarding mechanisms can be extended, rather than replaced. It includes rules/configuration changes, message and Master persistence updates if needed, focused fixtures and tests, review, and functional verification. It excludes delays obtaining representative IOP samples, resolving an unsettled data contract, or scheduling production deployment.

The existing Fulltext implementation already forwards optional DAS on `FulltextUpdate`. The remaining design work is the contract for structured related-object/named-content values, confirmation of their persistence in `records.fulltext`, and the schedule, selection watermark, and batching details for the Master cron submission path.

### E. Phase 1 work breakdown and estimates

The estimates below are planning ranges rather than commitments. They use one person-week = five person-days and distinguish active person-effort from elapsed observation time. “Owner” identifies the accountable team or role; each owner must assign an individual before implementation begins. Workstreams may proceed in parallel after their contract dependencies are settled.

| Workstream | Activities | Accountable owner(s) | Estimate |
| --- | --- | --- | ---: |
| Workflow and contract decisions | EH/TJ/TA working session; settle the Master request, Resource Extractor response, Classic file, state, acceptance, and operating contracts; consolidate decisions in the RFC | Resource Extractor lead, with Fulltext and Master leads | 1 person-day |
| Fulltext DAS extraction | Existing extraction, forwarding, message updates, and focused tests | Fulltext lead | Essentially complete; no new implementation estimate |
| Remaining Fulltext integration | Verify deployed Fulltext-to-Master DAS persistence, compatible `adsmsg`/`adsputils` versions, regression tests, and production container state; complete IOP Related Object/Named Content extraction and persistence if still required | Fulltext lead; Master lead; Operations/release lead | 5–8 person-days total: 2–3 for verification plus 3–5 for IOP work if required |
| Master cron and historical backfill | Implement change selection, authoritative `source_version`, compound watermark, fixed backfill cutoff, deterministic pagination, incremental schedule, overlap handling, publish confirmation, restart behavior, and boundary tests | Master Pipeline lead | 8–12 person-days |
| Resource Extractor core pipeline and contracts | Adapt the pipeline template; implement protobuf request/response handling, Celery tasks, transport-neutral extraction/normalization, `run.py`, package releases, unit tests, review, and functional tests | Resource Extractor lead | 12–15 person-days |
| Phase 1 operational state stores | Implement `models.py`, Alembic migrations, processing and published-row idempotency keys, watermark/status queries needed by the Resource Extractor, retention/backup behavior, and restart tests | Resource Extractor lead; Operations/DBA lead | 5–8 person-days |
| Quarantine, replay, and observability | Implement malformed/failed-record quarantine, replay through the normal request path, `adsputils` logging, metrics, alert hooks, and operator-facing diagnostics | Resource Extractor lead; Operations lead | 5–8 person-days |
| Classic flat-file and backoffice integration | Finalize filename and row schema; implement the single append-only writer, deduplication/update behavior, permissions, Classic consumption, and compatibility fixtures | Classic/backoffice lead; Resource Extractor lead | 5–8 person-days |
| Regression fixture suite and release verification | Build an extensive, versioned unit-test fixture suite for Classic compatibility, extraction edge cases, identifiers, state, replay, and exact flat-file rows; maintain the end-to-end fixture and differential comparison tooling | Resource Extractor lead; Classic/backoffice lead | 5–8 person-days |
| Dev and production deployment | Build containers; deploy to dev; run integration, failure, and recovery tests; prepare runbooks; deploy to production; verify permissions, metrics, alerts, and rollback controls | Operations lead; Resource Extractor lead | 10 person-days |
| Parallel observation, cutover, and rollback validation | Run old and new extraction in parallel, compare `(bibcode, normalized DOI)` row sets, investigate unexplained differences, exercise rollback, and approve disabling the old Classic script | Operations lead; Classic/backoffice lead; Resource Extractor lead | 3–5 person-days active effort across a short observation period of at least two complete consumption cycles and no more than one month unless differences remain |

The Phase 1 planning total is **59–83 person-days across all teams**, including the conditional 3–5 person-days for IOP Related Object/Named Content work. If that IOP work is confirmed unnecessary, the total becomes **54–80 person-days**. These totals are not a delivery-date estimate: parallel work, review availability, deployment windows, and the production observation period determine elapsed schedule.

### F. Verification and acceptance plan

#### Regression test suite

A curated evaluation dataset is explicitly out of scope for Phase 1. Release confidence comes from an extensive, versioned regression suite whose expected outputs are reviewed as code and changed only through pull request. The suite must cover:

- Fulltext-compatible NFKC and Unicode-dash cleanup before matching, the ported DOI regex, canonical DOI URLs, legacy DOI hosts, bare `doi:10...` and `10...` forms, mixed case, adjacent punctuation, XML whitespace, percent encoding, fragments/query strings, and malformed near-matches;
- line-broken and PDF-hyphenated DOI cases, with fixtures documenting whether Classic joins, rejects, or truncates each form;
- extraction from `body`, `das`, and `acknowledgements`, exclusion of the reference list, empty/missing fields, article-DOI and citation-heavy body noise, multiple DOI values, repeats within one field, and the same DOI across multiple fields;
- exactly one resource relationship per record and normalized DOI, with a deterministic first-seen response order and no sorting requirement for the flat file;
- protobuf round trips for bibcode-only, SciX-ID-only, and dual-identifier records; required `source_version`; empty and multi-resource responses; and the absence of source text in responses;
- Master selection boundaries, fixed upper bounds, compound watermarks, pagination, overlap, partial publication, restart, and backfill-to-incremental transition;
- duplicate delivery, changed source versions, identifier mismatch quarantine, bibcode lookup through article DOI, unmapped-record retry, failure recovery, and idempotent replay;
- exact headerless `bibcode<TAB>normalized DOI URL` rows in `Fulltextdatalinks.tab`, UTF-8/LF syntax, rejected tabs/newlines, atomic append, interruption safety, concurrent extraction with one writer, and published-row suppression;
- an end-to-end fixture that sends stored Fulltext JSON through the worker and compares the resulting file byte-for-byte with the approved output; and
- the existing Fulltext DAS regression tests.

Every production defect or approved Classic-compatibility exception must add a fixture before the fix is merged. The suite must run in CI and in the development container.

#### Observability and replay

Application and task logging will use `adsputils` logging facilities so configuration and log formatting follow the other SciX pipelines. Logs must include the primary record identifier, task or run context, processing outcome, match count, and error category, but must not include fulltext bodies or other large source fields.

The pipeline will expose counts for submitted, processed, no-match, appended, duplicate-suppressed, and failed records. Failed records must be discoverable and safely replayable through `run.py` or the normal queue path. Replay uses the same protobuf contract and passes through the same idempotency checks as first-time processing. The Phase 1 state table will hold the durable processing, publication, quarantine, and replay state; its retention, cleanup, and operator-query interfaces must be finalized before production deployment.

#### Production acceptance

- All unit, contract, state, task, writer, regression, and end-to-end tests pass in CI and the development container.
- The production deployment writes to the agreed path with the expected ownership and permissions.
- Classic successfully consumes the generated file.
- Metrics and logs allow operators to identify failed records and replay them safely.
- Old and new outputs are compared as sets of `(bibcode, case-folded normalized DOI)` rows for at least two complete Classic consumption cycles. The comparison reports intersection, Classic-only rows, Resource-Extractor-only rows, and the reason for every expected difference.
- Cutover requires no unexplained row differences and no unresolved write, consumption, replay, or alerting failure. The observation period should be shorter than one month unless unresolved differences require extension.
- The old Classic script is disabled only after sign-off, with documented rollback steps.

### G. Phase 2 data model considerations

The Phase 2 schema should distinguish an occurrence from a normalized resource. A single article can mention one resource multiple times and in multiple fields, while many articles can mention the same resource. A starting conceptual model is:

- **Source record:** SciX/bibcode identity and source-version metadata.
- **Extraction run:** extractor and ruleset versions, start/end time, status, and error details.
- **Extraction method:** regex, NER, or publisher-structured origin, allowing mentions without a URL to share the store.
- **Mention occurrence:** source field, raw value, normalized value, and optional location/context.
- **Resource:** canonical identifier/URL, resource type, authority, and metadata status.
- **Resolution attempt:** mention/resource mapping, resolver version, outcome, confidence/status, and timestamp.

The actual SQL schema, uniqueness constraints, retention rules, and migrations should be proposed in the Phase 2 design. Raw occurrences should be retained so changes to normalization or resolution do not require re-extracting fulltext when avoidable.

### H. Phase 3 resolution and ingestion considerations

Resolution should be asynchronous and repeatable. Extraction success must not depend on Crossref, a registry, or ingestion service being available. Resolution attempts should have bounded retries and explicit terminal states such as resolved, unresolved, ambiguous, rejected-by-policy, and pending-ingestion.

The mentions/credits graph should be derived from stored resolution state rather than being the only stored result. This supports re-resolution and auditability. Automated ingestion must be idempotent and should not create duplicate records when multiple mentions identify the same external resource.

### I. Risks and mitigations

| Risk | Impact | Mitigation |
| --- | --- | --- |
| Regex or cleanup behavior differs from the Classic script | Output regression or Classic incompatibility | Capture existing behavior in versioned fixtures and compare exact old/new rows before cutover |
| Remaining Phase 1 contract details are unresolved | Rework across Master, messaging, Resource Extractor, and Classic | Approve the cron, protobuf, and Classic file details identified in the decision matrix before implementation |
| Duplicate or concurrent deliveries corrupt the flat file | Duplicate, missing, or partial Classic input | Serialize appends through one writer and use a durable uniqueness key for idempotent submission, retry, and replay |
| Large fulltext messages stress RabbitMQ | Throughput or broker-memory issues | Measure representative payload sizes in dev; consider durable references to stored content only if measurements require it |
| Phase 1 logic is tightly coupled to Celery or cron | Kafka migration requires a costly rewrite and risks behavior changes | Keep transport adapters thin; test extraction and response construction independently of the delivery system |
| The Classic file contract is approved late or changes during implementation | The writer, compatibility fixtures, backoffice integration, and deployment tests are blocked or require rework | Assign one Classic/backoffice decision owner; timebox approval of the filename, row schema, identifiers, encoding, uniqueness, correction/deletion behavior, and accepted/rejected examples; version and freeze the contract before writer implementation |
| Fulltext parsing moves to Honeycomb and changes the Resource Extractor input | Field names, structure, provenance, or update semantics may diverge from `records.fulltext`, invalidating the request adapter, fixtures, and backfill assumptions | Keep the extractor core behind a versioned input adapter; define Master’s stored fulltext JSON as the stable boundary unless explicitly changed; add old/new contract fixtures and schema-version tests; coordinate Honeycomb cutover with Fulltext, Master, and Resource Extractor owners |
| Article DOI links and citation DOI noise in `body` are mistaken for resource mentions | False positives can create incorrect data/software links | Add citation-heavy and current-article-DOI regression fixtures; match the approved Classic behavior; exclude the current article DOI and reference/citation contexts when reliable structured evidence is available; retain rejected-candidate metrics for tuning |
| One developer is responsible for implementation across all three phases | Delivery becomes sequential and fragile, knowledge is concentrated in one person, reviews and incident response may stall, and later phases can disrupt Phase 1 operations | Gate the phases instead of overlapping them; cross-train a second maintainer before production; require design and code review by Master, Operations, and domain owners; maintain runbooks, fixtures, and replay procedures; reserve explicit maintenance capacity before starting Phases 2 and 3 |
| External metadata services are slow or unavailable | Phase 2/3 backlog and retries | Decouple extraction from enrichment; cache results and use bounded asynchronous retries |
| Resource policy changes | Previously resolved graph becomes stale | Version extraction/resolution rules and retain history for re-resolution |
| Automated ingestion creates duplicates | Corpus quality degradation | Require stable identifiers, idempotency keys, duplicate checks, and policy-based review |

### J. Rollout sequence

1. Resolve the true implementation blockers: the Classic file contract, `source_version` derivation, the Phase 1 definition of a resource, and the operational state-store model.
2. Confirm the existing Fulltext DAS implementation, Master persistence, deployed package versions, and any remaining structured-link work.
3. Implement the minimum Resource Extractor package, tasks, extractor, writer, and tests.
4. Run locally in eager mode against fixtures.
5. Deploy to development, run the full regression and end-to-end suites, and verify that Classic consumes the generated file.
6. Correct acceptance issues without expanding Phase 1 scope.
7. Deploy to production in parallel with the Classic script for the agreed observation period.
8. After at least two complete consumption cycles with no unexplained row-set differences, obtain Classic/backoffice and operations sign-off, switch Classic to the new file, and disable the superseded script with rollback available.
9. Begin separate detailed design reviews for the Phase 2 store and Phase 3 resolver/ingestion workflow.

#### Classic cutover and rollback

The Resource Extractor and existing Classic script will run in parallel for a short observation period: at least two complete Classic consumption cycles and no longer than one month unless unexplained differences remain. The comparison operates on `(bibcode, case-folded normalized DOI)` row sets and reports intersection, Classic-only rows, Resource-Extractor-only rows, and classified expected differences. Cutover occurs only after all differences are explained and Classic/backoffice and operations sign off.

Rollback keeps the prior Classic script and its configuration available for the observation period. If an unexplained row-set difference, file-consumption failure, data-loss risk, or unrecoverable replay failure occurs, the operations lead or on-call operator may stop Resource Extractor publication, restore the Classic-produced input, and replay the affected interval after correction.

### K. Decisions required to move from draft to implementation

The matrix is the authoritative registry of known design decisions and unresolved choices. Any new unresolved choice discovered during review should be added here rather than left only in prose. Preliminary directions may change during review, but implementation should use them as the current baseline. Phase 1 can move to implementation review when the rows required “Before implementation” have approved outcomes. Later-phase decisions may remain deferred without blocking Phase 1.

| Phase | Decision | Options considered | Preliminary decision or direction | Decision owner(s) | Required by | Status |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | Fields to extract | `body` + `das` only; include `acknowledgements`; include other structured fields | Extract from `body`, `das`, and `acknowledgements`; the reference list is excluded | Resource Extractor and Fulltext owners | Before implementation | Decision from meeting |
| 1 | Article-DOI filtering in `body` | Emit every DOI match; exclude only the current article DOI; suppress reference/citation contexts | Match approved Classic behavior and lock citation-heavy/current-article cases in regression fixtures; add filtering only where reliable structured evidence exists | Classic/backoffice and Resource Extractor owners | Before regression-suite approval | Preliminary; exact fixtures and available structured evidence open |
| 1 | Publisher structured-link representation | Include in Phase 1; fold into text fields; defer to a later extension | Defer publisher related-object/named-content values as a later extension; `body`, `das`, and `acknowledgements` are the Phase 1 inputs | Fulltext, Master, and Resource Extractor owners | Before later extension | Decision from meeting |
| 1 | Honeycomb migration input boundary | Keep `records.fulltext` JSON stable; introduce a versioned Honeycomb payload; support both through adapters during migration | Prefer `records.fulltext` plus identifiers and `source_version` as the stable contract; require a versioned adapter and dual contract fixtures if Honeycomb changes that representation | Fulltext/Honeycomb, Master, and Resource Extractor owners | Before Fulltext/Honeycomb integration or Resource Extractor contract freeze, whichever comes first | Open: Honeycomb target payload and migration timing |
| 1 | Fulltext integration closure | Treat current work as complete; perform verification only; implement remaining package/deployment/structured-link gaps | Audit the deployed Fulltext-to-Master path and estimate only the verified remaining gaps | Fulltext, Master, and operations owners | Before implementation | Open: remaining scope and effort |
| 1 | Submission of new and changed records | Event-triggered task; change capture; scheduled scan | Use a Master Pipeline cron job with resumable change tracking; also accept stored Fulltext JSON submission through `run.py` | Master and Resource Extractor owners | Before implementation | Manual JSON submission implemented; cron details open |
| 1 | Cron change marker and watermark | Record updated timestamp; fulltext-specific timestamp/revision; monotonically increasing sequence | Prefer an authoritative fulltext revision/change marker and persist a compound watermark of change marker plus primary identifier | Master and Resource Extractor owners | Before implementation | Open: confirm available Master fields and watermark store |
| 1 | Cron and backfill operating parameters | Hourly/daily schedule; various page and overlap sizes; single scan or fixed-bound backfill | Start with daily incremental runs, deterministic paging, fixed run bounds, a one-time fixed-cutoff backfill, and a small overlap window | Master and operations owners | Before dev deployment | Open: cutoff, cadence, page size, and overlap values |
| 1 | `source_version` derivation | Master revision; modification timestamp; canonical content digest | Use an authoritative Master value when suitable; otherwise use the documented SHA-256 canonical content digest | Master, data model, and Resource Extractor owners | Before protobuf approval | Open: authoritative source and canonicalization rules |
| 1 | Idempotency state store | Scan/index flat file each update; sidecar SQLite/index; service database state table | Use a PostgreSQL-backed Phase 1 state table defined in `resourceextractor/models.py` and managed by Alembic for processing keys, published-row keys, quarantine state, and replay state | Resource Extractor and operations owners | Before writer implementation | Preliminary decision; schema, retention, cleanup, and backup policy open |
| 1 | CLI interface | Separate text/file modes; JSON-only; stdin; exact option names | Initially accept stored Fulltext JSON through `--input-file`, require `--scix-id` or `--bibcode`, and allow an optional `--source-version`; generate a canonical JSON SHA-256 when it is omitted | Resource Extractor owner | Before implementation | Implemented for manual test submission; replay deferred |
| 1 | Record identifier precedence | Prefer `bibcode`; prefer `scix_id`; treat identifiers as equal aliases | Accept and retain either or both; use `scix_id` as primary and `bibcode` for backward compatibility; quarantine mismatched pairs | Master/data model owners | Before implementation | Preliminary decision |
| 1 | Identifier mismatch quarantine | Reject and log only; dead-letter queue; persistent quarantine file/table | Do not publish output; record quarantine status and diagnostic metadata in the Phase 1 state table without storing fulltext in logs | Master, Resource Extractor, and operations owners | Before dev deployment | Preliminary decision; retention and operational owner open |
| 1 | Queue and protobuf naming | Raw JSON; dedicated protobufs; reuse `FulltextUpdate`; possible queue/task names | Use `ResourceExtractorRequestList`/`ResourceExtractorResponseList` on `resourceextractor.tasks.task_extract_resources` and the `extract-resources` queue | Resource Extractor and `adsmsg` owners | Before implementation | Implemented and serializer-tested with `adsmsg==1.3.21`; compatible `adsputils` release pending |
| 1 | Empty or malformed request behavior | No-op; validation error; dead-letter | Reject missing identity/version data before processing a batch; return an empty resource list for valid records with empty text | Resource Extractor and operations owners | Before implementation | Implemented for extraction; dead-letter policy deferred |
| 1 | Task topology | One combined task; extraction task plus single writer task | Use a concurrent extraction stage followed by one serialized writer stage | Resource Extractor owner | Before implementation | Preliminary decision |
| 1 | Future Kafka portability | Couple logic to Celery now; build Kafka now; separate transport adapters from core logic | Keep core extraction, normalization, deduplication, and response construction transport-neutral; defer Kafka infrastructure until migration planning | Resource Extractor and architecture owners | Before implementation | Preliminary decision |
| 1 | DOI regex and Unicode cleanup | Port the temporary Fulltext behavior; copy current Classic behavior; use a third-party parser | Bootstrap the runnable core from the tested Fulltext implementation, capture it in Resource Extractor fixtures, and require Classic differential equivalence before production publication | Classic Process and Resource Extractor owners | Before implementation | Decision; runnable core implemented, production parity pending |
| 1 | Response resource-list semantics | Preserve occurrences; return unique resources; source order versus sorted order | Return unique normalized resources in deterministic first-seen order; no `body`/`das`/`acknowledgements` in the response; flat-file sorting is not required | Resource Extractor and `adsmsg` owners | Before implementation | Decision from meeting |
| 1 | Classic filename and environment paths | One shared name; environment-specific names/paths | Publish a separate pipeline-owned `/proj/ads/abstracts/config/links/data/Fulltextdatalinks.tab`; use a safe development path before production | Classic/backoffice and operations owners | Before writer integration | Decision; development path and permissions open |
| 1 | Classic row granularity and columns | Row per record; row per unique resource; row per occurrence; two or three identifier/resource columns | Write exactly one headerless `bibcode<TAB>normalized DOI URL` row per record/DOI relationship; never write `scix_id` | Classic/backoffice and Resource Extractor owners | Before writer implementation | Decision from meeting; real accepted fixture required |
| 1 | SciX-ID-only Classic handling | Write SciX ID; resolve to bibcode; hold/quarantine until mapping exists | Use the article DOI or another authoritative Master lookup to obtain a bibcode before publication; hold unmapped records for retry and do not write an incompatible row | Master/data model and Classic/backoffice owners | Before writer integration | Preliminary; lookup and retry owner open |
| 1 | Classic encoding and syntax | UTF-8 or legacy encoding; header/no header; escaping or rejection | Use UTF-8, LF, tabs, and no header; reject tabs/newlines after normalization; append directly to the `.tab` file | Classic/backoffice owner | Before writer implementation | Decision from meeting |
| 1 | Flat-file update model | Full snapshot; append-only stream; partitioned files | Use direct atomic append to the separate `.tab` file; suppress duplicate `(bibcode, case-folded normalized DOI)` keys in Resource Extractor state; do not sort | Classic/backoffice and Resource Extractor owners | Before writer implementation | Decision from meeting |
| 1 | Correction and deletion semantics | Tombstone rows; versioned supersession; periodic compacted replacement; external Classic correction | Use the existing Classic correction process outside the DOI-only file; Phase 1 emits no tombstones or supersession rows | Classic/backoffice owner | Before production | Decision from meeting; external procedure reference required |
| 1 | File ownership and concurrency | Single writer; distributed lock; merge per-worker fragments | Use a single designated writer; extraction workers must not append independently to the published file | Resource Extractor and operations owners | Before dev deployment | Preliminary decision |
| 1 | Classic consumer operations | Scheduled polling; triggered command; handoff acknowledgement; service accounts and permissions | Document consumer command/cadence, ownership/mode bits, acknowledgement, and alert path as part of the file contract | Classic Process and operations | Before dev deployment | Open |
| 1 | Regression fixture-suite coverage | Curated corpus; ad hoc examples; versioned unit and integration fixtures | A curated dataset is out of scope; use the exhaustive fixture categories in Section F and add every production regression before merging its fix | Resource Extractor and Classic/backoffice owners | Before dev deployment | Decision; exact Classic reference rows remain to be supplied |
| 1 | Regression release gates | Precision/recall thresholds; Classic parity; deterministic unit/integration expectations | Require all automated tests to pass, exact file fixtures to match, and no unexplained row-set differences during parallel observation | Resource Extractor, Classic/backoffice, and operations owners | Before production cutover | Decision; CI evidence and operational thresholds required |
| 1 | Regression failure review | Curator adjudication; developer-only update; code-review approval | Expected-output changes require a pull request with Classic/backoffice review when compatibility behavior changes | Resource Extractor and Classic/backoffice owners | Before regression fixture changes | Decision |
| 1 | Replay and observability | Manual log-based replay; persisted failure list; queue dead-letter workflow | Use `adsputils` logging, per-record outcomes and metrics, Phase 1 state-table failure/replay status, and idempotent replay without logging fulltext content | Resource Extractor and operations owners | Before production deployment | Preliminary; retention, queries, alerting, and operator workflow open |
| 1 | Classic cutover and rollback | Immediate replacement; parallel observation; Classic remains primary indefinitely | Compare `(bibcode, case-folded normalized DOI)` row sets for at least two full consumption cycles and no more than one month unless differences remain; cut over after all differences are explained and Classic/backoffice and operations sign off | Classic/backoffice and operations owners | Before production cutover | Decision; exact consumption cadence and alert path open |
| Future | Kafka event topology and operations | Topic-per-stage or shared topics; partition keys; consumer groups; protobuf/schema registry; ordering and replay policies | Reuse the transport-neutral core and design Kafka topology when migration is scheduled | Architecture, Resource Extractor, and operations owners | Before Kafka implementation | Deferred |
| 2 | Resource storage model | Occurrence/resource/run tables; denormalized document store; retention and migration choices | Preserve raw occurrences, normalized resources, extraction runs, and resolution history separately in a versioned relational schema | Resource Extractor and data model owners | Before Phase 2 | Deferred |
| 2 | Resource filtering and classification | Maintained domain list; Crossref lookup; multiple registries | Combine the maintained resource list with cached external metadata lookups; define authority precedence in the Phase 2 RFC | Product/data policy and Resource Extractor owners | Before Phase 2 | Deferred |
| 3 | Resolution and graph publication contract | Resolve synchronously or asynchronously; overwrite or retain history; graph snapshots or events | Use asynchronous, repeatable resolution with retained attempts and derive the mentions/credits graph from stored state | Resolver, graph, and Resource Extractor owners | Before Phase 3 | Deferred |
| 3 | Automated ingestion policy | Fully automatic; curator approval; allowlist by resource type/source | Begin with policy allowlists and human review for ambiguous or duplicate candidates; expand automation after operational evidence | Product/data policy, ingestion, and curators | Before Phase 3 | Deferred |

### L. Milestone sign-off checklist

A milestone should be checked only when its exit criterion is satisfied. The person accepting the work should add their name or initials and the sign-off date; the evidence field should link to the relevant pull request, test report, deployment record, or approval note.

| Phase | Milestone | Exit criterion | Complete | Signed off by | Date / evidence |
| --- | --- | --- | --- | --- | --- |
| 1 | RFC approved for implementation | Phase 1 preliminary decisions and remaining contract details are reviewed and approved | [ ] | __________ | __________ |
| 1 | Fulltext and Master input verified | A representative record's `body`, `das`, and `acknowledgements` are present in `records.fulltext` with usable identifiers | [ ] | __________ | __________ |
| 1 | Cron/backfill contract approved | Change marker, watermark store, source-version derivation, cutoff, cadence, batch size, overlap, and restart rules are approved | [ ] | __________ | __________ |
| 1 | Classic file contract approved | Filename, paths, rows, identifiers, encoding, uniqueness, permissions, consumption, correction, and deletion behavior are approved with examples | [ ] | __________ | __________ |
| 1 | Regression contract approved | Fixture categories, Classic reference rows, exact file output, CI requirements, and fixture-change review rules are approved | [ ] | __________ | __________ |
| 1 | Protobuf contracts published | The four `ResourceExtractor` request/response and list messages, including `source_version`, are released with ADS `Msg` wrappers in compatible `adsmsg`/`adsputils` versions and pass round-trip tests | [ ] | `adsmsg` complete; `adsputils` release pending | `adsmsg==1.3.21`; commit `f2f801c` |
| 1 | Transport boundary verified | Core extraction and response tests run without Celery or CLI dependencies, and transport adapters call the shared application interface | [x] | Resource Extractor | 2026-12-15; real-wrapper and Kombu round-trip tests |
| 1 | Master cron submission complete | The cron job submits new and changed records, persists its watermark, resumes after interruption, and avoids missed records | [ ] | __________ | __________ |
| 1 | `run.py` submission complete | The initial CLI submits stored Fulltext JSON using a SciX ID, bibcode, or both, with an explicit or canonical-digest source version | [x] | Resource Extractor | 2026-12-10 |
| 1 | DOI extraction and cleanup complete | Classic regex and Unicode cleanup behavior is captured in fixtures; unit tests pass for all three source fields | [ ] | __________ | __________ |
| 1 | Source-version and idempotency state complete | `models.py` and Alembic migrations create the Phase 1 state table; stable source versions distinguish duplicate delivery from changed content; processing/published-row keys and quarantine/replay status survive restart | [ ] | __________ | __________ |
| 1 | Append-only writer complete | The single writer produces the approved Classic rows and suppresses duplicates during retry, cron overlap, and replay | [ ] | __________ | __________ |
| 1 | Logging and replay complete | `adsputils` logging, required counters, failed-record discovery, and idempotent replay are demonstrated without logging fulltext | [ ] | __________ | __________ |
| 1 | Local and CI verification complete | Unit, contract, task, writer, regression, and functional tests pass in the supported environment | [ ] | __________ | __________ |
| 1 | Development deployment accepted | End-to-end processing succeeds in development and generated output is consumable by the Classic Process | [ ] | __________ | __________ |
| 1 | Regression suite accepted | All unit, contract, state, task, writer, regression, and end-to-end tests pass in CI and the development container | [ ] | __________ | __________ |
| 1 | Production deployment complete | Production workers, cron submission, append-only output, monitoring, and replay are verified | [ ] | __________ | __________ |
| 1 | Parallel observation complete | Resource Extractor and Classic outputs meet the agreed correctness and operational thresholds for the observation period | [ ] | __________ | __________ |
| 1 | Classic cutover complete | The Classic Process consumes Resource Extractor output, rollback is verified, and the superseded extraction script is disabled | [ ] | __________ | __________ |
| 2 | Phase 2 design approved | Database schema, URL scope, resource taxonomy, metadata authorities, migrations, and retention policy are approved | [ ] | __________ | __________ |
| 2 | Phase 2 production deployment complete | Extracted occurrences and normalized resources are stored with provenance and can be queried and reprocessed | [ ] | __________ | __________ |
| 3 | Phase 3 design approved | Resolution history, confidence/status, re-resolution, graph generation, and automated-ingestion policy are approved | [ ] | __________ | __________ |
| 3 | Phase 3 production deployment complete | Mentions resolve against the corpus, the mentions/credits graph is generated, and policy-approved missing records enter the ingestion workflow | [ ] | __________ | __________ |
