# Private encrypted JOSUE snapshot

Source code is on branch backup/autopilot-v0.9-20261108.
The encryption key is deliberately not present in GitHub. Keep it outside the Mac in your password manager.

Clone this private branch, run scripts/reconstruct-backup with this directory and a NEW destination directory, then use python -m josue.backup verify/restore with --folder and --key. Consult docs/RECOVERY_AND_OPENJARVIS.md on the source branch for exact commands.

This snapshot includes project artifacts, LoRA, voice and a consistent SQLite memory backup. It excludes downloaded base weights, virtual environments, symlinks and common credential files. All 1200 archived files passed local restore hashes; all encrypted chunks were checked against GitHub blob hashes. An independent-machine functional restore remains pending.
