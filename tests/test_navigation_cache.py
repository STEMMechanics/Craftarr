from zipfile import ZipFile

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import plugin_manager
from app.static_assets import VersionedStaticFiles


def test_only_versioned_bundles_get_longer_browser_cache(tmp_path):
    (tmp_path / "app.js").write_text("/* public JS */")
    (tmp_path / "other.js").write_text("/* not a designated bundle */")
    app = FastAPI()
    app.mount("/static", VersionedStaticFiles(directory=tmp_path))
    client = TestClient(app)
    bundled = client.get("/static/app.js?v=1")
    assert bundled.headers["cache-control"] == "public, max-age=300"
    revalidated = client.get("/static/app.js?v=1", headers={"If-None-Match": bundled.headers["etag"]})
    assert revalidated.status_code == 304
    assert revalidated.headers["cache-control"] == bundled.headers["cache-control"]
    assert "cache-control" not in client.get("/static/app.js").headers
    assert "cache-control" not in client.get("/static/other.js?v=1").headers


def test_plugin_descriptor_cache_does_not_share_mutable_dict_or_stale_file(tmp_path, monkeypatch):
    reads = 0
    read = plugin_manager._read_plugin_descriptor

    def count(*args):
        nonlocal reads
        reads += 1
        return read(*args)

    monkeypatch.setattr(plugin_manager, "_read_plugin_descriptor", count)

    def write(path, version):
        with ZipFile(path, "w") as jar:
            jar.writestr("plugin.yml", f"name: Example\nversion: {version}\n")

    path = tmp_path / "example.jar"
    write(path, "1")
    plugin_manager.read_plugin_yml(path)["version"] = "modified"
    assert plugin_manager.read_plugin_yml(path)["version"] == "1"
    assert reads == 1
    replacement = tmp_path / "replacement.jar"
    write(replacement, "2")
    replacement.replace(path)
    assert plugin_manager.read_plugin_yml(path)["version"] == "2"
    assert reads == 2
