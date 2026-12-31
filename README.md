<!-- readme-header-v1: Kopf nach ThreadDesk docs/contracts/readme-header-v1.md. Nicht von Hand umgestalten; scripts/readme_header.py apply/check verwenden. -->

<!-- README-LANGUAGES -->
<p align="center"><strong>English</strong> &nbsp;|&nbsp; <a href="README.de.md">Deutsch</a></p>

<p align="center">
  <img src="assets/readme/normalized/ThreadDesk-large.svg" alt="ThreadDesk" width="256" height="256">
</p>

<p align="center">
  <a href="https://github.com/landjunge/KiraBridge#readme" title="KiraBridge"><img src="assets/readme/normalized/KiraBridge-small.svg" alt="KiraBridge" width="48" height="48"></a>
  &nbsp;
  <a href="https://github.com/landjunge/4AllPass#readme" title="4AllPass"><img src="assets/readme/normalized/4AllPass-small.svg" alt="4AllPass" width="48" height="48"></a>
  &nbsp;
  <a href="https://github.com/landjunge/TollGate#readme" title="TollGate"><img src="assets/readme/normalized/TollGate-small.svg" alt="TollGate" width="48" height="48"></a>
  &nbsp;
  <a href="https://github.com/landjunge/AgentAuthority#readme" title="Agent Authority"><img src="assets/readme/normalized/Agent-Authority-small.svg" alt="Agent Authority" width="48" height="48"></a>
  &nbsp;
  <a href="https://github.com/landjunge/BlockDesign#readme" title="BlockDesign"><img src="assets/readme/normalized/BlockDesign-small.svg" alt="BlockDesign" width="48" height="48"></a>
  &nbsp;
  <a href="https://github.com/landjunge/KirOS#readme" title="KirOS"><img src="assets/readme/normalized/KirOS-small.svg" alt="KirOS" width="48" height="48"></a>
</p>

<!-- README-MEDIA:START -->
<!-- README-MEDIA:END -->


<p align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="brand/wordmark.svg"><img src="brand/wordmark-light.svg" alt="ThreadDesk" width="384"></picture></p>

<!-- AUTO-DOWNLOADS:START -->
<p align="center">
  <a href="https://github.com/landjunge/ThreadDesk/releases/download/v0.2.2/ThreadDesk-0.2.2-macOS-AppleSilicon.pkg" title="ThreadDesk-0.2.2-macOS-AppleSilicon.pkg herunterladen / download"><img src="assets/readme/download-macos-apple-silicon.svg" alt="Download macOS Apple Silicon 0.2.2 · PKG" width="190" height="52"></a>
  &nbsp;
  <a href="https://github.com/landjunge/ThreadDesk/releases/download/v0.2.2/ThreadDesk-0.2.2-macOS-Intel.pkg" title="ThreadDesk-0.2.2-macOS-Intel.pkg herunterladen / download"><img src="assets/readme/download-macos-intel.svg" alt="Download macOS Intel 0.2.2 · PKG" width="190" height="52"></a>
  &nbsp;
  <img src="assets/readme/download-windows.svg" alt="Windows: In Vorbereitung / Coming soon" width="190" height="52">
  &nbsp;
  <img src="assets/readme/download-linux-desktop.svg" alt="Linux Desktop: In Vorbereitung / Coming soon" width="190" height="52">
  &nbsp;
  <a href="https://github.com/landjunge/ThreadDesk/releases/download/v0.2.2/ThreadDesk-0.2.2-Linux-Server.tar.gz" title="ThreadDesk-0.2.2-Linux-Server.tar.gz herunterladen / download"><img src="assets/readme/download-debian-server.svg" alt="Download Debian Server 0.2.2" width="190" height="52"></a>
</p>
<!-- AUTO-DOWNLOADS:END -->

<!-- family-discovery-v1 -->
## Start here

**ThreadDesk is local project memory for you and your AI tools.** Each project has a thread that holds notes, decisions, files, open questions and the next step. When a chat has ended, you or another AI can pick up there without searching through old conversations.

If you know Notion, the starting point is familiar: one place for notes, files and projects. Your data stays on your computer. Syncing with a server is optional.

ThreadDesk works on its own. In the KiraBridge Family it remembers the state of the work, [KirOS](https://github.com/landjunge/KirOS) coordinates the AI sessions, and [KiraBridge](https://github.com/landjunge/KiraBridge) lets you use it by voice or text. [Family overview](https://github.com/landjunge/KiraBridge#the-kirabridge-family)

## Features

- **Keep projects in threads.** Collect notes, decisions and whiteboard entries. The top of a thread shows what applies, the latest result and the next open step.
- **Find things again.** Search threads, whiteboards and your file library. The search covers file names, origin and text from supported formats.
- **See connections.** A 2D or 3D map shows how tasks, decisions and files relate.
- **Collect files.** Import folders, selected files or ZIP archives into the local library.
- **Hand work over.** AI tools read the same project state through MCP or the command line. ThreadDesk records handoffs, questions and results. The work itself runs in KiraBridge or another tool you have set up.
- **Back up and restore.** A portable backup includes project state and library copies. Files that are only linked from outside the workspace are not included. Removed threads can be restored from the trash.
- **Sync if you want to.** Connect your own server and pause syncing for a whole profile at any time.

**Still in development:** automatic tidying of related threads through KirOS. ThreadDesk cannot send jobs there yet.

## Downloads

The buttons at the top lead to the current packages: macOS for Apple Silicon and Intel, and a Linux server archive. Windows and Linux desktop are in preparation. The current packages are previews. [All releases and checksums](https://github.com/landjunge/ThreadDesk/releases)

## Installation

You need macOS 13 or later.

1. Download the package for your Mac and compare its SHA-256 checksum with the release page.
2. If you are updating, back up your workspace and quit ThreadDesk.
3. Open the package:

<!-- MAC-INSTALL:START -->
- **macOS Apple Silicon** — Open the PKG and follow the installer to install ThreadDesk in **Applications**.
- **macOS Intel** — Open the PKG and follow the installer to install ThreadDesk in **Applications**.
<!-- MAC-INSTALL:END -->

4. If macOS blocks the first launch, choose **System Settings → Privacy & Security → Open Anyway** for ThreadDesk. The app is not notarized by Apple. [Apple instructions](https://support.apple.com/en-us/102445)
5. Create your first thread and add a note or import files.

New installations keep working files in `~/Documents/KiraBridge Family/ThreadDesk/` and internal data in `~/Library/Application Support/KiraBridge Family/ThreadDesk/`. An existing workspace in `~/.threaddesk` or `THREADDESK_HOME` stays where it is.

For the server, read [Server and sync](docs/SERVER-SYNC.md) first.

## Documentation

- [Interface](docs/UI-SCHEMA.md) · [Local search](docs/LOCAL-SEARCH.md) · [Library and backup](docs/contracts/library-backup-v1.md)
- [MCP interface](docs/MCP.md) · [Server and sync](docs/SERVER-SYNC.md)
- [Development notes](docs/DEVELOPMENT-NOTES.md): details on sync, GitHub status, KirOS and the map
- [0.2.0 release notes](docs/RELEASE-NOTES-0.2.0.md#english) · [Earlier README](docs/README-REFERENCE-20261130.md)

**Contribute:** [Open tasks and bugs](https://github.com/landjunge/ThreadDesk/issues) · Good first issues: [Create a first local thread](https://github.com/landjunge/ThreadDesk/issues/178), [Separate local setup from sync](https://github.com/landjunge/ThreadDesk/issues/179)

## License

**Netzwerkpunkt Personal Use License 1.0 — custom source-available terms.**

Private, non-business use is free, including installation, private modifications and private self-hosting. Internal business or professional use, resale and paid services require prior written permission or a separate license from the rightsholder. No general redistribution permission is granted.

See the [full German license and English translation](LICENSE); the German text governs. This is not a standard open-source license and has not undergone legal review. Historical license grants, including earlier MIT rights, remain intact. Existing downloads and older releases may retain their original terms; this change does not retroactively relicense them.
