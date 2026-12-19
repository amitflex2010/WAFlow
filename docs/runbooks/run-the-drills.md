# Run the drills

A second copy of the stack with its own data and ports and a stand-in for OpenAI and Meta. Nothing real is sent.

```bash
D="docker compose -p waflow-scratch --env-file infra/drill/drill.env -f docker-compose.yml -f infra/drill/compose.yml"
$D up -d --wait
printf 'drill only password\n' | $D run --rm -T migrate python -m app.cli create-super-admin drill-admin@example.com "Drill Admin"
$D run --rm -T --no-deps -v ./infra/drill:/drill:ro -e DRILL_PASSWORD="drill only password" api python -I /drill/seed.py
$D run --rm -T --no-deps -v ./infra/drill:/drill:ro api python -I /drill/load.py 120 2     # messages, per second
curl -X POST http://127.0.0.1:8060/mode -d '{"llm":"down"}'                               # or meta, or delay_ms
COMPOSE="$D" sh infra/backup/backup.sh /tmp/drill-backup
$D down -v                                                                                # only the drill data
```

The screens are at http://127.0.0.1:5210/admin (use `127.0.0.1`, so your development sign-in is left alone).

## Results on 2026-12-20 (a developer laptop, stand-in model)

| Drill | Result |
|---|---|
| 120 messages at 2 a second, model 0.3 s, 2 processes | acknowledged p95 27 ms; reply p95 1.8 s |
| 150 messages in 5 s, same | acknowledged p95 18 ms; all answered in 59 s |
| 40 messages in 4 s, model 3 s, 2 processes | all answered in 124 s |
| the same with 8 processes | all answered in 34 s; worker used about 1 GB |
| Model down | 6 of 6 customers got the fallback and were handed to staff after about 32 s; alert email sent |
| Meta down | each send tried 5 times over about 2.4 minutes, then listed as failed; alert email sent |
| Backup, empty volumes, restore | counts matched; a new message was answered and sent |
