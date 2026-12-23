"""Resolve historical edit references without changing persisted events."""
from __future__ import annotations

import re


def legacy_target(origin, reference):
    """Old writers emitted the source entry's 12-digit native ID on replicas."""
    if not isinstance(origin, str) or not isinstance(reference, str):
        return None
    prefix, _, suffix = origin.partition(':')
    if (re.fullmatch(r'[a-f0-9]{24,32}', prefix)
            and re.fullmatch(r'[a-f0-9]{12}', suffix)
            and re.fullmatch(r'[a-f0-9]{12}', reference)):
        return prefix + ':' + reference
    return None


def replica_ids(entries):
    """A repeated portable origin is never a usable target."""
    ids = {}
    for entry in entries:
        origin = entry.metadata.get('sync_origin')
        if isinstance(origin, str):
            ids[origin] = None if origin in ids else entry.id
    return ids


def local_reference(entry, reference, by_id, replicas):
    target = legacy_target(entry.metadata.get('sync_origin'), reference)
    if target is None:
        return reference
    resolved = replicas.get(target)
    if reference in by_id and reference != resolved:
        return None
    return resolved
