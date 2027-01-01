"""Tests for clone_route="fsx_api": the clone is created with the Amazon FSx
CreateVolume API and CloneConfiguration instead of the ONTAP REST API.

The FSx client is a MagicMock. The botocore pinned in requirements-dev.txt
(1.43.111) predates CloneConfiguration, so a Stubber on a real client would
reject the request shape; the model check is therefore mocked both ways, and
the "SDK too old" path is tested explicitly because that is what a Lambda
runtime with an older bundled SDK would hit.
"""

import json
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from botocore.exceptions import ClientError

sys.path.insert(0, str(Path(__file__).parent.parent))

from restore_verification import RestoreVerificationClient, RestoreVerificationError

FS_ID = "fs-0123456789abcdef0"
SVM_ID = "svm-0123456789abcdef0"
PARENT_ID = "fsvol-0123456789abcdef0"
SNAP_ID = "fsvolsnap-0123456789abcdef0"
CLONE_ID = "fsvol-0123456789abcdef1"


def _no_cifs() -> MagicMock:
    resp = MagicMock()
    resp.status = 200
    resp.data = json.dumps({"records": []}).encode()
    return resp


def _pages(**by_op):
    """get_paginator(op).paginate(...) returns the pages listed for op."""

    def get_paginator(op):
        paginator = MagicMock()
        paginator.paginate.return_value = by_op[op]
        return paginator

    return get_paginator


def _not_found(op: str) -> ClientError:
    return ClientError({"Error": {"Code": "S3AccessPointAttachmentNotFound"}}, op)


@pytest.fixture
def fsx_client():
    fsx = MagicMock()
    fsx.meta.service_model.shape_for.return_value.members = {"CloneConfiguration": object()}
    fsx.get_paginator.side_effect = _pages(
        describe_storage_virtual_machines=[
            {"StorageVirtualMachines": [{"Name": "svm-prod", "StorageVirtualMachineId": SVM_ID}]}
        ],
        describe_volumes=[
            {"Volumes": [
                {"Name": "other", "VolumeId": "fsvol-0123456789abcdef2"},
                {"Name": "vol_data", "VolumeId": PARENT_ID},
            ]}
        ],
        describe_snapshots=[
            {"Snapshots": [{"Name": "incident_response_1", "SnapshotId": SNAP_ID}]}
        ],
    )
    fsx.create_volume.return_value = {"Volume": {"VolumeId": CLONE_ID}}
    fsx.describe_volumes.return_value = {"Volumes": [{"VolumeId": CLONE_ID, "Lifecycle": "CREATED"}]}
    return fsx


@pytest.fixture
def s3_client():
    return MagicMock()


@pytest.fixture
def client(fsx_client, s3_client):
    c = RestoreVerificationClient(
        mgmt_ip="10.0.1.100",
        username="fsxadmin",
        password="test-password",
        file_system_id=FS_ID,
        fsx_client=fsx_client,
        s3_client=s3_client,
        clone_route="fsx_api",
    )
    c._http = MagicMock()
    c._http.request.return_value = _no_cifs()
    return c


@pytest.fixture
def fast_clock(monkeypatch):
    now = [0.0]
    monkeypatch.setattr("restore_verification.time.monotonic", lambda: now[0])
    monkeypatch.setattr(
        "restore_verification.time.sleep", lambda s: now.__setitem__(0, now[0] + s)
    )


def test_unknown_route_is_rejected(fsx_client, s3_client):
    with pytest.raises(ValueError, match="clone_route"):
        RestoreVerificationClient(
            mgmt_ip="10.0.1.100", username="u", password="p", file_system_id=FS_ID,
            fsx_client=fsx_client, s3_client=s3_client, clone_route="fsx",
        )


def test_default_route_is_unchanged(fsx_client, s3_client):
    c = RestoreVerificationClient(
        mgmt_ip="10.0.1.100", username="u", password="p", file_system_id=FS_ID,
        fsx_client=fsx_client, s3_client=s3_client,
    )
    assert c.clone_route == "ontap_rest"


class TestCreateCloneViaFsxApi:
    def test_names_resolve_to_ids_in_clone_configuration(self, client, fsx_client):
        info = client.create_clone_via_fsx_api(
            "svm-prod", "vol_data", "incident_response_1", clone_name="verify_x",
        )

        kwargs = fsx_client.create_volume.call_args.kwargs
        assert kwargs["VolumeType"] == "ONTAP"
        assert kwargs["Name"] == "verify_x"
        ontap = kwargs["OntapConfiguration"]
        assert ontap["StorageVirtualMachineId"] == SVM_ID
        assert ontap["JunctionPath"] == "/verify_x"
        assert ontap["CloneConfiguration"] == {"ParentVolumeId": PARENT_ID, "SnapshotId": SNAP_ID}
        assert info["fsvol_id"] == CLONE_ID
        assert info["clone_route"] == "fsx_api"
        assert info["ad_check"] == "not_applicable"

    def test_ontap_rest_is_used_only_for_the_ad_precheck(self, client):
        client.create_clone_via_fsx_api("svm-prod", "vol_data", "incident_response_1")
        methods = [c.args[0] for c in client._http.request.call_args_list]
        assert methods == ["GET"]

    def test_old_sdk_fails_before_any_fsx_call(self, client, fsx_client):
        fsx_client.meta.service_model.shape_for.return_value.members = {"JunctionPath": object()}
        with pytest.raises(RestoreVerificationError) as exc:
            client.create_clone_via_fsx_api("svm-prod", "vol_data", "incident_response_1")
        assert exc.value.step == "sdk_check"
        fsx_client.create_volume.assert_not_called()

    @pytest.mark.parametrize(
        ("svm", "volume", "snapshot", "missing"),
        [
            ("svm-other", "vol_data", "incident_response_1", "SVM"),
            ("svm-prod", "vol_missing", "incident_response_1", "Volume"),
            ("svm-prod", "vol_data", "snap_missing", "Snapshot"),
        ],
    )
    def test_unresolved_name_fails_without_creating(
        self, client, fsx_client, svm, volume, snapshot, missing,
    ):
        with pytest.raises(RestoreVerificationError, match=missing) as exc:
            client.create_clone_via_fsx_api(svm, volume, snapshot)
        assert exc.value.step == "fsx_id_resolve"
        fsx_client.create_volume.assert_not_called()

    def test_waits_until_created(self, client, fsx_client, fast_clock):
        fsx_client.describe_volumes.side_effect = [
            {"Volumes": [{"Lifecycle": "CREATING"}]},
            {"Volumes": [{"Lifecycle": "CREATING"}]},
            {"Volumes": [{"Lifecycle": "CREATED"}]},
        ]
        client.create_clone_via_fsx_api("svm-prod", "vol_data", "incident_response_1")
        assert fsx_client.describe_volumes.call_count == 3

    def test_failed_lifecycle_carries_the_clone_for_cleanup(self, client, fsx_client):
        fsx_client.describe_volumes.return_value = {
            "Volumes": [{"Lifecycle": "FAILED", "LifecycleTransitionReason": {"Message": "boom"}}]
        }
        with pytest.raises(RestoreVerificationError, match="boom") as exc:
            client.create_clone_via_fsx_api("svm-prod", "vol_data", "incident_response_1")
        assert exc.value.clone_info["fsvol_id"] == CLONE_ID

    def test_timeout_carries_the_clone_for_cleanup(self, client, fsx_client, fast_clock):
        fsx_client.describe_volumes.return_value = {"Volumes": [{"Lifecycle": "CREATING"}]}
        with pytest.raises(RestoreVerificationError, match="did not reach CREATED") as exc:
            client.create_clone_via_fsx_api("svm-prod", "vol_data", "incident_response_1")
        assert exc.value.clone_info["fsvol_id"] == CLONE_ID


class TestVerifySnapshotFsxRoute:
    def _available_ap(self, fsx_client):
        fsx_client.describe_s3_access_point_attachments.side_effect = [
            {"S3AccessPointAttachments": [
                {"Lifecycle": "AVAILABLE", "S3AccessPoint": {"ResourceARN": "arn:aws:s3:::ap/t"}}
            ]},
            _not_found("DescribeS3AccessPointAttachments"),  # cleanup: detach finished
        ]

    def test_clean_run_attaches_by_id_and_deletes_through_fsx(
        self, client, fsx_client, s3_client,
    ):
        self._available_ap(fsx_client)
        s3_client.get_paginator.return_value.paginate.return_value = [
            {"Contents": [{"Key": f"f{i}.docx"} for i in range(10)]}
        ]

        result = client.verify_snapshot("svm-prod", "vol_data", "incident_response_1", "vpc-1")

        assert result.verdict == "clean"
        assert result.cleaned_up is True
        attach = fsx_client.create_and_attach_s3_access_point.call_args.kwargs
        assert attach["OntapConfiguration"]["VolumeId"] == CLONE_ID
        fsx_client.delete_volume.assert_called_once_with(
            VolumeId=CLONE_ID, OntapConfiguration={"SkipFinalBackup": True},
        )
        assert all(c.args[0] == "GET" for c in client._http.request.call_args_list)

    def test_clone_that_never_reached_created_is_still_deleted(
        self, client, fsx_client, fast_clock,
    ):
        fsx_client.describe_volumes.return_value = {"Volumes": [{"Lifecycle": "CREATING"}]}

        result = client.verify_snapshot("svm-prod", "vol_data", "incident_response_1", "vpc-1")

        assert result.verdict == "error"
        assert "clone_create" in result.reason
        fsx_client.delete_volume.assert_called_once()
        fsx_client.create_and_attach_s3_access_point.assert_not_called()

    def test_clone_is_kept_while_the_access_point_is_still_deleting(
        self, client, fsx_client, s3_client, fast_clock,
    ):
        attached = {"S3AccessPointAttachments": [
            {"Lifecycle": "AVAILABLE", "S3AccessPoint": {"ResourceARN": "arn:aws:s3:::ap/t"}}
        ]}
        fsx_client.describe_s3_access_point_attachments.return_value = attached
        s3_client.get_paginator.return_value.paginate.return_value = [{"Contents": []}]

        result = client.verify_snapshot("svm-prod", "vol_data", "incident_response_1", "vpc-1")

        assert result.cleaned_up is False
        fsx_client.delete_volume.assert_not_called()
