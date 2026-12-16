# SciX Resource Extractor

The SciX Resource Extractor is a planned augment pipeline for finding resource
DOIs in full-text records. Phase 1 will consume the `body`, `das`, and
`acknowledgements` fields stored by Master, normalize and deduplicate DOI
matches, and publish a Classic-compatible flat file.

This repository contains a runnable, transport-independent DOI extraction core
and its initial protobuf/Celery adapter.
