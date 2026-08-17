"""Shared YAML loading for the corpus.

YAML's implicit typing is a hazard for this project specifically. Left alone it
turns `published: 2024-09-12` into a datetime.date and `published: 2024` into an
int, so citation dates silently stop being the strings the schema requires — and
worse, `2024` and `"2024"` would round-trip differently through the pipeline.

Dates here are provenance, not arithmetic. We never do date math on them; we
display them and compare them for staleness. So the correct move is to keep them
as written and strip YAML's timestamp/int coercion for these fields entirely.
"""

from __future__ import annotations

import re
from pathlib import Path

import yaml


class CorpusLoader(yaml.SafeLoader):
    """SafeLoader with implicit timestamp resolution removed."""


# Drop the implicit resolvers that would turn date-shaped scalars into dates.
for _ch, _resolvers in list(CorpusLoader.yaml_implicit_resolvers.items()):
    CorpusLoader.yaml_implicit_resolvers[_ch] = [
        (tag, regexp) for tag, regexp in _resolvers
        if tag != "tag:yaml.org,2002:timestamp"
    ]

_YEAR_ONLY = re.compile(r"^\d{4}$")
_DATE_FIELDS = {"published", "accessed", "as_of", "created",
                "last_reviewed", "verified_on"}


def _stringify_dates(node):
    """Recursively coerce known date-bearing keys to strings.

    Catches bare years, which YAML types as int and no resolver tweak fixes.
    """
    if isinstance(node, dict):
        return {
            k: (str(v) if k in _DATE_FIELDS and isinstance(v, int) else _stringify_dates(v))
            for k, v in node.items()
        }
    if isinstance(node, list):
        return [_stringify_dates(v) for v in node]
    return node


def load(path: Path | str):
    """Load a corpus YAML file with dates preserved as strings."""
    text = Path(path).read_text()
    return _stringify_dates(yaml.load(text, Loader=CorpusLoader))
