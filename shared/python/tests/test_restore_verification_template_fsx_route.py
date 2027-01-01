"""Tests for CloneRoute=fsx_api in shared/templates/restore-verification.yaml.

The template's Lambda functions are inline (Code.ZipFile), so the Python module's
tests do not exercise them. These tests take the inline source out of the
template with the same locator that shared/scripts/sync-inline-lambda.py uses,
run it against a mocked FSx client, and check that the state machine wires the
route: CreateFlexClone -> CloneRouteChoice -> CreateCloneViaFsxApi ->
WaitForCloneCreated -> AttachAccessPoint, with failures reaching cleanup.
"""

from __future__ import annotations

import importlib.util
import json
import re
import sys
import textwrap
import types
from pathlib import Path
from unittest.mock import MagicMock

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
TEMPLATE = REPO_ROOT / "shared" / "templates" / "restore-verification.yaml"
SYNC_SCRIPT = REPO_ROOT / "shared" / "scripts" / "sync-inline-lambda.py"

SVM_ID = "svm-0123456789abcdef0"
PARENT_ID = "fsvol-0123456789abcdef0"
SNAP_ID = "fsvolsnap-0123456789abcdef0"
CLONE_ID = "fsvol-0123456789abcdef1"


def _sync():
    spec = importlib.util.spec_from_file_location("sync_inline_lambda_rv", SYNC_SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _inline_source(resource: str) -> str:
    lines = TEMPLATE.read_text(encoding="utf-8").splitlines(True)
    block = _sync().locate(lines, resource)
    assert block is not None, f"no inline ZipFile for {resource}"
    return textwrap.dedent(block.body)


def _load(resource: str, fsx: MagicMock, monkeypatch) -> types.ModuleType:
    fake_boto3 = types.ModuleType("boto3")
    fake_boto3.client = lambda service, **_: fsx
    monkeypatch.setitem(sys.modules, "boto3", fake_boto3)
    module = types.ModuleType(f"inline_{resource}")
    exec(compile(_inline_source(resource), resource, "exec"), module.__dict__)  # noqa: S102
    return module


def _pages(**by_op):
    def get_paginator(op):
        paginator = MagicMock()
        paginator.paginate.return_value = by_op[op]
        return paginator

    return get_paginator


@pytest.fixture
def fsx():
    client = MagicMock()
    client.meta.service_model.shape_for.return_value.members = {"CloneConfiguration": object()}
    client.get_paginator.side_effect = _pages(
        describe_storage_virtual_machines=[
            {"StorageVirtualMachines": [{"Name": "svm-prod", "StorageVirtualMachineId": SVM_ID}]}
        ],
        describe_volumes=[{"Volumes": [{"Name": "vol_data", "VolumeId": PARENT_ID}]}],
        describe_snapshots=[{"Snapshots": [{"Name": "incident_1", "SnapshotId": SNAP_ID}]}],
    )
    client.create_volume.return_value = {"Volume": {"VolumeId": CLONE_ID}}
    return client


@pytest.fixture
def event():
    return {
        "svm_name": "svm-prod", "volume_name": "vol_data", "snapshot_name": "incident_1",
        "vpc_id": "vpc-0123456789abcdef0", "clone_route": "fsx_api", "ad_check": "verified",
    }


class TestCreateCloneViaFsxApiInline:
    def test_creates_clone_from_resolved_ids(self, fsx, event, monkeypatch):
        monkeypatch.setenv("FILE_SYSTEM_ID", "fs-0123456789abcdef0")
        out = _load("CreateCloneViaFsxApiFunction", fsx, monkeypatch).lambda_handler(event, None)

        ontap = fsx.create_volume.call_args.kwargs["OntapConfiguration"]
        assert ontap["StorageVirtualMachineId"] == SVM_ID
        assert ontap["CloneConfiguration"] == {"ParentVolumeId": PARENT_ID, "SnapshotId": SNAP_ID}
        assert ontap["JunctionPath"] == f"/{out['clone_name']}"
        assert out["fsvol_id"] == CLONE_ID
        assert out["vpc_id"] == event["vpc_id"]  # passthrough for AttachAccessPoint

    def test_old_sdk_fails_before_any_call(self, fsx, event, monkeypatch):
        monkeypatch.setenv("FILE_SYSTEM_ID", "fs-0123456789abcdef0")
        fsx.meta.service_model.shape_for.return_value.members = {"JunctionPath": object()}
        module = _load("CreateCloneViaFsxApiFunction", fsx, monkeypatch)
        with pytest.raises(RuntimeError, match="1.44.10"):
            module.lambda_handler(event, None)
        fsx.get_paginator.assert_not_called()
        fsx.create_volume.assert_not_called()

    def test_unknown_snapshot_creates_nothing(self, fsx, event, monkeypatch):
        monkeypatch.setenv("FILE_SYSTEM_ID", "fs-0123456789abcdef0")
        module = _load("CreateCloneViaFsxApiFunction", fsx, monkeypatch)
        with pytest.raises(module.CloneSourceNotFound):
            module.lambda_handler({**event, "snapshot_name": "missing"}, None)
        fsx.create_volume.assert_not_called()


class TestWaitForCloneCreatedInline:
    @pytest.mark.parametrize(("lifecycle", "error"), [
        ("CREATING", "FsxDiscoveryPending"),
        ("FAILED", "CloneCreateFailed"),
        ("MISCONFIGURED", "CloneCreateFailed"),
    ])
    def test_non_created_states_raise(self, fsx, event, monkeypatch, lifecycle, error):
        monkeypatch.setenv("FILE_SYSTEM_ID", "fs-0123456789abcdef0")
        fsx.describe_volumes.return_value = {"Volumes": [{"Lifecycle": lifecycle}]}
        module = _load("WaitForFsxDiscoveryFunction", fsx, monkeypatch)
        with pytest.raises(getattr(module, error)):
            module.lambda_handler({**event, "fsvol_id": CLONE_ID}, None)

    def test_created_passes_through_without_listing(self, fsx, event, monkeypatch):
        monkeypatch.setenv("FILE_SYSTEM_ID", "fs-0123456789abcdef0")
        fsx.describe_volumes.return_value = {"Volumes": [{"Lifecycle": "CREATED"}]}
        module = _load("WaitForFsxDiscoveryFunction", fsx, monkeypatch)
        out = module.lambda_handler({**event, "fsvol_id": CLONE_ID}, None)
        assert out["fsvol_id"] == CLONE_ID
        fsx.describe_volumes.assert_called_once_with(VolumeIds=[CLONE_ID])


class TestCreateFlexCloneInlineOnFsxRoute:
    def test_runs_only_the_ad_precheck(self, fsx, monkeypatch):
        monkeypatch.setenv("CLONE_ROUTE", "fsx_api")
        monkeypatch.setitem(sys.modules, "urllib3", MagicMock())
        module = _load("CreateCloneFunction", fsx, monkeypatch)
        calls = []
        module._request = lambda method, path, body=None: calls.append(method) or {"records": []}

        out = module.lambda_handler(
            {"svm_name": "svm-prod", "volume_name": "vol_data", "snapshot_name": "s"}, None,
        )

        assert out["clone_route"] == "fsx_api"
        assert calls == ["GET"]  # CIFS lookup only; no POST /storage/volumes


def _definition() -> dict:
    text = TEMPLATE.read_text(encoding="utf-8")
    start = text.index("DefinitionString: !Sub |")
    body = textwrap.dedent(text[start:].split("\n", 1)[1].split("\nOutputs:", 1)[0])
    body = re.sub(r"\$\{[A-Za-z0-9.]+\}", "0", body)  # ${Fn.Arn} -> string, ${Seconds} -> number
    body = body.replace('"Resource": 0', '"Resource": "arn"')
    return json.loads(body)


def test_clone_permissions_exist_only_for_the_fsx_route():
    text = TEMPLATE.read_text(encoding="utf-8")
    block = text.split("  FsxApiClonePolicy:\n", 1)[1].split("\n  # ====", 1)[0]
    assert "Condition: UseFsxApiRoute" in block
    for action in ("fsx:CreateVolume", "fsx:TagResource", "fsx:DescribeSnapshots",
                   "fsx:DescribeStorageVirtualMachines"):
        assert action in block
    assert "fsx:CreateVolume" not in text.split("  FsxApiClonePolicy:\n", 1)[0]


class TestStateMachineWiring:
    def test_route_choice_and_fsx_states(self):
        states = _definition()["States"]
        assert states["CreateFlexClone"]["Next"] == "CloneRouteChoice"
        choice = states["CloneRouteChoice"]
        assert choice["Choices"][0]["StringEquals"] == "fsx_api"
        assert choice["Choices"][0]["Next"] == "CreateCloneViaFsxApi"
        assert choice["Default"] == "WaitForFsxSync"
        assert states["CreateCloneViaFsxApi"]["Next"] == "WaitForCloneCreated"
        assert states["WaitForCloneCreated"]["Next"] == "AttachAccessPoint"
        assert states["WaitForCloneCreated"]["Catch"][0]["Next"] == "CleanupAfterError"

    def test_every_transition_target_exists(self):
        states = _definition()["States"]
        targets = set()
        for state in states.values():
            targets.update(filter(None, [state.get("Next"), state.get("Default")]))
            targets.update(c["Next"] for c in state.get("Choices", []))
            targets.update(c["Next"] for c in state.get("Catch", []))
        assert targets <= set(states)
