# Encryption at rest

The engine does not encrypt its own files. This is deliberate. Data lives in three places: the
`engine.duckdb` database, the preserved originals, and temporary working copies that the analysis
sandbox writes while a question runs. Encrypting only some of them would look safe and not be.

Encrypt the **disk or volume** that holds the data directory instead. That covers everything,
including temporary files:

- Cloud servers: turn on encryption for the data volume (AWS EBS, Google Persistent Disk, Azure
  Disk) and for backups and snapshots.
- Your own server: LUKS/dm-crypt on the data partition.
- Docker: mount the encrypted volume at `/data`.

Also: keep `ANALYST_COOKIE_SECURE=1` behind HTTPS, restrict who can read the data directory
(it is created with mode 0700), and never put API keys in the data directory.
