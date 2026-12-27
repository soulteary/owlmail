# T17.3 · SIM-01 cold backup and independent restores

[简体中文](cold_vault.zh-CN.md) · [Joint rehearsal](README.md) · [T17.1 baseline](recovery.md) · [Cold backup code](cold_vault.py)

Run from the repository root. These tests use temporary files and SQLite. They require no network, container, running service or existing mail.

```sh
python3 -B -m unittest discover -s tests/multiuser/rehearsal -p 'test_cold_vault.py'
```

## Recover three copies from one checkpoint

1. The caller pauses publication and claims and waits for the upstream work and local service to exit cleanly. The source and empty backup directories must be separate and have mode `0700`. A listener record or a WAL, SHM or rollback journal for either database stops the exercise. Read-only checks cover database integrity and foreign keys, the settled delivery and projection, seven message files with matching metadata and the decoded calendar attachment.
2. Walk the entire installation, including hidden files and empty directories. Record relative paths, modes, local UID/GID, file sizes and SHA-256 digests. Reject symbolic links, hard links and special files. Keep the TLS private key and synthetic system account file in a separate private materials directory. The data ZIP holds mail, hidden state, control database, upstream queue and ledger, settings and certificate. The archive and both recovery materials have mode `0400`.
3. Restore each copy from the same archive, separate materials and original in-memory inventory. Each destination must be new and separate from the source, backup and other restore directories. Verify the source and backup before writing, then compare the complete inventory and recheck the databases and delivery. One copy can model post-checkpoint activity while the other two test recovery and independent rollback.
4. Five separate controls must stop before startup. Remove the control database, omit the TLS key from the recovery materials, change permissions, alter the calendar and mix in another upstream ledger revision. Delivery reconciliation also needs to detect the revision change independently. All changes stay within disposable copies.

## Reading the summary

`files`, `directories` and `bytes` describe the complete installation including both separate materials. `archive_files` counts only files in the data ZIP. `archive_sha256` identifies the archive bytes. `manifest_sha256` covers the inventory excluding the two private materials. Compare these digests within one run. The fixture and archive can differ between runs. `local_owner_and_modes_match` becomes true after the first successful restore. No actual paths, accounts, private keys, complete file inventory or individual key digests appear in this report.

The harness removes temporary data and material files after the exercise. Mode `0400` and digest checks give local read-only access and change detection. Off-site media, enforced immutability, key management, ACLs, extended attributes, security labels and target recovery objectives still require deployment tests.
