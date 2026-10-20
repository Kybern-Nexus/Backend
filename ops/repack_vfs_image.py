"""Optional local VFS disk workaround; never publishes images or removes volumes.

Stop the selected new development container first. Default invocation is a dry run.
Repacking is for local development only and changes image identity/provenance.
"""

import argparse
import json
from pathlib import Path
import subprocess
import yaml

ROOT = Path(__file__).resolve().parents[1]
ALLOWED = {"elasticsearch", "grafana", "rabbitmq", "collector"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("service", choices=sorted(ALLOWED))
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    config = yaml.safe_load((ROOT / "compose.dev.yaml").read_text())
    source = config["services"][args.service]["image"]
    container = f"{config['name']}-{args.service}-1"
    target = f"martsplaza-local/{args.service}:vfs"
    if not args.execute:
        print(f"Dry run: repack stopped {container} into {target}; preserve volumes.")
        return
    state = json.loads(subprocess.check_output(["docker", "inspect", container]))[0]
    if (
        state["State"]["Running"]
        or state["Config"]["Labels"].get("com.docker.compose.service") != args.service
    ):
        raise SystemExit("Refusing: expected a stopped matching development container.")
    image = json.loads(subprocess.check_output(["docker", "image", "inspect", source]))[
        0
    ]
    if state["Image"] != image["Id"]:
        raise SystemExit(
            "Refusing: container does not use the selected upstream image."
        )
    image_config = image["Config"]
    command = ["docker", "import"]
    for key in ["Entrypoint", "Cmd"]:
        if image_config.get(key):
            command += ["--change", key.upper() + " " + json.dumps(image_config[key])]
    for key, directive in [
        ("User", "USER"),
        ("WorkingDir", "WORKDIR"),
        ("StopSignal", "STOPSIGNAL"),
    ]:
        if image_config.get(key):
            command += ["--change", directive + " " + image_config[key]]
    for value in image_config.get("Env") or []:
        key, value = value.split("=", 1)
        command += ["--change", "ENV " + key + "=" + json.dumps(value)]
    command += [
        "--change",
        "LABEL martsplaza.source=" + json.dumps(source),
        "-",
        target,
    ]
    export = subprocess.Popen(["docker", "export", container], stdout=subprocess.PIPE)
    result = subprocess.run(command, stdin=export.stdout, stdout=subprocess.DEVNULL)
    export.stdout.close()
    if export.wait() or result.returncode:
        raise SystemExit("Repack failed; original container/image retained.")
    override_path = ROOT / "compose.vfs.yaml"
    override = (
        yaml.safe_load(override_path.read_text())
        if override_path.exists()
        else {"services": {}}
    )
    override["services"][args.service] = {"image": target, "pull_policy": "never"}
    override.setdefault("x-repacked-sources", {})[args.service] = {
        "image": source,
        "id": image["Id"],
        "digests": image.get("RepoDigests", []),
    }
    override_path.write_text(yaml.safe_dump(override, sort_keys=False))
    subprocess.run(["docker", "rm", container], check=True, stdout=subprocess.DEVNULL)
    subprocess.run(
        ["docker", "image", "rm", source], check=True, stdout=subprocess.DEVNULL
    )
    print(
        f"Repacked {args.service}; use ignored compose.vfs.yaml. Do not publish this development derivative."
    )


if __name__ == "__main__":
    main()
