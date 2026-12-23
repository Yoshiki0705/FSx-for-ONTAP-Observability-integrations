# CrowdStrike Falcon LogScale Integration: Production Checklist

🌐 [日本語](../ja/production-checklist.md) | **English** (this page)

Use this list before moving the FSx for ONTAP to LogScale pipeline from a trial to production. Every item below was read against `integrations/crowdstrike/lambda/handler.py` and `integrations/crowdstrike/template.yaml` on `origin/main` (checked 2026-12-23), or against the cited LogScale page. Live LogScale ingest has not been verified in this repository (it needs a paid license, see the [README](../../README.md)), so none of the items has been run end to end against LogScale.

For the Datadog equivalent, see the [Datadog production checklist](../../../datadog/docs/en/production-checklist.md). For setup steps, see the [setup guide](setup-guide.md).

## Before the first delivery

- [ ] Confirm with CrowdStrike that HEC ingest is available to your tenant and what the daily ingest quota and retention are. The README records that the trial used for the sibling checks did not offer a data connector.
- [ ] Create a dedicated repository and an ingest token whose parser you chose. The LogScale HEC page documents that on the public endpoint the `index` field must match the repository of the token ([HEC API](https://library.humio.com/logscale-api/api-ingest-ingest-hec-post.html)). The handler sends `INDEX` (`fsxn_audit` in the template), so name the repository to match or change the parameter.
- [ ] Store the token in Secrets Manager. The handler accepts a plain string or JSON with an `ingest_token` or `token` key (`get_ingest_token`).
- [ ] Decide who owns token rotation and emergency revocation. The handler keeps the token in memory for the life of the Lambda execution environment (`_token_cache`) and does not reload it on a 401 or 403. After rotating the secret, force new execution environments (for example by updating the function configuration) before you expect the new token to be used.
- [ ] Confirm that audit events are approved to leave your network for the LogScale endpoint (data classification, egress policy).

## Handler behavior to decide on

- [ ] **Request size.** The handler sends all new events of one audit file in one HEC POST and does not split by size. The LogScale HEC page lists 413 (body too large) as a response code. A file that triggers it stops the run at that file on every schedule (tracked in issue #211). Set the ONTAP audit rotation size so a rotated file stays small, and watch the `HecFailure` alarm.
- [ ] **Overlapping runs.** The template does not set reserved concurrency. The checkpoint is read at the start of a run and written at the end, so two overlapping runs can send the same files twice. Set reserved concurrency to 1 on the function if duplicates matter to you.
- [ ] **Backlog.** `MaxKeysPerRun` (default 100, allowed 1 to 1000) bounds the files per run, and the handler stops starting new files when 30 seconds of the timeout remain. A large backlog drains over several runs; check that the schedule interval and the timeout fit your file arrival rate.
- [ ] **Timestamps.** The handler sets the top-level HEC `time` from the audit record when the timestamp parses. A record without a parseable timestamp is indexed at ingest time.
- [ ] **XML parsing.** The handler parses XML with the standard library `xml.etree.ElementTree`, not `defusedxml`. Decide whether the audit log content in the bucket is trusted before relying on that.
- [ ] **Checkpoint naming.** The checkpoint parameter name (`.../last-processed-key`) and its description in the template still say "key", while the handler stores a record timestamp (issue #212). Do not read the parameter value as an S3 key.

## Alarms and dashboards

The template creates four alarms. They notify only when `AlarmNotificationTopicArn` is set.

| Alarm | Metric | Condition |
|---|---|---|
| `*-errors` | Lambda `Errors` | Sum greater than 5 in 10 minutes |
| `*-dlq-depth` | SQS `ApproximateNumberOfMessagesVisible` | Greater than 0 in 5 minutes |
| `*-hec-failure` | `HecFailure` in `FSxONTAP/CrowdStrike/Pipeline` | Sum greater than 0 in 5 minutes |
| `*-delivery-latency` | `DeliveryLatencyMs` in the same namespace | Maximum above 60,000 ms for 2 periods |

- [ ] Set `AlarmNotificationTopicArn` to a topic someone reads.
- [ ] Decide whether you need an alarm on file age or checkpoint age. The handler emits `LogFileAgeSeconds`, but the template has no alarm on it, and none on the checkpoint.
- [ ] Test a failure once: make the token invalid in a non-production stack and confirm that `HecFailure` fires and the checkpoint does not advance.

## Recovery

- [ ] Read the [DLQ replay runbook](../../../../docs/en/runbooks/dlq-replay.md). The DLQ holds the scheduler's invocation input for 14 days (`MessageRetentionPeriod: 1209600`), not the HEC payloads, so a replay re-runs the poller.
- [ ] Decide how long an outage you must recover from, and rehearse one in a non-production stack. No such rehearsal is recorded in this repository.

## Audit log retention

- [ ] Decide where the original ONTAP audit files are kept and for how long, separately from LogScale retention. If you apply an immutability feature such as S3 Object Lock to a copy of them, a person must choose the mode and the retention period; this checklist does not suggest values, and the operation cannot be undone.
- [ ] Confirm that the audit log destination (the `-destination` of `vserver audit show`) is the dedicated audit volume, not the SVM root volume ([getting started](../../../../docs/en/getting-started.md)). Whether root volume content is covered by SVM disaster recovery was not checked here; confirm it in the ONTAP documentation before choosing the placement. For audit format and destination choices see [existing audit tool coexistence](../../../../docs/en/existing-audit-tool-coexistence.md).
