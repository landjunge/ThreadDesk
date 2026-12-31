# ThreadDesk development notes

[Deutsch](DEVELOPMENT-NOTES.de.md) · [Back to the README](../README.md)

Technical details that were part of the README until 31 December 2026, moved here unchanged. They describe the source code. A released package may differ.

## Features

In development source, the Showboxes add Films (a random demo every minute: general ones and the app's own), Help, News and Extras next to campaigns. Published installers do not include this yet.

The graph overview adjusts to the space available when the inspector opens. The 3D view uses the selected interface language.

- **Organize project work.** Keep notes, decisions and whiteboard entries in threads. The thread head shows what applies, the latest result evidence and the next open step, each linked to its original entry with its real date; missing evidence is stated and newer entries are flagged as "changed since" without replacing anything. Follow relationships in the activity graph and restore accidentally removed threads from the trash.
- **Look up KiraBridge references.** Current state on Mac, web and server shows up to two IDs from the displayed task and latest relevant entry. Earlier IDs stay in the whiteboard history. A whiteboard entry can carry `metadata.work_id` in the form `tw-` followed by 32 lowercase hexadecimal digits. While a local task is open, imported entries stay in history and cannot change its reference or next step. The view counts unresolved sync conflicts and leaves the assignment ambiguous during a whiteboard conflict. Tasks, attempts and sync operations retain separate IDs. The reference grants no access and triggers no job, wake, payment or approval. New sync operations omit invalid legacy work references from the checkpoint base. An invalid pending request stays unchanged for reconciliation and is not sent again.
- **Collect threads for KiraBridge (in development).** Mark threads with K1, K2 or K3 to find them and their whiteboards in the matching KiraBridge collection. [Interface guide](UI-SCHEMA.md)
- **Find files and knowledge.** Import complete files from folders, selections or ZIP archives. The local index records file names, origin and excerpts from supported text formats.
- **Search project context.** Unified MCP search combines thread fields and whiteboard entries in one bounded response and reports coverage limitations.
- **Hand work over.** The CLI and MCP share the same project context. ThreadDesk records handoffs, questions and returns. KiraBridge or another configured client executes work under its own permissions.
- **Back up data.** Portable backups include project state and library copies. Files linked outside the workspace are excluded.
- **Review profiles separately.** The [offline check](SERVER-SYNC.md#getrennte-profilprüfung) verifies HTTPS and legacy loopback bindings on separate copies. It contacts no server and grants no access.

**GitHub, KirOS and sync in development** · These changes describe the source code. The released download may differ.

- **Window controls.** Show or hide either sidebar at the top right. On Mac, the controls share the title bar with the window buttons. In the Mac app, the magnet in the middle links Family windows. Search, Map, language and Help are in the main workspace.

- **Check GitHub status** (`682e29e`). Use `github.bind` to link each of the six product threads to its designated repository for KiraBridge, ThreadDesk, KirOS, 4AllPass, TollGate or Agent Authority. Opening a linked thread shows the local branch, full commit SHA and, for a unique match, the pull request and check results. This requires a matching local checkout and GitHub access through `gh`. The comparison is read-only and sends no thread content. It distinguishes push, merge and installation status and leaves missing or conflicting evidence unresolved.
- **Track KirOS work.** Compare the outgoing sync ID from `worker.context` with the exact peer thread and check both context hashes. Route writes to one owner. `worker.event` records assignments, change receipts, checkpoints and results in its whiteboard. `worker.status` shows their history. ThreadDesk does not launch a worker or resend messages.
- **KirOS housekeeping** (`f2d362a`). ThreadDesk no longer uses Ollama or offers local model selection, execution or queuing. The handoff remains pending because ThreadDesk cannot yet send jobs to the central KirOS service.
- **Pause a profile.** In Server sync, pause and resume synchronization for the entire profile. Active transfers finish first. The pause survives a restart. On macOS and Debian, [`td sync-control status`](maintenance-rehearsal.md) shows the local profile’s state.
- **Server sync**. The development version syncs up to 8 MiB of project metadata per document when both peers are updated. The project page reports a missing or blank access token on opening and on each status refresh, even in manual mode. This check needs no contact with the sync server. The warning clears on the next refresh after the token is restored. The page separates device activity from local confirmation. It flags a changed local thread revision without claiming a fresh server check. Review current server values before resolving conflicts. Automatic sync pauses on unconfirmed metadata writes. A separately approved one-time sync covers a single project binding.

**After reconnecting.** In this development version, compare the work reference in Current state with the original whiteboard entry. When two tasks have the same title, use the reference to distinguish them. Resolve a reported conflict before relying on the assignment. Syncing an entry leaves execution with KiraBridge.

## Downloads

**Private test builds:** An installed development build may be newer than the public downloads. Private packages are not public releases.

| Status | Availability |
| --- | --- |
| **Released** | The buttons above show available installers by platform. [Releases and checksums](https://github.com/landjunge/ThreadDesk/releases) |
| **Development source** | The 3D graph now follows the selected language. Small groups use a compact overview so connected nodes stay within reach when zooming. Work on search, the family app bar and project workflows continues in source. New graph-view title drafts are retained in the same local browser profile and workspace until submitted. While a sync is running, Desktop Configure reports that the binding is busy and leaves the saved settings intact. The optional left and right Showboxes share one player between the browser and the Mac app. The technical documentation describes the scope and limits. |
| **Graph in development** | Select a node in 2D or 3D to highlight its neighbors. In 3D, drag to rotate and hold Alt while dragging to pan. Click a file in the inspector to preview it. The folder icon shows the stored library copy in the file manager. |
| **In preparation** | Shared server and voice workflows depend on configured peers and their permissions. |

The historical [0.1.1rc1 release](https://github.com/landjunge/ThreadDesk/releases/tag/v0.1.1rc1) documents its checksums and build metadata.

## Installation

**SwiftUI on macOS 13 or later.** The [native client](UI-SCHEMA.md) brings the KiraBridge header, workspace, search and map into a native window. Toggle either sidebar at the top right. Drag either divider to resize both sidebars equally. On the desk, open “Showbox” on the left for the story or on the right for films. Each side works independently. A green magnet indicates linked windows. Open “Karte 2D / 3D” to switch between the flat map, 3D view and list. Drag to rotate the 3D map or hold Option and drag to pan. Project planning, server sync, the library, backups and Showbox open directly in SwiftUI.

Open “Kontext” in a thread to review changes, sources, backlinks and task plans. “Daten” shows server connections and lets you choose the workspace for the next launch. The [deployment check](DEPLOYMENT-CHECK.md) compares your checkout, GitHub, installed app and server. The project map shows tasks, decisions and dependencies. A question mark flags unverified suggestions. Choose “Alle Quellen” for the document map.

Choose the download for your Mac above and verify its SHA-256 checksum. Quit ThreadDesk before updating.

If macOS blocks the ad-hoc-signed app on first launch, choose **System Settings → Privacy & Security → Open Anyway** for this app. [Apple instructions](https://support.apple.com/en-us/102445)
Create a thread and add a note or import files. Back up your workspace before replacing the app. In the development version, new Mac installations use `~/Documents/KiraBridge Family/ThreadDesk/` for working files and `~/Library/Application Support/KiraBridge Family/ThreadDesk/` for internal data. Existing `~/.threaddesk` workspaces and configured `THREADDESK_HOME` paths stay in place.

## Documentation

In development, desktop sync records the previous file before replacement. Reopen the same project with its original checkpoint to recover an interrupted replacement. A broken binding no longer stops unrelated projects.

- [0.2.0 release notes](RELEASE-NOTES-0.2.0.md#english)
- [Library and backup](contracts/library-backup-v1.md) · [Local search](LOCAL-SEARCH.md)
- [MCP interface](MCP.md) · [Server and sync](SERVER-SYNC.md)
- [Interface and implementation scope](UI-SCHEMA.md)
- [Historical CLI and project notes (November 2026)](README-REFERENCE-20261130.md#für-entwickler) · [Earlier README](README-REFERENCE-20261130.md)

Project sync keeps temporary board notes local. Corrections follow the original entry and its predecessor. Unlinking a shared relative path keeps the file on disk.

ThreadDesk is part of the Netzwerkpunkt tool family. KiraBridge connects the products through separately configured voice and computer-control workflows.
