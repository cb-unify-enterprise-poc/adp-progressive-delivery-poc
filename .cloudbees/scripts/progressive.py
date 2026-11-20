#!/usr/bin/env python3
"""Simulation-only contract for the ADP progressive delivery workflow.

This placeholder models the state transitions and CloudBees outputs used by
the workflow. It performs no network calls and makes no cluster changes. It
must be replaced before MODE=real is used.
"""

from __future__ import annotations

import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


STATE_FILE = Path(os.environ.get("STATE_FILE", ".progressive/state.json"))
OUTPUT_FILE = os.environ.get("CLOUDBEES_OUTPUTS", "")


def now() -> str:
    return datetime.now(timezone.utc).strftime("%H:%M:%S UTC")


def require_simulation() -> None:
    mode = os.environ.get("MODE", "simulation").strip().lower()
    if mode != "simulation":
        raise RuntimeError(
            "The placeholder progressive.py supports simulation only. "
            "Install the tested cluster implementation before setting MODE=real."
        )


def output(name: str, value: Any) -> None:
    """Write an output using the CloudBees output-directory convention."""

    if not OUTPUT_FILE:
        print(f"OUTPUT {name}={value}")
        return

    path = Path(OUTPUT_FILE)
    text = str(value)

    # CloudBees exposes CLOUDBEES_OUTPUTS as a directory. Each output must be
    # written to a separate file named after the output.
    if path.is_dir():
        destination = path / name
        destination.write_text(text, encoding="utf-8")
        return

    # Fallback for running the script outside CloudBees with a single
    # GitHub-style output file.
    path.parent.mkdir(parents=True, exist_ok=True)

    with path.open("a", encoding="utf-8") as handle:
        if "\n" in text:
            marker = f"CLOUDBEES_{name.upper().replace('-', '_')}_EOF"
            handle.write(f"{name}<<{marker}\n{text}\n{marker}\n")
        else:
            handle.write(f"{name}={text}\n")


def save(state: dict[str, Any]) -> None:
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(
        json.dumps(state, separators=(",", ":")),
        encoding="utf-8",
    )


def load() -> dict[str, Any]:
    if STATE_FILE.exists():
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))

    raw = os.environ.get("STATE_JSON", "").strip()

    if raw:
        state = json.loads(raw)
        save(state)
        return state

    raise RuntimeError(f"Progressive state was not found at {STATE_FILE}")


def artifact_leaf(value: Any, path: list[str] | None = None):
    path = path or []

    if isinstance(value, dict):
        if "id" in value and value.get("deploy", True) is True:
            return path, value

        for key, child in value.items():
            found = artifact_leaf(child, path + [str(key)])

            if found:
                return found

    elif isinstance(value, list):
        for index, child in enumerate(value):
            found = artifact_leaf(child, path + [str(index)])

            if found:
                return found

    return None


def safe_name(value: str) -> str:
    cleaned = re.sub(r"[^a-z0-9-]+", "-", value.lower()).strip("-")
    return cleaned[:53] or "progressive-demo"


def version_from_url(url: str) -> str:
    tail = url.rsplit("/", 1)[-1]
    return tail.rsplit(":", 1)[-1] if ":" in tail else "0.0.0"


def command_manifest() -> None:
    require_simulation()

    raw = os.environ.get("RELEASE_MANIFEST", "").strip()

    if not raw:
        raise RuntimeError("RELEASE_MANIFEST is required")

    manifest = json.loads(raw)
    found = artifact_leaf(manifest)

    if not found:
        raise RuntimeError(
            "No deployable artifact with an id was found in the release manifest"
        )

    path, artifact = found
    url = str(artifact.get("url", ""))

    component = path[0] if path else "progressive-demo"
    artifact_name = path[-1] if path else component
    version = str(artifact.get("version") or version_from_url(url))

    strategy = os.environ.get("STRATEGY", "rolling").strip().lower()

    if strategy not in {"rolling", "bluegreen", "canary"}:
        raise RuntimeError(f"Unsupported strategy: {strategy}")

    state = {
        "mode": "simulation",
        "component": component,
        "artifact_name": artifact_name,
        "artifact_id": str(artifact["id"]),
        "artifact_url": url,
        "release": safe_name(component),
        "candidate_version": version,
        "previous_version": "previous-known-good",
        "live_version": "previous-known-good",
        "environment": os.environ.get("TARGET_ENVIRONMENT", "unknown"),
        "namespace": os.environ.get(
            "NAMESPACE",
            "cloudbees-rollouts-poc",
        ),
        "strategy": strategy,
        "phase": "Planned",
        "outcome": "Planned",
        "traffic_on_candidate": "0%",
        "promoted": False,
        "rolled_back": False,
        "events": [
            f"{now()} selected artifact {artifact_name} {version}"
        ],
    }

    save(state)

    output("artifact-id", state["artifact_id"])
    output("artifact-name", artifact_name)
    output("component-name", component)
    output("version", version)

    print(
        f"Selected {artifact_name} {version} "
        f"for {strategy} simulation"
    )


def command_setup() -> None:
    require_simulation()

    state = load()
    state["events"].append(
        f"{now()} simulation prerequisites validated; "
        "no cluster login performed"
    )

    save(state)

    print(
        "Simulation mode confirmed. "
        "No Kubernetes credentials are required."
    )


def command_plan() -> None:
    require_simulation()

    state = load()
    state["phase"] = "Planned"
    state["events"].append(
        f"{now()} planned {state['strategy']} deployment to "
        f"{state['environment']}/{state['namespace']}"
    )

    save(state)

    print(json.dumps(state, indent=2))


def command_start() -> None:
    require_simulation()

    state = load()
    state["phase"] = "Progressing"
    state["outcome"] = "In progress"
    state["events"].append(
        f"{now()} started simulated rollout of "
        f"{state['candidate_version']}"
    )

    save(state)

    print("Simulated rollout started")


def command_watch() -> None:
    require_simulation()

    state = load()

    fail = (
        os.environ.get("FAIL_HEALTH", "false").strip().lower()
        == "true"
    )

    if fail:
        state["phase"] = "Degraded"
        state["outcome"] = "Health verification failed"
        state["events"].append(
            f"{now()} simulated health check failed"
        )

        save(state)

        output("needs-approval", "false")
        output(
            "state",
            json.dumps(state, separators=(",", ":")),
        )

        raise RuntimeError("Simulated health failure")

    if state["strategy"] == "rolling":
        state["phase"] = "Healthy"
        state["outcome"] = "Promoted"
        state["live_version"] = state["candidate_version"]
        state["traffic_on_candidate"] = "100%"
        state["promoted"] = True

        needs_approval = "false"

        state["events"].append(
            f"{now()} rolling deployment completed automatically"
        )

    else:
        state["phase"] = "Paused"
        state["outcome"] = "Awaiting approval"

        state["traffic_on_candidate"] = (
            "0%" if state["strategy"] == "bluegreen" else "33%"
        )

        needs_approval = "true"

        state["events"].append(
            f"{now()} candidate is ready; "
            "rollout paused for Promote or Abort"
        )

    save(state)

    output("needs-approval", needs_approval)
    output(
        "state",
        json.dumps(state, separators=(",", ":")),
    )

    print(f"Rollout phase: {state['phase']}")


def decision_value(raw: str) -> str:
    raw = raw.strip()

    if not raw:
        return "Promote"

    try:
        parsed = json.loads(raw)

        if isinstance(parsed, dict):
            return str(parsed.get("decision", "Promote"))

    except json.JSONDecodeError:
        pass

    match = re.search(
        r"decision\s*[:=]\s*[\"']?([A-Za-z]+)",
        raw,
        re.IGNORECASE,
    )

    return match.group(1) if match else raw


def command_decide() -> None:
    require_simulation()

    state = load()

    decision = decision_value(
        os.environ.get("APPROVAL_INPUTS", "Promote")
    ).strip().lower()

    state["events"].append(
        f"{now()} approver decision: {decision.title()}"
    )

    if decision == "promote":
        state["phase"] = "Healthy"
        state["outcome"] = "Promoted"
        state["live_version"] = state["candidate_version"]
        state["traffic_on_candidate"] = "100%"
        state["promoted"] = True

        save(state)

        print("Simulated rollout promoted")
        return

    if decision == "abort":
        state["phase"] = "Aborting"
        state["outcome"] = "Aborted by approver"
        state["promoted"] = False

        save(state)

        raise RuntimeError("Approver selected Abort")

    raise RuntimeError(f"Unknown approval decision: {decision}")


def command_revert() -> None:
    require_simulation()

    state = load()

    state["phase"] = "Healthy"
    state["outcome"] = "Rolled back"
    state["live_version"] = state["previous_version"]
    state["traffic_on_candidate"] = "0%"
    state["promoted"] = False
    state["rolled_back"] = True

    state["events"].append(
        f"{now()} simulated rollback restored "
        f"{state['previous_version']}"
    )

    save(state)

    print("Simulated rollback completed")


def command_summary() -> None:
    require_simulation()

    state = load()

    events = "\n".join(
        f"- {event}" for event in state.get("events", [])
    )

    markdown = f"""## Deployment outcome: {state['outcome']}

> **Simulation only:** No Kubernetes or OpenShift resources were changed.

| Field | Value |
|---|---|
| Mode | `{state['mode']}` |
| Component | `{state['component']}` |
| Artifact | `{state['artifact_name']}` |
| Strategy | `{state['strategy']}` |
| Candidate version | `{state['candidate_version']}` |
| Live version after this activity | `{state['live_version']}` |
| Environment | `{state['environment']}` |
| Namespace | `{state['namespace']}` |
| Traffic on candidate | `{state['traffic_on_candidate']}` |
| Rollout phase | `{state['phase']}` |
| Rolled back | `{str(state['rolled_back']).lower()}` |

### Simulated events

{events}
"""

    output("markdown", markdown)
    output(
        "promoted",
        str(bool(state.get("promoted"))).lower(),
    )

    print(markdown)


COMMANDS = {
    "manifest": command_manifest,
    "setup": command_setup,
    "plan": command_plan,
    "start": command_start,
    "watch": command_watch,
    "decide": command_decide,
    "revert": command_revert,
    "summary": command_summary,
}


def main() -> int:
    if len(sys.argv) != 2 or sys.argv[1] not in COMMANDS:
        print(
            f"Usage: {Path(sys.argv[0]).name} "
            f"<{'|'.join(COMMANDS)}>",
            file=sys.stderr,
        )
        return 2

    try:
        COMMANDS[sys.argv[1]]()
        return 0

    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
