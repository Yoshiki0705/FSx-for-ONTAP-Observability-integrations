#!/bin/bash
# =============================================================================
# build-boto3-layer.sh — Package boto3/botocore as a Lambda layer for
# CloneRoute=fsx_api in shared/templates/restore-verification.yaml
#
# CreateVolume CloneConfiguration is in botocore 1.44.10 (2026-11-23) and
# later. The Lambda Python runtimes bundled botocore 1.43.127 when checked on
# 2027-01-01 in ap-northeast-1, so the function that calls CreateVolume needs
# a newer SDK from a layer. The layer is attached only to that function.
#
# Usage:
#   bash shared/python/build-boto3-layer.sh            # builds the zip
#   BOTO3_VERSION=1.45.11 bash shared/python/build-boto3-layer.sh
#   # Output: shared/python/dist/boto3-clone-configuration-layer.zip
#
# Publish, then pass the LayerVersionArn as Boto3LayerArn:
#   aws lambda publish-layer-version \
#     --layer-name fsxn-boto3-clone-configuration \
#     --zip-file fileb://shared/python/dist/boto3-clone-configuration-layer.zip \
#     --compatible-runtimes python3.12 \
#     --query LayerVersionArn --output text
#
# The build fails unless the packaged botocore actually has CloneConfiguration,
# so a pin that is too old cannot produce a layer that deploys and then fails
# at run time.
# =============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DIST_DIR="${SCRIPT_DIR}/dist"
BUILD_DIR="${DIST_DIR}/boto3-layer-build"
LAYER_ZIP="${DIST_DIR}/boto3-clone-configuration-layer.zip"
# The version the Adoption Playbook used for its CreateVolume clone measurements.
BOTO3_VERSION="${BOTO3_VERSION:-1.45.11}"
# boto3 accepts a range of botocore releases, so botocore is pinned as well;
# the two are released with the same version number.
BOTOCORE_VERSION="${BOTOCORE_VERSION:-${BOTO3_VERSION}}"
PYTHON="${PYTHON:-python3}"

rm -rf "${BUILD_DIR}" "${LAYER_ZIP}"
mkdir -p "${BUILD_DIR}/python"

# boto3 and its dependencies are pure Python; the platform flags keep pip from
# picking up anything built for the local machine.
"${PYTHON}" -m pip install --quiet \
  --target "${BUILD_DIR}/python" \
  --platform manylinux2014_x86_64 --implementation cp --python-version 3.12 \
  --only-binary=:all: \
  "boto3==${BOTO3_VERSION}" "botocore==${BOTOCORE_VERSION}"

PYTHONPATH="${BUILD_DIR}/python" "${PYTHON}" - <<'EOF'
import botocore.session

model = botocore.session.get_session().get_service_model("fsx")
members = model.shape_for("CreateOntapVolumeConfiguration").members
if "CloneConfiguration" not in members:
    raise SystemExit(f"botocore {botocore.__version__} has no CloneConfiguration")
print(f"botocore {botocore.__version__}: CloneConfiguration present")
EOF

(cd "${BUILD_DIR}" && find python -name '__pycache__' -type d -prune -exec rm -rf {} + && zip -qr "${LAYER_ZIP}" python)
# The unpacked tree holds botocore example files that secret scanners of the
# working tree would read; only the zip is kept.
rm -rf "${BUILD_DIR}"
echo "Built ${LAYER_ZIP}"
