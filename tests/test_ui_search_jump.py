"""Direct entry reading and visible gaps in search results."""
import json

from test_ui_search import _client, _thread, _trash


def _entry(root, thread_id, entry_id, content, *, ordinal, created_at="2026-11-02T00:00:00+00:00"):
    folder = root / "whiteboard" / thread_id
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{entry_id}.json").write_text(json.dumps({
        "id": entry_id, "thread_id": thread_id, "ordinal": ordinal,
        "actor": "Test", "actor_type": "human", "entry_type": "note",
        "content": content, "created_at": created_at,
    }), encoding="utf-8")


def test_number_resolves_exact_title_and_ordinal(tmp_path, monkeypatch):
    _thread(tmp_path, "threadalpha01", title="Big Plan")
    _entry(tmp_path, "threadalpha01", "entryalpha001", "Fachstand", ordinal=190)
    _thread(tmp_path, "threadbravo02", title="Big Plan")
    _entry(tmp_path, "threadbravo02", "entrybravo001", "Old", ordinal=190)
    _trash(tmp_path, "threadbravo02")
    client = _client(monkeypatch, tmp_path)
    page = client.get("/search", params={"q": "big Plan #190"}, follow_redirects=False)
    assert page.status_code == 303
    link = page.headers["location"]
    assert link == "/?thread=threadalpha01&entry=entryalpha001#wb-entryalpha001"
    assert 'id="wb-entryalpha001"' in client.get(link).text
    assert client.get("/?thread=threadalpha01&entry=missing").status_code == 404
    assert "Kein Eintrag" in client.get("/search", params={"q": "Big Plan #1"}).text


def test_ambiguous_titles_never_redirect(tmp_path, monkeypatch):
    for key in ("alpha", "bravo"):
        _thread(tmp_path, f"thread{key}01", title="Big Plan")
        _entry(tmp_path, f"thread{key}01", f"entry{key}001", key, ordinal=190)
    page = _client(monkeypatch, tmp_path).get("/search", params={"q": "Big Plan #190"})
    assert not page.history and "Bitte auswählen" in page.text
    for key in ("alpha", "bravo"):
        assert f"#wb-entry{key}001" in page.text


def test_search_priority_and_gaps(tmp_path, monkeypatch):
    _thread(tmp_path, "threadalpha01", title="Big Plan")
    _entry(tmp_path, "threadalpha01", "entryalpha001", "CoreMIDI Entscheidung", ordinal=190)
    _entry(tmp_path, "threadalpha01", "entryalpha002", "CoreMIDI Verweis auf #190",
           ordinal=191, created_at="2026-12-01T00:00:00+00:00")
    client = _client(monkeypatch, tmp_path)
    for query in ("CoreMIDI", "Core MIDI"):
        page = client.get("/search", params={"q": query})
        assert page.text.index("#wb-entryalpha001") < page.text.index("#wb-entryalpha002")
        newest = client.get("/search", params={"q": query, "sort": "newest"})
        assert newest.text.index("#wb-entryalpha001") > newest.text.index("#wb-entryalpha002")
    empty = client.get("/search?q=absent")
    assert 'data-search-complete="false"' in empty.text and "Teilergebnis" in empty.text


def test_verified_cross_reference_can_surface_older_target(tmp_path, monkeypatch):
    _thread(tmp_path, "threadalpha01", title="Big Plan")
    _thread(tmp_path, "threadbravo01", title="Hardware")
    _entry(tmp_path, "threadbravo01", "entrybravo001", "CoreMIDI Fachstand", ordinal=14)
    _entry(tmp_path, "threadalpha01", "entryalpha001",
           "Verweis CoreMIDI [Hardware #14](/?thread=threadbravo01#notes)", ordinal=190)
    for i in range(25):
        _entry(tmp_path, "threadalpha01", f"otherentry{i:02}", "CoreMIDI Entscheidung",
               ordinal=191 + i, created_at="2026-12-01T00:00:00+00:00")
    page = _client(monkeypatch, tmp_path).get("/search?q=CoreMIDI")
    assert page.text.index("#wb-entrybravo001") < page.text.index("#wb-otherentry")
    assert "Verlinktes Ziel" in page.text and "Möglicher Verweis" in page.text


def test_mismatched_title_does_not_promote_a_link(tmp_path, monkeypatch):
    _thread(tmp_path, "threadalpha01", title="Big Plan")
    _thread(tmp_path, "threadbravo01", title="Hardware")
    _entry(tmp_path, "threadbravo01", "entrybravo001", "CoreMIDI Fachstand", ordinal=14)
    _entry(tmp_path, "threadalpha01", "entryalpha001",
           "Verweis CoreMIDI [Wrong #14](/?thread=threadbravo01#notes)", ordinal=190)
    page = _client(monkeypatch, tmp_path).get("/search?q=CoreMIDI")
    assert "Verlinktes Ziel" not in page.text


def test_changed_text_links_to_the_visible_original_in_index_and_direct_scan(tmp_path, monkeypatch):
    from threaddesk.storage.entry_index import EntryIndex

    tid, original = "threadalpha01", "entryalpha001"
    _thread(tmp_path, tid, title="Project")
    _entry(tmp_path, tid, original, "Olderword", ordinal=1)
    _entry(tmp_path, tid, "entryalpha002", "Freshword separate", ordinal=2)
    previous = original
    for ordinal, content in ((3, "Middleword"), (4, "Freshword edit")):
        identity = f"entryalpha00{ordinal}"
        _entry(tmp_path, tid, identity, content, ordinal=ordinal)
        path = tmp_path / "whiteboard" / tid / f"{identity}.json"
        data = json.loads(path.read_text())
        data["metadata"] = {"whiteboard_edit": {"entry_id": original, "previous_entry_id": previous}}
        path.write_text(json.dumps(data))
        previous = identity

    client = _client(monkeypatch, tmp_path)

    def verify():
        page = client.get("/search?q=Freshword")
        link = f"/?thread={tid}&entry={original}#wb-{original}"
        assert link.replace("&", "&amp;") in page.text
        assert "#wb-entryalpha002" in page.text and "#wb-entryalpha004" not in page.text
        assert "Freshword edit" in page.text and "Project #1" in page.text
        opened = client.get(link)
        assert opened.status_code == 200 and 'id="wb-entryalpha001"' in opened.text
        assert "Freshword edit" in opened.text
        for query in ("Olderword", "Middleword"):
            assert "#wb-entryalpha" not in client.get("/search", params={"q": query}).text

    with monkeypatch.context() as cold:
        cold.setattr(EntryIndex, "scan", lambda *a, **k: {"rebuilding": True, "complete": False})
        verify()
    verify()
