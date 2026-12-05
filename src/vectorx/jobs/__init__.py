"""Background maintenance jobs (stage 1, step 7).

Pure domain: job containers, the periodic registry and `JobRunner`. Storage
lives behind the `JobRepository` protocol (`repository.py`); the PostgreSQL
adapter is `vectorx.storage.postgres.job_repository`. Execution is driven by
an external scheduler (cron/systemd) calling `vectorx jobs run-due` — there is
no in-process scheduler and no Redis/Kafka (D-111,
`docs/stage-1/03-background-jobs.md`).
"""
