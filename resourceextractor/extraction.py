"""Transport-independent resource extraction domain logic.

This module will own Unicode cleanup, DOI matching, normalization,
cross-field deduplication, and response construction. It must not import Celery
or future Kafka clients.
"""

import re
import unicodedata
from collections.abc import Mapping


DOI_PATTERN = re.compile(
    r"(?<![A-Z0-9])10\s*\.\s*\d{4,9}\s*/\s*[-._;()/:A-Z0-9]+",
    re.IGNORECASE,
)
DOI_DASHES = dict.fromkeys(
    map(ord, "\u2010\u2011\u2012\u2013\u2014\u2015\u2212\ufe58\ufe63\uff0d"),
    "-",
)
RESOURCE_TEXT_FIELDS = ("body", "das", "acknowledgements")


def extract_doi_links(text):
    """Return canonical DOI URLs found in plaintext, in first-seen order.

    This behavior is ported from the temporary ADSfulltext implementation.
    """
    if text is None or text == "":
        return []
    if not isinstance(text, str):
        raise TypeError("text must be a string or None")

    text = unicodedata.normalize("NFKC", text).translate(DOI_DASHES)
    links = []
    seen = set()

    for match in DOI_PATTERN.finditer(text):
        doi = re.sub(r"\s+", "", match.group(0))
        doi = doi.rstrip(".,;:")

        while doi.endswith(")") and doi.count(")") > doi.count("("):
            doi = doi[:-1].rstrip(".,;:")

        key = doi.lower()
        if key and key not in seen:
            seen.add(key)
            links.append("https://doi.org/" + doi)

    return links


def extract_resources(record):
    """Extract unique DOI resources from a stored Fulltext record.

    Fields are searched in body, DAS, acknowledgements order. Missing and null
    fields are treated as empty; unrelated record metadata is ignored.
    """
    if not isinstance(record, Mapping):
        raise TypeError("record must be a mapping")

    resources = []
    seen = set()
    for field in RESOURCE_TEXT_FIELDS:
        value = record.get(field)
        if value is None:
            continue
        if not isinstance(value, str):
            raise TypeError("{} must be a string or None".format(field))

        for resource in extract_doi_links(value):
            key = resource.lower()
            if key not in seen:
                seen.add(key)
                resources.append(resource)

    return resources

