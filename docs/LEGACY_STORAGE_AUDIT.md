# Legacy storage audit

Run inside an authorized staging API container: `python legacy_storage_audit.py --limit 100`. Add `--verify` only when authorized to read legacy objects using configured credentials. Output is aggregate and bounded per collection; no writes, deletes or reference changes occur. This inventory covers CMS/Shop media, customer documents, support attachments and tuning assets; avatars and website quote images are out of scope. It is not a migration command. Back up both volumes and database before designing a write-mode migration.
