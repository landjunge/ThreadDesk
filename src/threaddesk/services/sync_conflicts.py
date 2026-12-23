"""Read the existing metadata journal without starting a sync or reading credentials."""


def open_conflicts(store, thread_id):
    # Each receipt may hold a full snapshot. Retain only the conflict records.
    journal = getattr(
        store, "iter_metadata_operations", store.list_management_operations
    )
    resolved = set()
    conflicts = []
    for record in journal():
        if record.get("thread_id") != thread_id:
            continue
        kind = record.get("kind", "")
        if kind == "metadata_resolve":
            resolved.add(record["result"].get("resolved_conflict"))
        if kind.startswith("metadata_"):
            conflicts.extend(record["result"].get("conflicts", []))
    return [conflict for conflict in conflicts if conflict["id"] not in resolved]
