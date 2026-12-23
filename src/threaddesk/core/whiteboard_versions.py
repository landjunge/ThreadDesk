"""The confirmed edit chain of each whiteboard contribution."""


from threaddesk.core.correction_refs import local_reference, replica_ids


def edit_reference(entry):
    marker = entry.metadata.get("whiteboard_edit")
    if not isinstance(marker, dict):
        return None
    original, previous = marker.get("entry_id"), marker.get("previous_entry_id")
    if not isinstance(original, str) or not original or not isinstance(previous, str) or not previous:
        return None
    return original, previous


def correction_chains(entries):
    by_id = {entry.id: entry for entry in entries}
    replicas = replica_ids(entries)
    chains = {}
    for entry in sorted(entries, key=lambda row: (row.ordinal, row.created_at, row.id)):
        reference = edit_reference(entry)
        if reference is None:
            continue
        original_id, previous_id = (local_reference(entry, ref, by_id, replicas) for ref in reference)
        original = by_id.get(original_id)
        if original is None or original.id == entry.id or original.thread_id != entry.thread_id:
            continue
        chain = chains.get(original_id, ())
        if previous_id == (chain[-1].id if chain else original_id):
            chains.setdefault(original_id, []).append(entry)
    return chains
