"""Remember an opted-in panel-owned server's intended power state."""

import logging

from .processes import server_status, start_server

logger = logging.getLogger(__name__)


def remember_panel_intent(server, running: bool) -> bool:
    """Record a panel-issued start or stop, without changing systemd policy.

    The caller commits along with the rest of the lifecycle action. Internal
    update/restart stops intentionally do not call this function.
    """
    if server.process_backend != "subprocess" or not server.resume_on_panel_start:
        return False
    server.panel_should_run = running
    return True


def set_panel_resume_policy(server, enabled: bool, running: bool) -> None:
    """Seed the intent from the current state only when opting in."""
    if server.process_backend != "subprocess" or not enabled:
        server.resume_on_panel_start = False
        server.panel_should_run = False
    elif not server.resume_on_panel_start:
        server.resume_on_panel_start = True
        server.panel_should_run = running


def resume_panel_servers(db, servers) -> None:
    """Run once after instance registration, not as a crash-restart loop."""
    for server in servers:
        if not (
            server.enabled
            and server.process_backend == "subprocess"
            and server.resume_on_panel_start
            and server.panel_should_run
        ):
            continue
        name = server.name
        try:
            if server_status(server.id).get("running"):
                continue
            pid = start_server(
                server.id, server.directory, server.memory, server.jar_name,
                server.java_args, server.min_memory, server.java_path,
            )
            server.plugins_dirty = False
            server.plugin_session_pid = pid
            db.commit()
            logger.info("Resumed panel-owned server %s (PID %s)", name, pid)
        except Exception:
            # A missing jar, port conflict or invalid Java path must not
            # prevent Craftarr or the remaining instances from starting.
            db.rollback()
            logger.exception("Could not resume panel-owned server %s", name)
