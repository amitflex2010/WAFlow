# Back up and restore

```bash
sh infra/backup/backup.sh backups/$(date +%F)              # database and uploaded files
sh infra/backup/restore.sh backups/2026-12-20 --replace    # everything since that backup is lost
```

- Keep `.env`, above all `ENCRYPTION_KEY`, somewhere safe and apart from the backups. Without the same key the stored
  WhatsApp tokens and businesses' model keys cannot be read.
- A backup holds customers' messages. Store it encrypted, off the server, and delete old ones.
- Redis is not backed up: queued work is rebuilt from the database.
- Restore onto a server with the same `.env`, then check: sign in, open a document list, send a test message.
- Run the backup every night (cron or Task Scheduler) once there is a server, and [practise the restore](run-the-drills.md).

Practised on 2026-12-20 with the drill stack: 724 messages, restored into empty volumes, then a new message was
received, answered from the documents and sent.
