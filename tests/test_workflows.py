"""Release and CI permissions are part of the project's security boundary."""

from __future__ import annotations

import re
from pathlib import Path

WORKFLOWS = Path(__file__).resolve().parents[1] / ".github" / "workflows"


def test_external_actions_are_pinned_and_checkouts_drop_credentials():
    for workflow in WORKFLOWS.glob("*.yml"):
        text = workflow.read_text(encoding="utf-8")
        for action in re.findall(r"^\s*- uses: (.+)$", text, re.MULTILINE):
            assert re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+@[0-9a-f]{40}(?:\s+#.*)?", action), (
                workflow,
                action,
            )
        for checkout in re.finditer(r"^\s*- uses: actions/checkout@.*(?:\n(?!\s*- ).*)*", text, re.MULTILINE):
            assert "persist-credentials: false" in checkout.group(), workflow


def test_release_checks_tag_version_and_main_ancestry_before_building():
    release = (WORKFLOWS / "release.yml").read_text(encoding="utf-8")
    assert "git merge-base --is-ancestor" in release
    assert "git rev-parse HEAD" in release and "git rev-parse origin/main" in release
    assert "GITHUB_REF_NAME" in release and "pyproject.toml" in release
    assert "id-token: write" in release and "environment: pypi" in release


def test_workflows_do_not_use_actions_with_a_deprecated_node20_runtime():
    deprecated = (
        "actions/checkout@11d5960a326750d5838078e36cf38b85af677262",
        "actions/setup-python@a26af69be951a213d495a4c3e4e4022e16d87065",
    )
    for workflow in WORKFLOWS.glob("*.yml"):
        text = workflow.read_text(encoding="utf-8")
        assert all(action not in text for action in deprecated), workflow


def test_registry_publisher_uses_reviewed_main_and_verified_publisher_only():
    workflow = (WORKFLOWS / "mcp-registry.yml").read_text()
    assert "workflow_dispatch:" in workflow and "pull_request" not in workflow
    assert "github.ref == 'refs/heads/main'" in workflow
    assert "github.repository == 'jackpas23/pitstop'" in workflow
    assert "id-token: write" in workflow and "contents: write" not in workflow
    assert re.search(r"[a-f0-9]{64}  publisher.tar.gz", workflow)
    steps = [
        "pypi.org/",
        "sha256sum -c",
        "tar -xzf",
        "mcp-publisher validate",
        "login github-oidc",
        "mcp-publisher publish",
    ]
    assert [workflow.index(s) for s in steps] == sorted(workflow.index(s) for s in steps)
