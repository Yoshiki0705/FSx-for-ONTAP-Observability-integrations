# FSx for ONTAP Observability Integrations

[![CI](https://github.com/Yoshiki0705/FSx-for-ONTAP-Observability-integrations/actions/workflows/ci.yaml/badge.svg)](https://github.com/Yoshiki0705/FSx-for-ONTAP-Observability-integrations/actions/workflows/ci.yaml)
[![OpenSSF Scorecard](https://api.scorecard.dev/projects/github.com/Yoshiki0705/FSx-for-ONTAP-Observability-integrations/badge)](https://scorecard.dev/viewer/?uri=github.com/Yoshiki0705/FSx-for-ONTAP-Observability-integrations)

🌐 [日本語](docs/ja/README.md) | **English**

日本語で読む方は [日本語版の「はじめ方」](docs/ja/README.md#はじめ方) から始めてください。

> Ship Amazon FSx for NetApp ONTAP audit logs to 9 observability vendors — plus EMS events and FPolicy file operations on 9 of them (3 of those paths E2E verified so far) — EC2-free, serverless, via FSx for ONTAP S3 Access Points. Community reference implementation for AWS + storage operations teams. See the [telemetry path coverage](#telemetry-path-coverage) matrix for the per-vendor breakdown.

## Get Started

Pick the table for the category closest to what you want to do, and open the first page it lists. If you have not chosen an approach yet, start with the first table.

### Choosing an approach

| I want to... | Guide | Time |
|---|---|---|
| **Decide how to monitor FSx for ONTAP at all** — not settled on an approach yet | [Adoption Playbook — Observability](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/en/domains/observability/README.md) | 10 min |

### Building CloudWatch monitoring

Both routes build CloudWatch dashboards and alarms. Choose by how you manage infrastructure: Terraform if you already hold state in Terraform, CloudFormation if you already deploy with stacks or StackSets. CloudFormation templates exist for the dashboard and capacity alarms (T1), the qtree quota part (part of T2) and the log alarms (T3); the SnapMirror collector and the SSD auto-increase sample (T4) exist only as Terraform. Either way, the syslog delivery path that brings the audit log into CloudWatch Logs is a CloudFormation template.

| I want to... | Guide | Time |
|---|---|---|
| Monitor FSx for ONTAP with CloudWatch using Terraform | [Terraform monitoring guide](docs/en/terraform-monitoring-guide.md) ([日本語](docs/ja/terraform-monitoring-guide.md)): module map, deployment order, verification status | — |
| Monitor FSx for ONTAP with CloudWatch using CloudFormation | [Monitoring design: CloudWatch monitoring](docs/en/monitoring-design.md#cloudwatch-monitoring) ([日本語](docs/ja/monitoring-design.md#cloudwatch-による監視)): what each template builds, with the [audit-log delivery setup guide](docs/en/syslog-vpce-setup-guide.md) | — |

### Shipping logs to a vendor

| I want to... | Guide | Time |
|---|---|---|
| Validate the pipeline end-to-end (first time) | [Minimum Test Path](docs/en/quick-start-minimum.md) | 15 min |
| Deploy a vendor integration to production | [Deployment Guide](docs/en/deployment-guide.md) | 30 min |
| Route logs to multiple backends with redaction | [OTel Collector setup guide](integrations/otel-collector/docs/en/setup-guide.md) · [Routing and filtering examples](integrations/otel-collector/docs/en/routing-filtering-examples.md) | 45 min |

> **One-command setup** per vendor: `bash integrations/<vendor>/scripts/setup-full-observability.sh`

### Security response and management

| I want to... | Guide | Time |
|---|---|---|
| Respond to ransomware at the storage layer | [Automated Incident Response](docs/en/automated-response-guide.md) | 20 min |
| Handle an ARP (Autonomous Ransomware Protection) alert that arrives through the EMS webhook | [ARP incident response guide](docs/en/arp-incident-response-guide.md) | — |
| Forward real-time file operations (FPolicy) and operate the pipeline | [FPolicy operational guide](docs/en/fpolicy-operational-guide.md) | — |
| See what the audit log and FPolicy record for access through S3 Access Points (applications, AI agents) | [Monitoring coverage for S3 Access Points](docs/en/s3ap-monitoring-coverage-implications.md) | — |
| Decide whether audit logs need a copy in a standard S3 bucket (Object Lock, versioning, lifecycle) | [Audit log integration by destination](docs/en/audit-log-integration-by-destination.md) | — |
| Map audit-log retention and evidence to ISMAP, FISC or SOC 2 | [Retention policy matrix](docs/en/retention-policy-matrix.md) · [Compliance evidence pack](docs/en/compliance-evidence-pack.md) | — |
| Manage FSx for ONTAP via browser GUI (AWS-native default) | [Self-hosted Management Console setup guide](management-console/docs/en/setup-guide.md) · [Amplify Gen2 file portal (sibling repo)](https://github.com/Yoshiki0705/FSx-for-ONTAP-S3AccessPoints-Serverless-Patterns/tree/main/solutions/amplify-portal) · [Management-plane decision tree](docs/en/decision-tree-management-monitoring.md) | 30 min |

> **GUI path, default first**: this project's default GUI options are AWS-native — the self-hosted [Management Console](management-console/) (Cognito/IAM) and the [Amplify Gen2 file portal](https://github.com/Yoshiki0705/FSx-for-ONTAP-S3AccessPoints-Serverless-Patterns/tree/main/solutions/amplify-portal) built in the sibling repo. NetApp Console remains a valid alternative for teams already using a NetApp SaaS relationship. Each has trade-offs: the native options are apps you deploy and operate yourself, while NetApp Console is a managed SaaS. See the [management-plane decision tree](docs/en/decision-tree-management-monitoring.md) for how to choose.

### Partner PoC

| I want to... | Guide | Time |
|---|---|---|
| Run a partner PoC with success criteria | [PoC Success Criteria](docs/en/poc-success-criteria.md) · [Solution Brief](docs/en/partner-solution-brief.md) | — |

## What this repository answers, and what it does not

This is the **implementation** side of a pair. It answers *how to build and operate* a
telemetry path, with templates, handler code and measurements from a real environment. It
does not answer *whether this is the route you should take* — that decision has its own
trade-offs, and putting it here would mean the repository implementing one route also
judged the others.

| Question | Where it is answered |
|----------|----------------------|
| How do I get audit logs, EMS events or FPolicy file operations to my platform | **Here.** [Deployment Guide](docs/en/deployment-guide.md) |
| How do I deploy the CloudWatch monitoring design with Terraform, and in what order | **Here**. [Terraform monitoring guide](docs/en/terraform-monitoring-guide.md) |
| What breaks first, and what did it actually cost | **Here.** Measured, with environment and dates — e.g. [S3 AP throughput](docs/en/s3ap-throughput-benchmark.md), [cost model](docs/en/cost-model.md) |
| Which collection route suits my constraints (CloudWatch / Harvest + Prometheus / SaaS / ONTAP REST) | [Adoption Playbook — Observability](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/en/domains/observability/README.md) |
| What are the limits of audit-based observability before I commit to it | Playbook — including that **a full audit destination stops client access** rather than degrading monitoring |
| Capacity, performance, security-governance, block-storage design decisions | Playbook, by domain. This repository covers observability only |
| Is FSx for ONTAP the right storage service at all | Playbook. Not a question this repository is positioned to answer |

**Reading order if you are starting cold**: choose a route in the Playbook, then come back
here for the one you chose. Roughly 80% of what is here only applies once that choice is
made.

> **Evidence split, stated plainly**: claims here are backed by runs in a stated
> environment, and are labelled where they are not. The Playbook's observability module is
> `documented` throughout — sourced to vendor and AWS documentation, with no measurement by
> its author. Neither side has measured a **cross-site** collection topology; both say so.

## Architecture

```
               ┌─────────────────────────────────────────────────┐
               │              FSx for ONTAP                      │
               │  audit volume ──► S3 Access Point (S3 API)      │
               └────────┬──────────────┬──────────────┬──────────┘
                        │              │              │
            Audit Logs (poll)    EMS (webhook)   FPolicy (TCP)
                        │              │              │
                        ▼              ▼              ▼
              EventBridge       API Gateway      ECS Fargate
              Scheduler              │           → SQS
                   │                 │              │
                   ▼                 ▼              ▼
               Lambda ──────────► Vendor API / OTel Collector
```

**Trigger model**: AWS lists `GetBucketNotificationConfiguration` as not supported on FSx for ONTAP S3 Access Points, so this project does not build on S3 Event Notifications. It uses EventBridge Scheduler polling with SSM checkpoint. See [Architecture](docs/en/architecture.md) for details.

<details><summary>📂 Supported Integrations (14 vendors)</summary>

| Vendor | Status | Path |
|--------|--------|------|
| [Datadog](integrations/datadog/) | ✅ E2E verified | Logs API v2 via Lambda |
| [New Relic](integrations/new-relic/) | ✅ E2E verified | Log API v1 via Lambda |
| [Splunk (Serverless)](integrations/splunk-serverless/) | ✅ E2E verified | HEC via Lambda |
| [OTel Collector](integrations/otel-collector/) | ✅ E2E verified | Vendor-neutral OTLP/HTTP (multi-backend) |
| [Grafana Cloud](integrations/grafana/) | ✅ E2E verified | OTLP Gateway (Loki fallback) |
| [Elastic](integrations/elastic/) | ✅ E2E verified | Bulk API |
| [Dynatrace](integrations/dynatrace/) | ✅ E2E verified | Log Ingest API v2 |
| [Sumo Logic](integrations/sumo-logic/) | ✅ E2E verified | HTTP Source |
| [Honeycomb](integrations/honeycomb/) | ✅ E2E verified | Events Batch API |
| [CrowdStrike Falcon LogScale](integrations/crowdstrike/) | ✅ HEC verified | Splunk HEC compatible |
| [Self-hosted Management Console](management-console/) | ✅ Validated | AWS-native GUI (Cognito/IAM) — **default GUI path** |
| [NetApp Console<!-- allow:naming -->](integrations/netapp-console/) | ✅ Verified | GUI management (SaaS) — alternative for existing NetApp SaaS teams |
| [Automated Incident Response](docs/en/automated-response-guide.md) | ✅ E2E verified | Storage-layer block/snapshot |
| [Mackerel](integrations/mackerel/) | ✅ E2E verified (2026-07-18, during beta) | OTLP/HTTP logs |

> The AWS-native **GUI/file-management** default is the self-hosted [Management Console](management-console/) plus the [Amplify Gen2 file portal](https://github.com/Yoshiki0705/FSx-for-ONTAP-S3AccessPoints-Serverless-Patterns/tree/main/solutions/amplify-portal) implemented in the sibling repo (React + Amplify Gen2, Cognito auth, S3-Access-Point-backed browse/process/view). This repo's own [integrations/amplify-portal/](integrations/amplify-portal/) audit-correlation module references that app but is **not yet verified end to end**.

### Telemetry path coverage

FSx for ONTAP emits three kinds of telemetry and each needs its own handler.
Audit logs are covered and verified everywhere. EMS and FPolicy handlers ship for
nine vendors, but only three of those paths have been observed end-to-end against
a live vendor account — so this matrix separates "implemented" from "verified"
rather than marking both with the same tick.

| Vendor | Audit logs | EMS events | FPolicy file ops |
|--------|:----------:|:----------:|:----------------:|
| [Datadog](integrations/datadog/) | ✅ | ✅ | ✅ |
| [OTel Collector](integrations/otel-collector/) | ✅ | ✅ | ✅ |
| [Grafana Cloud](integrations/grafana/) | ✅ | ✅ | ✅ |
| [Splunk (Serverless)](integrations/splunk-serverless/) | ✅ | 🔧 | 🔧 |
| [New Relic](integrations/new-relic/) | ✅ | 🔧 | 🔧 |
| [Elastic](integrations/elastic/) | ✅ | 🔧 | 🔧 |
| [Dynatrace](integrations/dynatrace/) | ✅ | 🔧 | 🔧 |
| [Sumo Logic](integrations/sumo-logic/) | ✅ | 🔧 | 🔧 |
| [Honeycomb](integrations/honeycomb/) | ✅ | 🔧 | 🔧 |
| [CrowdStrike Falcon LogScale](integrations/crowdstrike/) | ✅ | — | — |

| Mark | Meaning |
|:----:|---------|
| ✅ | **E2E verified.** Telemetry was observed arriving in the vendor UI, with a screenshot or a filled-in record under [`docs/en/verification-results-*.md`](docs/en/). |
| 🔧 | **Implemented, not yet E2E verified.** The handler and its CloudFormation stack ship and unit tests pass, but no run against a live vendor account has been recorded for that path. Treat it as untested, not as broken. |
| — | **Not implemented.** No handler exists for that path. |

Evidence behind the ✅ marks in the EMS and FPolicy columns: Datadog (verification
record, steps E1–E4 against a live ONTAP file system), Grafana Cloud (screenshot
evidence, indexed in its [verification record](docs/en/verification-results-grafana.md)),
OTel Collector (verification record — note its EMS step was exercised with a sample
OTLP payload against a local collector rather than a live ONTAP webhook).

Where a path is marked 🔧, the vendor's own record says so explicitly rather than
staying silent — see for example the
[Splunk record](docs/en/verification-results-splunk.md), which separates the verified
audit path from the unrecorded EMS, FPolicy and Firehose paths.

For a `—` path, `scripts/deploy.sh` skips the corresponding stack and prints why,
rather than deploying a placeholder Lambda that would accept events and discard
every one of them.

CrowdStrike has no `template-ems.yaml` or `template-fpolicy.yaml` at all, so
there is nothing to skip. To route EMS or FPolicy events there today, use the
[OTel Collector](integrations/otel-collector/) integration as the ingestion point
and configure LogScale as an OTLP exporter backend.

The nine vendors that ship EMS and FPolicy handlers share one implementation of the plumbing:
`shared/python/ems_event.py` handles API Gateway extraction and parser
delegation, `shared/python/fpolicy_event.py` handles SQS batch bookkeeping and
`batchItemFailures`, and `shared/python/vendor_shipper.py` owns the retry policy,
credential caching and batching. Each vendor supplies only its payload format and
endpoint.

</details>

<details><summary>⚠️ Constraints & Caveats</summary>

| Constraint | Impact | Workaround |
|---|---|---|
| S3 Event Notifications are not used: AWS lists `GetBucketNotificationConfiguration` as not supported on these access points | No push trigger is built on the access point | EventBridge Scheduler polling |
| AD-joined SVM requires AD DC reachability for S3 AP data ops | `AccessDenied` if AD is down | Pre-flight AD connectivity check |
| VPC Lambda + Gateway Endpoint may timeout on Internet-origin AP | Deploy fails silently | Use VPC-external Lambda or NAT |
| Uploads through an access point are limited to 50 GiB per object; downloads can be larger (AWS, read 2027-01-01) | Larger objects cannot be written through the access point | Multipart upload for objects up to 50 GiB |
| Object Lock, Object Versioning and Object Lifecycle are not supported on access points (AWS compatibility table, read 2027-01-01) | S3 Object Lock cannot be applied to data read or written through the access point | WORM for volume data is a volume-level feature (SnapLock), covered in the [Adoption Playbook](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/data-protection/notes/snaplock-and-layered-ransomware-readiness.md); bucket-side options: [Audit log integration by destination](docs/en/audit-log-integration-by-destination.md) |
| `CopyObject` and `UploadPartCopy` from an access point to a standard S3 bucket returned `403 AccessDenied` in the Hub's 2026-12-21 measurement, although AWS documents them as supported | Server-side copy out of the volume did not work in that environment | Known error, reported to AWS Support. Read with `GetObject` and write with `PutObject`: [Pattern B](docs/en/audit-log-integration-by-destination.md#pattern-b-server-side-copy-to-a-standard-s3-bucket) |

Full details: [S3 AP Specification](docs/en/s3ap-fsxn-specification.md) · [Deployment Guide — VPC Endpoint Matrix](docs/en/deployment-guide.md)

</details>

<details><summary>📚 Documentation & Related Resources</summary>

### Documentation

The table below is a starting point. For a complete, categorised index of all 82
documents, see the docs README in either language:
[English](docs/en/README.md#all-documents) · [日本語](docs/ja/README.md#ドキュメント一覧).

| Category | Key Documents |
|----------|--------------|
| Getting Started | [Prerequisites](docs/en/prerequisites.md) · [Deploying a Vendor Integration](docs/en/vendor-deployment-common.md) · [Deployment Guide](docs/en/deployment-guide.md) · [ONTAP Audit Setup](docs/en/ontap-audit-setup.md) |
| Architecture | [Architecture](docs/en/architecture.md) · [Event Sources](docs/en/event-sources.md) · [S3 AP Spec](docs/en/s3ap-fsxn-specification.md) |
| Operations | [Pipeline SLO](docs/en/pipeline-slo.md) · [Operational Guide](docs/en/operational-guide.md) · [Runbooks](docs/en/runbooks/) |
| Security | [Cyber Resilience Map](docs/en/cyber-resilience-capability-map.md) · [Automated Response](docs/en/automated-response-guide.md) · [Data Classification](docs/en/data-classification.md) |
| Enterprise | [Multi-Account](docs/en/multi-account-deployment.md) · [Cross-Region DR](docs/en/cross-region-replication.md) · [PII Redaction](integrations/otel-collector/docs/en/pii-redaction-cookbook.md) |
| Monitoring | [CloudWatch Log Alarm](docs/en/cloudwatch-log-alarm.md) · [EMS Detection](docs/en/ems-detection-capabilities.md) · [Detection Use Cases](docs/en/detection-use-cases.md) |

### Related Repositories

| Repository | Description |
|-----------|-------------|
| [FSx-for-ONTAP-S3AccessPoints-Serverless-Patterns](https://github.com/Yoshiki0705/FSx-for-ONTAP-S3AccessPoints-Serverless-Patterns) | 17 industry use cases with FPolicy pipeline — includes the [Amplify Gen2 file portal](https://github.com/Yoshiki0705/FSx-for-ONTAP-S3AccessPoints-Serverless-Patterns/tree/main/solutions/amplify-portal) (AWS-native GUI for NAS data) |
| [FSx-for-ONTAP-Lakehouse-Integrations](https://github.com/Yoshiki0705/FSx-for-ONTAP-Lakehouse-Integrations) | Data Lake / Lakehouse integrations via S3 AP |
| [FSx-for-ONTAP-Agentic-Access-Aware-RAG](https://github.com/Yoshiki0705/FSx-for-ONTAP-Agentic-Access-Aware-RAG) | Access-aware Agentic RAG with Bedrock |
| [FSx-for-ONTAP-Adoption-Playbook — Observability](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/en/domains/observability/README.md) | **Which collection route to choose**, before building one |

That last link is the module hub, not a note — notes get renamed. The hub also has a
[Japanese version](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/observability/README.md).
Read the hub first if you have
not settled on a route: this repository implements one of the four (ship logs to the
observability platform you already run) and does not argue that it is the right one for
every case. The hub also records limits that surface once a forwarding path is live —
**the audit destination filling up stops client access rather than degrading monitoring**,
SMB access auditing records only the first read and first write per object, and p99 latency
cannot be derived from the CloudWatch volume metrics.

### Articles

- [AWS Blog: Auditing FSx for ONTAP using Splunk](https://aws.amazon.com/blogs/storage/auditing-user-and-administrative-actions-on-amazon-fsx-for-netapp-ontap-using-splunk/) (EC2 approach — this project provides the EC2-free alternative)

</details>

<details><summary>🔧 For Developers</summary>

```bash
npm install                  # Install dependencies
npm test                     # TypeScript tests
python -m pytest integrations/*/tests/ shared/lambda-layers/ems-parser/tests/ -v  # All Python tests
cfn-lint integrations/*/template.yaml   # Validate CloudFormation
```

- **Tech stack**: CloudFormation (YAML) · Terraform ([monitoring guide](docs/en/terraform-monitoring-guide.md): dashboard, custom-metrics and log-alarm modules, plus the optional SSD auto-increase module) · Python 3.12 Lambda · TypeScript · GitHub Actions CI
- **Contributing**: See [CONTRIBUTING.md](CONTRIBUTING.md)
- **Changelog**: See [CHANGELOG.md](CHANGELOG.md)
- **Roadmap**: See [ROADMAP.md](ROADMAP.md)

</details>

## License

MIT

---

🌐 [日本語](docs/ja/README.md) | **English**
