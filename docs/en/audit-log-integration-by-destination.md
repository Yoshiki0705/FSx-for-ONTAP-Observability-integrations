# Audit Log Integration by Destination: S3 Access Points, Server-Side Copy, Snapshots and FlexClone

🌐 [日本語](../ja/audit-log-integration-by-destination.md) | **English** (this page)

> **Reading date**: AWS primary sources and the records of the [Adoption Playbook](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook) (the Hub) and its sibling repositories were read on 2027-01-01 (lists at the end). Each statement says whether it comes from AWS documentation or from a measurement, and whose. The Hub's notes are written in Japanese.

## Executive Summary

This page maps the audit-related logs of Amazon FSx for NetApp ONTAP (FSx for ONTAP) to destinations inside AWS (Amazon CloudWatch Logs, Amazon S3 with Amazon Athena) and outside AWS (the SaaS observability platforms in this repository). It adds two things that the other pages treat separately: server-side copy through FSx for ONTAP S3 Access Points, and the snapshot, volume clone (FlexClone) and SnapMirror resources that became manageable from the AWS console, the Amazon FSx API and AWS CloudFormation on 2026-11-23.

**Conclusion.** Keep reading the file access audit log directly through S3 Access Points as the default. Add the following only when a concrete requirement calls for it:

1. **Copy to a standard S3 bucket** when you need bucket features that S3 Access Points on FSx for ONTAP do not support (event notifications, versioning, Object Lock, lifecycle), or a central bucket in another account. AWS documents server-side copy from an access point to a bucket, but **the Hub measured `403 AccessDenied` on all 9 conditions it tried on 2026-12-21, and a re-run on 2027-01-01 returned 403 again**. Design the copier to read with `GetObject` and write with `PutObject` unless a re-test shows the copy works.
2. **A FlexClone of a snapshot, with its own access point,** when you need to replay, back-fill or test a pipeline against production-sized audit data without touching the production audit volume or the production access point. The Hub measured creating a clone and attaching an access point in about 62 to 71 seconds through the FSx API.
3. **A SnapMirror destination volume with its own access point** when collection should read from a replica. A sibling repository measured reading a mounted destination volume through an access point while SnapMirror kept running; the replication lag can be exposed as a pipeline freshness signal.

These results come from the Hub and its sibling repositories, not from a run of this repository. The 403 on copy is the one that changes a design; see Pattern B.

## What You Can Decide With This Page

- Which of the four event sources lands where, and which of those paths exist in this repository today.
- Whether a read path needs a standard S3 bucket in the middle.
- Whether snapshots, clones and SnapMirror belong in your observability design, and the quotas that bound them.
- Which destination (CloudWatch Logs, S3 plus Athena, a SaaS platform) fits which question. The choice of collection route itself (CloudWatch, Harvest with Prometheus, SaaS, ONTAP REST) is made in the [Adoption Playbook, Observability](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/en/domains/observability/README.md); this page starts after that choice.

## Event Sources and Their Landing Points

| # | Source | Collection path | Landing point in AWS | Status in this repository |
|---|--------|-----------------|----------------------|---------------------------|
| 1 | File access audit log (EVTX or XML on the audit volume) | FSx for ONTAP S3 Access Points, read by Lambda | Lambda memory, then a vendor or CloudWatch Logs | Measured for 9 vendors (Pattern A) |
| 2 | Administrator activity audit log | syslog to a CloudWatch Logs VPC endpoint | CloudWatch Logs | Under verification ([page](architecture-evolution-syslog-vpce.md)) (Pattern D) |
| 3 | EMS events | Webhook to Amazon API Gateway, or Amazon EventBridge | Lambda, then a vendor | Measured ([page](ems-detection-capabilities.md)) |
| 4 | FPolicy events | TCP to an Amazon ECS Fargate task, Amazon SQS | Lambda, then a vendor | Measured ([page](fpolicy-operational-guide.md)) |
| 5 | Data-protection control plane (snapshot, clone, SnapMirror changes) | Amazon FSx API calls recorded by AWS CloudTrail | CloudTrail, then Amazon EventBridge | CloudTrail records for clone creation observed by the Hub; alerting not run (Pattern C4) |

Sources 3 and 4 are unchanged by this page. Source 5 is new in scope because those operations can now be made through the FSx API.

## Architecture Overview

```mermaid
flowchart LR
  subgraph FSX["FSx for ONTAP"]
    AV["Audit volume<br/>(rotated EVTX / XML)"]
    SNAP["Snapshot"]
    CLONE["FlexClone volume"]
    DP["SnapMirror destination<br/>(DP volume)"]
    AV --> SNAP --> CLONE
    AV -- SnapMirror --> DP
  end
  AV -- "Access point A" --> L1["Lambda poller"]
  CLONE -- "Access point C1" --> L2["Replay / test pipeline"]
  DP -- "Access point C3" --> L3["Lambda poller (replica)"]
  AV -- "GetObject + PutObject<br/>(CopyObject returned 403)" --> B["Standard S3 bucket"]
  B -- "Bucket events" --> L4["Lambda or Firehose"]
  L1 --> CWL["CloudWatch Logs"]
  L1 --> SAAS["SaaS platforms"]
  L3 --> SAAS
  L4 --> SAAS
  L4 --> ATH["Athena (Parquet)"]
  SYS["Admin audit syslog"] --> CWL
  CWL -- "Subscription filter" --> SAAS
  API["FSx API calls"] --> CT["CloudTrail"] --> EB["EventBridge"]
```

## Pattern A: Direct Read Through S3 Access Points

This is the implemented path in `integrations/<vendor>/`. EventBridge Scheduler starts a Lambda function on a fixed interval. The function lists the access point, reads only rotated files (`audit_*.evtx` or `audit_*.xml`), ships the parsed events and advances a checkpoint. No data is copied.

Constraints that shape every other pattern on this page:

- S3 Access Points on FSx for ONTAP do not support bucket notification configuration, so the trigger is a schedule, not an object-created event. ([compatibility table](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/access-points-for-fsxn-object-api-support.html))
- The active file (`audit.evtx`) is skipped because it can be incomplete. See [ONTAP Audit Setup](ontap-audit-setup.md).
- An access point can be attached only to a mounted volume (one with a junction path), only in the same Region and account as the file system, and only on ONTAP 9.17.1 or later. ([restrictions](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/access-point-for-fsxn-restrictions-limitations-naming-rules.html))
- On an Active Directory-joined SVM, every data operation needs a reachable domain controller. See [S3 Access Points Knowledge Base](s3-access-points-knowledge.md).
- Reads through an access point are recorded in the ONTAP audit log without the requester's identity, and FPolicy does not fire for them. See [S3 Access Point monitoring coverage](s3ap-monitoring-coverage-implications.md).

> **Operations note**: Reading the audit volume through an access point adds read load on the same file system that serves clients. If the audit volume fills up, client access stops, not just monitoring. Patterns B and C exist partly to keep read load and experiments away from that volume.

## Pattern B: Server-Side Copy to a Standard S3 Bucket

### What the Hub Measured

On 2026-12-21, in `ap-northeast-1` on a first-generation `SINGLE_AZ_1` file system (ONTAP 9.19.1P4D3), `CopyObject`, `UploadPartCopy` and `aws s3 cp` with an access point as the source and a standard bucket in the same Region as the destination returned `403 AccessDenied` under all 9 conditions tried (Internet and VPC origin, UNIX and Windows identities, several copy parameters). The same day, `GetObject` from the access point, copy from a bucket to an access point, and copy within one access point succeeded. The denial happens before ONTAP: the ONTAP audit log has no record of it. `GetObject` followed by `PutObject` (multipart for large files) matched on SHA-256 for two files. Earlier successes in the same direction are in CloudTrail on 2026-12-06 and 2026-12-08, so the behavior changed between those dates and 12-21. The Hub states that the cause and any later change are unknown. A re-run in the Client Access Patterns repository on 2027-01-01 (same Region and file system generation, one internet-origin access point, a 64 MiB object, each operation once) returned `AccessDenied` again for `CopyObject` and for `aws s3 cp` (`UploadPartCopy`), while `get-object` and the copy from a bucket to the access point succeeded. Its 2026-11-27 success did not reproduce. That run did not try `GetObject` followed by `PutObject`. ([re-run record](https://github.com/Yoshiki0705/FSx-for-ONTAP-S3AccessPoints-Client-Access-Patterns/blob/main/benchmarks/records/2027-01-01-ap-to-bucket-copy-recheck.en.md); [Hub note, Japanese](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/data-utilization/notes/access-point-to-bucket-copy-denied.md))

Two consequences for this page. First, the copy examples below describe what AWS documents, not what works in that environment on 2026-12-21. Second, the Hub's self-check (read with `get-object`, try `copy-object`, fall back to `put-object`, compare SHA-256) is the first step before building Pattern B. Whether the copy works in your account and Region today has not been re-checked by this repository. The AWS documentation is the specification and is not in question here: the 403 is an observed, known error, and an inquiry to AWS Support about it is open.

### What AWS Documents

`CopyObject` and `UploadPartCopy` work against access points attached to FSx for ONTAP volumes, within one AWS Region, in three directions: from a standard bucket to an access point, from an access point to a standard bucket, and between two access points attached to FSx volumes (including FSx for ONTAP to FSx for OpenZFS). Copies between accounts are supported. ([Copying objects](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/access-points-for-fsxn-object-api-support.html))

- With an access point as the destination, the object is encrypted with SSE-FSX and any other server-side encryption setting returns `400 InvalidArgument`.
- With a bucket as the destination, the copy uses the encryption in the request or the bucket default.
- `aws s3 cp` uses `UploadPartCopy` for large files, so it handles files over 5 GB. `aws s3 mv` copies and then **deletes the source from the volume**.
- Uploads through an access point are limited to 50 GiB per object. Downloads can be larger.

The Hub's earlier measurements (2026-11-24, one run each, before the 403) add four limits: only the content is copied (owner, permissions and modification time are not preserved), one `CopyObject` handles up to 5 GiB (larger files need `UploadPartCopy`), a file over 50 GiB cannot be written to the volume through an access point, and objects in S3 Glacier Flexible Retrieval or Deep Archive must be restored in the bucket first. ([note, Japanese](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/data-utilization/notes/s3-access-points-server-side-copy-use-cases.md))

```bash
# Copy one rotated audit file from the access point alias to a standard bucket.
# Use cp, not mv: mv deletes the file from the audit volume.
aws s3 cp \
  s3://<access-point-alias>/audit/audit_20260115120000.evtx \
  s3://<central-audit-bucket>/fsxn/<svm-name>/2026/01/15/audit_20260115120000.evtx
```

### What It Adds and What It Does Not Change

| Aspect | Effect of copying to a standard bucket |
|--------|-----------------------------------------|
| Direct readers | Not needed: Amazon Athena, AWS Glue and Amazon Bedrock Knowledge Bases can read an access point directly. A copy makes two sources of truth. |
| Event-driven processing | Adds: S3 event notifications and EventBridge work on the bucket. The copy itself is still started by your code on a schedule, because the access point emits no event. |
| Versioning, Object Lock, lifecycle | Adds: the access point does not support them; the bucket does. |
| Central or cross-account bucket | Adds: cross-account copies are supported. |
| Parsing | No change: the bucket holds raw EVTX or XML. A parser still runs before a vendor or Athena sees records. |
| Network origin | No change: the copy request is still made to the access point, so its network origin rules still apply to the caller. |
| Storage | Cost: audit data exists on the volume and in the bucket. |

> **Cost note**: Pattern A stores one copy. Pattern B adds bucket storage and S3 request charges. This repository has not priced the difference.

> **Integrity note**: AWS states that a checksum supplied at upload is not stored on the volume or returned later, and that the ETag of an access point object is not an MD5 digest. Do not rely on the ETag or a stored checksum to prove a copy is complete. Compare object size, and hash the source and the copy yourself when evidence quality matters.

### Design Sketch

1. EventBridge Scheduler starts a copier Lambda function.
2. The function lists the access point and selects rotated files not yet recorded in the per-object ledger (`shared/python/object_ledger.py`). It then copies each file. With a working server-side copy, it calls `CopyObject` or `UploadPartCopy` with the access point alias as the source and the file bytes do not pass through the function. While the copy returns 403, it reads with `GetObject` and writes with `PutObject` (multipart for large files), so the bytes pass through the function and the Lambda memory and run-time limits apply.
3. The bucket's event notification starts the existing parser and shipper, or the lakehouse path in [Lakehouse Long-Term Retention](lakehouse-long-term-retention.md).

> **Reliability note**: ONTAP deletes the oldest rotated files when the audit volume is full (see [ONTAP Audit Setup](ontap-audit-setup.md)). The copy interval must be shorter than the time the volume needs to fill, or files are lost before they are copied.

## Pattern C: Snapshots, FlexClone and SnapMirror With S3 Access Points

### Management Through AWS Tools

On 2026-11-23, AWS announced that snapshots, volume clones and SnapMirror replication can be managed from the Amazon FSx console, the Amazon FSx API and AWS CloudFormation, in all Regions where FSx for ONTAP is available. Before that, these were available only through the ONTAP CLI or REST API. ([What's New](https://aws.amazon.com/about-aws/whats-new/2026/11/amazon-fsx-for-netapp-ontap-additional-resources/))

| Resource | Console | FSx API | CloudFormation |
|----------|---------|---------|----------------|
| Snapshot (optional SnapMirror label and expiry time) | Yes | `CreateSnapshot`, `DescribeSnapshots` | `AWS::FSx::Snapshot` |
| Volume clone | Yes | `CreateVolume` with `CreateCloneConfiguration` (`ParentVolumeId`, optional `SnapshotId`) | `AWS::FSx::Volume`, `OntapConfiguration.CloneConfiguration` |
| SnapMirror relationship and policy | Yes | `DescribeSnapmirrorRelationships` returns `State`, `Healthy`, `LagTimeInMinutes`, `TransferState` | `AWS::FSx::SnapmirrorRelationship` |
| S3 access point on a volume | Yes | `CreateAndAttachS3AccessPoint` | Not checked here |

> **Infrastructure-as-code note**: Reference the parent volume and snapshot from the clone with `Ref` or `Fn::GetAtt`. CloudFormation then deletes the clone before its parent, which matches the rule that a parent cannot be deleted while a clone exists.

### C1: Replay, Back-Fill and Pipeline Tests on a Clone

A clone is a writable point-in-time copy that shares blocks with its parent and uses extra capacity only as data changes. It is created in the same SVM as its parent, from the current state or from a snapshot. ([Volume clones](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/managing-volumes.html))

1. Create a snapshot of the audit volume (`CreateSnapshot`).
2. Create a clone from that snapshot and give it a junction path so it is mounted.
3. Attach a separate access point to the clone, with a read-only file system identity.
4. Point a test or back-fill pipeline at the new access point, with its own checkpoint.
5. Delete the access point and the clone when finished.

The production audit volume, the production access point and the production checkpoint are not touched. Because the snapshot is frozen, two runs (for example two parser versions, or two destinations) read identical input. Skip any `audit.evtx` copy in the clone for the same reason as in Pattern A.

> **Testing note**: Record the snapshot name next to every test result. Results from two parsers or two destinations are comparable only if they read the same snapshot.

AWS documentation does not state that an access point can be attached to a clone. The Hub measured it ([note, Japanese](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/data-utilization/notes/a-console-clone-attaches-s3-access-points-in-minutes.md)), on `ap-northeast-1`, first-generation `SINGLE_AZ_1`, 128 MBps, with a parent of about 1 GiB:

- In the console, choosing "clone from an existing volume" and enabling S3 access creates both in one operation. CloudTrail shows `CreateVolume` with `cloneConfiguration.parentVolumeId`, then `CreateAndAttachS3AccessPoint` one second later.
- With the SDK, the access point reached `AVAILABLE` 62.3 to 70.9 seconds after `CreateVolume` when attached right after the call (3 runs), and 68.5 to 70.6 seconds in total when attached after the clone was `CREATED` (3 runs). One console run took about 93 seconds.
- Creating the clone through the ONTAP CLI or REST API instead made the volume appear in the FSx API only after hundreds to more than a thousand seconds. Create clones through the FSx API or console.
- A clone of an NTFS volume needs a Windows user for its access point.

### C2: Keeping Evidence

A snapshot can carry an expiry time; the snapshot cannot be deleted until that time passes. ([Creating a snapshot](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/creating-snapshots.html)) Defining the snapshot as `AWS::FSx::Snapshot` in a CloudFormation stack ties it to reviewed infrastructure code. Snapshots also hold storage; size the audit volume for them, because a full audit volume stops client access.

> **Governance note**: An expiry time is a storage setting. How long audit evidence must be kept is decided by your compliance owner, not by this page.

### C3: Reading From a SnapMirror Destination

A DP volume is the read-only destination of SnapMirror. AWS states that a DP volume must be mounted before an access point can be attached to it. ([troubleshooting](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/troubleshooting-access-points-for-fsxn.html)) A sibling repository measured this on ONTAP 9.18.1P5, within one Region: a destination volume mounted with ONTAP accepted an access point, reads worked while SnapMirror kept transferring, and writes were refused. Two details matter. The junction path of a DP volume set through the FSx API (`UpdateVolume`) was silently discarded with a 200 response, so mount it with ONTAP and read it back with `DescribeVolumes`. And a snapshot-based clone of the destination accepts an access point and is writable, but it is fixed at that snapshot. ([record](https://github.com/Yoshiki0705/FSx-for-ONTAP-Lakehouse-Integrations/blob/main/docs/en/s3ap-flexcache-snapmirror-considerations.md); the Hub summary is in Japanese)

The access point must be in the same Region as that volume, so a destination in another Region gets its own access point and its own collector. Cross-Region reads have not been measured.

> **Network note**: An access point can be restricted to one VPC. A collector reading a restricted access point must run inside that VPC.

`DescribeSnapmirrorRelationships` reports `Healthy` and `LagTimeInMinutes`. Publishing those as a metric would give the collector a freshness figure: how many minutes behind the source the replica is. This is a design proposal, not an implemented feature.

### C4: Control-Plane Records in CloudTrail

AWS states that all Amazon FSx API calls are logged by CloudTrail. ([CloudTrail](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/logging-using-cloudtrail-win.html)) Snapshot, clone and SnapMirror changes made through the FSx API therefore carry the caller identity and time, and an EventBridge rule can alert on deletions. The same operations made through the ONTAP CLI or REST API are not FSx API calls; they appear in the ONTAP administrator audit log (Pattern D).

> **Pipeline health note**: Alarms on the pipeline itself (checkpoint age, dead-letter queue depth) are defined in [Pipeline SLO](pipeline-slo.md). Add the access point state and, for Pattern C3, the SnapMirror lag to the same alarm set.

### Quotas That Bound Pattern C

Read from the [Quotas](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/limits.html) page on 2027-01-01.

| Quota | Value | Why it matters here |
|-------|-------|---------------------|
| Volumes per file system when using S3 access points | 491 (second and third generation, 1 HA pair, and first generation); 975 (2 HA pairs); 903 (12 HA pairs) | Each clone counts as a volume. |
| Snapshots per volume | 1,023 | Frequent snapshots of the audit volume reach it. |
| S3 access points per account per Region (also per volume) | 10,000, adjustable | Per-clone access points add up. |
| Deleting a parent | Not allowed while a clone exists, and the source snapshot is also locked | Delete clones before the parent or the snapshot. |
| Splitting a clone | Copies shared blocks, so the clone then uses its own capacity | Split only when the clone must outlive the parent. |

> **Security note**: Give each extra access point a read-only file system identity and a VPC restriction. A clone holds the same audit data as production, so it needs the same access controls and the same retention decision.

## Pattern D: Administrator Audit Logs Through syslog

CloudWatch Logs accepts syslog over TCP, TCP with TLS or UDP at a VPC endpoint, with no agent, in all commercial Regions except Middle East (UAE), Middle East (Bahrain) and Israel (Tel Aviv) as of the 2026-06-23 announcement. ([What's New](https://aws.amazon.com/about-aws/whats-new/2026/06/amazon-cloudwatch-syslog-ingestion/)) The ONTAP side configuration is in [Architecture Evolution](architecture-evolution-syslog-vpce.md), which is still marked under verification. From CloudWatch Logs, a subscription filter fans out to Lambda, Amazon Data Firehose or an OpenTelemetry Collector.

## Destinations Inside and Outside AWS

### Inside AWS

| Destination | Fits | Path | Basis |
|-------------|------|------|-------|
| CloudWatch Logs and Logs Insights | Search within retention, alarms | Pattern A or D | Measured ([page](verification-results-cloudwatch-monitoring.md)) |
| S3 with Parquet and Athena | Multi-year SQL | Pattern B, then Firehose | Measured with 500 synthetic records ([page](lakehouse-long-term-retention.md)) |
| EventBridge and Lambda | Automated response | Pattern C4, EMS, FPolicy | See [Automated Response Guide](automated-response-guide.md) |

### Outside AWS

Delivery and batch limits per platform are in [Vendor Comparison](vendor-comparison.md). Each of the 9 vendor integrations (Datadog, New Relic, Grafana Cloud, Splunk, CrowdStrike Falcon LogScale, Elastic, Dynatrace, Sumo Logic, Honeycomb) and the OpenTelemetry Collector reads in Pattern A and can instead be fed from Pattern B or C3 by changing the reader only. Snowflake reads the Parquet bucket of the lakehouse path.

## Choosing a Path

```mermaid
flowchart TD
  S["Need file access audit logs outside the volume"] --> Q1{"Is a bucket feature required?<br/>events, versioning, Object Lock,<br/>lifecycle, cross-account"}
  Q1 -- Yes --> B["Pattern B: server-side copy"]
  Q1 -- No --> Q2{"Replay, back-fill or test<br/>on production-sized data?"}
  Q2 -- Yes --> C1["Pattern C1: snapshot, clone, own access point"]
  Q2 -- No --> Q3{"Read from a replica or<br/>another Region?"}
  Q3 -- Yes --> C3["Pattern C3: DP volume access point"]
  Q3 -- No --> A["Pattern A: direct read"]
```

## Failure Scenarios and Mitigations

| Scenario | Effect | Mitigation |
|----------|--------|------------|
| Copy interval longer than the volume's fill time | Oldest rotated files deleted before copy | Alarm on audit volume utilization; shorten the interval |
| Copy fails part-way on a large file | Incomplete object in the bucket | Use `UploadPartCopy` through `aws s3 cp`; compare size before recording in the ledger |
| Server-side copy from the access point returns 403 | Pattern B copier stops | Fall back to `GetObject` and `PutObject`; alarm on the 403 count so a later fix is noticed |
| Access point enters `MISCONFIGURED` | Reads fail | AWS states this happens when the file system identity cannot be resolved or the volume goes offline or unmounted, and clears itself when fixed; alarm on the state |
| Clone left behind | Parent and snapshot cannot be deleted; volume quota consumed | Tag clones with an owner and expiry; delete on a schedule |
| SnapMirror lag grows | Replica collector reads stale data | Alarm on `LagTimeInMinutes` and `Healthy` |
| Volume quota reached (491 and so on) | New clone or volume creation fails | Count clones; reuse one clone per test run |

## Adoption Steps

1. Run Pattern A for your destination. It is the measured baseline.
2. If a bucket feature is required, run the Hub's self-check (`get-object`, `copy-object`, then `put-object` if the copy returns 403) in your account. Then run Pattern B on one SVM for one day and compare the file list, sizes and hashes of the source and the bucket.
3. For Pattern C1, create the clone through the FSx API or console, attach the access point, and read one rotated file. The Hub's measurement is one file system; confirm it in yours.
4. For Pattern C3, mount the SnapMirror destination with ONTAP, attach an access point and read one rotated file while a transfer runs.
5. Define snapshots, clones and relationships in CloudFormation once the manual run succeeds.

## FAQ

**Does server-side copy remove the need for scheduling?** No. The access point emits no event, so something must start each copy.

**Does server-side copy from an access point to a bucket work today?** AWS documents it. The Hub measured 403 on 2026-12-21, and a re-run on 2027-01-01 in the Client Access Patterns repository returned 403 again (one environment, each operation once). Run the self-check in your account.

**Can I use `aws s3 mv` to drain the audit volume?** It deletes the source after copying. On the audit volume, use `cp` and let ONTAP rotation manage space.

**Is a FlexClone a backup?** No. It depends on the parent's blocks until split. Use backups or SnapMirror for protection.

**Does a clone count against the S3 access point volume limit?** The Quotas page counts volumes; a clone is a volume. The page does not list clones separately.

**Can I attach an access point to a clone or to a SnapMirror destination?** Yes in the Hub's and the sibling repository's measurements (one file system each). The destination must be mounted with ONTAP.

**Do these resources change which collection route to choose?** No. That decision is in the Hub; this page starts after it.

## What This Page Does Not Cover and Why

| Item | Reason |
|------|--------|
| Running any pattern in this repository's own environment | This page maps measurements made in the Hub and a sibling repository; this repository ran none of them (time) |
| Whether the 403 on copy from an access point still occurs after 2027-01-01, and in other accounts, Regions and generations | Both records are one file system in `ap-northeast-1`; needs a file system in the other configuration to re-run the self-check (time) |
| Server-side copy across accounts and Regions | Same-Region copy only is documented; the Hub's tests used one account (out of scope) |
| Cross-Region reads from a SnapMirror destination through an access point | Not measured by the sibling repository (budget) |
| Price comparison of A and B | Depends on volume of audit data; not measured (time) |
| CloudFormation resource for an access point | Not checked on the pages read (time) |
| Amazon OpenSearch Service and Amazon Security Lake as destinations | No integration in this repository (out of scope) |

## Primary Sources

Read on 2027-01-01:

- [Access point compatibility](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/access-points-for-fsxn-object-api-support.html)
- [Access point restrictions](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/access-point-for-fsxn-restrictions-limitations-naming-rules.html) and [troubleshooting](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/troubleshooting-access-points-for-fsxn.html)
- [Managing volumes](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/managing-volumes.html), [Creating a snapshot](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/creating-snapshots.html) and [Creating a SnapMirror policy](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/creating-snapmirror-policies.html)
- [Quotas](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/limits.html)
- [What's New 2026-11-23](https://aws.amazon.com/about-aws/whats-new/2026/11/amazon-fsx-for-netapp-ontap-additional-resources/)
- [AWS::FSx::Snapshot](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-fsx-snapshot.md), [AWS::FSx::SnapmirrorRelationship](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-fsx-snapmirrorrelationship.md), [AWS::FSx::Volume OntapConfiguration](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-properties-fsx-volume-ontapconfiguration.md)
- [DescribeSnapmirrorRelationships](https://docs.aws.amazon.com/fsx/latest/APIReference/API_DescribeSnapmirrorRelationships.html) and [CreateCloneConfiguration](https://docs.aws.amazon.com/fsx/latest/APIReference/API_CreateCloneConfiguration.html)
- [CloudTrail logging for FSx](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/logging-using-cloudtrail-win.html)
- [CloudWatch Logs syslog ingestion](https://aws.amazon.com/about-aws/whats-new/2026/06/amazon-cloudwatch-syslog-ingestion/)

## Records Read in the Hub and Sibling Repositories

Read on 2027-01-01, from `origin/main` of each repository. These are in Japanese except where noted.

- Client Access Patterns, [re-run of copy from an access point](https://github.com/Yoshiki0705/FSx-for-ONTAP-S3AccessPoints-Client-Access-Patterns/blob/main/benchmarks/records/2027-01-01-ap-to-bucket-copy-recheck.en.md) (measured 2027-01-01)
- Hub, [copy from an access point returned 403](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/data-utilization/notes/access-point-to-bucket-copy-denied.md) (measured 2026-12-21)
- Hub, [where server-side copy is and is not used](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/data-utilization/notes/s3-access-points-server-side-copy-use-cases.md) (measured 2026-11-24)
- Hub, [clone and access point attach time](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/data-utilization/notes/a-console-clone-attaches-s3-access-points-in-minutes.md) (measured 2026-11-22 and 2026-12-20)
- Hub, [serving a replication destination over S3](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/data-utilization/notes/serving-a-replication-destination-over-s3.md), which cites the [Lakehouse Integrations record](https://github.com/Yoshiki0705/FSx-for-ONTAP-Lakehouse-Integrations/blob/main/docs/en/s3ap-flexcache-snapmirror-considerations.md) (English)

## Related Documents

- [Architecture](architecture.md), [Architecture Evolution (syslog VPCE)](architecture-evolution-syslog-vpce.md), [Event Sources](event-sources.md)
- [ONTAP Audit Setup](ontap-audit-setup.md), [S3 Access Points Knowledge Base](s3-access-points-knowledge.md), [S3 Access Points Specification](s3ap-fsxn-specification.md)
- [Lakehouse Long-Term Retention](lakehouse-long-term-retention.md), [Cross-Region Replication](cross-region-replication.md), [Vendor Comparison](vendor-comparison.md)
