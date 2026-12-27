# AWS primary sources to read first

Before writing a specification, limit, or performance statement about Amazon FSx for NetApp ONTAP (FSx for ONTAP), and before reporting something as "unconfirmed" or "not documented", read the two pages below in full. Do not rely on the Hub or on earlier records and leave the primary source unopened. If this page and `AGENTS.md` disagree, `AGENTS.md` wins.

| Page | Why read it |
|---|---|
| [Quotas](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/limits.html) | Limits on the number of file systems, volumes, snapshots, SVMs, and S3 Access Points. The limits that change only when S3 Access Points are used are sub-items of the "Maximum number of volumes" row of the table. |
| [Performance](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/performance.html) | Network and disk baselines and bursts per throughput capacity, and the differences by generation and Region. A reference ceiling to compare measured results against. |

## Steps

1. Read both pages in full. Do not use a search excerpt as the source.
2. If the body of a `.html` fetch is almost empty, fetch the same URL with `.md` at the end instead. On 2026-12-25, `performance.html` returned 108 bytes and the `.md` version about 28 KB.
3. Record the date you read the pages in the environment section or the body of the document you are writing.
4. When asked about a condition, check the wording of the matching row on the page before answering. Table rows have sub-items of the form "When using ...", so do not stop reading in the middle of a row.
5. If the page does not state a condition, write "not stated on the page" with the date you read it.
6. Check claims about specifications and measured results against the AWS User Guide, API Reference, AWS Blog, and What's New.

## What was missed

On 2026-12-25, whether using S3 Access Points lowers the volume-count limit was reported as "unconfirmed", based only on a constraint note in the Hub. The "Maximum number of volumes" row of the [Quotas](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/limits.html) page gives the value for S3 Access Points use: 491 for one HA pair, 975 for two HA pairs, and 903 for twelve HA pairs. The Quotas page had not been opened.
