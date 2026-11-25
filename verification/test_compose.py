"""Protect development isolation, persistent data and the 8 GiB resource envelope."""

from pathlib import Path
import re
import yaml

CONFIG = yaml.safe_load(
    (Path(__file__).resolve().parents[1] / "compose.dev.yaml").read_text()
)


def test_services_are_pinned_or_built_locally():
    for service in CONFIG["services"].values():
        if "build" not in service:
            image = service["image"]
            assert "@sha256:" in image or re.search(r":v?\d+\.\d+\.\d+(?:-|$)", image)


def test_ports_are_loopback_only():
    for service in CONFIG["services"].values():
        for port in service.get("ports", []):
            # Validate the default bind without changing owner-selected host ports.
            host = port.split(":", 1)[0]
            if port.startswith("${MP_BIND_HOST:-"):
                host = port.split("}", 1)[0].split(":-", 1)[1]
            assert host == "127.0.0.1"


def test_resource_caps_leave_host_headroom():
    total = 0
    for service in CONFIG["services"].values():
        limit = service["mem_limit"]
        assert limit.endswith("m")
        total += int(limit[:-1]) * 1024**2
    assert total <= 6 * 1024**3  # 2 GiB minimum for host/dev tools in this workspace.


def test_existing_database_volumes_preserved():
    assert CONFIG["volumes"]["backend-postgres-data"]["name"] == "backend-postgres-data"
    assert CONFIG["volumes"]["backend-redis-data"]["name"] == "backend-redis-data"
    assert (
        "backend-postgres-data:/var/lib/postgresql/data"
        in CONFIG["services"]["postgres"]["volumes"]
    )


def test_application_waits_for_migration_and_does_not_import_developer_env():
    assert (
        CONFIG["services"]["api"]["depends_on"]["migrate"]["condition"]
        == "service_completed_successfully"
    )
    for service in CONFIG["services"].values():
        assert "env_file" not in service
    assert CONFIG["services"]["api"]["environment"]["DB_HOST"].startswith(
        "${MP_DB_HOST"
    )
    assert CONFIG["services"]["worker"]["environment"]["BROKER_URL"].startswith(
        "${MP_BROKER_URL"
    )


def test_local_credentials_are_private_and_never_overwritten(tmp_path):
    from scripts.init_compose import initialize

    path = tmp_path / ".env.compose"
    assert initialize(path)
    original = path.read_bytes()
    assert path.stat().st_mode & 0o777 == 0o600
    assert not initialize(path)
    assert path.read_bytes() == original


def test_search_and_media_overrides_reach_every_application_process():
    for name in ["api", "worker", "dispatcher", "indexer"]:
        env = CONFIG["services"][name]["environment"]
        for key in [
            "SEARCH_URL",
            "SEARCH_INDEX",
            "SEARCH_API_KEY",
            "MEDIA_DRIVER",
            "MEDIA_PUBLIC_ORIGIN",
            "MEDIA_PUBLIC_BUCKET",
            "MEDIA_S3_ENDPOINT",
            "MEDIA_S3_ACCESS_KEY",
            "MEDIA_S3_SECRET_KEY",
        ]:
            assert env[key].startswith("${MP_" + key + ":-")
        assert env["AWS_DEFAULT_REGION"].startswith("${MP_MEDIA_S3_REGION")
    assert (
        CONFIG["services"]["indexer"]["depends_on"]["elasticsearch"]["condition"]
        == "service_healthy"
    )
    assert "public-media:/app/var/public-media" in CONFIG["services"]["api"]["volumes"]


def test_all_services_bound_local_logs_to_prevent_dependency_disk_exhaustion():
    for name, service in CONFIG["services"].items():
        logging = service.get("logging", {})
        assert logging.get("driver") == "json-file", name
        options = logging.get("options", {})
        assert options.get("max-size") == "10m", name
        assert options.get("max-file") == "3", name
        assert options.get("mode") == "non-blocking", name
        assert options.get("max-buffer-size") == "1m", name


def test_independent_lane_workers_share_config_without_changing_critical_subscription():
    names = [
        "api",
        "dispatcher",
        "indexer",
        "worker",
        "worker-dialogue",
        "worker-notifications",
        "worker-search",
    ]
    for name in names:
        env = CONFIG["services"][name]["environment"]
        for field in [
            "DIALOGUE_QUEUE_SUFFIX",
            "NOTIFICATION_QUEUE_SUFFIX",
            "SEARCH_QUEUE_SUFFIX",
        ]:
            assert env[field].startswith("${MP_" + field + ":-")
    for lane in ["dialogue", "notifications", "search"]:
        service = CONFIG["services"]["worker-" + lane]
        assert service["environment"]["WORKER_ROLE"] == lane
        assert service["command"] != CONFIG["services"]["worker"]["command"]
        assert "--pool=solo" in service["command"]
        assert service["mem_limit"] == "256m"
