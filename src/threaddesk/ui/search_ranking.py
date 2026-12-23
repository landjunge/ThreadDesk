"""Rank candidate references on the current page without inferring validity."""

import re


def classify_hits(hits):
    # Only promote a cross-reference when title, board ID and ordinal all agree
    # with a returned entry. Never fetch arbitrary links from a snippet.
    targets = set()
    for hit in hits:
        text = hit["snippet"]
        if re.search(r"\b(verweis|reference|see)\b", text, re.I):
            for title, number, identity in re.findall(
                r"\[([^\]\n]+) #([0-9]{1,12})\]\(/\?thread=([a-zA-Z0-9_-]+)(?:#[^)]*)?\)", text
            ):
                targets.add((identity, title.casefold(), int(number)))
    for hit in hits:
        hit["priority"] = _priority(hit, targets)


def _priority(hit, targets):
    # Sort cues, never an assertion of authority. Preserve the index order on ties.
    text = hit["snippet"].casefold()
    if re.search(r"\b(veraltet|ersetzt durch|superseded|outdated|obsolete)\b", text):
        return 3
    if (hit["thread_id"], hit["title"].casefold(), hit["ordinal"]) in targets:
        return -1
    if re.search(r"\b(verweis|reference|siehe #|see #|refers to #)", text):
        return 2
    if hit["entry_type"] == "decision" or re.search(
        r"\b(entscheidung|beschluss|fachstand|decision|resolution)\b", text
    ):
        return 0
    return 1
