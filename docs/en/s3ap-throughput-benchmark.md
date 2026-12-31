# S3 Access Point Read Throughput Benchmark

🌐 [日本語](../ja/s3ap-throughput-benchmark.md) | **English** (this page)

## Purpose

This document provides a benchmark methodology and reference results for reading Amazon FSx for NetApp ONTAP audit logs via S3 Access Points. Use these results as a **sizing reference, not a service limit**.

The four sections "Measured in this repository (2026-10-10)", "Pooled re-measurement (2026-10-10)", "Tier comparison: SSD and capacity pool (2026-10-11)", and "Tiering path: direct ALL and NONE-then-ALL (2026-10-11)" hold the only S3 Access Points read-latency measurements in this repository. Their raw data is committed under `benchmark/s3ap-throughput/results/2026-10-10/` (averaged class percentiles), `benchmark/s3ap-throughput/results/2026-10-10-pooled/` (pooled class percentiles), `benchmark/s3ap-throughput/results/2026-10-11-tier/` (volumes with the NONE and ALL tiering policies, with the analysis scripts), `benchmark/s3ap-throughput/results/2026-10-11-tier-path/` (volumes that reached the ALL policy directly or by a switch from NONE, with the analysis scripts), and `benchmark/s3ap-throughput/results/2026-10-11-tier-elapsed/` (two further volumes read at exchanged elapsed times, with the analysis scripts that also compare the eight volumes of the three experiments). The position check is a subsection group of the second section, and its raw data is committed under `benchmark/s3ap-throughput/results/2026-10-10-position/`. The values under "Reference Results" are transcribed from sibling repositories.

> **Caveat**: Results are specific to the test environment described below. Your throughput will vary based on FSx throughput capacity, object size distribution, network path, concurrency, and workload mix. Always validate in your own environment.

> **Reader path:** Where results for other protocols and topics are located is mapped in the Adoption Playbook's [performance hub](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/en/domains/performance/README.md) and [performance evidence map](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/en/reference/performance-evidence-map.md). **The basis of the figures on this page is the run IDs in "Test Environment" and the raw data under `benchmark/s3ap-throughput/results/`.** The Playbook guides readers; this page does not rely on it.

## Test Environment

The table describes the 2026-10-10 measurement. The pooled re-measurement and the position check the same day used the same file system, volume, and Lambda settings; their differences are listed under "Pooled re-measurement (2026-10-10)" and "Position check: question, design, and differences from the pooled runs". The tier comparison of 2026-10-11 used three other volumes on a file system of the same type and sizing (SINGLE_AZ_1, 128 MBps, 1024 GiB SSD); its environment is listed in its own section. The tiering path experiment of 2026-10-11 used five other volumes on the same file system as the tier comparison and also has its own environment section. Experiment 3 of the same section (2026-10-11, 15:45 to 16:37 UTC) used two further volumes on that file system; its environment table is under "Experiment 3: environment and schedule".

| Parameter | Value |
|-----------|-------|
| Measurement date | 2026-10-10 |
| File system | SINGLE_AZ_1 (first generation), 1 HA pair, 1024 GiB SSD |
| FSx for ONTAP throughput capacity | 128 MBps |
| SVM and volume | One volume of one SVM (the file system has several SVMs) |
| Volume tiering policy | AUTO, cooling period 31 days (read from the FSx API on 2026-10-10) |
| Data tier at read time | SSD (primary tier). Inferred from the policy and the age of the objects (written minutes before the reads, cooling period 31 days). Not verified from a per-tier capacity metric; none was taken during the run |
| ONTAP version | 9.18.1P6, as read on 2026-10-06 through the ONTAP REST API on this file system (not re-read on the measurement day). A later read on 2026-10-11 returned 9.19.1P2. The date of the change is unknown, so the version in effect on the measurement day is not known ([record](verification-results-cloudwatch-monitoring.md#qtree-quota-monitor-run-with-a-read-only-ontap-account-on-2026-10-11)) |
| S3 Access Points type | ONTAP, internet origin, file system identity is UNIX user `root` |
| Client | The tool in `benchmark/s3ap-throughput/`, deployed as a Lambda function |
| Lambda memory and timeout | 256 MB, 300 s |
| Lambda placement | Outside VPC (no VPC config) |
| AWS Region | ap-northeast-1 |
| Test objects | Random bytes, 3 objects each of 1 KB, 100 KB, 1 MB, and 5 MB, one prefix per size |
| Benchmark run IDs | `bench-s3ap-2026-10-10` (run 1), `bench-s3ap-2026-10-10-r2` (run 2) |
| Pooled re-measurement run IDs | `bench-s3ap-2026-10-10-pooled-r1`, `bench-s3ap-2026-10-10-pooled-r2`, `bench-s3ap-2026-10-10-pooled-r3` |
| Position check run IDs | `position-r1-<series>`, `position-seq-r2-<series>`, `position-seq-r3-<series>` (sequential, counted); `position-r2-<series>`, `position-r3-<series>` (overlapped side set); the series IDs are listed in the results README |
| Tier comparison run IDs | `tier-r<run>-<condition>-<size>` (run 1 to 3; condition `a1`, `a2`, `b`; size `s64k`, `s1m`, `s5m`) and `tier-warm-<condition>` |
| Tiering path run IDs (experiment 2) | `x2-warm-<volume>`, `x2-pre-<volume>-r<n>`, `x2-cold-<volume>`, `x2-k1first-c<cohort>-<size>`, `x2-k1re-c<cohort>-<size>`, and `x2-coldre-m<minutes>-<volume>` (volume `k1`, `s2`, `s3`, `s3p`, `s4`; size `s64k`, `s1m`, `s5m`) |
| Experiment 3 run IDs | `x3-warm-<volume>` and `x3-<volume>-c<cohort>` (volume `dir`, `sw`; cohort `1`, `2`) |

## Methodology

### Test Script

The script below illustrates the method. The version of the tool in `benchmark/s3ap-throughput/` that produced the 2026-10-10 figures differs from it in two ways that affect how the figures read. It computes p50 and p99 by nearest rank instead of `statistics.median` and `int(iterations * 0.99)` indexing, and it returns per-size-class summaries in addition to per-object results.

```python
"""S3 AP throughput benchmark for FSx for ONTAP audit logs.

Run from Lambda or EC2 in the same region as the S3 Access Point.
"""

import time
import statistics
import boto3

s3 = boto3.client("s3")

S3_AP_ARN = "arn:aws:s3:ap-northeast-1:123456789012:accesspoint/fsxn-audit-ap"
PREFIX = "audit/svm-prod-01/2026/05/"


def benchmark_list_objects(iterations: int = 10) -> dict:
    """Measure ListObjectsV2 latency."""
    latencies = []
    for _ in range(iterations):
        start = time.perf_counter()
        s3.list_objects_v2(Bucket=S3_AP_ARN, Prefix=PREFIX, MaxKeys=100)
        latencies.append((time.perf_counter() - start) * 1000)
    return {
        "operation": "ListObjectsV2",
        "iterations": iterations,
        "p50_ms": statistics.median(latencies),
        "p99_ms": sorted(latencies)[int(iterations * 0.99)],
        "mean_ms": statistics.mean(latencies),
    }


def benchmark_get_object(keys: list[str], iterations: int = 5) -> dict:
    """Measure GetObject latency and throughput by object size."""
    results = []
    for key in keys:
        latencies = []
        sizes = []
        for _ in range(iterations):
            start = time.perf_counter()
            resp = s3.get_object(Bucket=S3_AP_ARN, Key=key)
            body = resp["Body"].read()
            latencies.append((time.perf_counter() - start) * 1000)
            sizes.append(len(body))
        avg_size = statistics.mean(sizes)
        avg_latency = statistics.mean(latencies)
        throughput_mbps = (avg_size / 1024 / 1024) / (avg_latency / 1000) if avg_latency > 0 else 0
        results.append({
            "key": key,
            "size_bytes": int(avg_size),
            "p50_ms": statistics.median(latencies),
            "p99_ms": sorted(latencies)[min(int(iterations * 0.99), iterations - 1)],
            "throughput_mbps": round(throughput_mbps, 2),
        })
    return results
```

### Object Size Categories

| Category | Typical Size | Description |
|----------|-------------|-------------|
| Small | 1-10 KB | Single audit event (JSON) |
| Medium | 100 KB - 1 MB | Rotated audit log file (typical) |
| Large | 1-5 MB | High-activity period log file |

## Measured in this repository (2026-10-10)

> **Measurement note**: This section is the earlier 2026-10-10 run. It used the averaging formula, so its p99 figures are not comparable with the p99 figures in "Pooled re-measurement (2026-10-10)", which are nearest-rank values over 120 pooled samples. Each class p99 in this section is the mean of three per-object p99 values, and each per-object p99 is the largest of 10 samples. For tail latency, take the figures from the pooled section and read them as indicative.

Evidence tier: `verified`, for one statement only. These latencies were observed in the environment under "Test Environment" on 2026-10-10. The tier does not cover other file systems, concurrency levels, network paths, or dates. Two runs were taken on the same day, about 20 minutes apart (raw timestamps 08:09 UTC and 08:29 UTC), so the figures show an observed range and not a stable value.

The volume's tiering policy was AUTO with a 31-day cooling period, and the test objects were written minutes before they were read. The reads are therefore inferred to have been served from the SSD (primary) tier. This is an inference from the policy and the object age. No per-tier capacity metric was captured during the run.

### Aggregation method

Each object was read 10 times in sequence (concurrency 1). ListObjectsV2 was called 20 times with no MaxKeys override, so the tool's default of 100 applied. The version of the tool that took these measurements computed nearest-rank p50 and p99 and the mean per object. The class-level p50 and p99 in the tables below are the simple mean of the three objects' own p50 and p99 values. They are not percentiles over the 30 pooled samples. Later versions of the tool compute the class figures over the pooled samples and mark each class with `percentile_method: "pooled_nearest_rank"` ([#147](https://github.com/Yoshiki0705/FSx-for-ONTAP-Observability-integrations/issues/147)); the raw files in `results/2026-10-10/` have no such key. The pooled re-measurement below used such a version. Class figures from a later version are therefore not directly comparable with the tables in this section. Throughput for one object is derived from that object's mean latency and size, and the class figure is the mean of the three. MB/s means MiB/s here (size divided by 1,048,576 bytes), as in the tool.

### Results of run 1 and run 2

Run 1 (`bench-s3ap-2026-10-10`, averaged class percentiles):

| Operation | p50 (ms) | p99 (ms) | Mean (ms) | Mean per-stream throughput (MB/s) |
|-----------|---------|---------|-----------|------------------------------------|
| ListObjectsV2 (20 iterations, 13 keys) | 29.788 | 278.046 | 44.2 | n/a |
| GetObject 1 KB | 40.577 | 43.14 | 40.753 | 0.02 |
| GetObject 100 KB | 49.89 | 58.157 | 50.798 | 1.93 |
| GetObject 1 MB | 60.388 | 74.535 | 62.883 | 15.94 |
| GetObject 5 MB | 119.753 | 191.688 | 131.909 | 38.13 |

Run 2 (`bench-s3ap-2026-10-10-r2`, averaged class percentiles):

| Operation | p50 (ms) | p99 (ms) | Mean (ms) | Mean per-stream throughput (MB/s) |
|-----------|---------|---------|-----------|------------------------------------|
| ListObjectsV2 (20 iterations, 13 keys) | 27.415 | 402.188 | 48.501 | n/a |
| GetObject 1 KB | 40.987 | 44.969 | 41.473 | 0.02 |
| GetObject 100 KB | 38.267 | 49.412 | 39.68 | 2.46 |
| GetObject 1 MB | 48.464 | 69.393 | 51.494 | 19.53 |
| GetObject 5 MB | 106.884 | 444.951 | 154.394 | 34.85 |

Between the two runs, p50 changed by 0.4 to 12.9 ms (largest change: 5 MB, 119.753 to 106.884 ms). p99 changed by 1.8 to 253.3 ms (ListObjectsV2 278.046 to 402.188 ms; 5 MB 191.688 to 444.951 ms).

### Limits of this measurement

- The p99 values are indicative only. Each per-object p99 is the maximum of 10 samples, and the ListObjectsV2 p99 is the maximum of 20 samples. In run 2, the 5 MB class p99 of 444.951 ms is the mean of three per-object maxima (152.683, 361.481, and 820.689 ms), so one slow read in one object sets most of it. The raw files keep summaries, not per-iteration samples, so the cause of a slow sample cannot be checked afterwards.
- Two runs do not establish statistical stability. No variance, confidence interval, or stable p99 is claimed.
- The ListObjectsV2 runs listed a prefix that held one pre-existing large file (about 103 MiB) in addition to the 12 test objects, so 13 keys were listed. The GetObject runs used one prefix per size and were not affected. A 13-key listing says nothing about directories with more keys.
- Throughput is per stream at concurrency 1, derived from mean latency and object size. It is not the file system's throughput limit and says nothing about concurrent reads. At 1 KB the figure reflects request latency, not bandwidth.
- The tool does not separate the Lambda cold-start effect. The first ListObjectsV2 sample, and the first request of each invocation, may include connection setup. The stored summaries do not show whether the maximum was the first call.
- Not covered: concurrency above 1, a VPC-attached Lambda or a NAT path (the latency differences in "Network Path" below were not derived from this measurement), other Lambda memory sizes, other throughput capacities, second-generation or multi-HA-pair file systems, and larger directories.
- Not covered by this run: volumes with the ALL tiering policy, and data already tiered to the capacity pool. A later measurement covers them for three object sizes at concurrency 1 on one file system; see "Tier comparison: SSD and capacity pool (2026-10-11)". The figures in this section are not capacity pool figures.

## Pooled re-measurement (2026-10-10)

Evidence tier: `verified`, for one statement only. These latencies were observed in the environment under "Test Environment" on 2026-10-10, in three runs between 14:55 and 14:59 UTC, later the same day than the earlier run (08:09 to 08:29 UTC), with a version of the tool that computes class percentiles over pooled samples. The tier does not cover other file systems, Regions, concurrency levels, network paths, or dates. Tables show tool output unless the heading says derived. Derived values were computed from the committed raw files and are not tool output. This is a sample run in one environment: a sizing reference, not a production estimate and not a service limit.

### Environment and differences from the earlier run

The file system, volume, Region, and Lambda settings are those under "Test Environment" (SINGLE_AZ_1, 128 MBps throughput capacity, 1 HA pair, 1024 GiB; the client is a 256 MB Lambda outside a VPC in the same Region). The volume's tiering policy was AUTO with a 31-day cooling period, read before and after the runs with identical values. SSD residency is inferred from the policy and the object age; no per-tier capacity metric was captured. The ONTAP version was not re-read for this re-measurement. The differences from the earlier run are:

| Item | Earlier run (averaged) | Pooled re-measurement |
|------|------------------------|-----------------------|
| Tool version | The version that averaged per-object percentiles per class | The tool at `main` commit `6808382` ([#147](https://github.com/Yoshiki0705/FSx-for-ONTAP-Observability-integrations/issues/147)) |
| Runs | 2, about 20 minutes apart | 3, within about 4 minutes |
| Reads per object | 10 | 40 |
| Samples per class | 30, not kept in the files | 120, kept as `samples_ms` |
| ListObjectsV2 | 20 iterations, 13 keys | 120 iterations, 12 keys |
| Test objects | Random bytes, 3 each of 1 KB, 100 KB, 1 MB, and 5 MB, one prefix per size; the ListObjectsV2 prefix also held a pre-existing 103 MiB file | Same layout under a new prefix that held only the 12 test objects |
| S3 Access Points | Type ONTAP, internet origin, UNIX user `root` | Same type; a new one created for this re-measurement and deleted afterwards |

The ListObjectsV2 figures of the two runs are therefore not strictly comparable (12 keys against 13, and 120 iterations against 20).

### Pooled aggregation and sampling

- Each class value is a nearest-rank figure over the pooled samples: 3 objects x 40 reads = 120 samples per class per run. Each class entry carries `percentile_method: "pooled_nearest_rank"` and `sample_count: 120`.
- Each object's raw latencies are stored in `per_object[].samples_ms` (40 per object).
- ListObjectsV2 is one series of 120 calls per run. Its result keeps no raw samples, so its p99 cannot be recomputed from the file.
- With 120 samples, the nearest-rank p99 is the second-largest sample.
- Reads were sequential in a single stream (concurrency 1). Throughput is per stream, not the file system limit. MB/s means MiB/s.
- In total there were 1,800 reads (360 ListObjectsV2 and 1,440 GetObject), and GetObject read about 2.1 GiB.

### Results of pooled runs 1 to 3

Each GetObject class value is a nearest-rank figure over 120 pooled samples (3 objects x 40 reads). ListObjectsV2 is one series of 120 calls. Max is the largest single read.

Pooled run 1 (`bench-s3ap-2026-10-10-pooled-r1`):

| Operation | p50 (ms) | p99 (ms) | Mean (ms) | Max (ms) | Mean per-stream throughput (MB/s) |
|-----------|---------|---------|-----------|----------|------------------------------------|
| ListObjectsV2 (120 iterations, 12 keys) | 28.11 | 267.198 | 34.352 | 349.378 | n/a |
| GetObject 1 KB | 44.008 | 229.291 | 46.56 | 235.698 | 0.02 |
| GetObject 100 KB | 44.939 | 169.818 | 48.671 | 244.485 | 2.01 |
| GetObject 1 MB | 60.024 | 291.514 | 65.402 | 376.875 | 15.36 |
| GetObject 5 MB | 120.898 | 263.822 | 129.447 | 545.569 | 38.63 |

Pooled run 2 (`bench-s3ap-2026-10-10-pooled-r2`):

| Operation | p50 (ms) | p99 (ms) | Mean (ms) | Max (ms) | Mean per-stream throughput (MB/s) |
|-----------|---------|---------|-----------|----------|------------------------------------|
| ListObjectsV2 (120 iterations, 12 keys) | 28.665 | 285.43 | 35.169 | 394.441 | n/a |
| GetObject 1 KB | 41.542 | 82.878 | 43.956 | 275.072 | 0.02 |
| GetObject 100 KB | 44.759 | 218.75 | 48.397 | 242.08 | 2.03 |
| GetObject 1 MB | 50.072 | 176.486 | 53.637 | 291.189 | 18.69 |
| GetObject 5 MB | 120.4 | 410.531 | 135.077 | 582.888 | 37.02 |

Pooled run 3 (`bench-s3ap-2026-10-10-pooled-r3`):

| Operation | p50 (ms) | p99 (ms) | Mean (ms) | Max (ms) | Mean per-stream throughput (MB/s) |
|-----------|---------|---------|-----------|----------|------------------------------------|
| ListObjectsV2 (120 iterations, 12 keys) | 28.58 | 234.278 | 33.887 | 310.04 | n/a |
| GetObject 1 KB | 44.786 | 208.932 | 48.404 | 318.009 | 0.02 |
| GetObject 100 KB | 38.132 | 59.016 | 42.305 | 328.127 | 2.34 |
| GetObject 1 MB | 51.964 | 203.847 | 56.805 | 315.515 | 17.62 |
| GetObject 5 MB | 118.597 | 501.195 | 135.154 | 518.805 | 37.06 |

### Class figures across the three runs (derived)

These figures are derived from the per-object samples of the three runs. They are not tool output. The pool is 3 runs x 3 objects x 40 reads = 360 samples per class, processed by nearest rank, so the p99 is the 4th-largest of 360. ListObjectsV2 is excluded because its result keeps no samples. A slow sample here is a sample at or above 3 times the class p50 in this table. The factor 3 is a chosen cut-off: the 5 MB run 2 sample at the 50th read (358.623 ms) is 1.2 ms below its threshold and is not counted.

| Size class | Samples | p50 (ms) | p99 (ms) | Max (ms) | Samples at or above 3 x p50 | Range of those samples (ms) |
|------------|---------|---------|---------|----------|------------------------------|------------------------------|
| 1 KB | 360 | 43.486 | 229.291 | 318.009 | 5 of 360 (1.4 %) | 208.932 to 318.009 |
| 100 KB | 360 | 43.833 | 218.75 | 328.127 | 5 of 360 (1.4 %) | 169.818 to 328.127 |
| 1 MB | 360 | 55.313 | 291.189 | 376.875 | 6 of 360 (1.7 %) | 176.486 to 376.875 |
| 5 MB | 360 | 119.944 | 501.195 | 582.888 | 7 of 360 (1.9 %) | 389.651 to 582.888 |

The 3 x p50 thresholds are 130.458, 131.499, 165.939, and 359.832 ms for 1 KB, 100 KB, 1 MB, and 5 MB.

The slow reads are concentrated at two positions in these 120-read invocations. This is derived from `samples_ms`, and these three runs do not isolate the cause. In all 12 GetObject invocations (4 size classes x 3 runs), the 100th read (object 3, read 20) took at least 3.8 times the class p50 in the table above (169.818 to 582.888 ms), and the 50th read (object 2, read 10) did so in 7 of 12. These two positions hold 19 of the 23 slow reads. The other 1,416 reads include 4 (0.3 %), all in the 5 MB class. One key listing precedes the first read of each invocation. In the position check taken later the same day (1 KB and 100 KB objects only), slow reads occurred only at multiples of 50, and the cause was not isolated there either.

### Comparison with the averaging formula (derived)

The earlier run reported each class p99 as the mean of three per-object p99 values (the averaging formula). The table applies the same formula to the per-object p99 values in the pooled-run files (40 samples per object) and sets it next to the pooled class p99 that the tool reported. The middle column is derived; the right column is tool output.

| Size class | Earlier run, averaged, 10 samples per object (run 1 / run 2) | Same formula on the pooled-run files, 40 samples per object (pooled run 1 / 2 / 3) | Pooled class p99, 120 samples (pooled run 1 / 2 / 3) |
|------------|------------------------------------------------|----------------------------------------------------|------------------------------------------|
| 1 KB | 43.14 / 44.969 | 172.5 / 130.2 / 199.1 | 229.291 / 82.878 / 208.932 |
| 100 KB | 58.157 / 49.412 | 156.9 / 171.7 / 146.1 | 169.818 / 218.75 / 59.016 |
| 1 MB | 74.535 / 69.393 | 251.7 / 191.2 / 201.2 | 291.514 / 176.486 / 203.847 |
| 5 MB | 191.688 / 444.951 | 336.9 / 450.7 / 399.9 | 263.822 / 410.531 / 501.195 |

The formula on 40-sample objects gives 130.2 to 251.7 ms for 1 KB to 1 MB, where the earlier run reported 43.14 to 74.535 ms from 10-sample objects. For 5 MB the two are in the same range (191.688 and 444.951 ms earlier; 336.9, 450.7, and 399.9 ms on the pooled-run files). A difference between the earlier p99 and the pooled p99 can come from the method, the sample count per object (10 earlier, 40 now), and the reads per invocation (30 earlier, 120 now); by itself it is not evidence that the file system changed.

Hypothesis, partly tested by the position check and not a re-test of the earlier run: each earlier invocation read 3 objects x 10 times = 30 times, so it never reached the 50th or the 100th read. If slow reads are tied to those positions in the invocation rather than to reads in general, a 30-read invocation would hold few of them. That would be consistent with the p99 values of 43 to 75 ms for 1 KB to 1 MB in the earlier run, and with 10-read objects that mostly held no slow read. The position check is consistent with this reading for invocations of similar length: invocations of 40 and 49 reads had no slow read (0 of 6), and no invocation had a slow read before its 50th read. It did not replay the earlier shape (it had no 30-read invocation, read 1 KB and 100 KB objects only, used a new S3 Access Points, and ran at a later time of day), and the earlier raw files keep no samples, so the earlier run itself cannot be checked. The hypothesis does not account for the 5 MB class: within its 30 reads, earlier run 2 had per-object largest values of 361.481 and 820.689 ms, and the position check did not read 5 MB objects.

### What the three runs support

- The class p50 varied by 2 to 20 % between runs. The spread within each class (largest class p50 divided by smallest, minus 1) is 2 % for 5 MB (118.597 to 120.898 ms), 8 % for 1 KB (41.542 to 44.786 ms), 18 % for 100 KB (38.132 to 44.939 ms), and 20 % for 1 MB (50.072 to 60.024 ms). With three runs, this statement is limited to these runs.
- A small share of reads took at least 3 times the class p50, in every size class. Of 360 samples, 5 (1.4 %) for 1 KB and 100 KB, 6 (1.7 %) for 1 MB, and 7 (1.9 %) for 5 MB. The ranges per class are in the derived table. These reads are not spread evenly: 19 of the 23 are the 50th or the 100th GetObject of an invocation (the 100th in all 12 invocations, the 50th in 7 of 12), and the other 1,416 reads include 4. These three runs do not isolate the cause of the slow reads or of the positional pattern: the client network path, the S3 Access Points front end, ONTAP, and Lambda were not separated in them. The position check below separates some candidates for the 100th-read event and leaves others open.
- A single run's class p99 is indicative only. With 120 pooled samples the class p99 is the second-largest sample, and it moved between runs. The largest p99 divided by the smallest is 1.7 for 1 MB (176.486 to 291.514 ms), 1.9 for 5 MB (263.822 to 501.195 ms), 2.8 for 1 KB (82.878 to 229.291 ms), and 3.7 for 100 KB (59.016 to 218.75 ms). The across-run p99 (4th-largest of 360) rests on a larger pool, but in every class that value is itself a 50th-read or 100th-read sample, and it is derived from three runs in one environment on one day.
- Across the three ListObjectsV2 series (12 keys), p50 ranged from 28.11 to 28.665 ms and p99 from 234.278 to 285.43 ms (the second-largest of 120).

### Limits of the pooled re-measurement

- Not covered: concurrency above 1, other file systems, other Regions, VPC-origin S3 Access Points, other Lambda memory sizes, and data not on SSD (capacity pool reads, tiering policy ALL; only "Tier comparison: SSD and capacity pool (2026-10-11)" and "Tiering path: direct ALL and NONE-then-ALL (2026-10-11)" cover these). The overlapped side set of the position check ran at about concurrency 2 by mistake; it is not a designed concurrency measurement.
- Not covered: other times of day. Only 08:09 to 08:29 UTC, 14:55 to 14:59 UTC, and (in the position check) 16:17 to 16:20 UTC on 2026-10-10 were sampled, and the sets use different aggregation or designs, so no time-of-day comparison is made.
- Throughput is per stream at concurrency 1. It is not the file system's throughput limit.
- That the reads were served from SSD is inferred from the tiering policy and was not measured.
- The tool does not separate the Lambda cold-start effect.
- The cause of the concentration of slow reads at the 50th and 100th read of an invocation is not isolated. The position check found the 100th-read event on a standard S3 bucket too and found it again at the 200th and 300th read. It did not separate an invocation-wide request counter from a connection-wide counter or from the lifetime of the client object, and it did not isolate the cause of the 50th-read events (see "Position check: what was and was not separated").
- The ListObjectsV2 p99 cannot be recomputed, because its result keeps no samples.
- Three runs do not establish statistical stability. No confidence interval is claimed.
- Request charges for this run were not estimated, and no cost figure is given.

### Position check: question, design, and differences from the pooled runs

Evidence tier: `verified`, for one statement only. These latencies were observed in the environment under "Test Environment" on 2026-10-10, in 40 invocations between 16:17 and 16:20 UTC, later the same day than the pooled re-measurement (14:55 to 14:59 UTC). The tier does not cover other file systems, Regions, clients, connection handling, concurrency levels, network paths, or dates. This is a sample run in one environment: a sizing reference, not a production estimate and not a service limit. Every count, ratio, and difference in this group is derived from `samples_ms` in the committed raw files under `benchmark/s3ap-throughput/results/2026-10-10-position/`; none of it is tool output.

The pooled re-measurement found that 19 of the 23 slow reads were the 50th or the 100th GetObject of an invocation. This check asks what ties slow reads to those positions. The predictions, the run order, and the slow-read criterion were written down before the first invocation.

The file system, volume, Region, and Lambda memory and VPC settings are those under "Test Environment" (256 MB, no VPC). The volume's tiering policy was AUTO with a 31-day cooling period, read before and after the runs with identical values. SSD residency is inferred from the policy and the object age; no per-tier capacity metric was captured. The ONTAP version was not re-read. The differences from the pooled re-measurement are:

| Item | Pooled re-measurement | Position check |
|------|-----------------------|----------------|
| Tool version | The tool at `main` commit `6808382` | The tool at `main` commit `d23f381`; `handler.py` is unchanged since `6808382` |
| Client | One boto3 S3 client per invocation, one key listing, then sequential GetObject calls at concurrency 1 | The same |
| S3 Access Points | A new one created for the re-measurement | A new one of the same type (ONTAP, internet origin, UNIX user `root`), created for this check and deleted afterwards |
| Test objects | 3 each of 1 KB, 100 KB, 1 MB, and 5 MB | 3 of 1 KB and 3 of 100 KB under a new prefix |
| Reads per invocation | 120 | 40 to 300, set per series |
| Diagnostic control | None | A temporary standard S3 bucket in the same Region, read by the same function: 3 objects of 1 KB, Block Public Access on, default encryption |

The series, each run as sequential invocations:

| Series | Target | Object size | Objects x reads per object | Reads per invocation | Sequential invocations |
|--------|--------|-------------|----------------------------|----------------------|------------------------|
| S0, replay of the pooled shape | S3 Access Points | 1 KB | 3 x 40 | 120 | 3 |
| S1, one object | S3 Access Points | 1 KB | 1 x 40, 1 x 49, 1 x 50, 1 x 100 | 40, 49, 50, 100 | 3 of each length (12) |
| S2, long invocation | S3 Access Points | 1 KB | 3 x 100 | 300 | 2 |
| S3, object size | S3 Access Points | 100 KB | 3 x 50 | 150 | 3 |
| S4, diagnostic control | Standard S3 bucket | 1 KB | 3 x 40, and 3 x 100 | 120, and 300 | 3, and 1 |

The invocations ran in three passes. The order inside a pass was fixed before the first invocation and interleaves the series. Each pass holds one invocation of S0, of each S1 length, of S3, and of S4 at 120 reads. Passes 1 and 2 also hold S2; pass 3 holds the 300-read S4 invocation instead. A read is slow when it is at least 3 times the median of that invocation's reads (all objects of the invocation, in measurement order). The pooled section used 3 times the class p50 over three runs, so counts in the two sections are not directly comparable. The ratio is recorded at every multiple of 50 whether or not it reaches 3.

> **Measurement note**: Passes 2 and 3 were first started at the same time by mistake, so about two invocations ran at once on the same S3 Access Points (concurrency about 2). Both passes were then re-run one invocation at a time in the planned order. The 24 sequential invocations (pass 1 and the two re-runs) are the primary set, and they are the only ones counted below. The 16 overlapped invocations are kept as a labelled side set; analysed afterwards with the same criterion, they show the same shape. All 40 invocations returned without a function error, and no read or invocation was dropped.

### Position check: slow reads occurred only at multiples of 50

Counts are from the 24 sequential invocations (20 on FSx for ONTAP S3 Access Points, 4 on the standard S3 control). Each cell is the number of invocations in which the read at that position was slow, out of the invocations that reached that position. In these invocations 32 of 2,787 reads were slow, and all 32 were at the 50th, 100th, 150th, 200th, 250th, or 300th read.

| Read position | FSx for ONTAP S3 Access Points (20 invocations) | Standard S3 bucket, diagnostic control (4 invocations) |
|---------------|--------------------------------------------------|--------------------------------------------------------|
| 50th | 9 of 14 | 0 of 4 |
| 100th | 11 of 11 | 4 of 4 |
| 150th | 2 of 5 | 0 of 1 |
| 200th | 2 of 2 | 1 of 1 |
| 250th | 0 of 2 | 0 of 1 |
| 300th | 2 of 2 | 1 of 1 |

- No read at a position that is not a multiple of 50 was slow, in any of the 24 sequential invocations or the 16 overlapped ones. The pooled runs had 4 slow reads outside the 50th and 100th read, all in the 5 MB class; this check read 1 KB and 100 KB only, so it neither confirms nor contradicts those 4.
- Invocations of 40 and 49 reads had no slow read (0 of 6). Invocations of 50 reads had exactly one, at the 50th read (3 of 3).
- The 100th, 200th, and 300th reads were slow in every invocation that reached them, on S3 Access Points (11 of 11, 2 of 2, 2 of 2) and on the standard S3 control (4 of 4, 1 of 1, 1 of 1). The repeating event at multiples of 100 is therefore not specific to S3 Access Points.
- The 50th, 150th, and 250th reads were intermittent on S3 Access Points (11 of 21 reads at those positions) and were not seen on the control (0 of 6). Of the 10 reads at those positions that were not slow, 8 were at most 1.68 times the invocation median and 2 were 2.67 and 2.79 times, just under the chosen cut-off of 3. Six control reads do not establish absence. In the overlapped side set the 250th read was slow in its one invocation, so absence at the 250th read is not established either.
- The 100 KB invocations (3) had slow reads at the same positions as the 1 KB ones: the 100th in 3 of 3, the 50th in 2 of 3, the 150th in 0 of 3, and none elsewhere. Three invocations do not establish equal rates.
- The first read of an invocation was not slow: its ratio to the invocation median had a median of 1.14 and a largest value of 1.90. Reads next to the multiples of 50 (the 49th and 51st, the 99th and 101st, and so on) were near the median: median ratio 1.02, largest 1.44.
- At the 100th, 200th, and 300th read the slow read was 3.49 to 7.59 times the invocation median on S3 Access Points (15 reads; +107.5 to +250.8 ms over invocation medians of 36.7 to 46.1 ms) and 3.42 to 4.55 times on the control (6 reads; +69.3 to +102.0 ms over medians of 27.9 to 29.3 ms). "+" means the read minus the invocation median.

> **Measurement note**: The standard S3 bucket is a diagnostic control for locating a cause. It is a different service path with no file system, so its medians (27.9 to 29.3 ms per invocation, and 36.7 to 46.1 ms on S3 Access Points) are listed to size the slow reads. They are not a like-for-like comparison, and no claim is made about either path's latency in general.

### Position check: predictions scored, and the one that did not hold as stated

The predictions were written before the first invocation. "Held" is judged against the primary set (the 24 sequential invocations).

| Prediction | Result |
|------------|--------|
| A slow read at every multiple of 50 that the invocation reaches | Did not hold as stated. It held for multiples of 100 (S3 Access Points 11 of 11, 2 of 2, 2 of 2; control 4 of 4, 1 of 1, 1 of 1) and failed for the odd multiples of 50 (the 50th, 150th, and 250th read: 11 of 21 on S3 Access Points, 0 of 6 on the control) |
| No slow read in invocations of 40 or 49 reads | Held: 0 of 6 |
| A slow read at the 50th read of a 50-read invocation | Held: 3 of 3 |
| No slow read at a position that is not a multiple of 50 | Held: none in the 24 sequential or the 16 overlapped invocations |
| The replay (S0) reproduces slow reads at the 50th and 100th read | Held: 100th read 3 of 3, 50th read 2 of 3 |
| At least one slow read at the 150th to 300th read of a 300-read invocation (the pre-registered falsifier was its absence) | Held. The falsifier did not occur: the data contradict "no slow read at the 150th to 300th read". On S3 Access Points the 150th, 200th, and 300th reads were slow in both 300-read invocations (the 250th in neither). The control's one 300-read invocation had the 200th and 300th reads slow and the 150th and 250th not. The reading "only two events per invocation (nothing after the 100th)" is not supported |
| The positions are the same at 100 KB as at 1 KB | Held for the positions, in 3 invocations. A size effect at the 150th read is not excluded: it was slow in 2 of 2 invocations at 1 KB (300 reads) and in 0 of 3 at 100 KB (150 reads), and the two groups differ in invocation length as well as in size |
| A standard S3 bucket read by the same function shows the same pattern if the cause is not specific to S3 Access Points | Partly: the multiples of 100 appeared on the control; the odd multiples of 50 did not (0 of 6) |

### Position check: a third-party report consistent with the 100th-read shape

Hypothesis, not checked at the connection level here. A public issue for the AWS SDK for Go v1 ([aws/aws-sdk-go issue 2825](https://github.com/aws/aws-sdk-go/issues/2825), 2019) reports that, for PutObject and UploadPart calls against standard S3, one HTTP connection was reused for 100 requests and the 101st request opened a new connection. In the same thread, a contributor to that repository wrote, after testing, that this "looks to be a behavior of S3 rather than the AWS SDK for Go": S3 closes a connection after it has received 100 requests on it. The reporter then saw a `Connection: close` header on the 100th response in a Wireshark capture, but not in the headers the Go client printed, and another contributor suggested that the Go HTTP client or transport removes that header. The tool here lists keys once before the reads on the same client, so the key listing is request 1 and the 100th GetObject is request 101. If the same happens here, the repeating slow reads at the 100th, 200th, and 300th read would be the first request on a new connection. That reading is consistent with the shape and is not verified: it is a user report and a contributor's comment in a public issue (2019) for a different SDK and different operations, it is not AWS documentation, no connection or packet trace was taken in this check, and the boto3 and urllib3 versions in the Lambda runtime were not recorded. The report does not address the 50th, 150th, and 250th-read events on S3 Access Points. No source for them was found; the search was not exhaustive.

### Position check: what was and was not separated

Separated by this series:

- The multiples-of-100 event is not specific to S3 Access Points: the standard S3 control, read by the same function in the same Region, showed it in every invocation that reached it.
- It is not tied to an object boundary. In the 120-read series (S0 and the control at 120 reads) the 100th read is the 20th read of object 3, and it was slow in 6 of 6 invocations; the last read of each object (40th, 80th, 120th) and the first read of objects 2 and 3 were not slow.
- It repeats: slow reads occurred at the 200th and 300th read, not only at the 100th.
- Slow reads did not occur before the 50th read of any invocation, and the first read of an invocation was not slow.
- The positions were the same at 1 KB and 100 KB (3 invocations at 100 KB).
- The overlapped side set (about concurrency 2) showed the same positions. It was an unplanned overlap and is not a concurrency measurement.

Not separated:

- An invocation-wide request counter, a connection-wide request counter, and the lifetime of the client object. In this tool they predict the same positions (one client, sequential reads, and a pooled connection that is expected, but not observed, to be reused). Separating them needs a tool option that recreates the client or the connection every N reads. That option has not been built.
- The cause of the 50th, 150th, and 250th-read events on S3 Access Points. The client network path, the S3 Access Points front end, ONTAP, and Lambda were not separated. The control did not show these events in 6 reads, which is too few to rule them out on the standard S3 path.
- Whether the connection was in fact replaced at the 100th request. No connection-level observation was made.

### Position check: practical reading and its bounds

In this tool's invocations of 100 or more reads (one client object, sequential reads, connection reuse not observed), all 21 reads at the 100th, 200th, and 300th positions took 3.4 to 7.6 times the invocation median, which is 21 slow reads out of 2,370 reads in those invocations (0.9 %, about one in 113, because the reads after the last multiple of 100 dilute the share). On S3 Access Points it was 3.49 to 7.59 times (+107.5 to +250.8 ms over invocation medians of 36.7 to 46.1 ms; 15 reads), and on the standard S3 control 3.42 to 4.55 times (+69.3 to +102.0 ms; 6 reads). On S3 Access Points, a further 8 of 18 reads at the 50th, 150th, and 250th positions in those invocations were slow (11 of 21 when the three 50-read invocations are included). These values come from this tool: one client per invocation, concurrency 1, 1 KB and 100 KB objects, a 256 MB Lambda outside a VPC, one environment on one day. They are not extrapolated to other clients, other connection handling, or concurrency above 1. A class p99 computed from fewer than 100 reads in one invocation cannot contain the 100th-read event, because such an invocation never reaches that position. The earlier statement stands that a single run's class p99 is indicative only.

### Limits of the position check

- Per-position counts range from 1 to 14 invocations (S3 Access Points: 14 at the 50th read, 11 at the 100th, 5 at the 150th, 2 at each of the 200th to 300th; control: 4 at the 50th and 100th, 1 at each of the 150th to 300th). No rate, variance, or confidence interval is claimed.
- One environment on one day (16:17 to 16:20 UTC), one S3 Access Points, one Lambda configuration. Objects of 1 KB and 100 KB only (100 KB in 3 invocations); 1 MB and 5 MB were not read.
- Concurrency 1 for the primary set. The overlapped side set ran at about concurrency 2 by mistake and is not a concurrency measurement. Concurrency above 1 is not covered.
- The factor 3 is a chosen cut-off. Two reads at the odd multiples were at 2.67 and 2.79 times the median, just below it. At positions that are not multiples of 50, the largest ratio in the 24 sequential invocations was 2.69 (the 102nd read of one control invocation); 3 of those 2,739 reads were at 2.0 or more, all on the control, and the largest on S3 Access Points was 1.94. In the overlapped side set the largest was 2.46 (control) and 1.95 (S3 Access Points).
- The boto3 and urllib3 versions in the Lambda runtime, and the cold or warm state of each invocation, were not recorded. No warm-up reads were excluded.
- No connection-level or packet-level observation was made, and the tool has no option to recreate the client every N reads.
- The standard S3 bucket is a diagnostic control for locating a cause, on a different service path with no file system. It is not a comparison of the two services.
- Not covered: other clients and SDKs, other Regions, a VPC-attached Lambda, and data not on SSD (capacity pool reads, tiering policy ALL; only "Tier comparison: SSD and capacity pool (2026-10-11)" and "Tiering path: direct ALL and NONE-then-ALL (2026-10-11)" cover these).
- Request charges were not estimated, and no cost figure is given.

## Tier comparison: SSD and capacity pool (2026-10-11)

Evidence tier: the measured values are `verified` for the environment, date, and sample size shown. Every other statement carries its own tier under "Evidence tiers of the statements in this section". These latencies and operation counts were observed in the environment under "Environment" below, on 2026-10-11, in 27 measured invocations between 08:38 and 09:24 UTC, with the tool at `main` commit `6808382`. The tier does not cover other file systems, Regions, ONTAP versions, object sizes, concurrency levels, network paths, or dates. This is a sample run in one environment: a sizing reference, not a production estimate and not a service limit. Tables show tool output unless the heading says derived. Derived values were computed from the committed raw files under `benchmark/s3ap-throughput/results/2026-10-11-tier/` and are not tool output.

On the volume with tiering policy ALL (B), the first read of an object took longer than on the two volumes with tiering policy NONE (A1 and A2) at 1 MiB and at 5 MiB, in all three runs. The per-run median difference D was +67.8 to +74.0 ms at 1 MiB (largest A1-A2 difference 14.0 ms) and +150.8 to +167.1 ms at 5 MiB (largest A1-A2 difference 21.5 ms). No difference is established at 64 KiB, or at any size when first and repeat reads are taken together. The B invocations caused 56, 56, and 54 capacity pool read operations at 1 MiB and 332, 323, and 298 at 5 MiB (5.4 to 5.6 and 29.8 to 33.2 per object), and none at 64 KiB. These are results for this environment and are not a general property of the service. They are for a volume created with policy ALL (B), whose data were written directly under that policy. A second experiment the same day on the same file system, in which volumes were changed from NONE to ALL after the data were written, found no capacity pool reads on their first reads: see "Tiering path: direct ALL and NONE-then-ALL (2026-10-11)".

### Question, design, and differences from the earlier runs

The question: when one procedure reads both, is the first read of an object that already sits in the capacity pool slower than the same read on SSD? Billing, other object sizes, concurrency above 1, and second-generation or Multi-AZ file systems are outside it.

- Three volumes on one SVM: A1 and A2 with tiering policy NONE, B with tiering policy ALL. B's policy was set at creation, so B is the directly written case: its data were written to a volume that already had policy ALL. A2 is there to show how far two volumes with the same policy differ. That difference is the noise floor for the A-versus-B difference.
- Each run reads objects that no earlier invocation had read (`run<run>/<size>/obj-00` to `obj-09`), so the first read of each object is its first read after the write. The bytes are random and differ per volume.
- One invocation lists a prefix once and reads each of its 10 objects 4 times in a row: 1 ListObjectsV2 and 40 GetObject requests on one new client, at concurrency 1. It makes 40 reads, so it does not reach the 50th read, where the position check first saw slow reads.
- Three read classes: first reads (read 1 of each object, n = 10 per invocation), repeat reads (reads 2 to 4, n = 30, each right after the first read of the same object), and all reads (n = 40).
- Three warm-up invocations ran before run 1: the `warm/` 64 KiB object read 4 times on each volume. They are kept in the raw data and not analysed. The tool has no warm-up option.
- The order of the conditions was rotated by Latin square, the size blocks ran in the order 64 KiB, 1 MiB, 5 MiB, invocations started 60 s apart, and the gap between runs was 637.9 s (run 1 to 2) and 653.8 s (run 2 to 3).

| Run | Order inside each size block | First start to last end (UTC) |
|-----|------------------------------|-------------------------------|
| 1 | A1, A2, B | 08:38:00 to 08:46:07 |
| 2 | A2, B, A1 | 08:56:45 to 09:04:49 |
| 3 | B, A1, A2 | 09:15:43 to 09:23:48 |

Run 3 was restarted from its first invocation after a credential refresh failure stopped the first attempt before any invocation; the schedule was not changed. The differences from the pooled re-measurement:

| Item | Pooled re-measurement (2026-10-10) | Tier comparison (2026-10-11) |
|------|------------------------------------|------------------------------|
| Volumes | 1, tiering policy AUTO | 3: NONE, NONE, ALL |
| Object sizes | 1 KB, 100 KB, 1 MB, 5 MB | 64 KiB, 1 MiB, 5 MiB |
| Objects per size in one invocation | 3 | 10 |
| Reads per object in one invocation | 40 | 4 |
| Requests in one GetObject invocation | 121 (1 listing, 120 reads) | 41 (1 listing, 40 reads) |
| Objects read in each run | The same objects in every run | A new set of objects in each run |
| Order of the conditions | One condition | Rotated per run |
| Decision rule | None, descriptive | Fixed before the first invocation |
| Warm-up | None | 3 dedicated invocations |
| ONTAP version | Not re-read | 9.19.1P2, read after the runs |

### Environment

The table lists what this measurement used and read back.

| Parameter | Value |
|-----------|-------|
| Measurement date and time | 2026-10-11. The 27 measured invocations ran from 08:38:00 to 09:23:48 UTC; the 3 warm-up invocations from 08:37:30 to 08:37:34 UTC |
| AWS Region | ap-northeast-1 |
| File system | SINGLE_AZ_1 (first generation), throughput capacity 128 MBps, 1024 GiB SSD |
| SSD utilization | About 3.5 % in a CloudWatch `StorageCapacityUtilization` reading taken before the volumes were created. It was not re-read afterwards and is not in the committed raw data. At or below 50 % only volumes with tiering policy ALL tier data ([documented](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/volume-storage-capacity.html)) |
| ONTAP version | 9.19.1P2, read through the ONTAP REST API after the runs. The 2026-10-10 tables record 9.18.1P6 (see "Test Environment"), so the versions differ and no comparison with those tables is claimed |
| Volumes | Three on one SVM, 1024 MiB each, UNIX security style, snapshot policy none (specified at creation, not read back). A1 and A2: tiering policy NONE. B: tiering policy ALL. The tiering policies were set at creation and read back through the ONTAP REST API after the runs |
| Cloud retrieval policy | `default` on all three volumes, read through the ONTAP REST API after the runs |
| Storage efficiency | Compression `inline` and deduplication `both` on all three volumes, read back through the ONTAP REST API after the runs. The test data are random bytes |
| Tier state at the start | B held 190,775,296 B in the capacity pool tier at three polls (08:31:55, 08:34:20, and 08:37:14 UTC) and A1 and A2 held 0 B. 190,775,296 B is the combined size of the 91 objects written to B (65,536 + 30 x 6,356,992 B) |
| Write to first read | Writes (`put-object` through the S3 Access Points) finished at 08:31:31 UTC. B invocations started 8.5 to 50.2 minutes later and all 27 invocations 6.5 to 52.2 minutes later. The earliest B invocation started 8.1 minutes after the first poll that showed the data in the capacity pool |
| S3 Access Points | Three, one per volume. Type ONTAP, internet origin, file system identity is UNIX user `root` |
| Client | The tool in `benchmark/s3ap-throughput/` at `main` commit `6808382` (`handler.py` and `template.yaml` unchanged since). Lambda Python 3.12, 256 MB, 300 s timeout, no VPC config. A new boto3 client per invocation. The boto3 and urllib3 versions and the cold or warm start of each invocation were not recorded |
| Test | `GetObject` with `max_keys` 10 and `iterations` 4 (`max_keys` 1 for warm-up). Concurrency 1: reads are sequential in a single stream |
| Test objects | Random bytes, different on each volume. Per run, 10 objects each of 64 KiB, 1 MiB, and 5 MiB (65,536, 1,048,576, and 5,242,880 bytes; labelled `64KB`, `1MB`, and `5MB` in the raw files), plus one 64 KiB `warm/` object |
| Percentiles | Nearest rank over the samples of a class, the tool's `pooled_nearest_rank`. The analysis uses the same definition. MB/s in the raw files means MiB/s |
| Benchmark run IDs | `tier-r<run>-<condition>-<size>` with run 1 to 3, condition `a1`, `a2`, or `b`, and size `s64k`, `s1m`, or `s5m`; warm-up `tier-warm-<condition>` |
| Totals | 27 measured invocations (27 ListObjectsV2 and 1,080 GetObject) and 3 warm-up invocations (3 and 12); 1,092 GetObject reads, 2,289,303,552 bytes |
| Raw data | `benchmark/s3ap-throughput/results/2026-10-11-tier/` |
| Cleanup | The three volumes and the three S3 Access Points were deleted afterwards. The file system and its other volumes and S3 Access Points were not changed. The deleted volumes were still in ONTAP's volume recovery queue at the end; their retention period was not read and they were not purged The queue was emptied after experiment 4; see "Experiment 4: environment and schedule". |

### Decision rule fixed before the first invocation

For a size and a read class, let `m_A1(r)`, `m_A2(r)`, and `m_B(r)` be the medians of the invocations of run `r`. Then:

- `D(r) = m_B(r) - (m_A1(r) + m_A2(r)) / 2`
- `N(r) = |m_A1(r) - m_A2(r)|`
- `N_largest` is the largest `N(r)` over the three runs.

B is called slower for that size and class only if `D(r) > 0` and `D(r) > N_largest` in all three runs. Otherwise no difference is established (`open`). The rule covers the first-read class and the all-reads class. Repeat reads are reported without a rule. The rule is one-sided: it does not test whether B is faster, and no such claim is made. The rule text was written before the first invocation, in a plan file that is not in this repository, so the order of rule and data cannot be checked from the repository.

### Results by run (derived)

Rule outcome per size and class:

| Size | Class | D(1) / D(2) / D(3) (ms) | N_largest (ms) | Rule |
|------|-------|-------------------------|----------------|------|
| 64 KiB | first reads | -1.80 / -0.84 / -4.32 | 7.40 | not met, `open` |
| 64 KiB | all reads | -2.80 / -0.08 / -3.27 | 7.73 | not met, `open` |
| 1 MiB | first reads | +72.33 / +67.80 / +73.97 | 14.01 | met |
| 1 MiB | all reads | -11.69 / +7.89 / +12.41 | 14.98 | not met, `open` |
| 5 MiB | first reads | +165.43 / +167.09 / +150.78 | 21.47 | met |
| 5 MiB | all reads | +7.52 / +10.82 / +17.90 | 19.56 | not met (D below N_largest in all three runs), `open` |

At 64 KiB first reads, D is negative in all three runs, but its absolute value (0.84 to 4.32 ms) is below N_largest, so neither direction is claimed.

Medians per run (ms). D = B - (A1 + A2) / 2 and N = |A1 - A2|.

| Size | Class (n per invocation) | Run | A1 | A2 | B | D | N |
|------|--------------------------|-----|----|----|---|---|---|
| 64 KiB | first reads (10) | 1 | 38.75 | 46.15 | 40.65 | -1.80 | 7.40 |
| 64 KiB | first reads (10) | 2 | 43.06 | 46.29 | 43.84 | -0.84 | 3.23 |
| 64 KiB | first reads (10) | 3 | 44.49 | 45.46 | 40.66 | -4.32 | 0.97 |
| 64 KiB | repeat reads (30) | 1 | 37.88 | 45.79 | 39.27 | -2.57 | 7.91 |
| 64 KiB | repeat reads (30) | 2 | 40.79 | 45.34 | 43.20 | +0.13 | 4.55 |
| 64 KiB | repeat reads (30) | 3 | 44.36 | 43.00 | 40.51 | -3.17 | 1.35 |
| 64 KiB | all reads (40) | 1 | 38.42 | 46.15 | 39.49 | -2.80 | 7.73 |
| 64 KiB | all reads (40) | 2 | 41.91 | 45.74 | 43.75 | -0.08 | 3.82 |
| 64 KiB | all reads (40) | 3 | 44.49 | 43.12 | 40.54 | -3.27 | 1.37 |
| 1 MiB | first reads (10) | 1 | 52.61 | 46.44 | 121.86 | +72.33 | 6.17 |
| 1 MiB | first reads (10) | 2 | 46.19 | 60.20 | 120.99 | +67.80 | 14.01 |
| 1 MiB | first reads (10) | 3 | 53.14 | 44.32 | 122.70 | +73.97 | 8.82 |
| 1 MiB | repeat reads (30) | 1 | 51.45 | 54.92 | 41.05 | -12.14 | 3.47 |
| 1 MiB | repeat reads (30) | 2 | 44.41 | 58.92 | 59.74 | +8.08 | 14.51 |
| 1 MiB | repeat reads (30) | 3 | 50.48 | 42.49 | 59.79 | +13.31 | 7.99 |
| 1 MiB | all reads (40) | 1 | 51.73 | 54.92 | 41.63 | -11.69 | 3.19 |
| 1 MiB | all reads (40) | 2 | 44.62 | 59.60 | 60.00 | +7.89 | 14.98 |
| 1 MiB | all reads (40) | 3 | 51.36 | 43.66 | 59.92 | +12.41 | 7.70 |
| 5 MiB | first reads (10) | 1 | 122.72 | 101.25 | 277.41 | +165.43 | 21.47 |
| 5 MiB | first reads (10) | 2 | 119.98 | 101.47 | 277.82 | +167.09 | 18.51 |
| 5 MiB | first reads (10) | 3 | 118.79 | 100.95 | 260.65 | +150.78 | 17.83 |
| 5 MiB | repeat reads (30) | 1 | 120.23 | 103.35 | 118.07 | +6.28 | 16.89 |
| 5 MiB | repeat reads (30) | 2 | 101.37 | 117.23 | 119.72 | +10.42 | 15.86 |
| 5 MiB | repeat reads (30) | 3 | 101.01 | 101.45 | 118.83 | +17.60 | 0.44 |
| 5 MiB | all reads (40) | 1 | 121.29 | 101.73 | 119.03 | +7.52 | 19.56 |
| 5 MiB | all reads (40) | 2 | 115.43 | 103.11 | 120.09 | +10.82 | 12.32 |
| 5 MiB | all reads (40) | 3 | 101.85 | 101.45 | 119.55 | +17.90 | 0.39 |

First reads at 1 MiB and 5 MiB meet the rule. No other size and class does. The rule does not cover repeat reads: their D is 12.14 ms below zero in run 1 at 1 MiB and 17.60 ms above zero in run 3 at 5 MiB.

### Pooled figures across the three runs (derived)

Descriptive only. A is A1 and A2 pooled, so n is 60, 180, or 240 for A and 30, 90, or 120 for B. The percentile is nearest rank over the pooled samples.

| Size | Class | A: n, p50, p90 (ms) | B: n, p50, p90 (ms) | p50 difference (ms) |
|------|-------|---------------------|---------------------|---------------------|
| 64 KiB | first reads | 60, 45.46, 51.19 | 30, 41.08, 47.49 | -4.39 |
| 64 KiB | repeat reads | 180, 43.35, 47.17 | 90, 40.81, 44.83 | -2.54 |
| 64 KiB | all reads | 240, 43.72, 48.31 | 120, 40.87, 45.39 | -2.85 |
| 1 MiB | first reads | 60, 53.70, 66.48 | 30, 122.70, 163.98 | +69.00 |
| 1 MiB | repeat reads | 180, 52.00, 60.02 | 90, 54.65, 60.26 | +2.65 |
| 1 MiB | all reads | 240, 52.61, 60.51 | 120, 59.79, 135.38 | +7.18 |
| 5 MiB | first reads | 60, 118.15, 140.90 | 30, 277.82, 363.60 | +159.66 |
| 5 MiB | repeat reads | 180, 103.02, 138.66 | 90, 118.73, 137.57 | +15.71 |
| 5 MiB | all reads | 240, 116.69, 139.26 | 120, 119.78, 296.62 | +3.09 |

First reads are one quarter of all reads. The all-reads p90 gap (1 MiB: 60.51 against 135.38 ms; 5 MiB: 139.26 against 296.62 ms) comes from them, while the all-reads p50 gap is +7.18 and +3.09 ms. The first-read distributions overlap. At 1 MiB, B first reads ranged from 89.963 to 218.758 ms and A from 41.352 to 108.572 ms; 6 of the 30 B first reads were not above the largest A first read. At 5 MiB, B ranged from 200.668 to 532.045 ms and A from 82.329 to 251.076 ms; 5 of 30 were not above it. Because the distributions overlap, the result concerns the median, and an individual B read can be as fast as an A read.

### Capacity pool reads per invocation (derived)

Each B invocation is assigned the CloudWatch 1-minute `CapacityPoolReadOperations` and `CapacityPoolReadBytes` buckets from its start minute through the minute after its end. In runs 2 and 3, all four B invocations that had capacity pool reads (1 MiB and 5 MiB, started 43 to 45 seconds past the minute) had every operation in the next minute's bucket; the two such invocations in run 1 (started at :00) did not. The cause was not investigated. B invocations are at least 3 minutes apart, so the windows do not overlap. The window affects this table only, not the decision rule.

| Invocation | Operations | Bytes | One pass of the objects (10 x size) | Bytes as share of one pass |
|------------|-----------:|------:|------------------------------------:|---------------------------:|
| run 1, 64 KiB | 0 | 0 | 655,360 | 0 % |
| run 1, 1 MiB | 56 | 9,907,200 | 10,485,760 | 94.5 % |
| run 1, 5 MiB | 332 | 52,243,968 | 52,428,800 | 99.6 % |
| run 2, 64 KiB | 0 | 0 | 655,360 | 0 % |
| run 2, 1 MiB | 56 | 9,907,200 | 10,485,760 | 94.5 % |
| run 2, 5 MiB | 323 | 52,227,456 | 52,428,800 | 99.6 % |
| run 3, 64 KiB | 0 | 0 | 655,360 | 0 % |
| run 3, 1 MiB | 54 | 9,948,480 | 10,485,760 | 94.9 % |
| run 3, 5 MiB | 298 | 50,151,072 | 52,428,800 | 95.7 % |

- A1 and A2 show 0 in every bucket of the CloudWatch window (08:30 to 09:26 UTC), for all four capacity pool metrics.
- The 64 KiB invocations caused no capacity pool reads, although the capacity pool tier of B held the combined size of all objects written to it.
- Each invocation reads every object 4 times, but the bytes read from the capacity pool are about one pass of the object bytes (94.5 % to 99.6 %), not four. At 5 MiB they are 23.9 % to 24.9 % of the 209,715,200 B that four passes would be. In total, the capacity pool served about one read of each object for four reads by the client.
- Per object, that is 5.4 to 5.6 operations at 1 MiB (176,914 to 184,231 bytes per operation) and 29.8 to 33.2 operations at 5 MiB (157,361 to 168,292 bytes per operation).
- Two buckets outside any invocation window have B read operations: 2 operations (8,192 B) at 08:30 UTC and 1 operation (4,096 B) at 08:31 UTC, which is 4,096 B each. They coincide with B's capacity pool writes in the same buckets. AWS documents that ONTAP performs a read on the capacity pool right after a write (`documented`, [Volume metrics](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/volume-metrics.html)).

Per-run sums of the per-invocation CloudWatch values, next to the increase of the node-level `get` row of the ONTAP `object_store_client_op` counter table, read through the ONTAP REST API (GET only) before and after each run:

| Run | Counter reads (UTC) | CloudWatch B operations | Node 1 `get` increase, operations | CloudWatch B bytes | Node 1 `get` increase, bytes | Equal |
|-----|---------------------|------------------------:|----------------------------------:|-------------------:|-----------------------------:|-------|
| 1 | 08:37:47 to 08:46:18 | 388 | 388 | 62,151,168 | 62,151,168 | yes |
| 2 | 08:56:42 to 09:05:01 | 379 | 379 | 62,134,656 | 62,134,656 | yes |
| 3 | 09:15:40 to 09:24:08 | 352 | 352 | 60,099,552 | 60,099,552 | yes |

Over the same intervals the node 1 `put` increase was 0 in all three runs, and the `head` increase was 16, 15, and 15 on node 1 and 16, 16, and 16 on node 2. Node 2 had no `get` or `put` row. In a 60 s window with no benchmark reads (08:34:58 to 08:35:58 UTC), `get` and `put` did not change and `head` rose by 2 on each node. The counters are cumulative from an unknown start, so only differences are used. The counter dumps are not committed because their row IDs contain a file system identifier; the table gives the differences.

Whether the CloudWatch operation count equals the number of capacity pool read requests that are billed is `open`. AWS describes the metric as read operations from the capacity pool tier that translate to a capacity pool read request ([Volume metrics](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/volume-metrics.html)). No billing data was compared, and no cost figure is derived from these counts.

### Setup checks and the A1-A2 spread (derived)

- Tier state: B held 190,775,296 B in the capacity pool tier at all four polls (08:31:55, 08:34:20, 08:37:14, and 09:24:10 UTC), so the volume's capacity pool size did not shrink during the runs. A1 and A2 held 0 B at all four. This is a volume-level metric; the location of individual objects was not checked. B's SSD figure went from 24,326,144 B to 15,732,736 B; the change was not examined.
- File-system-wide reads between 08:36 and 09:25 UTC: the `DataReadBytes` sum is 2,289,303,552 B and the `DataReadOperations` sum is 1,092, the same as the benchmark's own reads (2,288,517,120 B measured plus 786,432 B warm-up; 1,080 plus 12 GetObject reads). The `DataWriteBytes` sum is 0. These metrics do not count metadata operations.
- Position check: 4 samples were above 3 times their invocation median outside B's first reads, all in run 1 at 5 MiB (A1: reads 11 and 34, at 381.1 and 416.6 ms; B: reads 10 and 18, at 364.2 and 390.4 ms; invocation medians 121.3 and 119.3 ms). Runs 2 and 3 had none. The four positions differ and none is a multiple of 50. An invocation makes 41 requests, so the 50th and 100th request are never reached.
- A1-A2 spread (the noise floor): N for first reads is 0.97 to 7.40 ms at 64 KiB, 6.17 to 14.01 ms at 1 MiB, and 17.83 to 21.47 ms at 5 MiB. At 5 MiB first reads, A1 was slower than A2 in all three runs (118.79 to 122.72 against 100.95 to 101.47 ms) whichever condition ran first; the cause is unknown. For 5 MiB repeat reads, five medians lie between 117.23 and 120.23 ms and four between 101.01 and 103.35 ms. Which of A1 and A2 sits in which group changes between runs (run 1: 120.23 and 103.35; run 2: 101.37 and 117.23; run 3: 101.01 and 101.45), and B is in the upper group in all three runs (118.07, 119.72, and 118.83 ms). The all-reads class at 5 MiB is therefore not called by the rule: D is +7.52, +10.82, and +17.90 ms, and N_largest is 19.56 ms.

### What the numbers support and what they do not

The numbers support, for this environment and these three runs:

- At 1 MiB and 5 MiB, the first read of an object on the ALL volume (B, created with policy ALL) has a higher median than on the NONE volumes, by more than the largest A1-A2 difference, in all three runs. The per-run D is +67.80 to +73.97 ms at 1 MiB and +150.78 to +167.09 ms at 5 MiB. Pooled over the three runs, the first-read p50 is 53.70 ms for A and 122.70 ms for B at 1 MiB (+69.00 ms, 2.3 times), and 118.15 ms for A and 277.82 ms for B at 5 MiB (+159.66 ms, 2.4 times).
- The bytes read from the capacity pool are about one pass of the object bytes per invocation, not four, which is consistent with only first reads reaching the capacity pool.
- For B, the per-volume `CapacityPoolReadOperations` equals the increase of the node-level `get` counter in each run.

The numbers do not support:

- Any difference at 64 KiB, and any difference for first and repeat reads taken together at any size.
- A statement that repeat reads of B are as fast as on SSD. Across the nine run-by-size cells, the repeat-read D ranges from -12.14 to +17.60 ms against A1-A2 differences of 0.44 to 16.89 ms, and the rule is not defined for the class. Pooled repeat-read p50 differences are +2.65 ms at 1 MiB and +15.71 ms at 5 MiB, against +69.00 and +159.66 ms for first reads.
- A cost or billing figure.
- The reason repeat reads are fast, or the reason 64 KiB first reads caused no capacity pool reads (`hypothesis`). One candidate is a cache in ONTAP. It was not tested, and other causes are not excluded. The capacity pool size of B equals everything written to it, so the 64 KiB objects were presumably tiered too.

For a reader that fetches each object once, the first-read figures are the ones that correspond; the all-reads figures include repeat reads that this reader does not make. Whether such a reader finds its objects already in the capacity pool depends on the volume's tiering policy and on the time between the write and the read; here that time was 8.5 to 50.2 minutes for the B volume (6.5 to 52.2 minutes across all 27 invocations). In two further experiments the same day, the first reads of K1 and S3p (written directly under ALL, like B) had capacity pool reads, while those of four volumes changed from NONE to ALL had none, and so did those of one more volume written directly under ALL (DIR); those experiments do not isolate the reason (see "Tiering path: direct ALL and NONE-then-ALL (2026-10-11)"). For orientation only, the all-reads p50 of the A volumes was 52.61 ms at 1 MiB and 116.69 ms at 5 MiB, and the class p50 values of the three 2026-10-10 pooled runs were 50.07 to 60.02 ms at 1 MB and 118.60 to 120.90 ms at 5 MB. Sizes, read counts, volumes, and ONTAP versions differ, so no comparison is claimed.

### Limits of the tier comparison

- One file system, one Region, about 46 minutes on 2026-10-11 (08:38 to 09:24 UTC). Three object sizes. Concurrency 1 with sequential reads, from a 256 MB Lambda outside a VPC to internet-origin S3 Access Points.
- B first reads happened 8.5 to 50.2 minutes after the writes finished and at least 8.1 minutes after the capacity pool was first seen holding the data (A invocations: 6.5 to 52.2 minutes after the writes). The ONTAP cache state at that time is unknown. Only the volume-level capacity pool size was checked, not the location of individual objects.
- There are 10 objects per size in one invocation and 30 per condition and size over three runs. No significance test was run, and three runs do not establish stability.
- A1 and A2 have the same configuration and differ by up to 21.47 ms (5 MiB first reads). The cause is unknown.
- Not covered: second-generation or Multi-AZ file systems, other ONTAP versions, concurrency above 1, the AUTO policy, cloud retrieval policies other than `default`, a VPC-attached Lambda, and a billing comparison. Volumes changed to ALL after the data were written are covered in "Tiering path: direct ALL and NONE-then-ALL (2026-10-11)".
- The rule text was written before the first invocation in a plan file that is not in this repository.
- The boto3 and urllib3 versions and the cold or warm start of each invocation were not recorded. No request charge or cost figure was estimated.

### Evidence tiers of the statements in this section

| Statement | Tier | Basis |
|-----------|------|-------|
| The measured latencies, counts, and byte totals in this section, each with the environment, date, and n shown | `verified` | Sample run in one environment. Not a service limit and not a production estimate |
| At 1 MiB and 5 MiB, the first read of an object on the ALL volume (created with that policy) is slower than on the NONE volumes | `verified` | This environment and these three runs; the rule was met in 3 of 3 runs. Not a general property of the service |
| A difference for first reads at 64 KiB, and for all reads (first and repeat together) at any size | `open` | The rule was not met (see the rule outcome table) |
| Repeat reads (reads 2 to 4) of the ALL volume are as fast as on SSD | `open` | Repeat-read D was -12.14 to +17.60 ms against A1-A2 differences of 0.44 to 16.89 ms, and the rule is not defined for this class |
| For the ALL volume, per-volume `CapacityPoolReadOperations` equals the increase of the node-level `get` counter of `object_store_client_op` in each run | `verified` | This environment, 3 of 3 runs. Counters read through the ONTAP REST API; counter dumps are not published, only the differences |
| The capacity pool size of B did not change from before run 1 to after run 3 | `verified` | Volume-level metric at four points. The location of individual objects was not checked |
| No other data reads reached the file system between 08:36 and 09:25 UTC | `verified` | File-system-wide `DataReadBytes` and `DataReadOperations` equal the benchmark's own reads. These metrics do not count metadata operations |
| Under tiering policy ALL, written data goes to SSD first and is tiered to the capacity pool by a background process, and data blocks that are read stay cold instead of moving to SSD | `documented` | [Volume storage capacity](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/volume-storage-capacity.html), tiering policies |
| At or below 50 % SSD utilization only volumes with the ALL policy tier data; the default cloud retrieval policy follows the volume's tiering policy | `documented` | Same page, tiering thresholds and cloud retrieval policies |
| `CapacityPoolReadOperations` and `CapacityPoolReadBytes` count reads from the volume's capacity pool tier, and ONTAP reads from the capacity pool right after a write | `documented` | [Volume metrics](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/volume-metrics.html) |
| Why repeat reads are fast, and why 64 KiB first reads caused no capacity pool reads | `hypothesis` | One candidate is a cache in ONTAP. Not tested; other causes are not excluded |
| The relation between the CloudWatch operation count and billed capacity pool read requests | `open` | No billing data was compared |
| The cause of the A1-A2 difference (up to 21.47 ms at 5 MiB first reads) | `open` | Same configuration, different volumes and S3 Access Points; not isolated |

## Tiering path: direct ALL and NONE-then-ALL (2026-10-11)

Evidence tier: the measured values are `verified` for the environment, date, and sample size shown. Every other statement carries its own tier under "Evidence tiers of the tiering path statements". The tiers used are `documented`, `verified`, `hypothesis`, and `open`. This section holds four experiments of 2026-10-11 on one file system, beyond the tier comparison (experiment 1). Experiment 2 (the tiering path experiment, five volumes) was observed in the environment under "Environment of the tiering path experiment" below, in 47 invocations between 12:09 and 13:23 UTC (34 measured invocations, 8 pre-read invocations, and 5 warm-up invocations). Experiment 3 (two volumes read at exchanged elapsed times) was observed in 6 invocations between 15:56 and 16:28 UTC (4 measured invocations and 2 warm-up invocations); its environment is under "Experiment 3: environment and schedule". Experiment 4 (three directly written volumes read after reads of another volume, and that volume) was observed in 11 invocations between 18:05 and 18:24 UTC (6 cohort reads, 2 reads of the churn volume, and 3 warm-up invocations); its environment is under "Experiment 4: environment and schedule". Experiment 5 (a replication of experiment 3's two-volume design) was observed in 6 invocations between 18:46 and 19:25 UTC (4 cohort reads and 2 warm-up invocations); its environment is under "Experiment 5: environment and schedule". The tier comparison above is experiment 1. The tier does not cover other file systems, Regions, ONTAP versions, object sizes, concurrency levels, network paths, or dates. These are sample runs in one environment: a sizing reference, not a production estimate and not a service limit. Tables show tool output unless the heading says derived. Derived values were computed from the committed raw files under `benchmark/s3ap-throughput/results/2026-10-11-tier-path/` (experiment 2), `benchmark/s3ap-throughput/results/2026-10-11-tier-elapsed/` (experiment 3), `benchmark/s3ap-throughput/results/2026-10-11-tier-other-reads/` (experiment 4), and `benchmark/s3ap-throughput/results/2026-10-11-tier-replication/` (experiment 5) and are not tool output.

On the three volumes whose tiering policy was changed from NONE to ALL after the data were written (S2, S3, S4), the first read after tiering caused 0 capacity pool read operations. The 30 reads per volume were recorded (`DataReadOperations` was 30 per volume in the same windows), and re-reads about 30 and 60 minutes later (post-hoc) also caused 0. On the two volumes created with policy ALL and written directly (K1, S3p), the first read caused capacity pool reads: K1 1,896 operations and 246,862,656 B (0.971 of the logical size of the objects read), and S3p 374 operations and 916,864 B (0.014 of the logical size, and 1.07 times the bytes tiered for it (post-hoc); the bytes tiered for S3p were about 1/74 of its logical size). K1 re-reads caused 9 operations about 3 minutes later and none at about 8.4, 30, and 60 minutes. Reading each object 32 times before the switch (S2, S3) or not at all (S4) gave the same zero. Among the first six volumes (B of the tier comparison, K1, S3p, S2, S3, and S4), the first reads of B, K1, and S3p (written directly) reached the capacity pool and those of S2, S3, and S4 (changed from NONE to ALL) did not. No comparison in experiments 1 and 2 varied the write path alone, and the write path was the only one of five setup factors that separated those six volumes completely; a sixth factor, the time between the data entering the capacity pool and the first read, separated them completely too, taking the CloudWatch labels as recorded. Both were divisions found after the results, by lining up the factors examined, which makes them weak evidence (a rough guide, not a statistical test; see "Factors by volume"). These statements are dated: they describe the first six volumes, and experiment 3 overturned them.

Experiment 3 read two further volumes at exchanged elapsed times. DIR, created with ALL and written directly like B, K1, and S3p, caused 0 capacity pool read operations at its first reads, 5.4 to 6.5 minutes and 14.4 to 15.5 minutes after the data entered the capacity pool. SW, changed from NONE to ALL like S2, S3, and S4, caused 0 at 15.6 to 16.7 and 30.6 to 31.7 minutes (`verified`, this environment, this day). Of the eight volumes, the three with a positive first read were all written directly, and so was one that read none (DIR). The write path is therefore not sufficient in this record; whether it is necessary is not shown (4 volumes written directly, 4 switched). A threshold on elapsed time does not separate them either (a post-hoc comparison, because it uses the auxiliary DIR cohort 2): the range of DIR cohort 2 (14.4 to 15.5 minutes, none) lies inside the ranges of K1 (13.6 to 16.0) and S3p (13.5 to 15.6), whose first reads had capacity pool reads. Overlapping ranges do not exclude other time-dependent effects, because the true times can sit at opposite ends of the ranges. What the bounds do exclude is a one-sided threshold: no one-sided elapsed-time threshold fits the bounds, so a one-sided threshold is not a sufficient single explanation here (`verified`; the ranges are bounds, not points, and the basis is under "Elapsed time before the first read (derived)"). The record does not support the write path alone as the cause: `hypothesis` is the most it can be, and the data weaken it.

Experiment 4 read three further directly written volumes (Q, P1, P2), each created with ALL and matched to DIR, after other volumes of the run had read 0.5, 195.2, and 835.5 MB (per invocation, post-hoc). All three caused capacity pool reads at their first read: Q f 0.956 (3.9 to 5.0 minutes after the data entered the capacity pool), P1 f 0.977 (5.9 to 7.0), and P2 f 0.956 (8.4 to 9.5) (`verified`, this environment, this day). Q, the quiet control, was above 0.10, a row of the reading fixed before the first invocation under which this run alone cannot evaluate the candidate in the next paragraph. What the run shows is an observation: the dose of other reads varied from 0.5 MB through 195.2 MB to 835.5 MB without changing the outcome of the three directly written volumes of experiment 4, and DIR (0.3 MB, none, experiment 3) and Q (0.5 MB, positive) had almost the same dose and opposite outcomes. So the dose of other reads is not the determinant of the outcome for directly written volumes (`verified`, as an observation about these volumes in this environment on this day; no mechanism is claimed). Among all the volumes of the five experiments, every volume with a positive first read was written directly, and two directly written volumes (DIR in experiments 3 and 5) had none: writing directly is not sufficient, and whether it is necessary is not shown ("The thirteen volumes together (derived, post-hoc)").

Experiment 5 repeated experiment 3's design (two volumes, no large preceding write, a switched volume tiering out at the same time) and read DIR again: 0 capacity pool read operations on its first read at 5.7 to 6.8 minutes (central result 5.8 to 7.5 minutes, the write-bucket-end lower bound and the first-PUT reference), and 0 at 14.7 to 15.8 minutes; SW read 0 at 13.8 to 14.9 and 36.3 to 37.4 minutes (`verified`, this environment, this day). The node 1 `get` counter rose by 60 operations, all the write-following reads, so no data GET occurred during the four reads. DIR's zero is not a one-off: in experiment 3's design it was zero both times. Which of experiment 3's three conditions produces it is not isolated, and chance is not excluded; experiment 4, which lacked all three, had a positive first read on its directly written volumes ("The thirteen volumes together (derived, post-hoc)").

A third candidate was post-hoc and untested when experiment 3 ended (`hypothesis`): the bytes that the other volumes of the same experiment read between a volume's last tiering write bucket and its first read ("The eight volumes together (derived, post-hoc)", kept as the record of that time). Experiment 4 does not support it for directly written volumes (previous paragraph, and "Experiment 4: reads of other volumes (derived, post-hoc)"). It was an observation across 8 volumes and not a controlled comparison: data volume, the number of volumes written in parallel (3, 5, and 2; the experiment 1 figure comes from an upload script that is not in the repository, and the write times of experiments 2 and 3 are committed), and the differences between the experiments are not controlled either. These are results for this environment and are not a general property of the service.

The tier comparison above (experiment 1) used volume B, which was created with policy ALL and written directly. Experiment 2 adds the case in which the policy is changed to ALL after the data were written, experiment 3 reads a directly written volume and a switched volume at exchanged elapsed times, experiment 4 reads three directly written volumes after different doses of reads of other volumes, and experiment 5 repeats experiment 3's design to test whether the DIR zero reproduces.

### Question, design, and differences from the tier comparison

The question of experiment 2: does whether the first read of an object after tiering reaches the capacity pool differ between a volume created with ALL and written directly and a volume changed to ALL after the writes? Billing, other object sizes, concurrency above 1, second-generation or Multi-AZ file systems, and other ONTAP versions are outside it. The design turned out to contain no comparison that varies the write path alone (see "Factors by volume" below), so the results describe a split between two groups of volumes and do not attribute it to the write path.

AWS documents that when the ALL policy is applied to a volume that already contains data, the existing data is tiered from SSD to the capacity pool ([Volume storage capacity](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/volume-storage-capacity.html), tiering policies; `documented`). The page does not say whether later reads of that data reach the capacity pool in the same way as reads of data written under ALL. That is what this experiment measures.

Five volumes on one SVM, one per condition. S3p has the same content as S3 and was created with ALL.

| Volume | How it reached ALL | Content | Reads of each object before tiering | Objects read after tiering | Reads after tiering |
|--------|--------------------|---------|-------------------------------------|----------------------------|---------------------|
| K1 | Created with ALL, data written directly | Random bytes | None | 120 (4 cohorts x 3 sizes x 10) | First read of all 12 prefixes; cohorts 1 to 4 each read again once, at about 3, 8.4, 30, and 60 minutes respectively |
| S2 | Created with NONE, changed to ALL after the writes | Random bytes | 32 | 30 (3 sizes x 10) | First read; read again at about 30 and 60 minutes (post-hoc) |
| S3 | Created with NONE, changed to ALL after the writes | Same byte | 32 | 30 | As S2 |
| S3p | Created with ALL, data written directly | Same byte | None | 30 | First read only |
| S4 | Created with NONE, changed to ALL after the writes | Random bytes | None | 30 | As S2 |

- Sizes are 64 KiB, 1 MiB, and 5 MiB, 10 objects per size (K1: 10 objects per size in each of four cohorts). Random bytes come from `os.urandom` and differ per volume and per object. Same-byte content is one repeated byte value (the letter `r`), so all objects of one size have identical content. Each volume also holds one 64 KiB `warm/` object, read 4 times in a warm-up invocation.
- After tiering, each invocation reads each object once (`iterations` 1). S2 and S3 had been read 32 times per object before the switch, on SSD under policy NONE. No object was read between the switch and its first read after tiering.
- The first reads of S2, S3, S4, and S3p are one invocation per volume (`cold/`, `max_keys` 30, `iterations` 1: 1 ListObjectsV2 and 30 GetObject requests). Within it the objects are read in key order: the ten 1 MiB objects, then the ten 5 MiB objects, then the ten 64 KiB objects. The first reads of K1 are 12 invocations (`c<cohort>/<size>/`, `max_keys` 10, `iterations` 1: 11 requests each), cohort by cohort in the order 64 KiB, 1 MiB, 5 MiB. The pre-reads are 8 invocations (`cold/`, `max_keys` 30, `iterations` 8: 241 requests each; S2 and S3 alternate, r1 to r4), so each object is read 32 times. Concurrency is 1, with a new boto3 client per invocation.
- The design allows two comparisons that differ in one factor: S2 against S4 (reads before tiering) and S2 against S3 (content, on the switched path). No comparison varies the write path (how the volume reached ALL) alone. K1 against S4 also differs in data volume (120 against 30 objects) and in elapsed time before the first read (see "Elapsed time before the first read (derived)"). S3p against S3 also differs in reads before tiering. K1 against S3p differs in content and in data volume (120 against 30 objects).

Factors by volume, including B of the tier comparison (a different experiment on the same file system and day, with a different read procedure; see the table of differences below). "Objects measured / on the volume" gives the objects read after tiering, then all objects on the volume including the 64 KiB `warm/` object, with the logical size of everything on the volume. The last column is the range of minutes from the data entering the capacity pool to the first read, from "Elapsed time before the first read (derived)" below: for B only the lower ends (at least) are known; for the other volumes it runs from at least to at most.

| Volume | How it reached ALL | Content | Objects measured / on the volume (logical bytes) | Storage efficiency | Reads of each object before tiering | Minutes from the data entering the capacity pool to the first read |
|--------|--------------------|---------|--------------------------------------------------|--------------------|------------------------------------|---------------------------------------------------------------------|
| B (tier comparison) | Created with ALL, written directly | Random bytes | 90 / 91 (190,775,296 B) | Enabled (compression `inline`, deduplication `both`, read back) | None | At least 8.0 to at least 49.7; no upper end |
| K1 | Created with ALL, written directly | Random bytes | 120 / 121 (254,345,216 B) | Disabled (specified at creation, not read back) | None | 13.6 to 16.0 |
| S3p | Created with ALL, written directly | Same byte | 30 / 31 (63,635,456 B) | Disabled (specified at creation, not read back) | None | 13.5 to 15.6 |
| S2 | Created with NONE, changed to ALL | Random bytes | 30 / 31 (63,635,456 B) | Disabled (specified at creation, not read back) | 32 | 6.2 to 7.3 |
| S3 | Created with NONE, changed to ALL | Same byte | 30 / 31 (63,635,456 B) | Disabled (specified at creation, not read back) | 32 | 6.3 to 7.4 |
| S4 | Created with NONE, changed to ALL | Random bytes | 30 / 31 (63,635,456 B) | Disabled (specified at creation, not read back) | None | 6.3 to 7.4 |

- Observed among these six volumes: on B, K1, and S3p (the three directly written volumes) the first read caused capacity pool reads; on S2, S3, and S4 (the three volumes changed from NONE to ALL) the first read and the re-reads at about 30 and 60 minutes (post-hoc) caused none.
- Descriptive, for these six volumes: of the five setup factors in the table (how the volume reached ALL, content, data volume, storage efficiency, and reads before tiering), only how the volume reached ALL separated the two groups completely (a division found after the results, among the factors examined). Each other has a value that occurs in both groups: random and same-byte content, 30 measured objects (S3p and S2, S3, S4), storage efficiency disabled (K1, S3p, and the three changed volumes), and no reads before tiering. This holds for these six volumes only: DIR of experiment 3, written directly with random content, the same storage efficiency flag, and no reads before tiering, had no capacity pool reads, so with DIR included the way a volume reached ALL no longer separates the volumes with capacity pool reads from those without (see "The eight volumes together (derived, post-hoc)").
- The spread inside the groups differs. The directly written volumes have 90, 120, and 30 measured objects and the changed volumes 30, 30, and 30, so the value 30 occurs in both groups, but only the changed group is uniform. B alone has storage efficiency enabled and was measured in the tier comparison, another experiment; the other five volumes were measured in this experiment with storage efficiency disabled. The efficiency flag therefore does not separate the groups, and the directly written group spans both experiments while the changed group lies in one. The unit of a first read differs as well: B read 10 objects of one size per invocation, K1 read 10 objects per invocation in 12 invocations (12:22:38.2 to 12:23:01.9 UTC), and S3p, S2, S3, and S4 read 30 objects in one invocation.
- The sixth factor, the time between the data entering the capacity pool and the first read, is a range per volume (last column). Taking the CloudWatch labels as recorded, it also separated these six volumes completely: S2, S3, and S4 at most 7.4 minutes, B at least 8.0, K1 and S3p at least 13.5. Like the write-path division, this was found after the results, among the factors examined (a rough guide, not a test). Experiment 3 overturned it: DIR cohort 2 (14.4 to 15.5 minutes, none) lies inside the ranges of K1 and S3p (13.6 to 16.0 and 13.5 to 15.6 minutes, with capacity pool reads); see "Elapsed time before the first read (derived)".
- This describes the six volumes. It is not a test, and it does not show which factor, or which interaction among the unequal factors, accounts for the split.

How the finding arose. The write path was one of the candidate factors in the plan fixed before the first invocation, together with reads before tiering and content, and K1 against S4 and S3p against S3 were the planned comparisons for it (see "Interpretation fixed before the first invocation, and two additions made afterwards"); neither isolates it. The table above, with B of the other experiment added and S3p placed with the directly written volumes by operation count and g (post-hoc), was made after the results by lining up the factors of the six volumes. That, of the five setup factors, only the write path separated the two groups completely, and that the elapsed time separated them as well, were therefore divisions found after the experiment, not predictions the experiment tested. As a rough guide to what such a finding is worth: six volumes divide into two groups of three in 10 ways, so a two-valued factor that takes one value on three volumes and the other on the remaining three matches the observed division by chance with probability 0.1. If 3 such independent factors are examined, the chance that at least one matches is about 0.27, and for 6 factors about 0.47. This is arithmetic with stated assumptions, not a statistical test, and it counts only the factors examined here: write path, content, reads before tiering, data volume, storage efficiency, and elapsed time. A factor that was not examined, such as the state of the connection, the time of day, or the state of the Lambda container, may separate the groups too. Experiment 3 was planned after these divisions had been found, and neither held when DIR and SW were added.

Schedule (UTC, 2026-10-11). The times of the volume creation, writes, switch requests, and the first Amazon FSx API observation of ALL are from a run log that is not in this repository; the times of the writes, the switch requests, and that observation are also in `run-log-times.tsv`. The other times are in `invocations.jsonl` and `cw-storageused.tsv`.

| Step | Time (UTC) |
|------|-----------|
| Volumes created | About 12:03:50 to 12:04:48 |
| S3 Access Points available | 12:05:28 |
| Writes to the five volumes | 12:05:56 to 12:07:14 |
| Warm-up invocations | 12:09:16 to 12:09:22 |
| Pre-read invocations (S2, S3) | 12:09:30 to 12:12:21 |
| Switch requests (S2, S3, S4) | 12:13:21.8, 12:13:22.3, 12:13:22.7; the Amazon FSx API showed ALL from 12:14:29 |
| First one-minute point showing the full logical size in the capacity pool tier | 12:08 (K1, S3p); 12:15 (S2, S3, S4) |
| First reads of S2, S3, S4 | 12:22:15.9 to 12:22:26.0; started 534.1, 538.2, and 540.5 s after the switch requests (planned: 503 s) |
| First read of S3p | 12:22:33.5 to 12:22:38.2 |
| First reads of K1 (12 invocations) | 12:22:38.2 to 12:23:01.9 |
| K1 re-reads, cohorts 1 to 4 | Start 12:26:01, 12:31:25, 12:53:01, 13:23:01 |
| Re-reads of S2, S3, S4 (post-hoc) | 12:52:16 to 12:52:27 and 13:22:16 to 13:22:27 |

The differences from the tier comparison:

| Item | Tier comparison (2026-10-11) | Tiering path (2026-10-11) |
|------|------------------------------|---------------------------|
| Volumes | 3, with the policy set at creation: NONE, NONE, ALL | 5: two created with ALL, three created with NONE and changed to ALL |
| Storage efficiency | Compression `inline` and deduplication `both`, read back | `StorageEfficiencyEnabled` false, specified at creation, not read back |
| Content | Random bytes, different on each volume | Random bytes on K1, S2, S4; same-byte content on S3, S3p |
| Reads of an object before tiering | None | 32 on S2 and S3 |
| Reads of an object after tiering | 4 in a row in one invocation, in each of three runs | 1 per invocation, with re-reads at later times |
| Requests in a measured invocation | 41 | 31 for `cold/` invocations, 11 for K1 |
| Decision rule | A latency rule fixed before the first invocation | No latency rule; an interpretation of capacity pool reads fixed before the first invocation |
| Warm-up | 3 invocations | 5 invocations |
| Time from tiering to the first read | The earliest B invocation started 8.1 minutes after the first poll that showed the data in the capacity pool (counted from the end of the last one-minute bucket with tiering writes instead, at least 8.0 minutes; the two anchors differ) | At least 13.5 minutes (K1, S3p) and at least 6.2 minutes (S2, S3, S4) after the end of the first one-minute point that showed the full size; see "Elapsed time before the first read (derived)" |
| ONTAP version | 9.19.1P2, read after the runs | 9.19.1P2, read before the volumes were created |

### Environment of the tiering path experiment

The table lists what this experiment used and what was read back.

| Parameter | Value |
|-----------|-------|
| Measurement date and time | 2026-10-11. The volumes were created at about 12:03:50 to 12:04:48 UTC and the S3 Access Points were available at 12:05:28 UTC. The 47 invocations ran from 12:09:16 to 13:23:05 UTC |
| AWS Region | ap-northeast-1 |
| File system | The same file system as the tier comparison: SINGLE_AZ_1 (first generation), throughput capacity 128 MBps, 1024 GiB SSD |
| SSD utilization | About 3.5 % in a check at about 12:03 UTC, before the volumes were created. It was not re-read afterwards and is not in the committed raw data. At or below 50 % only volumes with tiering policy ALL tier data ([documented](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/volume-storage-capacity.html)) |
| ONTAP version | 9.19.1P2, read through the ONTAP REST API on 2026-10-11 before the volumes were created. The 2026-10-10 tables record 9.18.1P6 (see "Test Environment"); this section makes no comparison with them |
| Volumes | Five on one SVM, 1024 MiB each, UNIX security style, snapshot policy none, `StorageEfficiencyEnabled` false: all specified at creation and not read back through ONTAP. K1 and S3p were created with tiering policy ALL. S2, S3, S4 were created with NONE and changed to ALL through the Amazon FSx API (requests at the times above, from the run log); according to the run log the Amazon FSx API first showed ALL at 12:14:29 UTC. The tiering policy was not read through the ONTAP REST API for these volumes |
| Cloud retrieval policy | Not read for these volumes |
| Tier state | From the volume-level `StorageUsed` metric at one-minute points (`cw-storageused.tsv`): see "Setup checks (derived)". Individual object locations were not checked |
| Writes | `put-object` through the S3 Access Points, one object at a time per volume, the five volumes in parallel, 12:05:56 to 12:07:14 UTC. No object was deleted afterwards. A listing of each volume at 12:07:28 UTC matched the manifest (keys and sizes); the listings are not committed, `manifest.txt` is |
| S3 Access Points | Five, one per volume, internet origin |
| Client | The tool in `benchmark/s3ap-throughput/`. `handler.py` and `template.yaml` are those of `main` commit `6808382` and have not changed on `main` since; the commit actually deployed for this experiment was not recorded. Lambda Python 3.12, 256 MB, no VPC config (the template sets a 300 s timeout). Invoked through the AWS CLI; the client-side start and end times are in `invocations.jsonl`. The boto3 and urllib3 versions and the cold or warm start of each invocation were not recorded |
| Test | `GetObject` through the tool, concurrency 1: reads are sequential in a single stream. Parameters per invocation type are listed above and in the raw data README |
| Test objects | Per volume: one 64 KiB `warm/` object and 10 objects each of 64 KiB, 1 MiB, and 5 MiB (65,536, 1,048,576, and 5,242,880 bytes; labelled `64KB`, `1MB`, and `5MB` in the raw files) in one cohort (K1: four cohorts). Logical size per volume 63,635,456 B (K1: 254,345,216 B) including the `warm/` object |
| Percentiles | Nearest rank over the samples of a group, the tool's `pooled_nearest_rank`. The analysis uses the same definition. MB/s in the raw files means MiB/s |
| Benchmark run IDs | `x2-warm-<volume>`, `x2-pre-<volume>-r<n>` (volume `s2`, `s3`; n 1 to 4), `x2-cold-<volume>` (volume `s2`, `s3`, `s3p`, `s4`; the first read after tiering), `x2-k1first-c<cohort>-<size>`, `x2-k1re-c<cohort>-<size>` (cohort 1 to 4), and `x2-coldre-m<minutes>-<volume>` (minutes `30`, `60`; volume `s2`, `s3`, `s4`). Volume `k1`, `s2`, `s3`, `s3p`, `s4`; size `s64k`, `s1m`, `s5m` |
| Totals | 47 invocations (47 ListObjectsV2 and 2,480 GetObject reads, 5,214,044,160 bytes): 5 warm-up invocations (20 reads), 8 pre-read invocations (1,920 reads), and 34 measured invocations (540 reads) |
| Raw data | `benchmark/s3ap-throughput/results/2026-10-11-tier-path/` |
| Cleanup | The benchmark stack, the five S3 Access Points, and the five volumes were deleted afterwards, the volumes without a final backup and after their names, IDs, file system, and tag had been matched against the recorded list. The file system and its other volumes and S3 Access Points were not changed. The deleted volumes were in ONTAP's volume recovery queue at the end; their retention period was not read and they were not purged The queue was emptied after experiment 4; see "Experiment 4: environment and schedule". |

### Interpretation fixed before the first invocation, and two additions made afterwards

Fixed before the first invocation, in a plan file that is not in this repository, so the order cannot be checked from the repository:

- The metric f, the capacity pool read ratio: the `CapacityPoolReadBytes` of the volume in the invocation window divided by the logical size of the objects the invocation read. f below 0.10 reads as "the reads did not reach the capacity pool", f above 0.80 as "nearly all of the data was read from it", and a value in between as partial, reported as it is.
- The window rule: the one-minute buckets from the start minute of the invocation through the minute after its end.
- The K1 re-read intervals (about 3, 8.4, 30, and 60 minutes), read with the same f.
- The comparisons, with the write path, reads before tiering, and content as the candidate factors: K1 against S4 for the write path, S2 against S4 for reads before tiering, S3 against S2 and S3p against K1 for content, and S3p against S3 for the write path. Of these, only S2 against S4 and S3 against S2 vary one factor; the design section lists what the others also vary.
- The tiering write ratio: `CapacityPoolWriteBytes` divided by the logical size.
- Results are reported as they split, and the mechanism is not asserted.

Two additions were written into the same plan file afterwards. They are marked post-hoc wherever their values appear. The K1 re-reads at about 3, 8.4, 30, and 60 minutes were fixed before the first invocation and are not marked.

- Post-hoc 1, the stored-bytes ratio g: the capacity pool read bytes of a first read divided by the capacity pool write bytes of the volume's tiering. It was added after the S3p first-read result was seen. The f table is unchanged. By f, the S3p reads did not reach the capacity pool (0.014); by g they read the bytes that were tiered (1.07). The two readings disagree, and both are reported.
- Post-hoc 2, the re-reads of S2, S3, S4 at about 30 and 60 minutes after their first read, with the same f and a reading fixed before their results were seen (below 0.10: the first-read result persists; above 0.80: capacity pool reads start). The same note withdrew S3p against S3 as a write-path comparison, because it also differs in reads before tiering; the note named K1 against S4 for the write path, which also differs in data volume and in elapsed time before the first read (see the design above), so it is not a single-factor comparison either.

The two notes are timed 12:36 and 12:42 UTC. The first reads had been made by 12:23 UTC and the re-reads at about 30 minutes started at 12:52 UTC, so both notes lie between them. That order is stated by the plan file and cannot be checked from the repository.

Not in the plan file, and made after the results: the table "Factors by volume" with B added, the division of the six volumes into two groups, the finding that, of the five setup factors, only the write path separated them completely, and the elapsed-time ranges. They are post-hoc; "Factors by volume" states how far the finding goes. Experiment 3 has its own interpretation table, fixed before its first invocation, under "Experiment 3: question, design, and the interpretation fixed before the first invocation"; its post-hoc parts are listed there.

### Tiering writes (derived)

`CapacityPoolWriteOperations` and `CapacityPoolWriteBytes` summed over all rows of `cw-all.tsv`, per volume, against the logical size of everything on the volume, including the 64 KiB `warm/` object.

| Volume | Content | Write operations | Write bytes | Logical bytes | Write bytes / logical bytes | Bytes per operation |
|--------|---------|-----------------:|------------:|--------------:|----------------------------:|--------------------:|
| K1 | Random | 60 | 253,870,080 | 254,345,216 | 0.9981 | 4,231,168 |
| S2 | Random | 15 | 63,467,520 | 63,635,456 | 0.9974 | 4,231,168 |
| S3 | Same byte | 15 | 860,160 | 63,635,456 | 0.0135 | 57,344 |
| S3p | Same byte | 15 | 860,160 | 63,635,456 | 0.0135 | 57,344 |
| S4 | Random | 15 | 63,467,520 | 63,635,456 | 0.9974 | 4,231,168 |

- The random volumes wrote 0.9974 to 0.9981 of the logical size. K1 has four times the data and four times the operations (60 against 15).
- Both same-byte volumes wrote 860,160 B in 15 operations (1/74.0 of the logical size), on the switched path (S3) and on the direct path (S3p) alike.
- The capacity pool tier of S3 and S3p reached the full logical size of 63,635,456 B in `StorageUsed` (see "Setup checks (derived)"). The two metrics count different things. How same-byte content came to be written as fewer bytes was not examined; `StorageEfficiencyEnabled` was specified as false at creation and not read back.

### Reads by volume and time (derived)

Each first read and re-read is assigned the CloudWatch one-minute buckets from its start minute through the minute after its end, the rule of the tier comparison. One 30-object invocation reads 63,569,920 B (10 x (65,536 + 1,048,576 + 5,242,880)); the 12 K1 first-read invocations read 254,279,680 B. f is the capacity pool read bytes in the windows divided by that size. g (post-hoc) divides the first-read capacity pool read bytes by the capacity pool write bytes of the tiering table above; it is not defined for re-reads.

| Read | Volume | Start (UTC) | Capacity pool read operations | Capacity pool read bytes | f | g (post-hoc) | `DataReadOperations` |
|------|--------|-------------|------------------------------:|-------------------------:|--:|-------------:|---------------------:|
| First read | S2 | 12:22:15 | 0 | 0 | 0.000 | 0.000 | 30 |
| First read | S3 | 12:22:20 | 0 | 0 | 0.000 | 0.000 | 30 |
| First read | S4 | 12:22:23 | 0 | 0 | 0.000 | 0.000 | 30 |
| First read | S3p | 12:22:33 | 374 | 916,864 | 0.014 | 1.066 | 30 |
| First reads, 12 invocations | K1 | 12:22:38 | 1,896 | 246,862,656 | 0.971 | 0.972 | 120 |
| Re-read, cohort 1 (about 3 min) | K1 | 12:26:01 | 9 | 528,384 | 0.008 | - | 30 |
| Re-read, cohort 2 (about 8.4 min) | K1 | 12:31:25 | 0 | 0 | 0.000 | - | 30 |
| Re-read about 30 min after the first read (post-hoc) | S2 | 12:52:16 | 0 | 0 | 0.000 | - | 30 |
| Re-read about 30 min after the first read (post-hoc) | S3 | 12:52:20 | 0 | 0 | 0.000 | - | 30 |
| Re-read about 30 min after the first read (post-hoc) | S4 | 12:52:24 | 0 | 0 | 0.000 | - | 30 |
| Re-read, cohort 3 (30 min) | K1 | 12:53:01 | 0 | 0 | 0.000 | - | 30 |
| Re-read about 60 min after the first read (post-hoc) | S2 | 13:22:16 | 0 | 0 | 0.000 | - | 30 |
| Re-read about 60 min after the first read (post-hoc) | S3 | 13:22:21 | 0 | 0 | 0.000 | - | 30 |
| Re-read about 60 min after the first read (post-hoc) | S4 | 13:22:24 | 0 | 0 | 0.000 | - | 30 |
| Re-read, cohort 4 (60 min) | K1 | 13:23:01 | 0 | 0 | 0.000 | - | 30 |

- How a zero is read: a 0 means that `cw-all.tsv` has no `CapacityPoolReadOperations` datapoint with a positive Sum in the windows. The file holds only datapoints above 0. In the same windows `DataReadOperations` summed to 30 per volume (120 for the K1 first reads), which is the number of GetObject reads, so the reads were recorded and the zero is not a missing read.
- No operation count by object size is published for K1 or S3p. The 1,896 operations of the 12 K1 first-read invocations (12:22:38 to 12:23:01) are all in the 12:23 UTC bucket, and the S3p invocation reads three sizes at once, so one-minute data cannot separate the sizes.
- Buckets with positive `CapacityPoolReadOperations` that lie outside every window above: S2, S3, and S4 have 15 operations and 61,440 B each at 12:15 UTC, the minute of their 15 tiering write operations (4,096 B per read operation). K1 has 14 operations (57,344 B) at 12:07 and 46 (188,416 B) at 12:08, equal to its write operations in those minutes, and 1 operation (66,048 B) at 12:10. S3p has 14 operations (57,344 B) at 12:07 and 1 (4,096 B) at 12:08, equal to its write operations, and 1 (1,248 B) at 12:10. AWS documents that ONTAP performs a read on the capacity pool right after a write (`documented`, [Volume metrics](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/volume-metrics.html)). The two 12:10 buckets have no write operations in the same minute and lie in the minute after the end minute of the warm-up invocation of K1 and of S3p (12:09:16 to 12:09:19 and 12:09:20 to 12:09:21 UTC). Whether the warm-up reads caused them was not examined (`open`).
- Time since tiering: the first reads of K1 and S3p started at least 13.5 minutes, and the first reads of S2, S3, and S4 at least 6.2 minutes, after the end of the first one-minute point that showed the full logical size in the capacity pool tier (13.6 minutes for K1 and S3p, and 6.3 to 6.4 minutes for S2, S3, and S4; measured from the start of that point, 14.6 and 7.3 to 7.4 minutes). The re-reads of S2, S3, and S4 (post-hoc) therefore started at least 36 and at least 66 minutes after tiering, but they read objects that had been read once at about 7 minutes. "Elapsed time before the first read (derived)" gives the ranges.

### K1 re-read cohorts (derived)

Each K1 cohort of 30 objects was read once at its first read (all four within 12:22:38 to 12:23:01) and again once at the interval shown. The intervals were planned from the end of the first-read sweep (12:23:01.9 UTC).

| Cohort | Start (UTC) | Minutes after the end of the cohort's first read | Minutes after the end of the sweep | Operations | Bytes | f | p50 64 KiB (ms) | p50 1 MiB (ms) | p50 5 MiB (ms) |
|--------|-------------|-------------------------------------------------:|-----------------------------------:|-----------:|------:|--:|----------------:|---------------:|---------------:|
| 1 (about 3 min) | 12:26:01 | 3.3 | 3.0 | 9 | 528,384 | 0.008 | 41.8 | 63.2 | 364.5 |
| 2 (about 8.4 min) | 12:31:25 | 8.6 | 8.4 | 0 | 0 | 0.000 | 50.6 | 59.8 | 350.8 |
| 3 (30 min) | 12:53:01 | 30.1 | 30.0 | 0 | 0 | 0.000 | 47.0 | 58.8 | 120.7 |
| 4 (60 min) | 13:23:01 | 60.0 | 60.0 | 0 | 0 | 0.000 | 45.7 | 56.0 | 103.1 |

- Cohort 1 had 9 operations (528,384 B, f 0.008). Cohorts 2 to 4 had none.
- The 5 MiB p50 was 364.5 ms (cohort 1) and 350.8 ms (cohort 2), against 218.4 to 234.3 ms at the first reads of the four cohorts and 120.7 and 103.1 ms at cohorts 3 and 4. Of the 10 samples, 7 (cohort 1) and 9 (cohort 2) were above 300 ms, a chosen cut-off, and none were in cohorts 3 and 4.
- Cohort 2 had 0 capacity pool read operations, so its slow 5 MiB reads did not coincide with capacity pool reads. `DataReadOperations` of K1 in those windows equals the 30 reads of the re-read, so the volume had no other reads in them. The cause was not identified. This is one observation and was not reproduced (`open`).
- Slow 5 MiB reads also occurred on SSD before the switch: 95 of 320 samples on S2 and 30 of 320 on S3 were above 300 ms (policy NONE, with no capacity pool read operations before the 12:15 minute). A slow 5 MiB read is therefore not by itself a sign of a capacity pool read; DIR cohort 1 of experiment 3 adds a 363.1 ms p50 at 5 MiB with no capacity pool reads ("Experiment 3: latency (derived)"). Where those samples sit inside the pre-read invocations was not examined.

### Elapsed time before the first read (derived)

The elapsed time is the time between the data entering the capacity pool and the first read of the measured objects. It differs between the volumes, and it is given as a range because the time at which an object entered the capacity pool was not recorded. Each volume's range is computed from the committed files by the `analyze_capacity_pool.py` in its own raw directory: the one in this experiment's directory for K1, S3p, S2, S3, and S4, and the one in the tier comparison's directory for B. One rule applies to every volume, applied to the one-minute buckets with `CapacityPoolWriteOperations` above 0 (`cw-all.tsv`; for B also `cw-b-tiering.tsv`). Minutes in "at least" are rounded down and in "at most" up, so each stays a bound.

- At least: from the end of the last bucket to the start of the first read. The data had entered the capacity pool by the end of that bucket.
- At most: from the start of the first bucket to the start of the first read. The data had not entered the capacity pool before that bucket, if the bucket label is not later than the writes it records. The read operations of all five first reads of this experiment are in the 12:23 bucket, one minute after the minute in which each invocation started (12:22), and the same shift appears in experiment 3; the cause was not examined, and write operations were not checked. If the write operations are labelled the same way, each "at most" can be larger by up to about 1 minute: up to 17.0 (K1), 16.6 (S3p), 8.3 (S2), and 8.4 (S3, S4).
- The buckets are complete for these five volumes as far as the node counter shows: the 120 write operations in `cw-all.tsv` equal the increase of the node 1 `put` row of `object_store_client_op` over 09:24:08 to 13:26:13 UTC (see "Setup checks (derived)"), so there is no sign of a write operation missing from the file.
- The run-log times are not used as bounds. All 15 tiering write operations of each of S2, S3, and S4 are in the 12:15 bucket, which starts 1.6 minutes after the switch requests and 0.5 minutes after the first Amazon FSx API observation of ALL (a polled observation, so the policy may have applied earlier). Counted from the switch requests, the intervals to the first read are 8.9, 9.0, and 9.0 minutes (534.1, 538.2, and 540.5 s), looser than the bucket-based "at most".
- B has no "at most". `cw-b-tiering.tsv` shows 12 one-minute buckets with tiering writes, 08:20 to 08:31 UTC. Its pull range was not recorded, so it does not show whether tiering writes occurred before 08:20, and the tiering time of an individual object was not recorded. The elapsed time of a B object can exceed its "at least" value by an amount the record does not bound.

This experiment (the writes of the five volumes ended at or before 12:07:14, each volume's own end was not recorded):

| Volume | First reads start (UTC) | First bucket with tiering writes starts (UTC) | Last bucket ends (UTC) | At least (min) | At most (min) |
|--------|-------------------------|-----------------------------------------------|------------------------|---------------:|--------------:|
| K1 | 12:22:38.2 to 12:22:59.0 (12 invocations) | 12:07:00 | 12:09:00 | 13.6 to 13.9 | 15.7 to 16.0 |
| S3p | 12:22:33.5 | 12:07:00 | 12:09:00 | 13.5 | 15.6 |
| S2 | 12:22:15.9 | 12:15:00 | 12:16:00 | 6.2 | 7.3 |
| S3 | 12:22:20.5 | 12:15:00 | 12:16:00 | 6.3 | 7.4 |
| S4 | 12:22:23.2 | 12:15:00 | 12:16:00 | 6.3 | 7.4 |

B of the tier comparison, first reads of unread objects (each invocation read 10 objects of one size, 4 reads of each; the last bucket with tiering writes ends at 08:32:00):

| Run | Size | Start (UTC) | At least (min) | Capacity pool read operations in the windows |
|-----|------|-------------|---------------:|---------------------------------------------:|
| 1 | 64 KiB | 08:40:00 | 8.0 | 0 |
| 1 | 1 MiB | 08:43:00 | 11.0 | 56 |
| 1 | 5 MiB | 08:46:00 | 14.0 | 332 |
| 2 | 64 KiB | 08:57:45 | 25.7 | 0 |
| 2 | 1 MiB | 09:00:45 | 28.7 | 56 |
| 2 | 5 MiB | 09:03:45 | 31.7 | 323 |
| 3 | 64 KiB | 09:15:43.7 | 43.7 | 0 |
| 3 | 1 MiB | 09:18:43.7 | 46.7 | 54 |
| 3 | 5 MiB | 09:21:43.7 | 49.7 | 298 |

- Counted from the end of the writes (12:07:14), the first reads of all five volumes started 15.0 to 15.8 minutes later, so by that measure the volumes do not differ. What differs is when the data entered the capacity pool: within minutes of the writes on K1 and S3p (the 12:07 and 12:08 buckets), and 7 to 8 minutes later on S2, S3, and S4 (the 12:15 bucket), after the reads under policy NONE (32 per object on S2 and S3, none on S4).
- Taking the bucket labels as recorded, the elapsed time also separated the two groups of these six volumes completely: every first read on a directly written volume (B, K1, S3p) was at least 8.0 minutes (B) or at least 13.5 minutes (K1, S3p) after the data had entered the capacity pool, and every first read on S2, S3, and S4 was at most 7.3 to 7.4 minutes after. Like the write-path division, this was found after the results, covers the same six volumes, and holds only within the factors examined (a rough guide, not a test). Experiment 3 overturned it (last bullet). If the labels are later than the writes by up to a minute, the "at most" of S2, S3, and S4 rises to 8.3 and 8.4 minutes; it then reaches 8.0, the "at least" of the B reads at 64 KiB in run 1 (no capacity pool reads), and stays below 11.0, the smallest "at least" of a B read with capacity pool reads.
- B has lower ends only, so a time threshold cannot be placed from its reads. The B reads at 64 KiB had no capacity pool reads at least 8.0, 25.7, and 43.7 minutes after tiering (runs 1 to 3), while the B reads at 1 MiB and 5 MiB had them at least 11.0 minutes after tiering and later. None of the three zeros at 64 KiB can be placed against a time threshold, and the elapsed time does not explain them in this record. K1 and S3p have no per-size counts. That elapsed time and write path coincide in six volumes was not planned and not tested.
- The re-reads of S2, S3, and S4 at about 30 and 60 minutes (at least 36 and 66 minutes after the data entered the capacity pool) read objects that had already been read once at about 7 minutes, so they do not test the elapsed time for a first read. The same holds for the K1 cohort re-reads (9 operations at about 3 minutes, none from about 8.4 minutes). Experiments 1 and 2 had no first read of unread objects on a changed volume made more than 7.4 minutes after the data entered the capacity pool (8.4 with the label allowance above), and none on a directly written volume made less than 8.0 minutes after; experiment 3 supplies both (last bullet).
- Experiment 3 supplies both missing cases ("Experiment 3: reads, tiering writes, and node counters (derived)"). DIR, written directly, had no capacity pool reads at 5.4 to 6.5 minutes (cohort 1) and at 14.4 to 15.5 minutes (cohort 2); SW, changed from NONE, had none at 15.6 to 16.7 minutes (cohort 1) and 30.6 to 31.7 minutes (cohort 2). The range of DIR cohort 2 lies inside those of K1 (13.6 to 16.0) and S3p (13.5 to 15.6), whose first reads had capacity pool reads. Overlapping ranges do not exclude other time-dependent effects, because the true times can sit at opposite ends of the ranges. The bounds do exclude a one-sided threshold, taking the bucket labels as recorded: "capacity pool reads only above a time T" fails because SW cohort 1 (at least 15.600 minutes, none) is longer than S3p (at most 15.558, reads), and "only below T" fails because DIR cohort 1 (at most 6.5, none) is shorter than K1 (at least 13.6, reads). The first pair rests on the unrounded values printed by the analysis scripts, since the rounded bounds both read 15.6, and it counts S3p as positive by operation count and g (post-hoc), not by the f rule fixed before the first invocation. With the one-minute label allowance the upper bound of S3p rises to 16.6 and that pair no longer excludes; the second pair is not affected by the allowance. So no one-sided elapsed-time threshold fits the bounds, and a one-sided threshold is not a sufficient single explanation in this record (`verified`, this environment). The ranges are bounds, not points; DIR cohort 2 was read after cohort 1 of the same volume, which the plan said might influence it; and this use of DIR cohort 2 is post-hoc. Whether elapsed time plays a part together with other factors, or in a form other than a one-sided threshold, is `open`.

### Latency by volume and read (derived)

p50 in ms, nearest rank over the samples of one group. For a single invocation (n = 10 per size) the value equals the tool's `per_size_class` `p50_ms`; `analysis-latency.txt` checks this for all 54 single-invocation values. The pre-switch rows pool the four pre-read invocations of a volume (4 x 8 reads x 10 objects = 320 samples per size). The K1 pooled row is recomputed over the 40 samples of the four cohorts. Within a `cold/` invocation the 1 MiB objects are read first, the 5 MiB objects second, and the 64 KiB objects last.

| Read | Volume | n per size | 64 KiB | 1 MiB | 5 MiB |
|------|--------|-----------:|-------:|------:|------:|
| Before the switch (policy NONE, SSD), 4 invocations pooled | S2 | 320 | 42.4 | 53.5 | 117.3 |
| Before the switch (policy NONE, SSD), 4 invocations pooled | S3 | 320 | 40.0 | 55.7 | 102.3 |
| First read after the switch | S2 | 10 | 39.3 | 60.0 | 119.7 |
| First read after the switch | S3 | 10 | 43.6 | 54.2 | 100.0 |
| First read after the switch | S4 | 10 | 42.8 | 55.2 | 120.5 |
| First read (created with ALL) | S3p | 10 | 69.6 | 106.4 | 220.0 |
| First reads, four cohorts pooled | K1 | 40 | 50.0 | 113.6 | 225.4 |
| First reads, cohort 1 | K1 | 10 | 96.4 | 119.7 | 234.0 |
| First reads, cohort 2 | K1 | 10 | 41.1 | 131.5 | 234.3 |
| First reads, cohort 3 | K1 | 10 | 41.1 | 86.8 | 225.4 |
| First reads, cohort 4 | K1 | 10 | 52.3 | 102.7 | 218.4 |
| Re-read, cohort 1 (about 3 min) | K1 | 10 | 41.8 | 63.2 | 364.5 |
| Re-read, cohort 2 (about 8.4 min) | K1 | 10 | 50.6 | 59.8 | 350.8 |
| Re-read, cohort 3 (30 min) | K1 | 10 | 47.0 | 58.8 | 120.7 |
| Re-read, cohort 4 (60 min) | K1 | 10 | 45.7 | 56.0 | 103.1 |
| Re-read about 30 min after the first read (post-hoc) | S2 | 10 | 43.7 | 59.9 | 100.6 |
| Re-read about 30 min after the first read (post-hoc) | S3 | 10 | 76.1 | 69.5 | 141.1 |
| Re-read about 30 min after the first read (post-hoc) | S4 | 10 | 40.4 | 59.4 | 101.4 |
| Re-read about 60 min after the first read (post-hoc) | S2 | 10 | 44.1 | 70.2 | 137.8 |
| Re-read about 60 min after the first read (post-hoc) | S3 | 10 | 39.8 | 59.8 | 140.2 |
| Re-read about 60 min after the first read (post-hoc) | S4 | 10 | 39.1 | 63.6 | 122.6 |

- n is 10 per size and read, with no significance test and no latency decision rule. A 10-sample median moves between cohorts of one volume: the K1 first-read p50 at 1 MiB ranges from 86.8 to 131.5 ms.
- On the same volume, the first read after the switch is close to the reads before the switch: at 1 MiB 60.0 against 53.5 ms (S2) and 54.2 against 55.7 ms (S3), and at 5 MiB 119.7 against 117.3 ms (S2) and 100.0 against 102.3 ms (S3). The largest difference is 6.5 ms at 1 MiB and 2.4 ms at 5 MiB.
- At 1 MiB and 5 MiB the first reads of S3p (106.4 and 220.0 ms) and K1 (113.6 and 225.4 ms, pooled) are 1.8 to 2.1 times and 1.8 to 2.3 times the first reads of S2, S3, and S4 (54.2 to 60.0 ms and 100.0 to 120.5 ms). The same Lambda function made all of these reads. At 64 KiB, S3p (69.6 ms) and K1 cohort 1 (96.4 ms) are higher than the 39.3 to 43.6 ms of the switched volumes, while K1 cohorts 2 and 3 (41.1 ms) and cohort 4 (52.3 ms) are close to them. The per-size operation counts that would show whether the 64 KiB reads reached the capacity pool are not available. The directly written DIR of experiment 3 is close to the switched volumes at 1 MiB and 5 MiB, apart from one 5 MiB p50 ("Experiment 3: latency (derived)").
- Re-reads of the switched volumes at about 30 and 60 minutes (post-hoc) were slower at 5 MiB than their first reads in some cases (S3: 141.1 and 140.2 ms against 100.0 ms; S2 at 60 minutes: 137.8 ms against 119.7 ms), and S3 at 30 minutes was slower at all three sizes (76.1, 69.5, and 141.1 ms). None of these re-reads had capacity pool read operations. The cause was not examined; each is one observation (`open`).

### Setup checks (derived)

Node counters. Over 09:24:08 to 13:26:13 UTC (4 h 2 min) the node 1 `get` row of the ONTAP `object_store_client_op` counter table, read through the ONTAP REST API (GET only), rose by 2,401 operations and 248,866,720 B, and the `put` row by 120 operations and 382,525,440 B. These equal the sums of the five volumes' CloudWatch values in `cw-all.tsv`: `CapacityPoolReadOperations` 2,401 and `CapacityPoolReadBytes` 248,866,720, and `CapacityPoolWriteOperations` 120 and `CapacityPoolWriteBytes` 382,525,440. The interval starts at the last counter read of the tier comparison, so it also covers the time before this experiment's volumes existed, and no counter read was taken just before this experiment. The counters are cumulative from an unknown start, so only differences are used. The counter dumps are not committed because their row IDs contain a file system identifier; the figures above are the differences.

Read accounting per volume. CloudWatch `DataReadOperations` and `DataReadBytes` over the whole file equal the GetObject samples and sizes in `raw/` for all five volumes. File-system-level read metrics were not pulled for this experiment, so no file-system-wide statement is made.

| Volume | `DataReadOperations` | GetObject reads in `raw/` | `DataReadBytes` | Bytes in `raw/` |
|--------|---------------------:|--------------------------:|----------------:|----------------:|
| K1 | 244 | 244 | 508,821,504 | 508,821,504 |
| S2 | 1,054 | 1,054 | 2,225,209,344 | 2,225,209,344 |
| S3 | 1,054 | 1,054 | 2,225,209,344 | 2,225,209,344 |
| S3p | 34 | 34 | 63,832,064 | 63,832,064 |
| S4 | 94 | 94 | 190,971,904 | 190,971,904 |

Tier state. The source is the volume-level `StorageUsed` metric at one-minute points between 12:05 and 13:25 UTC (S3 and S3p have no point at 12:05). The capacity pool tier held the full logical size from the first point shown below and at every later point to 13:25. Earlier, it held 60,096,512 B (K1) and 60,030,976 B (S3p) at 12:07, and 0 B (S2, S3, S4) at 12:14.

| Volume | First point with the full logical size in the capacity pool tier (UTC) | Capacity pool tier (bytes) | SSD at 12:14 | SSD at 12:17 | SSD at 13:25 | SSD change, 12:17 to 13:25 |
|--------|------------------------------------------------------------------------|---------------------------:|-------------:|-------------:|-------------:|---------------------------:|
| K1 | 12:08 | 254,345,216 | 19,316,736 | 19,316,736 | 21,131,264 | +1,814,528 |
| S2 | 12:15 | 63,635,456 | 80,560,128 | 17,219,584 | 17,874,944 | +655,360 |
| S3 | 12:15 | 63,635,456 | 80,248,832 | 16,908,288 | 17,563,648 | +655,360 |
| S3p | 12:08 | 63,635,456 | 15,380,480 | 15,380,480 | 15,855,616 | +475,136 |
| S4 | 12:15 | 63,635,456 | 78,262,272 | 14,921,728 | 16,224,256 | +1,302,528 |

On S2, S3, and S4 the SSD figure was 77,946,880 to 80,560,128 B at the points from 12:09 to 12:14 and 14,921,728 to 17,219,584 B at 12:15, the minute in which the capacity pool tier filled. After 12:17 the SSD figure rose on all five volumes, by 0.7 % to 2.0 % of the logical size, in steps of 147,456 to 675,840 B. Every step except the step at 12:50, which occurs on all five volumes, lies in an invocation window of the same volume (start minute through the minute after the end). The step at 12:50 is 147,456 B on each of the five volumes and lies in no invocation window of any volume. Under policy ALL, data blocks that are read remain cold and are not written to the primary tier (`documented`, [Volume storage capacity](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/volume-storage-capacity.html)); the rises are 0.7 % to 2.0 % of the logical size, where moving all of the data back to SSD would add 100 % (63,635,456 B; K1: 254,345,216 B). The cause of the rises was not examined. This is a volume-level metric; the location of individual objects was not checked.

### Experiment 3: question, design, and the interpretation fixed before the first invocation

The question: in experiments 1 and 2 the way a volume reached ALL (written directly, or switched from NONE) and the elapsed time before the first read varied together. The directly written volumes were first read 13.5 minutes or more after the data entered the capacity pool (B: 8.0 minutes or more), the switched volumes 6.2 to 7.4 minutes after. Experiment 3 exchanges them: a directly written volume is read at about the elapsed time of the switched volumes, and a switched volume at about the elapsed time of the directly written volumes. The divisions of experiments 1 and 2 had been found before it was planned (see "Factors by volume"). Billing, other object sizes, concurrency above 1, other file systems, and other ONTAP versions are outside it.

Two volumes on one SVM of the file system of experiments 1 and 2, one per condition:

| Volume | How it reached ALL | Content | Objects measured / on the volume (logical bytes) | Storage efficiency | Reads of each object before tiering | Reads after tiering |
|--------|--------------------|---------|--------------------------------------------------|--------------------|------------------------------------|---------------------|
| DIR | Created with ALL, data written directly | Random bytes | 60 / 61 (127,205,376 B) | Disabled (specified at creation, not read back) | None | Cohort 1 (30 objects), then cohort 2 (30 other objects), one invocation each |
| SW | Created with NONE, changed to ALL after the writes | Random bytes | 60 / 61 (127,205,376 B) | Disabled (specified at creation, not read back) | None | Cohort 1 (30 objects), then cohort 2 (30 other objects), one invocation each |

- Matched between the two volumes: file system and SVM, volume size (1024 MiB), UNIX security style, snapshot policy none, the storage efficiency flag as specified, content type (random bytes from `os.urandom`, different per volume and object), data volume (127,205,376 B), the sizes and counts of the objects, no reads before tiering (apart from the warm-up), and the read procedure. Each volume holds one 64 KiB `warm/` object, read 4 times in a warm-up invocation, and in each of `cold/c1/` and `cold/c2/` 10 objects each of 64 KiB, 1 MiB, and 5 MiB.
- Not matched: the way the volume reached ALL, and by design the elapsed time before the read (DIR cohorts about 7 and 16 minutes after the end of the writes; SW cohorts about 16 and 31 minutes after tiering). Also different, and not planned: the reads that the other volume made before the first read ("The eight volumes together (derived, post-hoc)"), and the minute in which the data entered the capacity pool (15:56 for DIR, 15:57 for SW). The writes of the two volumes ran in parallel.
- Each cohort read is one invocation (`cold/c1/` or `cold/c2/`, `max_keys` 30, `iterations` 1: 1 ListObjectsV2 and 30 GetObject requests). Within it the objects are read in key order: the ten 1 MiB objects, then the ten 5 MiB objects, then the ten 64 KiB objects. Concurrency is 1, with a new boto3 client per invocation. Cohort 1 of each volume is the main read. Cohort 2 is auxiliary: it follows cohort 1 of the same volume, and the plan said that the earlier read might influence it; the size of any such influence is not known.
- Differences from experiment 2: two volumes instead of five; 127,205,376 B on each volume (experiment 2: 63,635,456 B, and 254,345,216 B on K1); no reads before tiering; the switched volume is first read about 16 minutes after tiering instead of about 7.

Fixed before the first invocation, in a plan file that is not in this repository, so the order cannot be checked from the repository (the plan file was frozen at 15:45:11 UTC; the volume creation at 15:45:39 UTC is in `run-log-times.tsv`):

- The metric f, the capacity pool read ratio, and the window rule are those of experiments 1 and 2 (see "Interpretation fixed before the first invocation, and two additions made afterwards"): f below 0.10 reads as "the reads did not reach the capacity pool", f above 0.80 as "nearly all of the data was read from it", and a value in between as partial, reported as it is.
- The reading of the two main reads, cohort 1 of each volume:

| SW cohort 1 (about 16 min) | DIR cohort 1 (about 7 min) | Reading fixed in advance |
|----------------------------|----------------------------|--------------------------|
| Below 0.10 | Above 0.80 | Elapsed time in this range does not account for the split; the write path, or a factor tied to it, remains. This would strengthen the write-path `hypothesis` |
| Above 0.80 | Below 0.10 | Elapsed time accounts for the split; the write path is not needed |
| Above 0.80 | Above 0.80 | The zero of the switched path is temporary and ends between about 8 and 16 minutes; the directly written volume has capacity pool reads at 7 minutes as well. Elapsed time acts within the switched path, and a difference at 7 minutes remains |
| Below 0.10 | Below 0.10 | A directly written volume with none at 7 minutes means that the direct path also has a time before capacity pool reads appear; a switched volume with none at 16 minutes means that the switched path needs more than 16 minutes. Elapsed time alone does not account for the split between the two groups |
| Any other value (0.10 to 0.80 on either) | | Partial. The value is reported and no reading is asserted |

- Cohort 2 is auxiliary and is not used for the reading above.
- The tiering write ratio, `CapacityPoolWriteBytes` divided by the logical size (about 0.998 for random content in experiments 1 and 2); a different value is explained afterwards.
- The measured values are `verified` (this environment, this day, one volume per condition); a mechanism is a `hypothesis`.
- Stop conditions: the volumes and S3 Access Points not available within 15 minutes, a listing that differs from the manifest, the capacity pool tier of DIR below 95 % of the logical size before its first read, and that of SW below 95 % within 60 minutes of the switch request. None was met.

Post-hoc, decided after the results were seen, and marked wherever the values appear: the use of DIR cohort 2 and of the elapsed-time ranges to compare with K1 and S3p; the table of the bytes that other volumes read before the first read of a volume, and its check against the file-system-level metric; and the choice of what to compare across the three experiments. The plan file named the first of these as outside the reading ("Cohort 2 is auxiliary").

### Experiment 3: environment and schedule

| Parameter | Value |
|-----------|-------|
| Measurement date and time | 2026-10-11. The volumes were created at 15:45:39 and 15:45:40 UTC and the S3 Access Points were available at 15:54:29 UTC. The 6 invocations ran from 15:56:11 to 16:28:41 UTC |
| AWS Region | ap-northeast-1 |
| File system | The same file system as experiments 1 and 2: SINGLE_AZ_1 (first generation), throughput capacity 128 MBps, 1024 GiB SSD |
| ONTAP version | 9.19.1P2, the value read through the ONTAP REST API before experiment 2 started. The record does not show a read for experiment 3 |
| Volumes | Two on one SVM, 1024 MiB each, UNIX security style, snapshot policy none, `StorageEfficiencyEnabled` false: all specified at creation and not read back through ONTAP. DIR was created with tiering policy ALL. SW was created with NONE and changed to ALL through the Amazon FSx API (request at 15:55:36.1 UTC, from the run log); the Amazon FSx API showed ALL at the first poll, 15:56:30 UTC. The tiering policy was not read through the ONTAP REST API |
| Cloud retrieval policy | Not read for these volumes |
| Tier state | From the volume-level `StorageUsed` metric at one-minute points (`cw-storageused.tsv`) and five polls (`tier-polls.log`): see "Experiment 3: setup checks (derived)". Individual object locations were not checked |
| Writes | `put-object` through the S3 Access Points, one object at a time per volume, the two volumes in parallel, 15:54:51 to 15:55:26 UTC (61 objects per volume, the `warm/` object first). No object was deleted afterwards. A listing of each volume at 15:55:36 UTC matched the manifest (keys and sizes); the listings are not committed, `manifest.txt` and `upload-times.tsv` are |
| S3 Access Points | Two, one per volume, internet origin |
| Client | The tool in `benchmark/s3ap-throughput/`, deployed again for this experiment (15:46:53 UTC) from the same stack definition as experiment 2: Lambda Python 3.12, 256 MB, no VPC config. The deployed commit, the boto3 and urllib3 versions, and the cold or warm start of each invocation were not recorded |
| Test | `GetObject` through the tool, concurrency 1: reads are sequential in a single stream |
| Test objects | Per volume: one 64 KiB `warm/` object and, in each of two cohorts, 10 objects each of 64 KiB, 1 MiB, and 5 MiB (65,536, 1,048,576, and 5,242,880 bytes; labelled `64KB`, `1MB`, and `5MB` in the raw files). Logical size per volume 127,205,376 B including the `warm/` object |
| Percentiles | Nearest rank over the samples of a group, as in experiment 2 |
| Benchmark run IDs | `x3-warm-<volume>` and `x3-<volume>-c<cohort>` (volume `dir`, `sw`; cohort 1, 2) |
| Totals | 6 invocations (6 ListObjectsV2 and 128 GetObject reads, 254,803,968 bytes): 2 warm-up invocations (8 reads) and 4 measured invocations (120 reads) |
| Raw data | `benchmark/s3ap-throughput/results/2026-10-11-tier-elapsed/` |
| Cleanup | The benchmark stack, the two S3 Access Points, and the two volumes were deleted afterwards, the volumes after their names, IDs, file system, and tag had been matched against the recorded list. The file system and its other volumes and S3 Access Points were not changed. Whether the deleted volumes entered ONTAP's volume recovery queue was not checked, and the queue was not purged The queue was emptied after experiment 4; see "Experiment 4: environment and schedule". |

Schedule (UTC, 2026-10-11). The times of the volume creation, the writes, the switch request, the first Amazon FSx API observations, and the cleanup are from a run log that is not in this repository; they are also in `run-log-times.tsv` and `upload-times.tsv`. The other times are in `invocations.jsonl`, `cw-storageused.tsv`, and `tier-polls.log`.

| Step | Time (UTC) |
|------|-----------|
| Plan fixed | 15:45:11 |
| Volumes created | 15:45:39 (SW), 15:45:40 (DIR) |
| S3 Access Points available | 15:54:29 |
| Writes to the two volumes | 15:54:51 to 15:55:26 (last PUT of DIR 15:55:26, of SW 15:55:25) |
| Listing check against the manifest | 15:55:36 |
| Switch request (SW) | 15:55:36.1; the Amazon FSx API showed ALL at the first poll (15:56:30) |
| Warm-up invocations (SW, then DIR) | 15:56:11 to 15:56:14 |
| First one-minute point showing the full logical size in the capacity pool tier | 15:56 (DIR), 15:57 (SW; the poll of 15:57:10 still showed 0, the poll of 15:57:31 the full size) |
| DIR cohort 1, DIR cohort 2 | Start 16:02:26, 16:11:26 |
| SW cohort 1, SW cohort 2 | Start 16:13:36, 16:28:36 |
| Node counter reads | 13:26:13 (the end of experiment 2), 16:17:10, 16:29:33 |
| Cleanup done | 16:36:54 |

### Experiment 3: reads, tiering writes, and node counters (derived)

Each cohort read is assigned the CloudWatch one-minute buckets from its start minute through the minute after its end, the rule of experiments 1 and 2. One 30-object invocation reads 63,569,920 B. f is the capacity pool read bytes in the window divided by that size. The elapsed time is the range from the end of the last, and the start of the first, one-minute bucket with tiering writes to the start of the read, by the rule of "Elapsed time before the first read (derived)".

| Read | Volume | Start (UTC) | Minutes since the data entered the capacity pool (at least to at most) | Capacity pool read operations | Capacity pool read bytes | f | `DataReadOperations` |
|------|--------|-------------|------------------------------------------------------------------------:|------------------------------:|-------------------------:|--:|---------------------:|
| Cohort 1 (main) | DIR | 16:02:26 | 5.4 to 6.5 | 0 | 0 | 0.000 | 30 |
| Cohort 2 (auxiliary) | DIR | 16:11:26 | 14.4 to 15.5 | 0 | 0 | 0.000 | 30 |
| Cohort 1 (main) | SW | 16:13:36 | 15.6 to 16.7 | 0 | 0 | 0.000 | 30 |
| Cohort 2 (auxiliary) | SW | 16:28:36 | 30.6 to 31.7 | 0 | 0 | 0.000 | 30 |

- The row of the table fixed before the first invocation: both main reads are below 0.10, the fourth row. By that row, a directly written volume with none at about 7 minutes means that the direct path also has a time before capacity pool reads appear, and a switched volume with none at about 16 minutes means that the switched path needs more than 16 minutes; elapsed time alone does not account for the split between the two groups. Of this reading, the switched half stands: SW had none at 15.6 to 16.7 minutes (cohort 1, the main read) and to 31.7 minutes (post-hoc, because that part uses the auxiliary cohort 2). The direct half is not supported (post-hoc, because it uses the auxiliary cohort 2): DIR cohort 2 had none at 14.4 to 15.5 minutes, inside the ranges of K1 and S3p below, so no time before reads appear can be read from the direct volumes.
- DIR cohort 2 (auxiliary, so outside the reading fixed in advance) was a directly written volume with none at 14.4 to 15.5 minutes. K1 and S3p of experiment 2, also written directly, had capacity pool reads at 13.6 to 16.0 and 13.5 to 15.6 minutes. This comparison is post-hoc; see "The eight volumes together (derived, post-hoc)". Experiment 5 later reproduced DIR's zero under experiment 3's design ("The thirteen volumes together (derived, post-hoc)").
- How a zero is read: a 0 means that `cw-all.tsv` has no `CapacityPoolReadOperations` datapoint with a positive Sum in the windows. The file holds only datapoints above 0. In the same windows `DataReadOperations` summed to 30 per read, the number of GetObject reads, so the reads were recorded and the zero is not a missing read.
- Counted from the run log instead (printed by the script, not used as bounds): DIR cohorts 1 and 2 started 7.0 and 16.0 minutes after the end of the DIR writes, and SW cohorts 1 and 2 started 18.0 and 33.0 minutes after the switch request.
- Buckets with positive `CapacityPoolReadOperations` that lie outside every read window: DIR has 30 operations and 122,880 B at 15:56 UTC and SW 30 operations and 122,880 B at 15:57 UTC, equal to their 30 tiering write operations in the same minute (4,096 B per read operation). AWS documents that ONTAP performs a read on the capacity pool right after a write (`documented`, [Volume metrics](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/volume-metrics.html)). Each of these buckets also lies in the window of the warm-up invocation of the same volume, so the file alone cannot separate the two; the counts and bytes match the write operations.

Tiering writes. `CapacityPoolWriteOperations` and `CapacityPoolWriteBytes` over all rows of `cw-all.tsv`, per volume, against the logical size of everything on the volume including the `warm/` object.

| Volume | Content | Write operations | Write bytes | Logical bytes | Write bytes / logical bytes | Bytes per operation | Bucket (UTC) |
|--------|---------|-----------------:|------------:|--------------:|----------------------------:|--------------------:|--------------|
| DIR | Random | 30 | 126,935,040 | 127,205,376 | 0.9979 | 4,231,168 | 15:56 |
| SW | Random | 30 | 126,935,040 | 127,205,376 | 0.9979 | 4,231,168 | 15:57 |

The ratio 0.9979 is within the range of experiments 1 and 2 for random content (0.9974 to 0.9981).

Node counters. The node 1 `get` and `put` rows of the ONTAP `object_store_client_op` counter table were read through the ONTAP REST API (GET only) at 13:26:13 UTC (after experiment 2), 16:17:10 UTC, and 16:29:33 UTC. The counters are cumulative from an unknown start, so only differences are used; the values are in `node-counters.tsv`, and the dumps are not committed because their row IDs contain a file system identifier.

| Row | 13:26:13 to 16:17:10 | 16:17:10 to 16:29:33 | CloudWatch sum over the two volumes (`cw-all.tsv`) |
|-----|---------------------:|---------------------:|----------------------------------------------------|
| `get`, operations | +60 | +0 | `CapacityPoolReadOperations` 60 |
| `get`, bytes | +245,760 | +0 | `CapacityPoolReadBytes` 245,760 |
| `put`, operations | +60 | +0 | `CapacityPoolWriteOperations` 60 |
| `put`, bytes | +253,870,080 | +0 | `CapacityPoolWriteBytes` 253,870,080 (126,935,040 x 2) |

- The first interval contains the writes and tiering of both volumes, DIR cohorts 1 and 2, and SW cohort 1; the second contains SW cohort 2. The `get` increase of the first interval is 60 operations of 4,096 B, equal to the 30 + 30 read operations that CloudWatch recorded in the minutes of the tiering writes. The reads of the four cohorts added no GET to the capacity pool at node 1 (`verified`, this environment, one interval): the node counter confirms the CloudWatch zero.
- The counters are those of node 1. The first interval also covers the time between experiment 2 and the creation of these volumes, so a GET to the capacity pool by any other volume of the file system in that time would be in it; the increase was the 60 operations only. The ONTAP version was not read again for experiment 3.

### Experiment 3: latency (derived)

p50 in ms, nearest rank over the 10 samples of one size in one invocation; the value equals the tool's `per_size_class` `p50_ms`, which `analysis-latency.txt` checks for all 14 single-invocation values. The warm-up p50 values (4 reads of the 64 KiB object) are 50.5 ms (SW) and 50.0 ms (DIR).

| Read | Volume | n per size | 64 KiB | 1 MiB | 5 MiB |
|------|--------|-----------:|-------:|------:|------:|
| Cohort 1 (main) | DIR | 10 | 40.6 | 60.0 | 363.1 |
| Cohort 2 (auxiliary) | DIR | 10 | 46.4 | 59.4 | 118.6 |
| Cohort 1 (main) | SW | 10 | 43.2 | 61.0 | 118.7 |
| Cohort 2 (auxiliary) | SW | 10 | 41.9 | 61.9 | 122.1 |

- n is 10 per size and read, with no significance test and no latency decision rule.
- A single slow value: the 5 MiB p50 of DIR cohort 1 is 363.1 ms, about 3 times the other three (118.6 to 122.1 ms). All 10 samples were between 342.8 and 398.5 ms. The capacity pool read operations in its window were 0 and `DataReadOperations` was 30, so the slow reads did not coincide with capacity pool reads. The K1 re-reads of experiment 2 showed the same level at 5 MiB (364.5 ms at about 3 minutes with 9 operations, and 350.8 ms at about 8.4 minutes with none; see "K1 re-read cohorts (derived)"). Each is a single observation, DIR cohort 2 at 118.6 ms did not reproduce it, and the cause was not identified (`open`). A slow 5 MiB p50 is therefore not by itself a sign of a capacity pool read.
- Apart from that value, the 1 MiB and 5 MiB p50 values of the four reads (59.4 to 61.9 ms and 118.6 to 122.1 ms) are close to the first reads of S2, S3, and S4 in experiment 2 (54.2 to 60.0 ms and 100.0 to 120.5 ms), and are 0.5 to 0.6 times those of K1 (pooled) and S3p (106.4 to 113.6 ms and 220.0 to 225.4 ms), whose first reads had capacity pool reads. This includes the directly written DIR. It is a description of these values, not a test.

### Experiment 3: setup checks (derived)

Read accounting per volume. CloudWatch `DataReadOperations` and `DataReadBytes` over the whole file equal the GetObject samples and sizes in `raw/` for both volumes: 64 reads and 127,401,984 B each (4 warm-up reads, then 30 + 30).

Tier state. The source is the volume-level `StorageUsed` metric at one-minute points between 15:50 and 16:34 UTC. The capacity pool tier held the full logical size (127,205,376 B) from the first point shown below and at every later point to 16:34. The polls agree: at 15:56:30 UTC DIR held 127,205,376 B and SW 0 B in the capacity pool tier, and SW held 127,205,376 B at the poll of 15:57:31 (it still held 0 B at 15:57:10).

| Volume | First point with the full logical size in the capacity pool tier (UTC) | SSD one point before | SSD at that point | SSD at 16:34 | SSD change, that point to 16:34 |
|--------|------------------------------------------------------------------------|---------------------:|------------------:|-------------:|-------------------------------:|
| DIR | 15:56 | 66,867,200 | 14,753,792 | 15,253,504 | +499,712 (0.4 % of the logical size) |
| SW | 15:57 | 141,955,072 | 15,351,808 | 15,691,776 | +339,968 (0.3 % of the logical size) |

The rises are 0.3 % to 0.4 % of the logical size, where moving all of the data back to SSD would add 100 %. The cause of the rises was not examined. This is a volume-level metric; the location of individual objects was not checked.

### Experiment 3: deviations and limits

Deviations from the plan:

- The wait after the volume creation waited for the Amazon FSx API lifecycle state AVAILABLE, but an ONTAP volume reports CREATED as its settled state, so the S3 Access Points were requested about 7 minutes late (about 15:47 to 15:54). The reads were scheduled from the end of the writes, so their times were not affected.
- The warm-up was made at 15:56:11 UTC, 0.75 minutes after the end of the writes instead of the planned 2.5, so that SW was read before its tiering finished (the switch had been requested at 15:55:36).
- The elapsed time of DIR cohort 1 was 5.4 to 6.5 minutes instead of the planned about 7, because the tiering writes of DIR fell into one bucket (15:56).
- The first attempt to create the volumes, typed in an interactive shell, failed because the shell did not split the volume specification into two words. No resource was created; the volumes were created with a bash script.

Limits:

- One file system, one Region, and 2026-10-11 only (15:45 to 16:37 UTC). Three object sizes. Concurrency 1 with sequential reads, from a 256 MB Lambda outside a VPC to internet-origin S3 Access Points.
- One volume per condition, 60 measured objects per volume (30 per cohort), n of 10 per size and read. No significance test. The result for DIR and SW does not extend to other volumes.
- The two volumes differ in the write path and, by design, in the elapsed time of the reads; they also differ in the bytes that the other volume read before their first read (0.3 and 127.1 MB, post-hoc) and in the minute in which the data entered the capacity pool. Cohort 2 of each volume was read after cohort 1 of the same volume.
- The elapsed times are ranges from one-minute buckets, with the bucket labels as recorded; the label of a bucket can be later than the writes it records.
- Per-size operation counts are not available. A zero means no positive datapoint.
- The interpretation text was written before the first invocation in a plan file that is not in this repository.
- The node counters are those of node 1, and the first interval starts at the last counter read of experiment 2. The deployed commit of the tool was not recorded. No request charge or cost figure was estimated.

### The eight volumes together (derived, post-hoc)

The table lists the first reads of the eight volumes of experiments 1 to 3 from the committed files (`analyze_cross_experiment.py` in the experiment 3 directory). It was made after the results of experiment 3 were seen, so it is post-hoc. It stays as the record at the time experiment 3 ended; experiment 4 and the table across all the volumes follow under "Experiment 4: question, design, and the interpretation fixed before the first invocation" and "The thirteen volumes together (derived, post-hoc)".

| Volume | Experiment | How it reached ALL | First read: capacity pool reads | Minutes since the data entered the capacity pool (at least to at most) |
|--------|-----------:|--------------------|---------------------------------|-----------------------------------------------------------------------:|
| B | 1 | Direct | At 1 MiB and 5 MiB in all three runs (54 to 332 operations); none at 64 KiB in all three runs | At least 8.0 to at least 49.7; no upper end |
| K1 | 2 | Direct | Yes (1,896 operations) | 13.6 to 16.0 |
| S3p | 2 | Direct | Yes (374 operations; f 0.014) | 13.5 to 15.6 |
| DIR | 3 | Direct | None (cohorts 1 and 2) | 5.4 to 6.5 (cohort 1), 14.4 to 15.5 (cohort 2) |
| S2 | 2 | Changed from NONE | None | 6.2 to 7.3 |
| S3 | 2 | Changed from NONE | None | 6.3 to 7.4 |
| S4 | 2 | Changed from NONE | None | 6.3 to 7.4 |
| SW | 3 | Changed from NONE | None (cohorts 1 and 2) | 15.6 to 16.7 (cohort 1), 30.6 to 31.7 (cohort 2) |

- Observed (`verified`, this environment, this day, 8 volumes): all three volumes with a positive first read (B, K1, S3p) were written directly, and so was one volume that had none (DIR). So the write path is not sufficient in this record. Experiment 5 later reproduced DIR's zero under experiment 3's design ("The thirteen volumes together (derived, post-hoc)"). Whether it is necessary is not shown: 4 volumes were written directly and 4 were switched, and all 4 switched volumes had none. That fits a necessary condition, but four switched volumes read under one procedure do not show it. S3p counts as positive by operation count and g (post-hoc), not by the f rule fixed in advance (its f, 0.014, is below 0.10); the conclusion holds with or without it.
- The earlier statement that the write path alone separates the volumes completely was a statement about the first six volumes (B, K1, S3p, S2, S3, S4), found after the results. Experiment 3 overturned it: with DIR included, no setup factor of the table in "Factors by volume" separates the volumes with capacity pool reads from those without.
- Elapsed time: the range of DIR cohort 2 (14.4 to 15.5 minutes, none) lies inside the ranges of K1 (13.6 to 16.0) and S3p (13.5 to 15.6), whose first reads had capacity pool reads; the range of SW cohort 1 (15.6 to 16.7, none) overlaps that of K1 and touches that of S3p (the ranges are rounded outward, so a shared end point is not evidence of a shared time). Overlapping ranges do not exclude other time-dependent effects, because the true times can sit at opposite ends of the ranges. No one-sided elapsed-time threshold fits the bounds, so a one-sided threshold is not a sufficient single explanation here (`verified`, this environment, bucket labels as recorded; the basis is under "Elapsed time before the first read (derived)"; the ranges are bounds, not points, DIR cohort 2 was read after cohort 1 of the same volume, and the comparison is post-hoc). B has lower ends only: its 64 KiB reads had none at least 8.0, 25.7, and 43.7 minutes after tiering, and its 1 MiB and 5 MiB reads had capacity pool reads from at least 11.0 minutes.
- DIR against SW is the closest pair in the record to a comparison of the write path alone: the same content type, data volume, storage efficiency flag, object sizes and counts, and no reads before tiering. Both volumes had no capacity pool reads at any of their four reads, with elapsed times from 5.4 to 31.7 minutes. The pair also differs in the elapsed time of its reads, in the other volume's reads, and in the minute of tiering, and it is two volumes.
- The write path as the cause: the record does not support the write path alone as the cause, and the data weaken it. `hypothesis` is the most it can be.

A candidate factor, post-hoc and untested when experiment 3 ended (`hypothesis`; experiment 4 does not support it, see "Experiment 4: reads of other volumes (derived, post-hoc)"): the bytes that the other volumes of the same experiment read between a volume's last tiering write bucket and its first read. MB are 10^6 B. For B the other volumes are A1 and A2.

| Volume | First read | Other volumes' reads before it (MB, post-hoc) | First read: capacity pool reads |
|--------|------------|----------------------------------------------:|---------------------------------|
| B (experiment 1, direct), run 1 | 64 KiB 08:40:00, 1 MiB 08:43:00, 5 MiB 08:46:00 | 5.8, 89.7, 509.1 | None, yes (56 operations), yes (332) |
| B, run 2 | 08:57:45, 09:00:45, 09:03:45 | 509.1, 514.3, 598.2 | None, yes (56), yes (323) |
| B, run 3 | 09:15:43, 09:18:43, 09:21:43 | 1,017.6, 1,020.3, 1,064.8 | None, yes (54), yes (298) |
| K1 (experiment 2, direct) | 12:22:38 | 4,069.5 | Yes (1,896) |
| S3p (experiment 2, direct) | 12:22:33 | 4,069.5 | Yes (374) |
| S2, S3, S4 (experiment 2, changed from NONE) | 12:22:15, 12:22:20, 12:22:23 | 0.0 | None |
| DIR (experiment 3, direct) | Cohort 1 16:02:26, cohort 2 16:11:26 | 0.3 (both) | None |
| SW (experiment 3, changed from NONE) | Cohort 1 16:13:36, cohort 2 16:28:36 | 127.1 (both) | None |

- How it is computed: the `DataReadBytes` of the other volumes of the experiment in the one-minute buckets from the end of the volume's last tiering write bucket up to, not including, the minute in which the first read started, with the bucket labels as recorded. The script prints each row with the contribution of each volume.
- The column counts other volumes only. A volume's own earlier reads are not in it: DIR cohort 2 and SW cohort 2 had each read 63.6 MB from their own cohort 1, and B had read its own objects in earlier invocations. The file-system-level `DataReadBytes`, which count every volume on the file system, equal the sum of the experiment's own volumes (the other volumes plus the volume itself) in every row: the difference is 0 B in all rows. For B the file-system-level file starts at 08:36 UTC, four buckets after the end of B's last tiering write bucket (08:32), so those four buckets are compared by the per-volume file only, which has no positive datapoint before 08:38. In these windows no read on a volume outside the experiment shows in the file-system-level metric. `DataReadBytes` does not measure writes or non-data activity, so a write by another volume that overlapped, and activity that is not a data read, were not measured.
- Among the four directly written volumes, the first reads with capacity pool reads (B at 1 MiB and 5 MiB, K1, S3p) had 89.7 MB or more read by the other volumes, and DIR, with 0.3 MB, had none. Among the four switched volumes, none had capacity pool reads, at 0 to 127.1 MB. So the figure does not separate the two paths by itself: SW had none at 127.1 MB, more than the 89.7 MB of B's smallest read with capacity pool reads. It does not account for B's 64 KiB reads either: they had none at 5.8, 509.1, and 1,017.6 MB, while B's 1 MiB reads, at 89.7, 514.3, and 1,020.3 MB, had capacity pool reads.
- This is an observation across 8 volumes and not a controlled comparison. The factor and the interval were chosen after the results; the resolution is one minute; the bucket labels can be later than the reads. Data volume (B 190.8 MB, K1 254.3 MB, S2, S3, S3p, and S4 63.6 MB, DIR and SW 127.2 MB), the number of volumes written in parallel (3 in experiment 1, 5 in experiment 2, 2 in experiment 3; the experiment 1 figure comes from an upload script that is not in the repository, and the write times of experiments 2 and 3 are committed), the object size, and the differences between the experiments are not controlled, and no experiment varied this factor. The mechanism, if any, is not known.

### Experiment 4: question, design, and the interpretation fixed before the first invocation

The question: among the eight volumes of experiments 1 to 3, the directly written volumes whose first read had capacity pool reads had 89.7 MB or more read by other volumes before it, and DIR, with 0.3 MB, had none ("The eight volumes together (derived, post-hoc)"). That table was made after the results, and the candidate it suggests (the bytes that other volumes read between a volume's last tiering write bucket and its first read) was a `hypothesis`. Experiment 4 changes the dose of other reads on directly written volumes and keeps everything else as in DIR. Billing, other object sizes, concurrency above 1, other file systems, and other ONTAP versions are outside it.

Four volumes on one SVM of the file system of experiments 1 to 3:

| Volume | How it reached ALL | Content | Objects measured / on the volume (logical bytes) | Reads by other volumes before the first read (planned) | Reads |
|--------|--------------------|---------|--------------------------------------------------|---------------------------------------------------------|-------|
| Q (quiet control) | Created with ALL, data written directly | Random bytes | 60 / 61 (127,205,376 B) | About 0.5 MB (the warm-ups only) | Cohort 1 (30 objects) 5.5 minutes after the end of the writes (U), cohort 2 (30 other objects) at U + 15.0 minutes |
| P1 | Created with ALL, data written directly | Random bytes | 60 / 61 (127,205,376 B) | About 200 MB (the `a/` part of CHN, read just before, and Q cohort 1) | Cohort 1 at U + 7.5, cohort 2 at U + 17.0 minutes |
| P2 | Created with ALL, data written directly | Random bytes | 60 / 61 (127,205,376 B) | About 800 MB (CHN `a/` and `b/`, and the reads of Q and P1) | Cohort 1 at U + 10.0, cohort 2 at U + 19.0 minutes |
| CHN (churn) | Created with NONE | Random bytes | 135 objects of 5 MiB (707,788,800 B) on a 2048 MiB volume | Not applicable | `a/` (25 objects) at U + 6.5 and `b/` (110 objects) at U + 8.5 minutes, once each; no cohort 2 |

- Three directly written volumes, not two: with a control and one dosed volume, a zero on the dosed volume could not tell too small a dose from no effect of the dose. P1 and P2 give two doses.
- CHN is the source of the reads of another volume: a volume with policy NONE holding 5 MiB objects, so that its reads cause no capacity pool operations and are not reads of the volumes under test.
- Matched between Q, P1, P2 and DIR of experiment 3: file system and SVM, volume size (1024 MiB), UNIX security style, snapshot policy none, the storage efficiency flag as specified, tiering policy ALL at creation, direct writes, content type (random bytes from `os.urandom`, different per volume and object), data volume (127,205,376 B), the sizes and counts of the objects, no reads before tiering (apart from the warm-up), and the read procedure. Each volume holds one 64 KiB `warm/` object, read 4 times in a warm-up invocation, and in each of `cold/c1/` and `cold/c2/` 10 objects each of 64 KiB, 1 MiB, and 5 MiB.
- Not matched: the dose of other reads (by design); the elapsed time of the cohort 1 read (3.9 to 9.5 minutes, DIR 5.4 to 6.5); and, as facts and not planned, 707,788,800 B written to CHN before the direct writes, three volumes written in parallel (two in experiment 3), and no switched volume in the run ("The thirteen volumes together (derived, post-hoc)").
- Each cohort read is one invocation (`cold/c1/` or `cold/c2/`, `max_keys` 30, `iterations` 1: 1 ListObjectsV2 and 30 GetObject requests), objects in key order (ten 1 MiB, ten 5 MiB, ten 64 KiB), concurrency 1, a new boto3 client per invocation. Cohort 2 is auxiliary: it follows cohort 1 of the same volume and is not used for the reading fixed in advance.

Fixed before the first invocation, in a plan file that is not in this repository, so the order cannot be checked from the repository (the plan file was frozen at 18:01:24 UTC; the volume creation at 18:01:25 UTC is in `run-log-times.tsv` and the first invocation at 18:05:14 UTC in `invocations.jsonl`):

- The metric f, the capacity pool read ratio, and the window rule are those of experiments 1 to 3: f below 0.10 reads as "the reads did not reach the capacity pool", f above 0.80 as "nearly all of the data was read from it", and a value in between as partial, reported as it is.
- The reads of other volumes: the `DataReadBytes` of the other volumes of the run, in the one-minute buckets from the end of the volume's last tiering write bucket up to, not including, the start minute of its first read (the rule of experiments 1 to 3), with the file-system-level `DataReadBytes` alongside. Planned doses: about 0.5, 200, and 800 MB.
- The reading of the three main reads, cohort 1 of Q, P1, and P2:

| Q | P1 | P2 | Reading fixed in advance |
|---|----|----|--------------------------|
| Below 0.10 | Above 0.80 | Above 0.80 | Consistent with the candidate: the reads of other volumes change the outcome of a directly written volume, with a boundary between Q's dose (about 0.5 MB) and P1's (about 200 MB). The `hypothesis` would be strengthened; the mechanism is not known |
| Below 0.10 | Below 0.10 | Above 0.80 | The outcome depends on the dose, with a boundary between P1's (about 200 MB) and P2's (about 800 MB) |
| Below 0.10 | Below 0.10 | Below 0.10 | The candidate is not supported up to this dose (about 800 MB): a directly written volume had none even after many reads of other volumes, and the positive first reads of B, K1, and S3p are not accounted for by the dose |
| Above 0.10 | Any | Any | The control is not zero: the zero of DIR in experiment 3 was not reproduced, and this experiment alone cannot evaluate the candidate. The values are reported |
| Any other combination | | | Reported as they are; no mechanism is asserted |

- Cohort 2 is auxiliary and is not used for the reading above.
- The tiering write ratio, `CapacityPoolWriteBytes` divided by the logical size (about 0.998 for random content in the earlier experiments); a different value is explained afterwards.
- The measured values are `verified` (this environment, this day, one volume per condition); a mechanism is a `hypothesis`.
- Stop conditions: the volumes and S3 Access Points not available within 15 minutes, a listing that differs from the manifest, the capacity pool tier of Q, P1, or P2 below 95 % of the logical size before its first read, and a resource other than those of this experiment about to be operated on. None was met.

Post-hoc, decided after the results were seen, and marked wherever the values appear: the per-invocation recount of the reads of other volumes (the bucket rule dropped reads of CHN), the table across all the volumes, the comparison of Q with DIR, and the use of the auxiliary cohort 2 in those comparisons.

### Experiment 4: environment and schedule

| Parameter | Value |
|-----------|-------|
| Measurement date and time | 2026-10-11. The volumes were created at 18:01:25 to 18:01:26 UTC and the S3 Access Points were available at 18:02:51 UTC. The 11 invocations ran from 18:05:14 to 18:23:36 UTC |
| AWS Region | ap-northeast-1 |
| File system | The same file system as experiments 1 to 3: SINGLE_AZ_1 (first generation), throughput capacity 128 MBps, 1024 GiB SSD |
| ONTAP version | 9.19.1P2, read through the ONTAP REST API earlier on 2026-10-11, before the volumes were created. The record does not show a read for experiment 4 |
| Volumes | Four on one SVM, `StorageEfficiencyEnabled` false, UNIX security style, snapshot policy none: all specified at creation and not read back through ONTAP. Q, P1, and P2: 1024 MiB, tiering policy ALL. CHN: 2048 MiB, policy NONE. The Amazon FSx API policy was read once, at 18:08:02 UTC (`tier-polls.log`); the tiering policy was not read through the ONTAP REST API |
| Cloud retrieval policy | Not read for these volumes |
| Tier state | From the volume-level `StorageUsed` metric at one-minute points (`cw-storageused.tsv`) and one poll (`tier-polls.log`): see "Experiment 4: setup checks (derived)". Individual object locations were not checked |
| Writes | `put-object` through the S3 Access Points, one object at a time per volume. CHN (four uploads in parallel) 18:03:00 to 18:03:39 UTC; Q, P1, and P2 (in parallel) 18:03:51 to 18:04:29 UTC (U). No object was deleted afterwards. A listing of each volume at 18:04:31 UTC matched the manifest (keys and sizes); the listings are not committed, `manifest.txt` and `upload-times.tsv` are |
| S3 Access Points | Four, one per volume, internet origin |
| Client | The tool in `benchmark/s3ap-throughput/`, deployed again for this experiment (18:02:41 UTC) from the same stack definition as experiments 2 and 3: Lambda Python 3.12, 256 MB, no VPC config. The deployed commit, the boto3 and urllib3 versions, and the cold or warm start of each invocation were not recorded |
| Test | `GetObject` through the tool, concurrency 1: reads are sequential in a single stream |
| Test objects | Q, P1, P2: one 64 KiB `warm/` object and, in each of two cohorts, 10 objects each of 64 KiB, 1 MiB, and 5 MiB (labelled `64KB`, `1MB`, and `5MB` in the raw files), 127,205,376 B including the `warm/` object. CHN: 25 objects of 5 MiB under `a/` and 110 under `b/` |
| Percentiles | Nearest rank over the samples of a group, as in experiment 2 |
| Benchmark run IDs | `x4-warm-<volume>`, `x4-<volume>-c<cohort>` (volume `q`, `p1`, `p2`; cohort 1, 2), `x4-chn-a`, `x4-chn-b` |
| Totals | 11 invocations (11 ListObjectsV2 and 327 GetObject reads, 1,089,994,752 bytes): 3 warm-up invocations (12 reads), 6 cohort reads (180 reads), and 2 reads of CHN (135 reads) |
| Raw data | `benchmark/s3ap-throughput/results/2026-10-11-tier-other-reads/` |
| Cleanup | The benchmark stack, the four S3 Access Points, and the four volumes were deleted afterwards, the volumes after their names, IDs, file system, and tag had been matched against the recorded list. The file system and its other volumes and S3 Access Points were not changed. After that, the ONTAP volume recovery queue was emptied: it held 14 entries (the deleted volumes of this and the three earlier runs; all names start with `zz_tier`), each purged by name through the ONTAP REST API, and a read of the queue afterwards returned no entry. The statements in the cleanup rows above, that the deleted volumes were not purged or that the queue was not checked, were true when written and are superseded by this. AWS documents that deleted FSx for ONTAP volumes are retained in the recovery queue for at least 12 hours ([`documented`](https://repost.aws/knowledge-center/fsx-ontap-recover-deleted-volume)); the purge was made on request |

Schedule (UTC, 2026-10-11). The times of the volume creation, the writes, the listing check, and the cleanup are from a run log that is not in this repository; they are also in `run-log-times.tsv` and `upload-times.tsv`. The other times are in `invocations.jsonl`, `node-counters.tsv`, `tier-polls.log`, and `cw-storageused.tsv`.

| Step | Time (UTC) |
|------|-----------|
| Plan fixed | 18:01:24 |
| Volumes created | 18:01:25 to 18:01:26 |
| S3 Access Points available | 18:02:51 |
| Writes to CHN | 18:03:00 to 18:03:39 |
| Node counter read | 18:03:49 |
| Writes to Q, P1, P2 (U = 18:04:29) | 18:03:51 to 18:04:29 |
| Listing check against the manifest | 18:04:31 |
| Warm-up invocations (Q, P1, P2) | 18:05:14 to 18:05:18 |
| Tiering write bucket of Q, P1, P2 | 18:05 (all three) |
| Poll: capacity pool tier full on Q, P1, P2, empty on CHN | 18:08:02 |
| Q cohort 1, CHN `a/`, P1 cohort 1, CHN `b/`, P2 cohort 1 | Start 18:09:59, 18:10:59, 18:11:59, 18:12:59, 18:14:29 |
| Q, P1, P2 cohort 2 | Start 18:19:29, 18:21:29, 18:23:29 |
| Node counter read | 18:24:05 |
| Cleanup done | 18:30:37 |

### Experiment 4: reads, tiering writes, and node counters (derived)

Each cohort read is assigned the CloudWatch one-minute buckets from its start minute through the minute after its end, the rule of experiments 1 to 3. One 30-object invocation reads 63,569,920 B. f is the capacity pool read bytes in the window divided by that size. The elapsed time is the range from the end of the last, and the start of the first, one-minute bucket with tiering writes to the start of the read, by the rule of "Elapsed time before the first read (derived)" (minutes in "at least" rounded down, so each stays a bound). The reads by other volumes are per invocation (post-hoc; the next subsection gives the bucket rule as well).

| Read | Volume | Start (UTC) | Minutes since the data entered the capacity pool (at least to at most) | Reads by other volumes before it (MB, per invocation, post-hoc) | Capacity pool read operations | Capacity pool read bytes | f | `DataReadOperations` |
|------|--------|-------------|------------------------------------------------------------------------:|---------------------------------------------------------------:|------------------------------:|-------------------------:|--:|---------------------:|
| Cohort 1 (main) | Q | 18:09:59 | 3.9 to 5.0 | 0.5 | 372 | 60,768,288 | 0.956 | 30 |
| Cohort 1 (main) | P1 | 18:11:59 | 5.9 to 7.0 | 195.2 | 399 | 62,134,656 | 0.977 | 30 |
| Cohort 1 (main) | P2 | 18:14:29 | 8.4 to 9.5 | 835.5 | 419 | 60,751,776 | 0.956 | 30 |
| Cohort 2 (auxiliary) | Q | 18:19:29 | 13.4 to 14.5 | 835.5 | 371 | 62,122,272 | 0.977 | 30 |
| Cohort 2 (auxiliary) | P1 | 18:21:29 | 15.4 to 16.5 | 899.0 | 353 | 60,698,112 | 0.955 | 30 |
| Cohort 2 (auxiliary) | P2 | 18:23:29 | 17.4 to 18.5 | 962.6 | 394 | 62,085,120 | 0.977 | 30 |

- The row of the table fixed before the first invocation is "Q above 0.10": the quiet control was not zero. Q (0.5 MB read by other volumes, 3.9 to 5.0 minutes after the data entered the capacity pool) had capacity pool reads, f 0.956, so the zero of DIR in experiment 3 was not reproduced, and by the reading fixed in advance this experiment alone cannot evaluate the candidate that the bytes read by other volumes determine the outcome. P1 (195.2 MB, f 0.977) and P2 (835.5 MB, f 0.956) also had capacity pool reads.
- Varying the dose from 0.5 MB (Q) through 195.2 MB (P1) to 835.5 MB (P2) did not change the outcome of the three directly written volumes of experiment 4: all had capacity pool reads. Together with the pair DIR (0.3 MB, none, experiment 3) and Q (0.5 MB, positive), whose doses differ by 262,144 B (one warm-up invocation of another volume) and whose outcomes are opposite, this is what the following statement rests on: the dose of other reads is not the determinant of the outcome for directly written volumes (`verified`, as an observation about these four volumes, this environment, this day; no mechanism is claimed). It does not show what did determine the outcome, and it is not a test of the dose on volumes that differ in other respects.
- Auxiliary cohort 2 of all three volumes also had capacity pool reads (f 0.955 to 0.977), after the other volumes had read 835.5 to 962.6 MB. It is outside the reading fixed in advance.
- CHN (policy NONE) reads: `a/` 25 reads, 131,072,000 B, and `b/` 110 reads, 576,716,800 B; `DataReadOperations` in the windows equal the number of reads, and CHN had 0 capacity pool operations in all its rows.
- How a zero is read: a 0 means that `cw-all.tsv` has no `CapacityPoolReadOperations` datapoint with a positive Sum in the windows (CHN only). The file holds only datapoints above 0.
- Buckets with positive `CapacityPoolReadOperations` that lie outside every read window: Q, P1, and P2 each have 30 operations and 122,880 B at 18:05 UTC, equal to their 30 tiering write operations in the same minute (4,096 B per read operation). AWS documents that ONTAP performs a read on the capacity pool right after a write (`documented`, [Volume metrics](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/volume-metrics.html)). Each of these buckets also lies in the window of the warm-up invocation of the same volume, so the file alone cannot separate the two.

Tiering writes. `CapacityPoolWriteOperations` and `CapacityPoolWriteBytes` over all rows of `cw-all.tsv`, per volume, against the logical size of everything on the volume including the `warm/` object.

| Volume | Content | Write operations | Write bytes | Logical bytes | Write bytes / logical bytes | Bytes per operation | Bucket (UTC) |
|--------|---------|-----------------:|------------:|--------------:|----------------------------:|--------------------:|--------------|
| Q | Random | 30 | 126,935,040 | 127,205,376 | 0.9979 | 4,231,168 | 18:05 |
| P1 | Random | 30 | 126,935,040 | 127,205,376 | 0.9979 | 4,231,168 | 18:05 |
| P2 | Random | 30 | 126,935,040 | 127,205,376 | 0.9979 | 4,231,168 | 18:05 |

The ratio 0.9979 is the same as DIR and SW of experiment 3 and within the range of experiments 1 and 2 for random content (0.9974 to 0.9981). CHN had no capacity pool write datapoint.

Node counters. The node 1 `get` and `put` rows of the ONTAP `object_store_client_op` counter table were read through the ONTAP REST API (GET only) at 18:03:49 UTC (before the first PUT to Q, P1, and P2, after the writes to CHN) and at 18:24:05 UTC (after the last read). The counters are cumulative from an unknown start, so only differences are used; the values are in `node-counters.tsv`, and the dumps are not committed because their row IDs contain a file system identifier.

| Row | Increase, 18:03:49 to 18:24:05 | CloudWatch sum over Q, P1, P2 (`cw-all.tsv`) |
|-----|-------------------------------:|----------------------------------------------|
| `get`, operations | +2,398 | `CapacityPoolReadOperations` 2,398 |
| `get`, bytes | +368,928,864 | `CapacityPoolReadBytes` 368,928,864 |
| `put`, operations | +90 | `CapacityPoolWriteOperations` 90 |
| `put`, bytes | +380,805,120 | `CapacityPoolWriteBytes` 380,805,120 (126,935,040 x 3) |

- Of the 2,398 `get` operations, 90 (30 per volume, 4,096 B each) are the reads that follow the writes at tiering, and 2,308 are the operations of the six cohort reads (372 + 399 + 419 + 371 + 353 + 394). The counters confirm the CloudWatch values: the capacity pool reads of the cohort reads are real GETs at node 1 (`verified`, this environment, one interval). CHN's reads added no GET.
- The counters are those of node 1. The interval starts after the volumes were created, so a GET or PUT to the capacity pool by any other volume of the file system in the interval would be in it; the increases equal the sums of the three volumes. The ONTAP version was not read again for experiment 4.

### Experiment 4: reads of other volumes (derived, post-hoc)

For each cohort read of Q, P1, and P2, the bytes that the other volumes of the run read after the end of the volume's last tiering write bucket (18:06) and before the read started, counted two ways (`analyze_other_reads.py`). MB are 10^6 B. Both ways are post-hoc: the doses were planned before the first invocation, and the bucket rule and the per-invocation recount were chosen or added after the results were seen.

| Read | One-minute bucket rule of experiments 1 to 3 (MB) | Per invocation (MB) | Difference (B) | Invocations of other volumes counted by the per-invocation recount |
|------|--------------------------------------------------:|--------------------:|---------------:|-------------------------------------------------------------------|
| Q cohort 1 | 0.5 | 0.5 | 0 | The warm-ups of P1 and P2 |
| P1 cohort 1 | 64.1 | 195.2 | 131,072,000 | + Q cohort 1 and CHN `a/` |
| P2 cohort 1 | 756.8 | 835.5 (835,452,928 B) | 78,643,200 | + P1 cohort 1 and CHN `b/` |
| Q cohort 2 (auxiliary) | 835.5 | 835.5 | 0 | |
| P1 cohort 2 (auxiliary) | 899.0 | 899.0 | 0 | |
| P2 cohort 2 (auxiliary) | 962.6 | 962.6 | 0 | |

- How the two are computed: the bucket rule sums the `DataReadBytes` of the other volumes in the one-minute buckets t with E <= t < m, where E is the end of the last bucket with tiering writes of the volume and m is the start minute of its read, labels as recorded. The per-invocation recount sums the bytes each invocation of another volume read (the GetObject sizes in `raw/`), for the invocations that started after U and ended before the read started. The three warm-up invocations count: they ran at 18:05:14 to 18:05:18, before the end of the last tiering write bucket (18:06:00) by the clock, and CloudWatch labels their operations 18:06.
- Why the bucket rule undercounts here: the operations of an invocation are labelled by CloudWatch in a later minute than the one in which the invocation ran (the invocation of CHN `b/` ended at 18:13:13.7, and 15 of its 110 reads are labelled 18:14; the cohort reads that started at hh:mm:29 are labelled in the following minute). A read of another volume that finished before a later read started can therefore carry a label equal to the later read's start minute m, and the rule t < m leaves that bucket out. Two reads are affected: CHN `a/` (131,072,000 B, labelled 18:11, the start minute of P1 cohort 1) and the last 15 reads of CHN `b/` (78,643,200 B, labelled 18:14, the start minute of P2 cohort 1). The cause of the labelling was not examined. The recount does not depend on the label; it uses client-side times to the second and counts an invocation whole.
- The file-system-level `DataReadBytes` equal the sum of the four volumes in every bucket counted for Q cohort 1 and P1 cohort 1, and for the cohort 2 reads. For P2 cohort 1 the two metrics place 4 reads of CHN (20,971,520 B) in adjacent minutes (18:13 and 18:14); the sum of the differences over the file is 0 B. No read on a volume outside the run shows in the file-system-level metric.
- The doses by the per-invocation recount (0.5, 195.2, and 835.5 MB) are close to the planned about 0.5, 200, and 800 MB; by the bucket rule P1 and P2 fall to 64.1 and 756.8 MB. The outcome of the three volumes is the same under both ways of counting.

### Experiment 4: latency (derived)

p50 in ms, nearest rank over the 10 samples of one size in one invocation; the value equals the tool's `per_size_class` `p50_ms`, which `analysis-latency.txt` checks for all 23 single-invocation values. The warm-up p50 values (4 reads of the 64 KiB object) are 45.9 ms (Q), 45.9 ms (P1), and 38.1 ms (P2).

| Read | Volume | n per size | 64 KiB | 1 MiB | 5 MiB |
|------|--------|-----------:|-------:|------:|------:|
| Cohort 1 (main) | Q | 10 | 47.0 | 127.5 | 260.5 |
| Cohort 1 (main) | P1 | 10 | 42.3 | 111.3 | 262.1 |
| Cohort 1 (main) | P2 | 10 | 38.5 | 118.6 | 243.2 |
| Cohort 2 (auxiliary) | Q | 10 | 43.6 | 191.0 | 253.9 |
| Cohort 2 (auxiliary) | P1 | 10 | 42.3 | 155.0 | 240.4 |
| Cohort 2 (auxiliary) | P2 | 10 | 45.3 | 112.6 | 258.9 |

- n is 10 per size and read, with no significance test and no latency decision rule.
- The 1 MiB and 5 MiB p50 values of the six reads (111.3 to 191.0 ms and 240.4 to 262.1 ms) are close to those of the first reads of K1 and S3p in experiment 2 (106.4 to 113.6 ms and 220.0 to 225.4 ms), whose first reads had capacity pool reads, and 1.8 to 3.2 times those of the reads of DIR and SW in experiment 3 at 1 MiB (59.4 to 61.9 ms) and 2.0 to 2.2 times at 5 MiB (118.6 to 122.1 ms, leaving out the 363.1 ms of DIR cohort 1). This is a description of these values, not a test.
- The reads of CHN (policy NONE, 5 MiB objects, SSD) had p50 120.0 ms (`a/`, 25 reads) and 119.8 ms (`b/`, 110 reads), the level of the 5 MiB reads of the switched volumes of experiment 2 (100.0 to 120.5 ms).
- Slow 5 MiB samples (above 300 ms, a chosen cut-off) occurred in all six cohort reads (1 to 4 of 10), with capacity pool reads in each; the p50 of DIR cohort 1 in experiment 3 (363.1 ms with no capacity pool reads) was not reproduced.

### Experiment 4: setup checks (derived)

Read accounting per volume. CloudWatch `DataReadOperations` and `DataReadBytes` over the whole file equal the GetObject samples and sizes in `raw/` for all four volumes: 64 reads and 127,401,984 B each for Q, P1, and P2 (4 warm-up reads, then 30 + 30), and 135 reads and 707,788,800 B for CHN.

Tier state. The source is the volume-level `StorageUsed` metric at one-minute points between 18:03 and 18:27 UTC. The capacity pool tier of Q, P1, and P2 held the full logical size (127,205,376 B) from 18:05 and at every later point to 18:27 (one earlier point, 18:04, held 262,144 B); CHN held 0 B in the capacity pool tier at every point. The poll of 18:08:02 UTC agrees: policy ALL on Q, P1, and P2 with the full size, policy NONE on CHN with 0 B.

| Volume | First point with the full logical size in the capacity pool tier (UTC) | SSD one point before | SSD at that point | SSD at 18:27 | SSD change, that point to 18:27 |
|--------|------------------------------------------------------------------------|---------------------:|------------------:|-------------:|-------------------------------:|
| Q | 18:05 | 34,959,360 | 15,933,440 | 16,744,448 | +811,008 (0.6 % of the logical size) |
| P1 | 18:05 | 31,473,664 | 15,089,664 | 16,756,736 | +1,667,072 (1.3 % of the logical size) |
| P2 | 18:05 | 34,967,552 | 15,941,632 | 16,752,640 | +811,008 (0.6 % of the logical size) |

The rises are 0.6 % to 1.3 % of the logical size, where moving all of the data back to SSD would add 100 %. The cause of the rises was not examined. This is a volume-level metric; the location of individual objects was not checked.

### Experiment 4: deviations and limits

Deviations from the plan:

- The design has three directly written volumes and a churn volume, so that a zero on one dosed volume could be told from too small a dose. It was fixed in the plan file before the first invocation.
- Cohort 2 reads were added to each volume as auxiliary reads.
- The read times are U plus planned offsets, which put four starts at hh:mm:59 and four at hh:mm:29; the bucket labels of their operations are described under "Experiment 4: reads of other volumes (derived, post-hoc)".
- The recovery queue was emptied after the cleanup and not during the experiment, as planned.

Limits:

- One file system, one Region, and 2026-10-11 only (18:01 to 18:30 UTC). Three object sizes. Concurrency 1 with sequential reads, from a 256 MB Lambda outside a VPC to internet-origin S3 Access Points.
- One volume per condition (Q, P1, P2), 60 measured objects per volume (30 per cohort), n of 10 per size and read. No significance test. The three volumes differ in the dose of other reads and in the elapsed time of their reads (by design), so the run does not vary the dose alone either.
- The result does not show what determines the outcome of a directly written volume. It shows that the dose of other reads, as counted here, did not.
- The doses are one-minute-bucket and per-invocation counts of `DataReadBytes`; writes of other volumes and activity that is not a data read were not measured. The elapsed times are ranges from one-minute buckets, with the bucket labels as recorded.
- DIR of experiment 3 is the comparison volume of a different day's run; the two experiments differ in more than the dose ("The thirteen volumes together (derived, post-hoc)").
- Per-size operation counts are not available. The storage efficiency flag was specified and not read back. The ONTAP version was not read again, the node counters are those of node 1, and the deployed commit of the tool was not recorded. No request charge or cost figure was estimated.
- The interpretation text was written before the first invocation in a plan file that is not in this repository.

### Experiment 5: question, design, and the interpretation fixed before the first invocation

The question: in experiment 3, DIR (created with ALL, written directly) read zero on its first read, the only directly written volume in experiments 1 to 4 that did; experiment 4 did not reproduce the zero, but experiment 4 differed from experiment 3 in more than one way (an earlier 707,788,800 B write to a NONE volume, three volumes written in parallel instead of two, no switched volume tiering out at the same time). Experiment 5 repeats experiment 3's design exactly, to see whether DIR's zero reproduces. Billing, other object sizes, concurrency above 1, other file systems, and other ONTAP versions are outside it.

Two volumes on one SVM of the file system of experiments 1 to 4, the same design as experiment 3:

| Volume | How it reached ALL | Content | Objects measured / on the volume (logical bytes) | Reads |
|--------|--------------------|---------|--------------------------------------------------|-------|
| DIR | Created with ALL, data written directly | Random bytes | 60 / 61 (127,205,376 B) | Cohort 1 (30 objects) at U + 7.0 minutes, cohort 2 (30 other objects) at U + 16.0 minutes |
| SW | Created with NONE, changed to ALL after the writes | Random bytes | 60 / 61 (127,205,376 B) | Cohort 1 at T + 18.0, cohort 2 at T + 33.0 minutes (U = end of the writes, T = switch request) |

- Replication of experiment 3: the design (two volumes, one directly written and one switched, no large write before them, the warm-up and read schedule) is that of experiment 3. Only the volume names and the random byte sequences differ.
- Differences that remain, as in experiment 3 and unavoidable: the date and time, the byte sequences, and the wait between volume creation and upload. Experiment 3 had a wait-loop error that left about 7 minutes between creation and upload; the error was fixed for experiment 5, so creation to upload was about 1.7 minutes, shorter than experiment 3.
- Matched to experiment 3's DIR and SW: file system and SVM, volume size (1024 MiB), UNIX security style, snapshot policy none, the storage efficiency flag as specified, content type (random bytes from `os.urandom`, different per volume and object), data volume (127,205,376 B), the sizes and counts of the objects, no reads before tiering (apart from the warm-up), and the read procedure. Each volume holds one 64 KiB `warm/` object, read 4 times in a warm-up invocation, and in each of `cold/c1/` and `cold/c2/` 10 objects each of 64 KiB, 1 MiB, and 5 MiB.
- Each cohort read is one invocation (`cold/c1/` or `cold/c2/`, `max_keys` 30, `iterations` 1: 1 ListObjectsV2 and 30 GetObject requests), objects in key order (ten 1 MiB, ten 5 MiB, ten 64 KiB), concurrency 1, a new boto3 client per invocation. Cohort 2 is auxiliary: it follows cohort 1 of the same volume and is not used for the reading fixed in advance.

Fixed before the first invocation, in a plan file that is not in this repository, so the order cannot be checked from the repository (the plan file was frozen at 18:42:26 UTC; the volume creation at 18:42:26 to 18:42:30 UTC is in `run-log-times.tsv` and the first cohort invocation at 18:51:47 UTC in `invocations.jsonl`):

- The metric f, the capacity pool read ratio, and the window rule are those of experiments 1 to 4: f below 0.10 reads as "the reads did not reach the capacity pool", f above 0.80 as "nearly all of the data was read from it", and a value in between as partial, reported as it is.
- The reading of the two main reads, cohort 1 of DIR and SW:

| DIR cohort 1 | SW cohort 1 | Reading fixed in advance |
|--------------|-------------|--------------------------|
| Below 0.10 | Below 0.10 | Experiment 3 reproduced: DIR's zero holds under experiment 3's conditions (two volumes, no large preceding write, a switched volume tiering out at the same time). Which condition matters, if any, is not isolated; the mechanism is not asserted |
| Above 0.80 | Below 0.10 | Experiment 3's DIR zero was not reproduced. Among the directly written volumes 7 of 8 then had a positive first read; the earlier zero stays a single observation of experiment 3 |
| Below 0.10 | Above 0.80 | The switched volume reached the capacity pool. The switched path is not uniformly zero. The values are reported |
| Above 0.80 | Above 0.80 | Both reached it, unlike experiment 3. The values are reported |
| Any other combination | | Reported as they are; no mechanism is asserted |

- Cohort 2 is auxiliary and is not used for the reading above.
- The tiering write ratio, `CapacityPoolWriteBytes` divided by the logical size (about 0.998 for random content in the earlier experiments); a different value is explained afterwards.
- The measured values are `verified` (this environment, this day, one volume per condition); a mechanism is a `hypothesis`.
- Stop conditions: the volumes and S3 Access Points not available within 15 minutes, a listing that differs from the manifest, the capacity pool tier of DIR or SW below 95 % of the logical size before its first read, and a resource other than those of this experiment about to be operated on. None was met.

Post-hoc, decided after the results were seen, and marked wherever the values appear: the table of the thirteen volumes and the use of the auxiliary cohort 2 in any comparison. SW cohort 2 is an auxiliary cohort that was additionally run late and by hand (see "Experiment 5: deviations and limits").

### Experiment 5: environment and schedule

| Parameter | Value |
|-----------|-------|
| Measurement date and time | 2026-10-11. The volumes were created at 18:42:26 to 18:42:30 UTC and the S3 Access Points were available at 18:44:07 UTC. The 6 invocations ran from 18:46:09 to 19:25:25 UTC |
| AWS Region | ap-northeast-1 |
| File system | The same file system as experiments 1 to 4: SINGLE_AZ_1 (first generation), throughput capacity 128 MBps, 1024 GiB SSD |
| ONTAP version | 9.19.1P2, read through the ONTAP REST API earlier on 2026-10-11. The record does not show a read for experiment 5 |
| Volumes | Two on one SVM, `StorageEfficiencyEnabled` false, UNIX security style, snapshot policy none: all specified at creation and not read back through ONTAP. DIR: 1024 MiB, tiering policy ALL. SW: 1024 MiB, policy NONE at creation, changed to ALL after the writes. The Amazon FSx API policy was read in the polls of `tier-polls.log`; the tiering policy was not read through the ONTAP REST API |
| Cloud retrieval policy | Not read for these volumes |
| Tier state | From the volume-level `StorageUsed` metric at one-minute points (`cw-storageused.tsv`) and the polls (`tier-polls.log`): see "Experiment 5: setup checks (derived)". Individual object locations were not checked |
| Writes | `put-object` through the S3 Access Points, one object at a time per volume. DIR and SW (in parallel) 18:44:14 to 18:44:48 UTC (U). The switch request for SW was at 18:44:49.6 UTC. No object was deleted afterwards. A listing of each volume at 18:44:49 UTC matched the manifest (keys and sizes); the listings are not committed, `manifest.txt` and `upload-times.tsv` are |
| S3 Access Points | Two, one per volume, internet origin |
| Client | The tool in `benchmark/s3ap-throughput/`, deployed again for this experiment (18:43:44 UTC) from the same stack definition as experiments 2 to 4: Lambda Python 3.12, 256 MB, no VPC config. The deployed commit, the boto3 and urllib3 versions, and the cold or warm start of each invocation were not recorded |
| Test | `GetObject` through the tool, concurrency 1: reads are sequential in a single stream |
| Test objects | DIR, SW: one 64 KiB `warm/` object and, in each of two cohorts, 10 objects each of 64 KiB, 1 MiB, and 5 MiB (labelled `64KB`, `1MB`, and `5MB` in the raw files), 127,205,376 B including the `warm/` object |
| Percentiles | Nearest rank over the samples of a group, as in experiments 2 to 4 |
| Benchmark run IDs | `x5-warm-<volume>`, `x5-<volume>-c<cohort>` (volume `dir`, `sw`; cohort 1, 2) |
| Totals | 6 invocations (6 ListObjectsV2 and 128 GetObject reads, 254,803,968 bytes): 2 warm-up invocations (8 reads) and 4 cohort reads (120 reads) |
| Raw data | `benchmark/s3ap-throughput/results/2026-10-11-tier-replication/` |
| Cleanup | The benchmark stack, the two S3 Access Points, and the two volumes were deleted afterwards, the volumes after their names, IDs, file system, and tag had been matched against the recorded list. The file system and its other volumes and S3 Access Points were not changed. After that, the two deleted volumes of this run were purged from the ONTAP volume recovery queue by name through the ONTAP REST API, and a read of the queue afterwards returned no entry. AWS documents that deleted FSx for ONTAP volumes are retained in the recovery queue for at least 12 hours ([`documented`](https://repost.aws/knowledge-center/fsx-ontap-recover-deleted-volume)); the purge was made on request |

Schedule (UTC, 2026-10-11). The times of the volume creation, the writes, the listing check, the switch request, the warm-up, and the cleanup are from a run log that is not in this repository; they are also in `run-log-times.tsv` and `upload-times.tsv`. The other times are in `invocations.jsonl`, `node-counters.tsv`, `tier-polls.log`, and `cw-storageused.tsv`.

| Step | Time (UTC) |
|------|-----------|
| Plan fixed | 18:42:26 |
| Volumes created | 18:42:26 to 18:42:30 |
| Benchmark stack deployed | 18:43:44 |
| S3 Access Points available | 18:44:07 |
| Writes to DIR and SW (U = 18:44:48) | 18:44:14 to 18:44:48 |
| Listing check against the manifest | 18:44:49 |
| Switch request for SW | 18:44:49.6 |
| Warm-up invocations (DIR, SW) | 18:46:09.7 |
| Tiering write bucket | DIR 18:45, SW 18:48 |
| DIR cohort 1 | Start 18:51:47 |
| DIR cohort 2 (auxiliary) | Start 19:00:47 |
| SW cohort 1 | Start 19:02:49 |
| SW cohort 2 (auxiliary, run late and by hand) | Start 19:25:20 |
| Node counter reads | 18:24:05 and 19:27:31 |
| Cleanup done | 19:30:39 |

### Experiment 5: reads, tiering writes, and node counters (derived)

Each cohort read is assigned the CloudWatch one-minute buckets from its start minute through the minute after its end, the rule of experiments 1 to 4. One 30-object invocation reads 63,569,920 B. f is the capacity pool read bytes in the window divided by that size. The elapsed time is the range from the end of the last, and the start of the first, one-minute bucket with tiering writes to the start of the read, by the rule of "Elapsed time before the first read (derived)" (minutes in "at least" rounded down, so each stays a bound).

| Read | Volume | Start (UTC) | Minutes since the data entered the capacity pool (at least to at most) | Capacity pool read operations | Capacity pool read bytes | f | `DataReadOperations` |
|------|--------|-------------|------------------------------------------------------------------------:|------------------------------:|-------------------------:|--:|---------------------:|
| Cohort 1 (main) | DIR | 18:51:47 | 5.7 to 6.8 | 0 | 0 | 0.000 | 30 |
| Cohort 2 (auxiliary) | DIR | 19:00:47 | 14.7 to 15.8 | 0 | 0 | 0.000 | 30 |
| Cohort 1 (main) | SW | 19:02:49 | 13.8 to 14.9 | 0 | 0 | 0.000 | 30 |
| Cohort 2 (auxiliary) | SW | 19:25:20 | 36.3 to 37.4 | 0 | 0 | 0.000 | 30 |

- The row of the table fixed before the first invocation is "DIR cohort 1 below 0.10 and SW cohort 1 below 0.10": experiment 3 reproduced. DIR (created with ALL, written directly) read zero on its first read at 5.7 to 6.8 minutes, as in experiment 3 (5.4 to 6.5 minutes). All four reads were f 0.000.
- The elapsed-time bounds in the table use the tiering-write-bucket rule of the other result directories: "at least" from the end of the last write bucket (DIR 18:46, SW 18:49) and "at most" from the start of the first (DIR 18:45, SW 18:48). The run log also records, as references not used as bounds, DIR cohort 1 at about 7.5 minutes from the first PUT and SW cohort 1 at 18.0 minutes from the switch request (`analyze_capacity_pool.py`, block 7). The central result is stated below as 5.8 to 7.5 minutes for DIR cohort 1 (the write-bucket-end lower bound and the first-PUT reference); the table's 5.7 to 6.8 is the stricter bucket-start upper bound.
- How a zero is read: a 0 means that `cw-all.tsv` has no `CapacityPoolReadOperations` datapoint with a positive Sum in the windows. The file holds only datapoints above 0. The control is `DataReadOperations` in the same window, 30 per read.
- Buckets with positive `CapacityPoolReadOperations` that lie outside every cohort read window: DIR has 30 operations and 122,880 B at 18:46 UTC (one minute after its 18:45 tiering write) and SW 30 operations and 122,880 B at 18:48 UTC (the same minute as its tiering write), each 4,096 B per operation, equal to the 30 tiering write operations of the volume. AWS documents that ONTAP performs a read on the capacity pool right after a write (`documented`, [Volume metrics](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/volume-metrics.html)). The DIR bucket also lies in the window of DIR's warm-up invocation, so the file alone cannot separate the two there.

Tiering writes. `CapacityPoolWriteOperations` and `CapacityPoolWriteBytes` over all rows of `cw-all.tsv`, per volume, against the logical size of everything on the volume including the `warm/` object.

| Volume | Content | Write operations | Write bytes | Logical bytes | Write bytes / logical bytes | Bytes per operation | Bucket (UTC) |
|--------|---------|-----------------:|------------:|--------------:|----------------------------:|--------------------:|--------------|
| DIR | Random | 30 | 126,935,040 | 127,205,376 | 0.9979 | 4,231,168 | 18:45 |
| SW | Random | 30 | 126,935,040 | 127,205,376 | 0.9979 | 4,231,168 | 18:48 |

The ratio 0.9979 is the same as DIR and SW of experiment 3 and within the range of experiments 1 and 2 for random content (0.9974 to 0.9981).

Node counters. The node 1 `get` and `put` rows of the ONTAP `object_store_client_op` counter table were read through the ONTAP REST API (GET only) at 18:24:05 UTC and at 19:27:31 UTC (after the last read). The counters are cumulative from an unknown start, so only differences are used; the values are in `node-counters.tsv`, and the dumps are not committed because their row IDs contain a file system identifier.

| Row | Increase, 18:24:05 to 19:27:31 | Reading |
|-----|-------------------------------:|---------|
| `get`, operations | +60 | All 60 are the write-following reads (30 per volume, 4,096 B each), equal to the `CapacityPoolReadOperations` sum in `cw-all.tsv` |
| `get`, bytes | +245,760 | 60 x 4,096 B |
| `put`, operations | +60 | The two volumes' 30 tiering write operations each, equal to the `CapacityPoolWriteOperations` sum |
| `put`, bytes | +253,870,080 | The two volumes' `CapacityPoolWriteBytes` (126,935,040 x 2) |

- The `get` increase (60 operations, 245,760 B) equals the capacity pool read operations of the two write-following reads and no more, so no data GET occurred during the four cohort reads (`verified`, this environment, one interval). The node counters confirm the CloudWatch zero.
- The counters are those of node 1. The interval holds this run's writes, tiering, and reads, so a GET or PUT to the capacity pool by any other volume of the file system in the interval would be in it. The ONTAP version was not read again for experiment 5.

### Experiment 5: latency (derived)

p50 in ms, nearest rank over the 10 samples of one size in one invocation; the value equals the tool's `per_size_class` `p50_ms`, which `analysis-latency.txt` checks for all 14 single-invocation values. The warm-up p50 values (4 reads of the 64 KiB object) are 51.0 ms (DIR) and 50.3 ms (SW).

| Read | Volume | n per size | 64 KiB | 1 MiB | 5 MiB |
|------|--------|-----------:|-------:|------:|------:|
| Cohort 1 (main) | DIR | 10 | 45.4 | 60.0 | 373.6 |
| Cohort 2 (auxiliary) | DIR | 10 | 44.9 | 65.3 | 119.5 |
| Cohort 1 (main) | SW | 10 | 47.8 | 59.5 | 120.2 |
| Cohort 2 (auxiliary) | SW | 10 | 42.8 | 65.5 | 118.4 |

- n is 10 per size and read, with no significance test and no latency decision rule.
- DIR cohort 1 at 5 MiB has p50 373.6 ms, about three times the other three 5 MiB reads (118.4 to 120.2 ms), with 0 capacity pool read operations. Its 10 samples run 346.3 to 564.4 ms. This is an unexplained single observation (`open`), consistent with experiment 3's DIR cohort 1 (363.1 ms, no capacity pool reads) and with the K1 re-reads of experiment 2 (364.5 and 350.8 ms). The cause was not identified.
- The 1 MiB and 5 MiB p50 of the other reads (59.5 to 65.5 ms and 118.4 to 120.2 ms) are at the level of the DIR and SW reads of experiment 3 (59.4 to 61.9 ms and 118.6 to 122.1 ms, leaving out the 363.1 ms of DIR cohort 1). This is a description of these values, not a test.

### Experiment 5: setup checks (derived)

Read accounting per volume. CloudWatch `DataReadOperations` and `DataReadBytes` over the whole file equal the GetObject samples and sizes in `raw/` for both volumes: 64 reads and 127,401,984 B each (4 warm-up reads, then 30 + 30).

Tier state. The source is the volume-level `StorageUsed` metric at one-minute points. DIR's capacity pool tier held the full logical size (127,205,376 B) from 18:45 and at every later point; SW's reached it at 18:48, after the switch to ALL (one earlier point, 18:47, held 3,563,520 B). The polls of `tier-polls.log` agree: DIR policy ALL with the full size from 18:45; SW policy NONE until 18:46, then ALL, with the capacity pool tier full from 18:48. The two main reads started after the capacity pool tier was full (DIR 18:51:47, SW 19:02:49).

| Volume | First point with the full logical size in the capacity pool tier (UTC) | SSD one point before | SSD at that point |
|--------|------------------------------------------------------------------------|---------------------:|------------------:|
| DIR | 18:45 | 12,947,456 | 14,913,536 |
| SW | 18:48 | 138,698,752 | 15,204,352 |

This is a volume-level metric; the location of individual objects was not checked.

### Experiment 5: deviations and limits

Deviations from the plan:

- The first scheduler start fired before the uploads finished and failed; a partial log was read, no resource was created, and the run restarted at about 18:46:0x UTC with a complete log. U and the switch request are unchanged. The warm-up ran about 80 seconds after the switch request (18:46:09.7) instead of the planned 35 seconds; experiment 3's warm-up was 35 seconds after.
- The scheduler process was lost after SW cohort 1 (19:02:49) and before SW cohort 2 (planned 19:17:49) because the terminal closed. SW cohort 2 (auxiliary, not used for the reading) was run by hand at 19:25:20; its elapsed time is the measured value (40.5 minutes from the switch request). SW cohort 2 is therefore outside the reading fixed in advance and was additionally run late and by hand.
- The wait after the volumes were created was shorter than experiment 3's (about 1.7 minutes against about 7), because an experiment 3 wait-loop error was fixed.
- The recovery queue was emptied after the cleanup and not during the experiment, as planned.

Limits:

- One file system, one Region, and 2026-10-11 only (18:42 to 19:31 UTC). Three object sizes. Concurrency 1 with sequential reads, from a 256 MB Lambda outside a VPC to internet-origin S3 Access Points.
- One volume per condition (DIR, SW), 60 measured objects per volume (30 per cohort), n of 10 per size and read. No significance test.
- Experiment 5 reproduces experiment 3's DIR zero under experiment 3's conditions, but it does not isolate which of those conditions (two volumes written in parallel, no large preceding write, a switched volume tiering out at the same time) matters, and it does not show what determines the outcome of a directly written volume.
- The elapsed times are ranges from one-minute buckets, with the bucket labels as recorded. The run-log references (from the first PUT, from the switch request) are not bounds.
- Per-size operation counts are not available. The storage efficiency flag was specified and not read back. The ONTAP version was not read again, the node counters are those of node 1, and the deployed commit of the tool was not recorded. No request charge or cost figure was estimated.
- The interpretation text was written before the first invocation in a plan file that is not in this repository.

### The thirteen volumes together (derived, post-hoc)

The table lists the first reads of the thirteen volumes of experiments 1 to 5 from the committed files (`analyze_thirteen_volumes.py` in the experiment 5 directory, which imports `analyze_eleven_volumes.py` and, through it, `analyze_cross_experiment.py`). It was made after the results of experiment 5 were seen, so it is post-hoc. The counts below come from block 2 of that script; this subsection is the one place in this section that states them.

| Volume | Experiment | How it reached ALL | First read: capacity pool reads | Minutes since the data entered the capacity pool (at least to at most) | Reads by other volumes before it (MB, post-hoc) |
|--------|-----------:|--------------------|---------------------------------|-----------------------------------------------------------------------:|------------------------------------------------:|
| B | 1 | Direct | At 1 MiB and 5 MiB in all three runs (54 to 332 operations); none at 64 KiB in all three runs | At least 8.0 to at least 49.7; no upper end | 5.8 to 1,064.8 (bucket rule) |
| K1 | 2 | Direct | Yes (1,896 operations) | 13.6 to 16.0 | 4,069.5 (bucket rule) |
| S3p | 2 | Direct | Yes (374 operations; f 0.014) | 13.5 to 15.6 | 4,069.5 (bucket rule) |
| DIR | 3 | Direct | None (cohorts 1 and 2) | 5.4 to 6.5 (cohort 1), 14.4 to 15.5 (cohort 2) | 0.3 (both) |
| DIR (exp 5) | 5 | Direct | None (cohorts 1 and 2) | 5.7 to 6.8 (cohort 1), 14.7 to 15.8 (cohort 2) | 0.3 (both) |
| Q | 4 | Direct | Yes (cohort 1, 372 operations; cohort 2, 371) | 3.9 to 5.0 (cohort 1), 13.4 to 14.5 (cohort 2) | 0.5 (cohort 1), 835.5 (cohort 2) |
| P1 | 4 | Direct | Yes (cohort 1, 399; cohort 2, 353) | 5.9 to 7.0 (cohort 1), 15.4 to 16.5 (cohort 2) | 195.2 (cohort 1), 899.0 (cohort 2) |
| P2 | 4 | Direct | Yes (cohort 1, 419; cohort 2, 394) | 8.4 to 9.5 (cohort 1), 17.4 to 18.5 (cohort 2) | 835.5 (cohort 1), 962.6 (cohort 2) |
| S2 | 2 | Changed from NONE | None | 6.2 to 7.3 | 0.0 (bucket rule) |
| S3 | 2 | Changed from NONE | None | 6.3 to 7.4 | 0.0 (bucket rule) |
| S4 | 2 | Changed from NONE | None | 6.3 to 7.4 | 0.0 (bucket rule) |
| SW | 3 | Changed from NONE | None (cohorts 1 and 2) | 15.6 to 16.7 (cohort 1), 30.6 to 31.7 (cohort 2) | 127.1 (both) |
| SW (exp 5) | 5 | Changed from NONE | None (cohorts 1 and 2) | 13.8 to 14.9 (cohort 1), 36.3 to 37.4 (cohort 2) | 127.1 (both) |

For experiment 4 the reads by other volumes are the per-invocation figures; by the bucket rule of experiments 1 to 3 they are 0.5, 64.1, 756.8 (cohort 1) and 835.5, 899.0, 962.6 (cohort 2) MB. The experiment 5 elapsed bounds use the tiering-write-bucket rule; the run-log references (DIR cohort 1 at about 7.5 minutes from the first PUT, SW cohort 1 at 18.0 minutes from the switch request) are not bounds.

- Counts (`analyze_thirteen_volumes.py`, block 2). Written directly: 8 volumes, 6 with capacity pool reads at their first read (B, K1, S3p, Q, P1, P2) and 2 with none (experiment 3 DIR, experiment 5 DIR). Changed from NONE to ALL: 5 volumes (S2, S3, S4, experiment 3 SW, experiment 5 SW), none with capacity pool reads. 13 volumes in total.
- Observed (`verified`, this environment, this day): all volumes with capacity pool reads at their first read were written directly. Two directly written volumes (DIR in experiments 3 and 5) had none, so writing directly is not sufficient for capacity pool reads. Whether it is necessary is not shown: the switched volumes had none, but they differ from the directly written volumes in more than the write path (the design section and the limits above list what). S3p counts as positive by operation count and g (post-hoc), not by the f rule fixed before its run (its f, 0.014, is below 0.10); the conclusions hold with or without it.
- The dose of other reads: among the directly written volumes, Q had capacity pool reads at 0.5 MB and DIR had none at 0.3 MB in both experiments 3 and 5; P1 (195.2 MB) and P2 (835.5 MB) had them. The dose of other reads is not the determinant of the outcome for directly written volumes (`verified`, as an observation about these volumes; no mechanism). The candidate of the eight-volume subsection is not supported by experiment 4.
- DIR's zero reproduces. Experiment 5 repeated experiment 3's design (two volumes, no large preceding write, a switched volume tiering out at the same time) and DIR read zero again on its first read at 5.7 to 6.8 minutes, as in experiment 3 (5.4 to 6.5 minutes). The DIR zero is not a one-off: in experiment 3's design it was zero both times. Experiment 4, which differed from experiment 3's design in more than one way, had a positive first read on its directly written volumes. Which of experiment 3's three conditions produces the zero is not isolated.
- Elapsed time and the dose of other reads do not separate the directly written volumes that read zero from those that did not. The doses of the DIR and Q cohort 1 reads differ by 262,144 B with opposite outcomes. Among the directly written volumes with both bounds, no one-sided elapsed-time threshold fits: a read that read zero sits both below and above reads that reached the capacity pool, with the bounds as recorded and with every "at most" raised by one minute (`analyze_thirteen_volumes.py`, block 4; post-hoc: the pairs use the auxiliary cohorts; the ranges are bounds, not points).
- Which of experiment 3's three conditions produces the DIR zero is not isolated (`open`). The conditions are: two volumes uploaded in parallel, no large write before them, and a switched volume (SW) tiering out at the same time as DIR. Experiment 4 lacked all three and had a positive first read on its directly written volumes; experiments 3 and 5 held all three and read zero. The experiments vary the conditions together, so the files do not tell them apart. Chance is also not excluded: each outcome is one observation, now two for DIR.
- The write path as the cause: the record does not support the write path alone as the cause, and the data weaken it. `hypothesis` is the most it can be.
- This is an observation across the volumes of the table and not a controlled comparison. The factors and the intervals were chosen after the results; the resolution is one minute; the bucket labels can be later than the reads. These are results for this environment and are not a general property of the service.

### What the tiering path numbers support and what they do not

The numbers support, for this environment and this day. For experiment 2, five volumes:

- On the three volumes changed from NONE to ALL, the first read after tiering and the re-reads at about 30 and 60 minutes (post-hoc) caused 0 capacity pool read operations. This held whether the objects had been read 32 times before the switch (S2, S3) or not at all (S4), and for random content (S2, S4) and same-byte content (S3).
- On the two volumes created with ALL, the first read caused capacity pool reads (K1 f 0.971; S3p f 0.014, g 1.07 (post-hoc)). K1 re-reads fell to 9 operations at about 3 minutes and to 0 at about 8.4, 30, and 60 minutes.
- Reads before the switch made no difference to the zero (S2 against S4).
- Content changed the bytes written at tiering (0.0135 against 0.9974 to 0.9981). For random content the ratio was about the same at 120 objects (K1, 0.9981) and at 30 objects (S2 and S4, 0.9974); same-byte content was measured at 30 objects only (S3 and S3p). On the direct path, f was 0.014 on S3p and 0.971 on K1, which differ in content and also in data volume (30 and 120 objects). g (post-hoc) was close to 1 on both (1.07 and 0.97).
- Among the first six volumes (experiments 1 and 2), a split was observed between the directly written volumes (B of the tier comparison, K1, and S3p) and the volumes changed from NONE to ALL (S2, S3, and S4): the first read caused capacity pool reads on the first three and none on the last three, and the re-reads of S2, S3, and S4 at about 30 and 60 minutes (post-hoc) caused none. S3p is placed with the directly written volumes by its 374 operations and by g (post-hoc); by the f rule fixed before the first invocation (below 0.10), it is in the group whose reads did not reach the capacity pool.
- Among the first six volumes, of the five setup factors in the table "Factors by volume", only how the volume reached ALL separated the two groups completely; each other factor has a value that occurs in both groups. This describes those six volumes. It is a division found after the results by lining up the factors, a rough guide and not a test, and it held within the factors examined. The sixth factor, the elapsed time before the first read, also separated them completely, taking the CloudWatch labels as recorded. Experiment 3 overturned both statements (next bullets).

For experiment 3 and the eight volumes of experiments 1 to 3, in this environment on this day:

- On DIR (created with ALL, written directly) and SW (created with NONE, changed to ALL), none of the four reads (cohorts 1 and 2) caused capacity pool read operations, at 5.4 to 31.7 minutes after the data entered the capacity pool. The node 1 counters confirm it: 60 operations (the write-time reads) and none during the reads.
- Of the eight volumes, the three with a positive first read (B, K1, S3p) were written directly, and so was one that had none (DIR). The write path is therefore not sufficient in this record. Whether it is necessary is not shown: 4 volumes were written directly and 4 were switched.
- The range of DIR cohort 2 (14.4 to 15.5 minutes, none) lies inside those of K1 (13.6 to 16.0) and S3p (13.5 to 15.6), which had capacity pool reads (a post-hoc comparison). Overlapping ranges do not exclude other time-dependent effects. No one-sided elapsed-time threshold fits the bounds, so a one-sided threshold is not a sufficient single explanation here.
- DIR against SW is the closest pair in the record to a comparison of the write path alone (same content type, data volume, storage efficiency flag, object sizes, and no reads before tiering): both had no capacity pool reads at any read. It is two volumes, and the pair differs in the elapsed time of its reads and in the other volume's reads.
- A candidate factor, the bytes that the other volumes of the same experiment read before a volume's first read, was post-hoc and untested when experiment 3 ended (`hypothesis`); it was an observation across 8 volumes, not a controlled comparison. Experiment 4 does not support it for directly written volumes (below).

For experiment 4 and experiment 5, and the thirteen volumes of experiments 1 to 5, in this environment on this day:

- On Q, P1, and P2 (experiment 4, created with ALL, written directly), the first read caused capacity pool read operations after 0.5, 195.2, and 835.5 MB of reads by other volumes (per invocation, post-hoc): f 0.956, 0.977, and 0.956. The node 1 counters confirm the operations (2,398 `get` operations, 90 of them the reads that follow the writes).
- By the reading fixed before experiment 4's first invocation, Q above 0.10 means that that run alone cannot evaluate the candidate. As an observation, the dose of other reads varied from 0.5 to 835.5 MB without changing the outcome of the directly written volumes of experiment 4, and DIR (0.3 MB, none) and Q (0.5 MB, positive) had opposite outcomes at almost the same dose: the dose of other reads is not the determinant of the outcome for directly written volumes (no mechanism).
- Experiment 5 repeated experiment 3's design (two volumes, no large preceding write, a switched volume tiering out at the same time) and DIR read zero again on its first read at 5.7 to 6.8 minutes (table 5.8 to 7.5 from the write-bucket-end lower bound and the first-PUT reference), with 0 capacity pool read operations confirmed by the node 1 `get` counter (60 operations, all the write-following reads). SW, the switched volume, was also zero. DIR's zero is not a one-off: in experiment 3's design it was zero both times (`verified`, this environment, this day).
- Every volume with a positive first read was written directly, and two directly written volumes (DIR in experiments 3 and 5) had none: writing directly is not sufficient, and whether it is necessary is not shown (counts in "The thirteen volumes together (derived, post-hoc)").
- Which of experiment 3's three conditions produces the DIR zero is not isolated. Experiment 5 holds all three and reads zero; experiment 4 lacked all three and had a positive first read on its directly written volumes. The files vary the conditions together (`open`).

The numbers do not support:

- That a volume changed to ALL never reads from the capacity pool: this is five volumes (S2, S3, S4, and the SW of experiments 3 and 5), one file system, one ONTAP version, up to 60 minutes (S2, S3, S4) and up to 37.4 minutes (SW), three sizes, and concurrency 1.
- That the write path alone is the cause of whether the first read reaches the capacity pool. Two directly written volumes (DIR in experiments 3 and 5) had none, so it is not sufficient in this record, and that it is necessary is not shown. In experiments 1 and 2 no comparison varied it alone (K1 against S4 also differs in data volume and in elapsed time before the first read, S3p against S3 also differs in reads before tiering, and B differs in storage efficiency and was measured in another experiment), and interactions among the unequal factors are not excluded.
- That the elapsed time before the first read plays no part. It is not a sufficient single explanation in this record, and its part together with other factors was not examined (`open`). The earlier statement that the printed ranges of the two groups do not overlap held for the first six volumes only (with the one-minute label allowance they could overlap even then); with the DIR cohorts of experiments 3 and 5 they overlap. The re-reads of S2, S3, and S4 at about 30 and 60 minutes read objects already read at about 7 minutes.
- That the bytes read by other volumes before the first read account for the outcome (`hypothesis`, post-hoc; not supported by experiment 4 for directly written volumes: Q, with 0.5 MB, and P1 and P2, with 195.2 and 835.5 MB, had capacity pool reads, and DIR, with 0.3 MB, had none). In the eight-volume record, SW had none at 127.1 MB, more than the 89.7 MB of the smallest B read with capacity pool reads, and the B reads at 64 KiB had none from 5.8 to 1,017.6 MB.
- That the DIR zero was a one-off: experiment 5 reproduced it under experiment 3's design. What the record does not show is which of experiment 3's three conditions (two volumes written in parallel, no large preceding write, a switched volume tiering out at the same time) produces it, or whether it has a cause at all rather than chance; the conditions vary together and each outcome is one observation (`open`).
- That elapsed time or the dose of other reads separates the directly written volumes that read zero from those that did not, or that any single one of experiment 3's conditions (the number of volumes written in parallel, the absence of a large preceding write, the tier-out of a switched volume at the same time, chance) is the cause (`open`).
- Any statement about the mechanism, including that an ONTAP cache explains the zero (`hypothesis`). That the zero persists to 60 minutes while SSD usage stays at about 8 % to 28 % of the logical size (at 13:25) has not been shown to fit an ordinary cache, and other explanations are not excluded.
- A content effect on reads on the switched path: S2 and S3 are both zero.
- Any per-size capacity pool statement for K1 or S3p, any cost or billing figure, or any relation between the CloudWatch operation count and billed requests (`open`).
- An explanation of the K1 5 MiB re-read slowdown at about 3 and 8.4 minutes, or of the S3 slowdown at 30 minutes.
- Any comparison with the 2026-10-10 tables, which record 9.18.1P6.

### Limits of the tiering path experiment

These are the limits of experiment 2 and of the statements about the first six volumes. The limits of experiment 3 are under "Experiment 3: deviations and limits", those of the table across the eight volumes under "The eight volumes together (derived, post-hoc)", those of experiment 4 under "Experiment 4: deviations and limits", those of experiment 5 under "Experiment 5: deviations and limits", and those of the table across all the volumes under "The thirteen volumes together (derived, post-hoc)".

- One file system, one Region, and 2026-10-11 only (invocations 12:09 to 13:23 UTC; from the volume creation at about 12:03:50, from the run log, to the last node-counter read at 13:26:13). Three object sizes. Concurrency 1 with sequential reads, from a 256 MB Lambda outside a VPC to internet-origin S3 Access Points.
- One volume per condition, 30 objects per volume (K1: 120). No significance test, and n is 10 per size and read.
- In experiments 1 and 2 no comparison varied the write path alone. K1 against S4 differ in data volume (120 against 30 objects) and in elapsed time before the first read (13.6 to 16.0 against 6.3 to 7.4 minutes). The re-reads of S2, S3, and S4 (post-hoc) at about 30 and 60 minutes were zero too, but they read objects already read at about 7 minutes, so they do not test whether the elapsed time accounts for the split. The design did not vary it. In experiment 3, DIR against SW is the closest pair; it differs in the elapsed time of its reads and in the other volume's reads ("Experiment 3: deviations and limits").
- One count of reads before the switch (32), and one interval from the switch request to the first read (534 to 541 s). Neither was varied.
- Volume settings other than those specified were not read back: storage efficiency, the cloud retrieval policy, and the tiering policy beyond what the Amazon FSx API reported.
- Per-size operation counts are not available for K1 and S3p. A zero means no positive datapoint.
- The interpretation text was written before the first invocation in a plan file that is not in this repository.
- The boto3 and urllib3 versions and the cold or warm start of each invocation were not recorded, and the deployed commit of the tool was not recorded. No request charge or cost figure was estimated.
- The node-counter interval starts at the last counter read of the tier comparison, not just before this experiment.
- Deviations from the plan:
  - The first reads of S2, S3, and S4 started 534 to 541 s after the switch requests instead of 503 s. A display error in the polling output delayed the start by about 30 s.
  - A repeated update request for S4 was rejected because an update was in progress; it had no effect.
  - Duplicate rows in an analysis pull briefly doubled the operation counts. They were removed by de-duplication, and `DataReadOperations` returned to 30 per window.
  - The two post-hoc additions above.

### Evidence tiers of the tiering path statements

| Statement | Tier | Basis |
|-----------|------|-------|
| The measured counts, byte totals, and latencies in this section, each with the environment, date, and n shown | `verified` | Sample run in one environment. Not a service limit and not a production estimate |
| On S2, S3, and S4 (changed from NONE to ALL after the writes), the first read after tiering and the re-reads at about 30 and 60 minutes (post-hoc) caused no capacity pool read operations | `verified` | This environment, 3 of 3 volumes, one experiment. `DataReadOperations` in the same windows was 30 per volume, so the zero is not an unrecorded read |
| On K1 and S3p (created with ALL, written directly), the first read caused capacity pool reads | `verified` | This environment, 2 of 2 volumes. B of the tier comparison, also written directly, had them too. S3p is counted by its 374 operations and by g (post-hoc); its f of 0.014 is below the 0.10 line fixed before the first invocation |
| Among the first six volumes (experiments 1 and 2), the observed split: on the directly written volumes (B of the tier comparison, K1, S3p) the first read caused capacity pool reads; on the volumes changed from NONE to ALL (S2, S3, S4) the first read and the re-reads at about 30 and 60 minutes (post-hoc) caused none | `verified` | This environment, one day, 3 volumes against 3. S3p is placed in the first group by operation count and g (post-hoc), not by the f rule fixed before the first invocation. B was measured in another experiment with another read procedure and has storage efficiency enabled. Not a general property of the service. DIR of experiment 3, written directly, had none (rows below), so the split does not extend to the eight volumes |
| Among the first six volumes, of the five setup factors in "Factors by volume" (how the volume reached ALL, content, data volume, storage efficiency, reads before tiering), only how the volume reached ALL separated the two groups completely | `verified` | A description of the recorded setup of those six volumes: each other factor has a value that occurs in both groups. Found after the results by lining up the factors, so it is weak evidence of a cause: the chance that a two-valued factor matches the observed 3 and 3 division by coincidence is 0.1 for one factor, about 0.27 for 3 independent factors and about 0.47 for 6 (a rough guide, not a statistical test; it covers only the factors examined). The storage efficiency of the five volumes of experiment 2 was specified at creation and not read back. Experiment 3 overturned it: with DIR added, no factor of the table separates the volumes with capacity pool reads from those without |
| The write path (how the volume reached ALL) alone causes whether the first read reaches the capacity pool | `hypothesis` | The record does not support it, and the data weaken it: DIR, written directly, had no capacity pool reads (rows below), so the write path is not sufficient in this record, and whether it is necessary is not shown (4 volumes written directly, 4 switched). In experiments 1 and 2 no comparison varied the write path alone: K1 against S4 also differs in data volume (120 and 30 objects) and in elapsed time before the first read (13.6 to 16.0 and 6.3 to 7.4 minutes); S3p against S3 also differs in reads before tiering; K1 against S3p differs in content and in data volume; B has storage efficiency enabled and was measured in another experiment with another read procedure. Interactions among the unequal factors are not excluded. The single-factor effect of the write path is not shown |
| The elapsed times in "Elapsed time before the first read (derived)" | `verified` | Derived from the one-minute buckets with tiering writes in the committed CloudWatch files, one rule for every volume. The run-log times (copied to `run-log-times.tsv`; the log itself is not in this repository) are not used as bounds. The "at most" takes the bucket label as not later than the writes. It also assumes that `cw-all.tsv` has no earlier write bucket; the section supports that through the equality with the node counter ("Setup checks (derived)"), whose node side is not in the repository and cannot be recomputed. B has lower ends only, and the others have a range, not a point |
| Among the first six volumes, the elapsed time before the first read also separated the two groups completely: S2, S3, and S4 at most 7.3 to 7.4 minutes, B at least 8.0, K1 and S3p at least 13.5 | `verified` | A description of the recorded timestamps of those six volumes, this environment, one day, 3 volumes against 3, taking the bucket labels as recorded. Found after the results, among the factors examined (a rough guide, not a statistical test). If the labels are later than the writes by up to a minute, the S2, S3, S4 values rise to 8.4, which reaches 8.0, the "at least" of the B reads at 64 KiB in run 1, but not 11.0. Experiment 3 overturned it (rows below) |
| No one-sided elapsed-time threshold fits the bounds of the recorded first reads: "capacity pool reads only above a time T" fails (SW cohort 1, at least 15.600 minutes, none, against S3p, at most 15.558, reads), and "only below T" fails (DIR cohort 1, at most 6.5, none, against K1, at least 13.6, reads) | `verified` | This environment, one day, bucket labels as recorded. The ranges are bounds, not points. The first pair rests on the unrounded values printed by the analysis scripts (the rounded bounds both read 15.6) and counts S3p as positive by operation count and g (post-hoc), not by the f rule fixed before the first invocation; with the one-minute label allowance the upper bound of S3p rises to 16.6 and that pair no longer excludes. The second pair is not affected by the allowance. Overlapping ranges do not exclude other time-dependent effects (`open`, next row): the range of DIR cohort 2 (14.4 to 15.5 minutes, no capacity pool reads) lies inside the ranges of K1 (13.6 to 16.0) and S3p (13.5 to 15.6), whose first reads had capacity pool reads, and the true times can sit at opposite ends of the ranges. DIR cohort 2 is an auxiliary read that follows cohort 1 of the same volume and that the plan excluded from its reading, so this use is post-hoc; the pre-registered reading of the two main reads (both below 0.10) already says that elapsed time alone does not account for the split between the two groups. The B reads at 64 KiB in runs 1 to 3 had no capacity pool reads at least 8.0, 25.7, and 43.7 minutes after tiering and cannot be placed against a time threshold, because B has lower ends only |
| Whether elapsed time plays a part together with other factors, or in a form other than a one-sided threshold | `open` | Not examined. The re-reads of S2, S3, and S4 at about 30 and 60 minutes read objects already read at about 7 minutes, so they do not test it |
| Experiment 3: on DIR (created with ALL, written directly) and SW (created with NONE, changed to ALL), none of the four reads (cohorts 1 and 2) caused capacity pool read operations | `verified` | This environment, 2 volumes, one per condition, 4 reads; `DataReadOperations` in the same windows was 30 per read, so the zero is not an unrecorded read. The node 1 `get` counter rose by 60 operations (the write-time reads) and by none during the reads. Interpretation fixed before the first invocation: both main reads below 0.10 |
| Among the 8 volumes of experiments 1 to 3, every volume with a positive first read was written directly (3 of 3), and so was one volume with none (DIR): the write path is not sufficient in this record | `verified` | This environment, one day; 4 volumes written directly and 4 switched. B was measured in another experiment with another read procedure and has storage efficiency enabled. Whether the write path is necessary is not shown. S3p counts as positive by operation count and g (post-hoc), not by the f rule fixed before the first invocation (its f, 0.014, is below 0.10); the conclusion holds with or without it |
| The bytes that the other volumes of the same experiment read between a volume's last tiering write bucket and its first read determine the outcome of a directly written volume | `hypothesis` | Post-hoc candidate of the eight-volume table. Not supported by experiment 4: Q (0.5 MB), P1 (195.2 MB), and P2 (835.5 MB) all had capacity pool reads, and DIR (0.3 MB) had none; the dose varied from 0.5 to 835.5 MB without changing the outcome of the directly written volumes of experiment 4. Observations across volumes, not a controlled comparison: data volume, the number of volumes written in parallel, object size, and the differences between the experiments are not controlled. The eight-volume subsection stays as the record at the time of experiment 3 |
| The values of the post-hoc table of other volumes' reads (0.0 to 4,069.5 MB) | `verified` | Recomputed from the committed per-volume CloudWatch files by `analyze_cross_experiment.py`; the file-system-level `DataReadBytes` equal the sum of the experiment's own volumes in every row (difference 0 B), so no read on a volume outside the experiment shows in them. For B the file-system-level file starts at 08:36 UTC, four buckets after the end of its last tiering write bucket. One-minute resolution; writes of other volumes and non-data activity were not measured |
| Experiment 4: on Q, P1, and P2 (created with ALL, written directly) the first read caused capacity pool read operations (f 0.956, 0.977, 0.956) after 0.5, 195.2, and 835.5 MB of reads by other volumes | `verified` | This environment, 3 volumes, one per condition, one day; the reads are the cohort 1 reads. `DataReadOperations` in the same windows was 30 per read. The node 1 counters rose by 2,398 `get` operations and 368,928,864 B, equal to the CloudWatch sums (`analyze_capacity_pool.py`). The doses are per-invocation counts (post-hoc); by the bucket rule of experiments 1 to 3 they are 0.5, 64.1, and 756.8 MB |
| The reading fixed before the first invocation put experiment 4 in the row "Q above 0.10", so the run alone cannot evaluate the candidate of the eight-volume table | `verified` | The reading was fixed in a plan file that is not in this repository (frozen at 18:01:24 UTC, before the first invocation at 18:05:14); the order cannot be checked from the repository. The row follows from the f of Q (0.956) |
| The dose of other reads is not the determinant of the outcome for directly written volumes | `verified` | An observation about four volumes, this environment, this day: Q, P1, and P2 had capacity pool reads at 0.5 to 835.5 MB, and DIR (0.3 MB) and Q (0.5 MB), directly written with random content at almost the same dose, had opposite outcomes. No mechanism is claimed, and the experiments differ in more than the dose. Post-hoc: the per-invocation doses and the comparison of Q with DIR |
| Among the volumes of experiments 1 to 5, every volume with a positive first read was written directly, and two directly written volumes (DIR in experiments 3 and 5) had none: the write path is not sufficient in this record | `verified` | The counts, volumes, and elapsed ranges are printed by `analyze_thirteen_volumes.py` from the committed files and tabulated under "The thirteen volumes together (derived, post-hoc)". This environment, one day. Whether the write path is necessary is not shown. S3p counts as positive by operation count and g (post-hoc), not by the f rule fixed before its run |
| Experiment 5 reproduced experiment 3: a directly written volume (DIR) read zero on its first read at 5.7 to 6.8 minutes (central result 5.8 to 7.5 minutes from the write-bucket-end lower bound and the first-PUT reference), as in experiment 3 (5.4 to 6.5). The DIR zero is not a one-off | `verified` | This environment, this day; experiment 5 repeats experiment 3's design (two volumes, no large preceding write, a switched volume tiering out at the same time). `DataReadOperations` was 30 per read and the node 1 `get` counter rose by 60 operations, all the write-following reads, so no data GET occurred during the four reads. All four reads were f 0.000 |
| Which of experiment 3's three conditions (two volumes written in parallel, no large preceding write, a switched volume tiering out at the same time) produces the DIR zero, or whether it is chance | `open` | Experiments 3 and 5 hold all three and read zero; experiment 4 lacked all three and had a positive first read on its directly written volumes. The conditions vary together across the experiments, and each outcome is one observation (two for DIR), so the files cannot tell them apart |
| Deleted FSx for ONTAP volumes are retained in the volume recovery queue for at least 12 hours | `documented` | [Amazon re:Post knowledge center article on recovering a deleted volume](https://repost.aws/knowledge-center/fsx-ontap-recover-deleted-volume) |
| After experiment 4 the recovery queue held 14 entries of the four runs and was emptied by purging each by name, and after experiment 5 the two volumes of that run were purged the same way; a read afterwards returned no entry each time | `verified` | This environment, two occasions; the queue was read before and after. The earlier statements that the deleted volumes were not purged were true when written |
| The 5 MiB p50 of DIR cohort 1 (363.1 ms in experiment 3, 373.6 ms in experiment 5) with no capacity pool reads | `open` | A single observation per experiment (experiment 5: 10 samples, 346.3 to 564.4 ms), not reproduced by DIR cohort 2 (118.6 ms in experiment 3, 119.5 ms in experiment 5); the K1 re-reads of experiment 2 showed a similar level (364.5 and 350.8 ms). The cause was not identified |
| Reads before the switch (32 per object) did not change the zero (S2 against S4) | `verified` | S2 against S4: 0 and 0 operations. One count of reads before the switch, not varied |
| Same-byte content wrote 860,160 B (0.0135 of the logical size) at tiering on both S3 and S3p; random bytes wrote 0.9974 to 0.9981 | `verified` | Two same-byte volumes, one content pattern, measured at 30 objects per volume only. For random content the ratio was 0.9981 at 120 objects (K1) and 0.9974 at 30 objects (S2, S4) |
| On S3p the first-read capacity pool bytes were 1.07 times the bytes tiered for it (post-hoc), while f was 0.014 | `verified` | Stored-bytes ratio g, added post-hoc after the result was seen; one volume |
| K1 re-reads caused 9 operations at about 3 minutes and none at about 8.4, 30, and 60 minutes | `verified` | One cohort of 30 objects per interval |
| Summed over the five volumes, `CapacityPoolReadOperations` and `CapacityPoolReadBytes` equal the increase of the node 1 `get` row of `object_store_client_op` (2,401 operations, 248,866,720 B), and `CapacityPoolWriteOperations` and `CapacityPoolWriteBytes` equal the increase of the `put` row (120 operations, 382,525,440 B) | `verified` | This environment, one interval (09:24:08 to 13:26:13 UTC). Counters read through the ONTAP REST API; counter dumps are not published, only the differences, so the node side cannot be recomputed from the committed files (the CloudWatch side can, from `cw-all.tsv`). The interval starts at the last counter read of the tier comparison |
| Whether content changes capacity pool reads on the switched path | `open` | S2 and S3 are both zero, so the comparison cannot resolve it |
| Why B, K1, S3p, Q, P1, and P2 had capacity pool reads at their first read while DIR (experiments 3 and 5), S2, S3, S4, and SW (experiments 3 and 5) had none | `open` | Not tested. The write path alone is not sufficient in this record (DIR was written directly and had none in two experiments), and the dose of other reads is not the determinant for directly written volumes (Q against DIR) |
| One candidate for the zero: a cache in ONTAP | `hypothesis` | That the zero persists to 60 minutes while SSD usage stays at about 8 % to 28 % of the logical size (at 13:25) has not been shown to fit an ordinary cache explanation. Other explanations are not excluded |
| The K1 5 MiB re-read slowdown at about 3 and 8.4 minutes, and the S3 slowdown at 30 minutes | `open` | One observation each, not reproduced. Cohort 2 had 0 operations |
| The relation between the CloudWatch operation count and billed capacity pool read requests | `open` | No billing data was compared |
| Whether the ONTAP version affects this result | `open` | Only 9.19.1P2 was read for this experiment, so it could not vary the version |
| When the ALL policy is applied to a volume that already contains data, the existing data is tiered from SSD to the capacity pool; blocks that are read under ALL remain cold and are not written to the primary tier | `documented` | [Volume storage capacity](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/volume-storage-capacity.html), tiering policies |
| ONTAP reads from the capacity pool right after a write, and `CapacityPoolReadOperations` and `CapacityPoolReadBytes` count reads from the capacity pool tier | `documented` | [Volume metrics](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/volume-metrics.html) |

## Reference Results

> **Where these numbers come from**: the ListObjectsV2 (100 keys) and GetObject by Size values below are transcribed from measurements recorded in sibling repositories. They were not measured in this repository, and no raw data for them is committed here. For this repository's own measurements, see "Measured in this repository (2026-10-10)", "Pooled re-measurement (2026-10-10)", "Tier comparison: SSD and capacity pool (2026-10-11)", and "Tiering path: direct ALL and NONE-then-ALL (2026-10-11)". For "Effective Processing Rate", the read leg and the parse leg are measured in this environment on this day (raw data committed), and delivery to a vendor is modelled, not measured. None of these is a service limit or guarantee.

### Environment Differences

The measurement in this repository, the transcribed measurements, and the earlier planned configuration differ as follows.

| Item | Measured here (2026-10-10) | Transcribed measurements | Earlier planned row |
|---|---|---|---|
| FSx for ONTAP throughput capacity | 128 MBps | 128 MBps | 512 MBps |
| Deployment type | SINGLE_AZ_1 (first generation), 1 HA pair | Single-AZ | Not specified |
| Client | Lambda outside a VPC (256 MB) | Local workstation over the internet | Lambda outside a VPC (256 MB) |
| S3 Access Points NetworkOrigin | Internet | Internet | Internet |
| Status | Measured, raw data committed | Transcribed, not measured here | Never measured |

The earlier planned row (512 MBps) appeared in a previous version of the Test Environment table as a plan. No measurement exists for it. A Lambda outside a VPC at 128 MBps has now been measured; a measurement at 512 MBps from a Lambda outside a VPC has not been taken (tracked in [#98](https://github.com/Yoshiki0705/FSx-for-ONTAP-Observability-integrations/issues/98)).

The transcribed GetObject p50 values below (30.5, 34.1, 48.5, and 111.0 ms) are within about 16 ms of the p50 values measured here at every size. Both sets come from 128 MBps Single-AZ file systems, so they differ in client and network path (a local workstation over the internet versus a Lambda in the same Region), not in file system capacity. Repetition counts and percentile aggregation also differ (5-10 repetitions in the source versus 10 per object in the earlier run and 40 per object in the pooled re-measurement), so the data do not isolate a cause for the remaining gaps. The source S3 Access Points benchmark records that over the internet, client-side bandwidth became the limit and the effect of 512 MBps was not visible; the measurement here does not test that statement.

### ListObjectsV2 (100 keys)

| Metric | Value |
|--------|-------|
| Median latency | 52.0 ms (min 49.2 ms, max 62.1 ms) |
| p99 latency | Unverified (not computed from 5 trials) |
| Keys per request | 100 (one call) |

Source: [BENCH-S3AP-LIST-001](https://github.com/Yoshiki0705/FSx-for-ONTAP-Lakehouse-Integrations/blob/main/verification-pack/s3ap-list-latency/evidence/2026-08-05/benchmark-result.yaml) (2026-08-05, ap-northeast-1, SINGLE_AZ_1, 128 MBps, over the internet, 5 trials, all objects under one prefix).

### GetObject by Size

| Object Size | P50 Latency | Max Latency | Mean Throughput |
|-------------|-------------|-------------|-----------|
| 1 KB | 30.5 ms | 117.1 ms | 0.03 MB/s |
| 100 KB | 34.1 ms | 59.2 ms | 2.7 MB/s |
| 1 MB | 48.5 ms | 83.7 ms | 18.1 MB/s |
| 5 MB | 111.0 ms | 172.3 ms | 41.8 MB/s |

Source: the GetObject table in [S3 Access Points benchmark results](https://github.com/Yoshiki0705/FSx-for-ONTAP-S3AccessPoints-Serverless-Patterns/blob/main/docs/s3ap-benchmark-results.en.md) (2026-05-22, ap-northeast-1, Single-AZ (First-generation), 128 MBps, macOS + boto3 1.34.x, over the internet, concurrency 1, 5-10 repetitions). The audit-log size classes above (about 5 KB, 200 KB, and 2 MB) were not measured as such. p99 is unverified under these conditions.

### Effective Processing Rate

> **Read + parse is measured; delivery is modelled.** The read leg and the parse leg were measured in this environment on this day (tier `verified`), raw data under `benchmark/s3ap-throughput/results/2026-10-11-processing-rate/`. Delivery to a vendor was **not** measured and is modelled (tier `hypothesis`); it is not included in the durations below.

The GetObject latencies measured on 2026-10-10 cover only the S3 read part of this work. On 2026-10-11 the read leg (GetObject) and the parse leg (`parse_audit_log`) were each timed per object, so the durations below are the measured read+parse p50 times the file count, at concurrency 1 (sequential). They do not include delivery to a vendor.

For the audit log poller Lambda (256 MB, outside VPC), read+parse only:

| Scenario | Files/Invocation | Duration (read+parse) | Notes |
|----------|-----------------|-----------------------|-------|
| 10 small files (5 KB each) | 10 | about 0.4 s | Well within the 5-min timeout |
| 50 medium files (200 KB each) | 50 | about 7.9 s | Comfortable |
| 100 medium files (200 KB each) | 100 | about 15.7 s | The key limit default |
| 100 large files (2 MB each) | 100 | about 172 s | Parse-dominated; see the note below |

The 100 x 2 MB case is about 172 s, parse-dominated and larger than the old `~60-120 s` guess. It is within the 300 s timeout but with little margin.

> **2 MB row deviation**: the 2 MB class was measured on 10 files x 3 iterations, not 100 x 5, because 100 x 5 exceeded the 290 s client read timeout. Read and parse are per object, so the file count does not change their p50; the 100-file duration above is read+parse p50 x 100, not timed end to end.

**Read vs parse.** Parse time scales with the number of audit events in the file: 11 events -> 0.4 ms, 412 events -> about 100 ms, 4,212 events -> about 1,619 ms. Read scales weakly with size: 39 -> 56 -> 103 ms. These are per-file p50, Lambda 256 MB, no VPC, internet origin, concurrency 1, ONTAP 9.19.1P2, 2026-10-11.

**Delivery leg (hypothesis, modelled).** There is no committed per-request delivery latency in this repository, so delivery is **not** included in the measured figures above. The model shape only: delivery time is roughly `ceil(payload / vendor batch limit)` HTTPS round trips times a per-round-trip latency that is **not measured**. The one committed input is the per-vendor batch limit from [docs/agent/vendor-api-reference.md](../agent/vendor-api-reference.md): Datadog 5 MB / 1000 items, New Relic / Dynatrace / Sumo Logic 1 MB, Grafana/Loki about 4 MB, Elastic about 10 MB, Honeycomb 5 MB, Splunk no hard limit. The per-round-trip latency and the one-round-trip-per-batch assumption are unmeasured; no latency number is given here.

## Factors Affecting Throughput

### FSx Throughput Capacity

FSx for ONTAP throughput capacity is shared across NFS, SMB, and S3 AP access. If production workloads are consuming throughput, S3 AP reads will be slower.

| FSx Throughput Capacity | Expected S3 AP Impact |
|------------------------|----------------------|
| 128 MB/s | Audit reads may compete with production |
| 512 MB/s | Audit reads unlikely to impact production |
| 2048 MB/s | No measurable impact |

### Network Path

| Lambda Placement | S3 AP Access | Latency Impact |
|-----------------|-------------|----------------|
| Outside VPC | Direct (internet-origin AP) | Lowest latency |
| VPC + NAT Gateway | Via NAT | +10-30 ms per request |
| VPC + Gateway EP only | TIMEOUT (internet-origin AP) | Does not work |

### Concurrency

The audit poller uses `ReservedConcurrentExecutions: 1` to prevent overlapping runs. This means sequential file processing within each invocation. For higher throughput:
- Increase Lambda memory (more CPU = faster processing)
- Use `ThreadPoolExecutor` for parallel GetObject calls within a single invocation
- Move to SQS-based fan-out for parallel file processing

### Tiering Policy and Data Tier

The figures measured on 2026-10-10 were taken on a volume with the AUTO tiering policy, on data inferred to be resident on the SSD (primary) tier. This page does not restate the tiering conditions of the transcribed values. Reads of data tiered to the capacity pool were measured in three experiments on one file system on 2026-10-11, in "Tier comparison: SSD and capacity pool (2026-10-11)" and, in two experiments, in "Tiering path: direct ALL and NONE-then-ALL (2026-10-11)": 64 KiB, 1 MiB, and 5 MiB objects, concurrency 1, volumes with the NONE and ALL policies, and volumes that reached ALL directly or by a switch from NONE. Do not extend those figures to other object sizes, concurrency levels, or tiering policies.

## Recommendations

### For Typical Deployments (< 100 files/5 min)

Default settings are sufficient:
- `MAX_KEYS_PER_RUN=100`
- `SAFETY_THRESHOLD_MS=30000`
- Lambda memory: 256 MB
- Lambda timeout: 300 s

### For High-Volume Deployments (> 100 files/5 min)

Options:
1. **Increase schedule frequency**: `rate(1 minute)` instead of `rate(5 minutes)`
2. **Increase Lambda memory**: 512 MB or 1024 MB for more CPU
3. **Parallel GetObject**: Use ThreadPoolExecutor (concurrency 5-10)
4. **SQS fan-out**: List files in one Lambda, process in parallel workers

### Monitoring Throughput

Add these CloudWatch custom metrics to track pipeline throughput:

```python
import boto3

cloudwatch = boto3.client("cloudwatch")

cloudwatch.put_metric_data(
    Namespace="Custom/FSxONTAPPipeline",
    MetricData=[
        {
            "MetricName": "FilesProcessedPerInvocation",
            "Value": files_processed,
            "Unit": "Count",
        },
        {
            "MetricName": "ProcessingDurationMs",
            "Value": duration_ms,
            "Unit": "Milliseconds",
        },
        {
            "MetricName": "BytesReadPerInvocation",
            "Value": bytes_read,
            "Unit": "Bytes",
        },
    ],
)
```

## Running Your Own Benchmark

The tool lives in [`benchmark/s3ap-throughput/`](../../benchmark/s3ap-throughput/README.md): `template.yaml` (CloudFormation stack, one Lambda with 256 MB memory, a 300 s timeout, and no VPC config), `run-benchmark.sh` (invoke helper), and `handler.py` (the function, with unit tests under `tests/`).

```bash
# 1. Deploy the benchmark Lambda. Replace the placeholder with your
#    S3 Access Points ARN.
aws cloudformation deploy \
  --template-file benchmark/s3ap-throughput/template.yaml \
  --stack-name fsxn-s3ap-benchmark \
  --capabilities CAPABILITY_NAMED_IAM \
  --parameter-overrides \
    S3AccessPointArn=<s3-access-point-arn> \
    BenchmarkRegion=ap-northeast-1

# 2. Run the ListObjectsV2 and GetObject tests. Every value comes from an
#    environment variable. S3AP accepts the alias or the ARN.
FUNCTION_NAME=fsxn-s3ap-benchmark-fn \
S3AP=<s3-access-point-alias-or-arn> \
PREFIX=<key-prefix>/ \
AWS_REGION=ap-northeast-1 \
  benchmark/s3ap-throughput/run-benchmark.sh

# 3. Remove the stack when the measurement is done.
aws cloudformation delete-stack --stack-name fsxn-s3ap-benchmark
```

`run-benchmark.sh` applies one `PREFIX` to both tests and writes one combined JSON file. Optional overrides are `LIST_ITERATIONS` (default 20), `GET_ITERATIONS` (default 5), `MAX_KEYS` (default 10), `BENCHMARK_RUN_ID`, and `OUT_FILE`. The 2026-10-10 raw files are the function's per-test responses, one file per size prefix, not that combined file.

Record the result together with its environment context: FSx for ONTAP throughput capacity, S3 Access Points network origin, Region, date, and run ID. The tool's [README](../../benchmark/s3ap-throughput/README.md) has the deployment details.

## Related Documents

- [Benchmark tool (README)](../../benchmark/s3ap-throughput/README.md)
- [Raw data of the earlier 2026-10-10 measurement (averaged class percentiles)](../../benchmark/s3ap-throughput/results/2026-10-10/README.md)
- [Raw data of the 2026-10-10 pooled re-measurement](../../benchmark/s3ap-throughput/results/2026-10-10-pooled/README.md)
- [Raw data of the 2026-10-10 position check](../../benchmark/s3ap-throughput/results/2026-10-10-position/README.md)
- [Raw data of the 2026-10-11 tier comparison](../../benchmark/s3ap-throughput/results/2026-10-11-tier/README.md)
- [Raw data of the 2026-10-11 tiering path experiment](../../benchmark/s3ap-throughput/results/2026-10-11-tier-path/README.md)
- [Raw data of the 2026-10-11 exchanged elapsed times experiment (experiment 3)](../../benchmark/s3ap-throughput/results/2026-10-11-tier-elapsed/README.md)
- [S3 AP Specification & Troubleshooting](s3ap-fsxn-specification.md)
- [Pipeline SLO](pipeline-slo.md)
- [Operational Guide](operational-guide.md)
