"""Synthetic source evidence for isolated workspace/fixture tests; never packaged."""

from datetime import timedelta
from uuid import NAMESPACE_URL, uuid4, uuid5

from sqlalchemy.orm import Session

from devloop.storage.connections_models import Connection, ConnectionJob
from devloop.storage.database import db_time

SSH_CONFIG = {
    "host": "synthetic.example.invalid",
    "port": 22,
    "username": "synthetic",
    "base_path": "/srv/synthetic",
    "host_fingerprint": "SHA256:" + "A" * 43,
}


def payload(stable=False):
    return {
        "repository": "synthetic/target",
        "objective": "Create a synthetic playable garden",
        "target": {"port": 18999, "public_url": "https://synthetic.example.invalid"},
        "directory": "/srv/synthetic/app",
        **{
            f"{kind}_job_id": str(
                uuid5(NAMESPACE_URL, "devloop-smoke-source-" + kind) if stable else uuid4()
            )
            for kind in ("github", "ssh")
        },
    }


def seed(engine, stable=False):
    values = payload(stable)
    with Session(engine) as session, session.begin():
        timestamp = db_time(session)
        for kind in ("github", "ssh"):
            row = session.get(Connection, kind)
            if row is None:
                row = Connection(kind=kind, version=1)
                session.add(row)
            row.status, row.verified_at = "connected", timestamp
            row.config = SSH_CONFIG if kind == "ssh" else {}
            row.details = {"account": "synthetic"} if kind == "github" else {}
            session.flush()
            details = (
                {
                    "repositories": [{"id": 321, "name": "synthetic/target", "private": True}],
                    "installation_id": 789,
                }
                if kind == "github"
                else {"target": SSH_CONFIG, "selectable": ["/srv/synthetic/app"]}
            )
            job = session.get(ConnectionJob, values[f"{kind}_job_id"])
            if job is None:
                job = ConnectionJob(
                    id=values[f"{kind}_job_id"],
                    kind=kind,
                    action="repositories" if kind == "github" else "directories",
                    generation=row.version,
                    expires_at=timestamp + timedelta(minutes=2),
                )
                session.add(job)
            job.status, job.finished_at = "completed", timestamp
            job.result = {"status": "connected", "details": details}
    return values


if __name__ == "__main__":
    import os

    from devloop.settings import Settings
    from devloop.storage.database import make_engine

    assert os.environ.get("DEVLOOP_DISPOSABLE_SMOKE", "").startswith("devloop-smoke-")
    seed(make_engine(Settings()), stable=True)
