from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app import panel_resume, web_servers
from app.models import Base, Server


@pytest.fixture
def engine(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'panel.db'}")
    Base.metadata.create_all(engine)
    return engine


def new_server(db, name, **kwargs):
    server = Server(name=name, service_name=name, directory=f"/instances/{name}", **kwargs)
    db.add(server)
    db.flush()
    return server


def test_only_opted_in_running_panel_instances_resume_after_restart(engine, monkeypatch):
    with Session(engine) as db:
        stopped = new_server(db, "stopped")
        panel_resume.set_panel_resume_policy(stopped, True, False)
        running = new_server(db, "running")
        panel_resume.set_panel_resume_policy(running, True, True)
        new_server(db, "legacy")
        new_server(db, "systemd", process_backend="systemd", resume_on_panel_start=True,
                   panel_should_run=True)
        new_server(db, "disabled", enabled=False, resume_on_panel_start=True,
                   panel_should_run=True)
        running_id = running.id
        db.commit()

    launched = []
    monkeypatch.setattr(panel_resume, "server_status", lambda _id: {"running": False})
    def launch(server_id, *args):
        launched.append(server_id)
        return 123
    monkeypatch.setattr(panel_resume, "start_server", launch)

    with Session(engine) as db:
        panel_resume.resume_panel_servers(db, db.query(Server).all())
        assert launched == [running_id]
        assert db.get(Server, running_id).plugin_session_pid == 123


def test_failed_resume_does_not_block_other_instances(engine, monkeypatch):
    with Session(engine) as db:
        broken = new_server(db, "broken", resume_on_panel_start=True, panel_should_run=True)
        healthy = new_server(db, "healthy", resume_on_panel_start=True, panel_should_run=True)
        already = new_server(db, "already", resume_on_panel_start=True, panel_should_run=True)
        broken_id, healthy_id, already_id = broken.id, healthy.id, already.id
        db.commit()
        monkeypatch.setattr(panel_resume, "server_status",
                            lambda id: {"running": id == already_id})
        def launch(server_id, *args):
            if server_id == broken_id:
                raise RuntimeError("bad Java path")
            assert server_id == healthy_id
            return 124
        monkeypatch.setattr(panel_resume, "start_server", launch)
        panel_resume.resume_panel_servers(db, db.query(Server).order_by(Server.id).all())
        assert db.get(Server, broken_id).panel_should_run is True
        assert db.get(Server, healthy_id).plugin_session_pid == 124
        assert db.get(Server, already_id).plugin_session_pid is None


@pytest.mark.parametrize("stop_route", ["web_stop_server", "web_force_stop_server"])
def test_panel_start_and_explicit_stop_persist_intent(engine, monkeypatch, stop_route):
    request = SimpleNamespace(state=SimpleNamespace())
    with Session(engine) as db:
        server = new_server(db, "dev", resume_on_panel_start=True)
        db.commit()
        server_id = server.id
        monkeypatch.setattr(web_servers, "get_accessible_server",
                            lambda id, request, db: (object(), db.get(Server, id)))
        monkeypatch.setattr(web_servers, "has_permission", lambda *_: True)
        monkeypatch.setattr(web_servers, "start_server", lambda *args: 321)
        monkeypatch.setattr(web_servers, "run_pre_stop_commands", lambda *_: None)
        monkeypatch.setattr(web_servers, "stop_server", lambda *_: None)
        monkeypatch.setattr(web_servers, "force_stop_server", lambda *_: True)
        assert web_servers.web_start_server(server_id, request, db)["success"]
        with Session(engine) as fresh:
            assert fresh.get(Server, server_id).panel_should_run is True
        assert getattr(web_servers, stop_route)(server_id, request, db)["success"]
        with Session(engine) as fresh:
            assert fresh.get(Server, server_id).panel_should_run is False


def test_setting_off_clears_intent_and_systemd_cannot_opt_in(engine):
    with Session(engine) as db:
        server = new_server(db, "dev", resume_on_panel_start=True, panel_should_run=True)
        panel_resume.set_panel_resume_policy(server, False, True)
        assert not server.panel_should_run and not server.resume_on_panel_start
        server.process_backend = "systemd"
        panel_resume.set_panel_resume_policy(server, True, True)
        assert not server.panel_should_run and not server.resume_on_panel_start
