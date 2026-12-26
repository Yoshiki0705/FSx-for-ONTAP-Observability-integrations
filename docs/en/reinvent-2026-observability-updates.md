# Observability updates around re:Invent 2026 and what they change in this repository

🌐 [日本語](../ja/reinvent-2026-observability-updates.md) | **English** (this page)

Around re:Invent 2026 (2026-11-30 to 12-04), AWS and Splunk announced several changes that touch Amazon CloudWatch, Splunk integration and the management plane of Amazon FSx for NetApp ONTAP. This page sorts out which part of this repository's audit log delivery (FSx for ONTAP → S3 Access Points → Lambda → each vendor) each one changes. It is written for readers reconsidering how they deliver to Splunk, and for readers who want to send logs already in CloudWatch Logs to an OpenTelemetry-capable backend.

## Conclusion

- **CloudWatch Logs subscription filters can now send directly to an OTLP HTTPS endpoint.** With Splunk's official OTLP input add-on on Splunk Enterprise, logs reached Splunk with no Lambda function and no OTel Collector in between. I checked this in the Tokyo Region on 2026-12-24. Authentication uses the "API key" scheme with the header name `Authorization` and the secret value `Splunk <HEC token>`. The "Bearer token" scheme was rejected by the test message sent at creation.
- **This repository's audit logs do not pass through CloudWatch Logs.** A Lambda function reads them from S3 Access Points and sends them to HEC. The subscription filter path applies only to logs that are already in CloudWatch Logs (the Lambda functions' own logs, the logs of the function receiving EMS webhooks, or a design that first writes audit logs to a log group). It does not replace the existing direct-to-HEC path.
- **The only destination port is 443.** On 2026-12-24 the AWS documentation allowed ports 443 and 4318, but data did not arrive on 4318, and exposing the same Splunk input on port 443 delivered it. The current documentation, which I re-read on 2026-12-26, allows port 443 only (details in [Results of the OTLP delivery test to Splunk](#results-of-the-otlp-delivery-test-to-splunk)).
- The Splunk SecOps on AWS beta and the CloudWatch Omni updates do not change this repository's implementation. The FSx for ONTAP updates (third generation, server-side copy through S3 Access Points, CloudFormation support for snapshots and SnapMirror) do not change how audit logs are read.

## List of updates

The "What the announcement says" column is based on the text of each announcement. Entries in the last column that carry a date are results I checked on a live environment.

| Announcement (date posted) | What the announcement says | Effect on this repository |
|---|---|---|
| [CloudWatch Logs subscription filters support OTLP delivery](https://aws.amazon.com/about-aws/whats-new/2026/12/cloudwatch-logs-otlp-delivery/) (2026-12) | Sends logs and traces directly to an OTLP HTTP endpoint. Logs not in OpenTelemetry format are converted to OTLP log records and given the log group and log stream names as attributes. All commercial Regions except Middle East (Bahrain) and Middle East (UAE) | Adds one more way to send logs that are in CloudWatch Logs to Splunk. Delivery to Splunk Enterprise with the OTLP input add-on was confirmed (2026-12-24, `ap-northeast-1`) |
| [Native OTLP log ingestion for the Splunk Platform](https://www.splunk.com/en_us/blog/platform/expanding-log-ingestion-options-with-opentelemetry.html) (2026-04-30, Splunk blog) | Ingests logs over OTLP from the Splunk Distribution of OpenTelemetry Collector. The receiver is the [Splunk Connect for OTLP](https://github.com/splunk/splunk-connect-for-otlp) add-on, authenticated with HEC tokens | The receiving end of the row above. The add-on repository is deprecated, and its README says the code moves to `packaging/otlpinput` in `signalfx/splunk-otel-collector` |
| [Splunk SecOps on AWS](https://www.splunk.com/en_us/blog/security/meet-splunk-secops-on-aws.html) (beta, during re:Invent) | Streaming detection on CloudWatch log groups, ingestion of GuardDuty and Security Hub findings, normalization to OCSF. Press coverage reports general availability planned for 2027 | Could apply to a design that keeps audit logs in CloudWatch Logs. Not tried, because it is in beta |
| [CloudWatch Omni adds agent experiments, agent cost and SLOs](https://aws.amazon.com/about-aws/whats-new/2026/12/cloudwatch-omni-agent-observability-v2/) (2026-12) | Detects AI agent quality regressions, shows agent cost (preview), adds SLOs | No effect. This repository does not observe AI agents |
| [CloudWatch ingests AWS Config configuration items](https://aws.amazon.com/about-aws/whats-new/2026/12/cloudwatch-aws-config-items/) (2026-12) | Delivers configuration items to a log group, queryable with Logs Insights or CloudWatch Omni | Changes to security groups or Secrets Manager could be correlated with audit logs in the same CloudWatch Logs. Not tried |
| [Third-generation FSx for ONTAP file systems](https://aws.amazon.com/about-aws/whats-new/2026/11/amazon-fsx-for-netapp-ontap-third-generation/) (2026-11) | Up to 18 GB/s per HA pair and up to 216 GB/s per file system | Where audit logs are written and how they are read does not change. If audit log volume grows, revisit the batch design in [Pipeline SLO](pipeline-slo.md) |
| [Server-side copy between S3 and FSx through S3 Access Points](https://aws.amazon.com/about-aws/whats-new/2026/11/s3-access-points-server-side-copy-fsx/) (2026-11) | `CopyObject` and `UploadPartCopy` copy between general purpose buckets and FSx file systems | Archiving audit logs to an S3 bucket might skip the download and upload. Not tried |
| [Console and CloudFormation support for snapshots, clones and SnapMirror](https://aws.amazon.com/about-aws/whats-new/2026/11/amazon-fsx-for-netapp-ontap-additional-resources/) (2026-11) | In addition to the ONTAP CLI and REST API, these can be created from the Amazon FSx API and CloudFormation | Automated response (`shared/python/ontap_response.py`) takes snapshots through the ONTAP REST API. Its behavior does not change |

CloudWatch Observations (preview) and CloudWatch Profiles (preview) are not in the table: articles reported them, but I could not find AWS announcement text for either.

## How to choose a path

```mermaid
flowchart TD
  A[Where are the logs] -->|FSx for ONTAP audit logs<br/>read through S3 Access Points| B[Existing Lambda → HEC<br/>the layout in this README]
  A -->|A CloudWatch Logs log group| C{Does the destination accept<br/>OTLP over HTTPS}
  C -->|Splunk Enterprise with<br/>the OTLP input add-on| D[Subscription filter<br/>OTLP delivery, port 443]
  C -->|HEC only| E[Firehose Splunk destination,<br/>or Lambda]
  B --> F{More than 1,000 events per second}
  F -->|Yes| G[Firehose path]
  F -->|No| B
```

## Results of the OTLP delivery test to Splunk

### Setup

| Item | Value |
|---|---|
| Date and time | 2026-12-24 15:08 to 16:05 (JST) |
| Region | `ap-northeast-1` |
| Splunk | `splunk/splunk:9.4` (9.4.18) in Docker on EC2 (t3.large, Amazon Linux 2023) |
| OTLP receiver | Splunk Connect for OTLP v0.4.1, TLS on, Let's Encrypt certificate |
| CloudWatch Logs calls | boto3 1.45.8. AWS CLI 2.38.3 and boto3 1.43.93 had no `otlpDestination` |
| Logs sent | One or two JSON events written with `PutLogEvents`, imitating FSx for ONTAP audit events. Not real audit logs |

Installing the add-on through Splunk's `SPLUNK_APPS_URL` created only `local/` in the add-on directory, and TLS connections to port 4318 failed. Extracting the release `.tgz` inside the container again started the receiver.

### Results

| What was tried | Result |
|---|---|
| "API key" scheme, header name `Authorization`, secret value `Splunk <HEC token>`, port 443 | The test message at creation passed, and all 3 attempts were searchable in Splunk (2 with Splunk exposed directly, 1 through a TLS-terminating relay) |
| "Bearer token" scheme, same secret | `PutSubscriptionFilter` failed with `InvalidParameterException: Could not deliver test message to HTTP endpoint`. CloudWatch Logs sends `Authorization: Bearer <value>`, and the add-on expects the `Splunk` scheme |
| "API key" scheme, port 4318 | Creating the filter succeeded, and the control message sent at creation (`CWL CONTROL MESSAGE: Checking health of destination OTLP endpoint.`) reached Splunk. Later logs did not arrive in any of 4 attempts, and the CloudWatch metric `DeliveryErrors` recorded `ErrorType=DESTINATION_UNREACHABLE`. Sending the exact body CloudWatch Logs had sent to port 4318 with `curl` returned HTTP 200 |

`DeliveryErrors` also recorded 1 to 2 errors per minute during the period when port 443 delivered. The metric did not show which request failed.

![The create menu for CloudWatch Logs subscription filters. The OTLP destination is the fifth option](../../integrations/splunk-serverless/screenshots/cwl-otlp-01-create-menu.png)

![The create form for an OTLP destination: signals, endpoint URL and authentication scheme. The URL is replaced with example.com](../../integrations/splunk-serverless/screenshots/cwl-otlp-02-create-form.png)

### Shape of the events in Splunk

| Splunk field | Value |
|---|---|
| `_raw` | The CloudWatch Logs message as is (for example `{"EventID":4663,"user":"..."}`). CloudWatch Logs does not parse JSON |
| `aws.log.group.names`, `aws.log.stream.names`, `aws.log.group.arns`, `aws.log.stream.arns` | Resource attributes added by CloudWatch Logs. They become indexed fields |
| `index` | `main`. The HEC token's default index (`fsxn_audit`) was not used |
| `host` | `unknown` |
| `sourcetype`, `source` | `splunk-connect-for-otlp`, `splunk-connect-for-otlp://otlp-connector` |

The add-on chooses the index from the resource attribute `com.splunk.index`. A CloudWatch Logs subscription filter can only add headers, not resource attributes. Routing to an index such as `fsxn_audit` therefore needs `props.conf` and `transforms.conf` on the Splunk side that look at `aws.log.group.names` (not tried; reason: time). This repository's search examples (`index=fsxn_audit`) and dashboards do not work unchanged.

> **Security note**: CloudWatch Logs does not publish its source IP ranges, so the receiver's security group opened port 443 to `0.0.0.0/0`. Only the HEC token and TLS protect the receiver. The token is kept in Secrets Manager, encrypted with a customer managed KMS key, and `logs.amazonaws.com` is allowed to read it through the secret's resource policy and the key policy (the [API reference](https://docs.aws.amazon.com/AmazonCloudWatchLogs/latest/APIReference/API_HttpAuthentication.html) says the AWS managed key `aws/secretsmanager` cannot be used).

> **Operations note**: The console create form showed "You can add up to 10 more headers" for additional headers. The [API reference](https://docs.aws.amazon.com/AmazonCloudWatchLogs/latest/APIReference/API_OtlpDestinationConfiguration.html) allows up to 20. I have not checked which is correct (reason: time; creating a filter with 11 or more headers would settle it).

### Not measured

| Item | Reason |
|---|---|
| Delivery to Splunk Cloud Platform | Product out of scope. I could not confirm in Splunk's documentation that Splunk Cloud exposes an OTLP receiver. Trials also do not provision the HEC DNS record ([Splunk verification record](verification-results-splunk.md)) |
| Why port 4318 did not deliver in the test | Time. What happens inside CloudWatch Logs is not visible to the user. I asked AWS Support on 2026-12-24. As of 2026-12-26 the public documentation allows only port 443 |
| Real FSx for ONTAP audit logs | Out of scope. This repository's audit logs do not pass through CloudWatch Logs |
| Delivery latency and throughput | Time. Only one or two events were sent |
| Cost compared with the Firehose Splunk destination | Time |

## FAQ

**Q. If I switch to this path, do I still need the audit log Lambda function?**
A. Yes. FSx for ONTAP audit logs have to be read from S3 Access Points and do not enter CloudWatch Logs automatically. This path applies only after the logs are written to CloudWatch Logs.

**Q. Does it work with Splunk Cloud?**
A. Not checked (reason: product out of scope; it needs a paid stack). A subscription filter sends to an endpoint that accepts OTLP over HTTPS on port 443 and has a public DNS name. Splunk Cloud's HEC accepts the HEC format.

**Q. Can I use port 4318?**
A. No. The [current documentation](https://docs.aws.amazon.com/AmazonCloudWatch/latest/logs/subscription-concepts.html), which I read on 2026-12-26, allows port 443 only. In the 2026-12-24 test, data did not arrive on 4318 even though the documentation at that time allowed it. Receive on 443. Forwarding port 443 to 4318 on the receiver's host (`iptables` `REDIRECT`) is a layout that I confirmed delivers.

**Q. Can any backend use the Bearer token scheme?**
A. Any backend that accepts `Authorization: Bearer` can. The Splunk OTLP input add-on expects the `Splunk` scheme, so use the API key scheme and name the `Authorization` header.

## Steps to check it in your own environment

1. Install [Splunk Connect for OTLP](https://github.com/splunk/splunk-connect-for-otlp/releases) on Splunk Enterprise and expose its HTTP receiver (`http_port`) with TLS. Issue the certificate for a public DNS name.
2. Create a HEC token and store `Splunk <token>` as plain text in a Secrets Manager secret. Encrypt it with a customer managed KMS key, and allow `logs.amazonaws.com` `secretsmanager:GetSecretValue` and `kms:Decrypt`.
3. In the CloudWatch console, open the log group, and on the "Subscription filters" tab choose "Create", then "Create OTLP endpoint destination subscription filter".
4. Select only the "Logs" signal, enter `https://<host name>:443` as the endpoint URL, choose "API key", enter `Authorization` as the header name and the secret ARN, and choose "Start streaming".
5. Write logs to the log group. Confirm that the `AWS/Logs` metric `ForwardedLogEvents` (dimension `DestinationType=HTTP_OTLP`) increases, and that searching `source="splunk-connect-for-otlp://*"` in Splunk returns the events.

## Related Documents

- [Splunk Serverless Integration Verification Results](verification-results-splunk.md)
- [Splunk Serverless Integration README](../../integrations/splunk-serverless/README.md)
- [Vendor Comparison](vendor-comparison.md)
- [OTel Collector Integration E2E Verification Results](verification-results-otel-collector.md)
- [CloudWatch Logs subscription filter concepts (AWS documentation)](https://docs.aws.amazon.com/AmazonCloudWatch/latest/logs/subscription-concepts.html)
- [OpenTelemetry attributes added to exported logs (AWS documentation)](https://docs.aws.amazon.com/AmazonCloudWatch/latest/logs/Subscriptions-otlp-attributes.html)
