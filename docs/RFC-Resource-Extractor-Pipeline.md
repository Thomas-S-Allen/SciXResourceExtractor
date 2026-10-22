# RFC — Resource Extractor Pipeline

| Field | Value |
| --- | --- |
| Status | First draft |
| Authors | TSA, author 2 |
| Core reviewers | person 1, person 2 |
| Last updated | 2026-10-20 |

## Top-level summary

### Goal / Problem / Opportunity

Scientific full text contains links and DOI mentions for data, software, and other research resources. These mentions are not cited consistently across disciplines and are therefore not captured reliably by citation-only workflows. Extracting them will make resources more discoverable and will support mentions and credits for data and software products. This capability was specifically requested by the Earth Science community.

The immediate opportunity is to replace the remaining Classic link-extraction script with a maintained pipeline. The longer-term opportunity is to create a durable resource-mention graph that can be re-resolved as the SciX corpus and resource registries evolve.

### Proposed solution

Create a Resource Extractor augment pipeline using the same operational layout as the Fulltext, Reference, and Classifier pipelines: a Python package with an `ADSCelery` application, explicit Celery tasks and queues, protobuf message contracts in `adsmsg`, configuration through `adsputils`, a `run.py` command-line entry point, unit and functional tests, and containerized deployment.

The pipeline is expected to migrate eventually to a Kafka event-based architecture. Phase 1 will not implement Kafka, but transport, scheduling, extraction, normalization, and output logic must be separated so the Celery/cron input can later be replaced by a Kafka consumer without rewriting the extraction domain logic.

The work will be delivered in three phases. All three phases are represented in the Priorities spreadsheet; that spreadsheet remains the source for scheduling and priority.

#### Phase 1 — Extract DOI URLs and produce the Classic flat file

The Fulltext pipeline's DAS extraction work is essentially complete. When Fulltext ingests a record, it extracts the full-text body, DAS, and acknowledgements and forwards them to Master. Master persists that payload as JSON in the `fulltext` field of its `records` table. A Master Pipeline cron job will submit new and changed records through a Resource Extractor-specific protobuf; `run.py` will provide a manual text/file submission path. The Resource Extractor will:

1. Receive the stored fulltext JSON, identified by `bibcode`, `scix_id`, or both.
2. Search the full-text body, DAS, and acknowledgements with the DOI regular expression from the Classic Process.
3. Apply the Unicode-to-ASCII cleanup from the Classic Process and normalize matches to the agreed DOI URL form.
4. Remove duplicate matches according to the agreed output semantics.
5. Append the agreed rows to a tab-delimited flat file under `/proj/ads/abstracts/config/links/data/FILENAME.tab` for the Classic backoffice process to consume.

The Classic Process will provide the production regular expression, cleanup implementation, final filename, flat-file schema, and Classic backoffice integration. The Resource Extractor team owns the pipeline, tests, deployment, and production file generation.

Phase 1 is complete when:

- the existing Fulltext DAS output is verified end to end through persistence in `records.fulltext`, along with any required related-object/named-content data;
- the Resource Extractor is deployed to production and consumes the production message contract;
- an idempotent, append-only flat file is created at the agreed path and can be consumed by Classic;
- representative output has been reviewed and accepted by curators; and
- the superseded Classic extraction script can be turned off with an agreed rollback procedure.

#### Phase 2 — Store extracted resources in a database

Replace the flat file as the system of record with a Resource Extractor database while retaining any flat-file export still needed by Classic. Expand extraction to all in-scope URLs in the full-text body, DAS, and acknowledgements. Store each mention with its source record, source field, raw value, normalized value, extraction version, timestamps, and processing status.

Phase 2 also introduces filtering and resource classification. Known resource domains can be matched against the maintained resource list. For unknown DOI targets, the pipeline may query Crossref or another agreed authority for resource type. Exact filtering policy, authority order, caching, retry behavior, and treatment of non-DOI URLs require a separate design decision before implementation.

#### Phase 3 — Resolve mentions and build the mentions/credits graph

Resolve normalized resource mentions against records in the SciX corpus. Following the Reference Pipeline model, retain the extracted mention separately from resolution attempts so that mentions can be re-resolved when the corpus, resolver, or policy changes. The store must represent the source record, mentioned resource, resolution history, result, confidence or status, and the version of the resolver used.

The resolved relationships will generate the data/software mentions and credits graph. When policy requires a resource record that is not yet present, the workflow should trigger automated ingestion in a way comparable to the citation-capture pipeline. Automated ingestion, deduplication, review, and failure handling must be specified before Phase 3 implementation.

### Alternatives

1. **Keep the Classic script.** This has the lowest initial cost but does not provide the standard pipeline lifecycle, testability, observability, or path to a re-resolvable mention store. It also leaves the existing script in service.
2. **Perform all extraction inside Fulltext.** This avoids another service, but couples fulltext parsing to resource policy and resolution. Changes to resource extraction would require Fulltext changes and reprocessing, and Phase 2/3 responsibilities would make Fulltext substantially broader.
3. **Implement the database and resolver immediately.** This could avoid an interim format, but delays the near-term curator and Classic deliverable and combines several unsettled contracts. The phased approach provides a smaller production checkpoint.
4. **Use an external text-mining service as the system of record.** This may improve entity recognition later, but does not remove the need for SciX-owned provenance, reprocessing, operational integration, and resolution state.

### Open questions

- What schedule, change marker, and persistent watermark will the Master Pipeline cron job use to select new and changed records?
- What are the final protobuf package name, field numbers, queue name, and Celery task name?
- What are the exact Classic filename, tab-delimited columns, escaping rules, and per-row uniqueness key?
- How should an append-only correction or deletion supersede an earlier row without breaking the Classic consumer?
- What numeric thresholds will be adopted after the curator evaluation set and Classic baseline have been measured?
- How long is the parallel cutover period, and which conditions trigger rollback?
- What are the Phase 2 resource taxonomy, useful-URL policy, and authoritative metadata services?
- What data/software policy triggers automated ingestion in Phase 3, and where does human review occur?

## Appendix: All the Details

### A. Scope and assumptions

This draft makes the following assumptions explicit:

- Phase 1 is an augment pipeline, not a replacement for Fulltext parsing or Master storage.
- Fulltext remains responsible for identifying structured article sections such as DAS and for handling publisher-specific XML, including IOP related-object/named-content structures.
- Fulltext DAS extraction and forwarding are essentially complete and are treated as an existing upstream capability, not a new Resource Extractor development workstream.
- The Resource Extractor consumes the JSON stored in Master's `records.fulltext` field; it does not reopen publisher source files in the normal production path.
- An input may contain a `bibcode`, a `scix_id`, or both. At least one identifier is required.
- The Phase 1 extraction scope is the full-text body, DAS, and acknowledgements. The technical JSON key remains `acknowledgements`, matching `FulltextUpdate`.
- `scix_id` is the primary corpus identifier when present. `bibcode` remains supported for backward compatibility.
- New and changed records are submitted by a Master Pipeline cron job. `run.py` also supports manual submission of a text blob or file.
- Resource Extractor requests and responses use dedicated protobuf contracts rather than reusing `FulltextUpdate`.
- Phase 1 output is append-only for compatibility with the Classic Process and has one designated writer.
- Kafka is a future transport target, not part of Phase 1. Core extraction and normalization logic must remain independent of Celery, cron, CLI, and Kafka APIs.
- Phase 1 extracts DOI URLs only. Extraction of arbitrary URLs and resource classification belong to Phase 2.
- The flat file is a compatibility artifact for Classic. It is not intended to become the long-term source of truth.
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

The Reference Pipeline provides the relevant Phase 3 precedent: it stores source material, processing history, and resolved results separately, and supports later reprocessing. The Classifier Pipeline provides examples of Master-to-augment-to-Master protobuf messaging and staged Celery tasks. The Resource Extractor should follow those repository conventions without copying database or task complexity that Phase 1 does not need.

### C. Proposed Phase 1 architecture

```mermaid
flowchart LR
    S[Publisher source] --> F[Fulltext Pipeline]
    F --> M[(Master database<br/>records.fulltext JSON)]
    M --> CRON[Master Pipeline cron job]
    CRON -->|ResourceExtractionRequest| Q[Resource Extractor input queue]
    CLI[run.py<br/>text blob or file] -->|ResourceExtractionRequest| Q
    Q --> E[Extract DOI candidates]
    E --> N[Unicode cleanup and DOI normalization]
    N --> D[Deduplicate and format]
    D -->|ResourceExtractionResponse| W[Single append-only flat-file writer]
    W --> CLASSIC[Classic backoffice]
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
├── Dockerfile
├── resourceextractor/
│   ├── __init__.py
│   ├── app.py
│   ├── extraction.py
│   ├── tasks.py
│   └── writer.py
├── tests/
│   ├── test_extraction.py
│   ├── test_tasks.py
│   ├── test_writer.py
│   └── stubdata/
└── docs/
```

`models.py`, Alembic, and PostgreSQL should be added in Phase 2, when persistence requirements are defined. Phase 1 should not introduce an unused database.

#### Proposed task boundaries

- `task_extract_resources`: validate/deserialize a request, extract and normalize DOI URLs, and produce a `ResourceExtractionResponse`.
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

Each field is optional because not every source provides every section. The extractor applies the same DOI matching and normalization behavior to each field while retaining the source-field name in its internal result. The existing British-spelling key `acknowledgements` is used in JSON and protobuf to remain compatible with `FulltextUpdate`.

#### Submission paths

The primary production submission path is a cron job owned by the Master Pipeline. On each run, it selects `records` rows whose `fulltext` JSON is new or changed, adds identifiers from the containing row when necessary, constructs a `ResourceExtractionRequest`, and submits it to the Resource Extractor queue. The cron job must maintain a durable watermark or equivalent checkpoint so it can resume safely and recover records missed during an outage. The exact change marker, schedule, batch size, and overlap strategy remain to be defined.

The Resource Extractor's `run.py` CLI provides a second submission path for testing, diagnostics, targeted replay, and backfill. It must accept:

- a text value supplied directly on the command line; or
- a path to a text or JSON file.

CLI submissions must identify the input as `body`, `das`, or `acknowledgements` and provide a `scix_id`, a `bibcode`, or both. Both CLI forms are normalized into the same `ResourceExtractionRequest` used by the Master cron path before entering the worker flow. Exact command-line option names will be defined during implementation.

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

The preliminary request schema is:

```protobuf
message ResourceExtractionRequest {
  string scix_id = 1;
  string bibcode = 2;
  string body = 3;
  string das = 4;
  string acknowledgements = 5;
}
```

##### Return contract

The preliminary return schema is:

```protobuf
message ResourceExtractionResponse {
  string scix_id = 1;
  string bibcode = 2;
  repeated string resources = 3;
}
```

The response preserves the available record identifiers but does not repeat `body`, `das`, or `acknowledgements`. For Phase 1, `resources` is a list of the extracted, normalized resource values. A response with no matches has an empty `resources` list.

The final protobuf package name and field numbering must be coordinated with the `adsmsg` maintainers. Validation outside protobuf enforces that at least one identifier is populated in both messages. Request producers may omit any text field that is unavailable, but a request with no non-empty text fields is a no-op or validation failure and must not create output.

The definition belongs in `adsmsg`. Compatible `adsmsg` and `adsputils` releases must be published to PyPI and pinned or constrained in the Master and Resource Extractor deployments before cluster testing. The final Celery queue and task names remain to be selected.

#### DOI extraction and Unicode cleanup

The implementation should treat the regex and cleanup code from the Classic Process as external requirements and lock their behavior with fixtures before refactoring them. Tests should cover at least:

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

The filename and exact row schema will match the Classic consumer contract. They remain to be documented by the Classic Process, including column order, escaping, whether rows represent a record, unique DOI, or occurrence, and the uniqueness key used for retries. The file will be written under `/proj/ads/abstracts/config/links/data/FILENAME.tab` until the final filename is confirmed.

#### Append-only update model

Phase 1 output is append-only for compatibility with the Classic Process. The writer appends only rows whose uniqueness keys have not already been published. The implementation must define how it durably recognizes an already-published key so Celery retries, cron overlap, and manual replay do not create duplicate logical records.

One implementation option is to run a deduplication script or function on every update. Before new rows are appended, it would compare their approved uniqueness keys with previously published rows and with other rows in the same update, then pass only unseen rows to the writer. This could be implemented as part of the writer or as a separate pre-publication step. The design should be evaluated against production file size and update frequency so deduplication does not require an unbounded full-file scan for every update.

Because append-only output cannot replace an earlier row in place, the final Classic contract must define how corrections and deletions supersede prior rows. Compaction or snapshot generation may be added later as a separate operation, but is not the Phase 1 publication model.

#### File ownership and concurrency

A single designated writer owns the published flat file. Extraction workers may operate concurrently, but they submit formatted results to that writer rather than appending to the destination independently. The writer must:

- serialize append operations and flush complete rows;
- recover safely if interrupted during a write;
- prevent duplicate logical rows during retry or replay;
- record enough context in logs to trace a row to the source record without logging entire fulltext blobs; and
- expose counts for processed records, matches, unique normalized DOIs, no-match records, and failures.

### D. Fulltext pipeline status and remaining integration

Fulltext DAS extraction is essentially complete and should be treated as an available upstream capability. The remaining work is integration verification rather than a new DAS implementation. It includes:

- confirming the deployed Fulltext and Master versions accept, forward, and persist DAS in `records.fulltext`;
- verifying compatible `adsmsg`/`adsputils` package versions in the target environments;
- completing any still-required IOP Related Object/Named Content extraction and persistence work;
- running the existing Fulltext unit and functional tests as regression coverage; and
- confirming the production container and deployment state before Resource Extractor integration testing.

The existing Fulltext implementation already forwards optional DAS on `FulltextUpdate`. The remaining design work is the contract for structured related-object/named-content values, confirmation of their persistence in `records.fulltext`, and the schedule, selection watermark, and batching details for the Master cron submission path.

### E. Phase 1 work breakdown and estimates

The supplied estimates are planning inputs rather than commitments.

| Workstream | Activities | Estimate |
| --- | --- | ---: |
| Workflow design | EH/TJ/TA working session; settle contracts and consolidate notes into a unified workflow document | 1 person-day |
| Fulltext DAS extraction | Extraction, forwarding, message updates, and focused tests | Essentially complete; no new implementation estimate |
| Fulltext integration verification | Confirm Master persistence, compatible package versions, deployment state, and any remaining Related Object/Named Content work | Remaining effort TBD |
| Resource Extractor development | Adapt pipeline template; implement tasks and `run.py`; define protobuf and flat-file output; publish dependencies; unit tests; review; functional tests | 1.5 person-months |
| Resource Extractor deployment | Build dev container; deploy/test in dev; evaluate acceptance criteria and collect feedback; build/deploy/test prod | 2 person-weeks |

### F. Verification and acceptance plan

#### Automated verification

- Unit tests reproduce the DOI regex and Unicode cleanup behavior from the Classic Process.
- Contract tests construct, serialize, and deserialize both dedicated protobufs for bibcode-only, SciX-ID-only, and dual-identifier records; response tests also cover empty and multi-resource lists.
- Task tests cover eager/synchronous execution, retry behavior, empty fields, malformed messages, and duplicate delivery.
- Writer tests prove correct tab formatting, serialized append behavior, interruption safety, and idempotent reprocessing.
- A functional test sends representative Fulltext payloads through the worker and compares the generated file with an approved fixture.
- Existing Fulltext DAS tests continue to pass during integration verification.

#### Observability and replay

Application and task logging will use `adsputils` logging facilities so configuration and log formatting follow the other SciX pipelines. Logs must include the primary record identifier, task or run context, processing outcome, match count, and error category, but must not include fulltext bodies or other large source fields.

The pipeline will expose counts for submitted, processed, no-match, appended, duplicate-suppressed, and failed records. Failed records must be discoverable and safely replayable through `run.py` or the normal queue path. Replay uses the same protobuf contract and passes through the same idempotency checks as first-time processing. The durable representation of failed-record and append-idempotency state remains an implementation detail to be selected before production deployment.

#### Curator acceptance

Before production cutover, curators will review a representative, versioned evaluation set that includes at least Earth Science records, multiple publishers, body, DAS, and acknowledgements matches, repeated DOI URLs, Unicode cleanup cases, and known false-positive cases. Results will be compared with the Classic baseline. The team must record the acceptance decision and any approved exceptions. Numeric precision/recall targets are intentionally left TBD until the evaluation set and current Classic baseline are available.

#### Production acceptance

- The dev deployment processes the evaluation set without unhandled failures.
- The production deployment writes to the agreed path with the expected ownership and permissions.
- Classic successfully consumes the generated file.
- Metrics and logs allow operators to identify failed records and replay them safely.
- New and old outputs are compared for an agreed observation period.
- The old Classic script is disabled only after sign-off, with documented rollback steps.

### G. Phase 2 data model considerations

The Phase 2 schema should distinguish an occurrence from a normalized resource. A single article can mention one resource multiple times and in multiple fields, while many articles can mention the same resource. A starting conceptual model is:

- **Source record:** SciX/bibcode identity and source-version metadata.
- **Extraction run:** extractor and ruleset versions, start/end time, status, and error details.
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
| Regex or cleanup behavior differs from the Classic script | Output regression or curator distrust | Capture existing behavior in a shared fixture set and compare old/new outputs before cutover |
| Remaining Phase 1 contract details are unresolved | Rework across Master, messaging, Resource Extractor, and Classic | Approve the cron, protobuf, and Classic file details identified in the decision matrix before implementation |
| Duplicate or concurrent deliveries corrupt the flat file | Duplicate, missing, or partial Classic input | Serialize appends through one writer and use a durable uniqueness key for idempotent submission, retry, and replay |
| Large fulltext messages stress RabbitMQ | Throughput or broker-memory issues | Measure representative payload sizes in dev; consider durable references to stored content only if measurements require it |
| Phase 1 logic is tightly coupled to Celery or cron | Kafka migration requires a costly rewrite and risks behavior changes | Keep transport adapters thin; test extraction and response construction independently of the delivery system |
| External metadata services are slow or unavailable | Phase 2/3 backlog and retries | Decouple extraction from enrichment; cache results and use bounded asynchronous retries |
| Resource policy changes | Previously resolved graph becomes stale | Version extraction/resolution rules and retain history for re-resolution |
| Automated ingestion creates duplicates | Corpus quality degradation | Require stable identifiers, idempotency keys, duplicate checks, and policy-based review |

### J. Rollout sequence

1. Resolve the remaining Phase 1 contract details and approve the evaluation set.
2. Confirm the existing Fulltext DAS implementation, Master persistence, deployed package versions, and any remaining structured-link work.
3. Implement the minimum Resource Extractor package, tasks, extractor, writer, and tests.
4. Run locally in eager mode against fixtures.
5. Deploy to development, run end-to-end tests, compare against Classic, and obtain curator feedback.
6. Correct acceptance issues without expanding Phase 1 scope.
7. Deploy to production in parallel with the Classic script for the agreed observation period.
8. Obtain operational and curator sign-off, switch Classic to the new file, and disable the superseded script with rollback available.
9. Begin separate detailed design reviews for the Phase 2 store and Phase 3 resolver/ingestion workflow.

#### Classic cutover and rollback

The Resource Extractor and existing Classic script will run in parallel for an agreed observation period. Curators and the Classic Process will compare outputs and validate that the new append-only file is consumed correctly. Cutover occurs only after curator, Classic Process, and operations sign-off.

Rollback keeps the prior Classic script and its configuration available for the observation period. If agreed correctness or operational thresholds are violated, operations will stop Resource Extractor publication, restore the Classic-produced input, and replay any affected interval after the defect is corrected. The observation-period length, rollback thresholds, and owner authorized to initiate rollback remain to be recorded.

### K. Decisions required to move from draft to implementation

The matrix records preliminary decisions for Phase 1 and identifies details that still need approval. These directions may change during review, but implementation should use them as the current baseline. Phase 1 can move to implementation review when the rows required “Before implementation” have approved outcomes. Later-phase decisions may remain deferred without blocking Phase 1.

| Phase | Decision | Options considered | Preliminary decision or direction | Decision owner(s) | Required by | Status |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | Fields to extract | `body` + `das` only; include `acknowledgements`; include other structured fields | Extract from `body`, `das`, and `acknowledgements` | Resource Extractor, Fulltext, curators | Before implementation | Preliminary decision |
| 1 | Submission of new and changed records | Event-triggered task; change capture; scheduled scan | Use a Master Pipeline cron job with resumable change tracking; also accept direct text and file submission through `run.py` | Master and Resource Extractor owners | Before implementation | Preliminary; cron details open |
| 1 | Record identifier precedence | Prefer `bibcode`; prefer `scix_id`; treat identifiers as equal aliases | Accept and retain either or both; use `scix_id` as primary and `bibcode` for backward compatibility; quarantine mismatched pairs | Master/data model owners | Before implementation | Preliminary decision |
| 1 | Queue and message contract | Raw JSON; dedicated protobufs; reuse `FulltextUpdate` | Use a Resource Extractor-specific request carrying both identifiers and the three input text fields, plus a response carrying the identifiers and a repeated `resources` field | Resource Extractor and `adsmsg` owners | Before implementation | Preliminary; names and field numbers open |
| 1 | Future Kafka portability | Couple logic to Celery now; build Kafka now; separate transport adapters from core logic | Keep core extraction, normalization, deduplication, and response construction transport-neutral; defer Kafka infrastructure until migration planning | Resource Extractor and architecture owners | Before implementation | Preliminary decision |
| 1 | DOI regex and Unicode cleanup | Copy current Classic behavior; rewrite immediately; use a third-party parser | Use the implementation from the Classic Process unchanged, capture its behavior in fixtures, and refactor only after equivalence is proven | Classic Process and Resource Extractor owners | Before implementation | Preliminary decision |
| 1 | Flat-file filename and row schema | Row per record; row per unique DOI; row per occurrence | Match the existing Classic consumer contract exactly and document the filename, columns, escaping, ordering, and duplicate semantics | Classic Process | Before implementation | Preliminary direction; exact contract open |
| 1 | Flat-file update model | Full snapshot; append-only stream; partitioned files | Use an append-only stream for Classic compatibility, with idempotency and explicit correction/deletion semantics | Classic Process and Resource Extractor owners | Before implementation | Preliminary; supersession details open |
| 1 | File ownership and concurrency | Single writer; distributed lock; merge per-worker fragments | Use a single designated writer; extraction workers must not append independently to the published file | Resource Extractor and operations owners | Before dev deployment | Preliminary decision |
| 1 | Curator acceptance | Informal review; fixed evaluation set; numeric precision/recall threshold | Use a versioned evaluation set and differential comparison with Classic; set numeric thresholds after measuring the baseline | Curators and Resource Extractor owner | Before dev evaluation | Preliminary; thresholds open |
| 1 | Replay and observability | Manual log-based replay; persisted failure list; queue dead-letter workflow | Use `adsputils` logging, per-record outcomes and metrics, and idempotent replay without logging fulltext content | Resource Extractor and operations owners | Before production deployment | Preliminary; state storage open |
| 1 | Classic cutover and rollback | Immediate replacement; parallel observation; Classic remains primary indefinitely | Run both processes for an agreed observation period, then cut over after Classic Process, curator, and operations sign-off with rollback available | Classic Process, curators, and operations | Before production cutover | Preliminary; duration and thresholds open |
| 2 | Resource filtering and classification | Maintained domain list; Crossref lookup; multiple registries | Combine the maintained resource list with cached external metadata lookups; define authority precedence in the Phase 2 RFC | Product/data policy and Resource Extractor owners | Before Phase 2 | Deferred |
| 3 | Automated ingestion policy | Fully automatic; curator approval; allowlist by resource type/source | Begin with policy allowlists and human review for ambiguous or duplicate candidates; expand automation after operational evidence | Product/data policy, ingestion, and curators | Before Phase 3 | Deferred |

### L. Milestone sign-off checklist

A milestone should be checked only when its exit criterion is satisfied. The person accepting the work should add their name or initials and the sign-off date; the evidence field should link to the relevant pull request, test report, deployment record, or approval note.

| Phase | Milestone | Exit criterion | Complete | Signed off by | Date / evidence |
| --- | --- | --- | --- | --- | --- |
| 1 | RFC approved for implementation | Phase 1 preliminary decisions and remaining contract details are reviewed and approved | [ ] | __________ | __________ |
| 1 | Fulltext and Master input verified | A representative record's `body`, `das`, and `acknowledgements` are present in `records.fulltext` with usable identifiers | [ ] | __________ | __________ |
| 1 | Protobuf contracts published | `ResourceExtractionRequest` and `ResourceExtractionResponse` are released in compatible `adsmsg`/`adsputils` versions and pass round-trip tests | [ ] | __________ | __________ |
| 1 | Transport boundary verified | Core extraction and response tests run without Celery or CLI dependencies, and transport adapters call the shared application interface | [ ] | __________ | __________ |
| 1 | Master cron submission complete | The cron job submits new and changed records, persists its watermark, resumes after interruption, and avoids missed records | [ ] | __________ | __________ |
| 1 | `run.py` submission complete | The CLI submits direct text and text/JSON files for body, DAS, or acknowledgements using either supported identifier | [ ] | __________ | __________ |
| 1 | DOI extraction and cleanup complete | Classic regex and Unicode cleanup behavior is captured in fixtures; unit tests pass for all three source fields | [ ] | __________ | __________ |
| 1 | Append-only writer complete | The single writer produces the approved Classic rows and suppresses duplicates during retry, cron overlap, and replay | [ ] | __________ | __________ |
| 1 | Logging and replay complete | `adsputils` logging, required counters, failed-record discovery, and idempotent replay are demonstrated without logging fulltext | [ ] | __________ | __________ |
| 1 | Local and CI verification complete | Unit, contract, task, writer, regression, and functional tests pass in the supported environment | [ ] | __________ | __________ |
| 1 | Development deployment accepted | End-to-end processing succeeds in development and generated output is consumable by the Classic Process | [ ] | __________ | __________ |
| 1 | Curator acceptance complete | Curators approve results from the versioned evaluation set and Classic differential comparison | [ ] | __________ | __________ |
| 1 | Production deployment complete | Production workers, cron submission, append-only output, monitoring, and replay are verified | [ ] | __________ | __________ |
| 1 | Parallel observation complete | Resource Extractor and Classic outputs meet the agreed correctness and operational thresholds for the observation period | [ ] | __________ | __________ |
| 1 | Classic cutover complete | The Classic Process consumes Resource Extractor output, rollback is verified, and the superseded extraction script is disabled | [ ] | __________ | __________ |
| 2 | Phase 2 design approved | Database schema, URL scope, resource taxonomy, metadata authorities, migrations, and retention policy are approved | [ ] | __________ | __________ |
| 2 | Phase 2 production deployment complete | Extracted occurrences and normalized resources are stored with provenance and can be queried and reprocessed | [ ] | __________ | __________ |
| 3 | Phase 3 design approved | Resolution history, confidence/status, re-resolution, graph generation, and automated-ingestion policy are approved | [ ] | __________ | __________ |
| 3 | Phase 3 production deployment complete | Mentions resolve against the corpus, the mentions/credits graph is generated, and policy-approved missing records enter the ingestion workflow | [ ] | __________ | __________ |
