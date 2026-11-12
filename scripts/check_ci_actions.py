"""Require immutable upstream action commits in every workflow using a YAML parser."""

import re
import sys
from pathlib import Path

import yaml

PIN = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_./-]+)?@[a-f0-9]{40}")


def violations(source):
    """Inspect YAML keys, including quoted/flow mappings and reusable workflows.

    Report line numbers only; never print potentially sensitive source values.
    Invalid YAML/duplicate keys fail closed. Aliases are visited once.
    """
    try:
        root = yaml.compose(source, Loader=yaml.SafeLoader)
    except yaml.YAMLError:
        return [1]
    invalid, visited = [], set()

    def visit(node):
        if node is None or id(node) in visited:
            return
        visited.add(id(node))
        if isinstance(node, yaml.MappingNode):
            keys = set()
            for key, value in node.value:
                if not isinstance(key, yaml.ScalarNode) or key.value in keys:
                    invalid.append(key.start_mark.line + 1)
                else:
                    keys.add(key.value)
                    if key.value == "uses" and (
                        not isinstance(value, yaml.ScalarNode)
                        or not PIN.fullmatch(value.value)
                    ):
                        invalid.append(key.start_mark.line + 1)
                visit(value)
        elif isinstance(node, yaml.SequenceNode):
            for child in node.value:
                visit(child)

    visit(root)
    return sorted(set(invalid))


def main():
    paths = [Path(p) for p in sys.argv[1:]] or sorted(
        p for p in Path(".github/workflows").glob("*") if p.suffix in {".yml", ".yaml"}
    )
    if not paths:
        print("No workflow files found", file=sys.stderr)
        return 1
    failed = False
    for path in paths:
        for number in violations(path.read_text()):
            print(
                f"{path}:{number}: action must use a full upstream commit SHA",
                file=sys.stderr,
            )
            failed = True
    if not failed:
        print(f"Immutable action references verified in {len(paths)} workflow(s)")
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
