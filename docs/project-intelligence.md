# Project Intelligence & File Format Limitations

This document describes how **MCP for Zelio** manages workspace files in **Milestone 3 (Project Intelligence)** while respecting proprietary format boundaries.

---

## 1. Observed File Extensions in Zelio Soft 2 (`Z2User`)

Inspecting the installed `ZelioSoft2 V5.4.2\Z2User\Examples` directory (filename & metadata only) confirms:

| Extension | Role | Handling in MCP for Zelio |
| :--- | :--- | :--- |
| `.zm2` | Zelio Soft 2 project file (used by both Ladder and FBD/SFC Grafcet programs) | **Read-only** metadata, SHA-256 checksum, and verified backups. Never parsed or modified in-place. |
| `.z2b` | Zelio Soft 2 backup/archive file | **Read-only** metadata and backups. |
| `.az2` | Zelio Soft 2 modem phonebook file (`PhoneBook.az2`) | **Read-only** metadata and backups. |
| `.json` | Open JSON files (e.g., future MCP for Zelio Ladder IR documents) | Read-only summary (`project_name`, `controller`, `program_type`, `rung_count`). |
| Other | Unrecognized extensions | Listed and backed up safely as opaque files with explicit warnings. |

---

## 2. File Integrity & Safe Backup Policy

- **Workspace confinement:** Both `zelio_get_project_info` and `zelio_create_backup` resolve paths against `ZELIO_MCP_WORKSPACE_DIR` and reject any relative path attempting directory traversal (`..`).
- **Cryptographic checksums:** `zelio_get_project_info` computes a read-only `SHA-256` digest. `zelio_create_backup` computes `source_sha256`, copies using `shutil.copy2` into `ZELIO_MCP_BACKUP_DIR` (default `<workspace>/.zelio_backups`), and verifies `backup_sha256 == source_sha256`.
- **Non-overwriting backups:** Backup filenames include a UTC timestamp (and optional sanitized label). If a collision occurs within the same second, an incrementing counter (`_1`, `_2`, ...) is appended so existing backups are never overwritten.
- **Hidden backup directory:** `.zelio_backups` is excluded from `zelio_list_projects` by default (`include_backups=False`) to keep active project listings clean.

---

## 3. Format Limitations

- Proprietary Schneider Electric binary formats (`.zm2`, `.z2b`, `.az2`) are **not** reverse-engineered, decoded into ladder rungs, or written directly.
- `zelio_get_project_info` only inspects up to the first 8 header bytes to report generic standard container signatures (`OLE2 Compound Binary`, `ZIP Archive`, or `Binary / Unspecified Format`) alongside filesystem metadata and SHA-256 checksums.
