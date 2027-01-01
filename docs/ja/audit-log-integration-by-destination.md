# 連携先別の監査ログ連携: S3 Access Points、サーバーサイドコピー、スナップショット、FlexClone

🌐 **日本語**（このページ） | [English](../en/audit-log-integration-by-destination.md)

> **確認日**: AWS の一次情報と、[Adoption Playbook](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook)（Hub）とその姉妹リポジトリの記録を、2027-01-01 に読みました（一覧は末尾）。各記述は、AWS ドキュメントに基づくか、誰かの実測に基づくかを示します。

## エグゼクティブサマリ

このページは、Amazon FSx for NetApp ONTAP（FSx for ONTAP）の監査関連ログを、AWS 内の連携先（Amazon CloudWatch Logs、Amazon S3 と Amazon Athena）と、AWS 外の連携先（このリポジトリが対応する SaaS 型オブザーバビリティ基盤）へ対応づけます。ほかのページが別々に扱っている次の 2 点を加えます。FSx for ONTAP S3 Access Points 経由のサーバーサイドコピーと、2026-11-23 から AWS マネジメントコンソール・Amazon FSx API・AWS CloudFormation で管理できるようになったスナップショット、ボリュームクローン（FlexClone）、SnapMirror です。

**結論**: ファイルアクセス監査ログは、既定では S3 Access Points 経由の直接読み取りのままにします。次の 3 つは、具体的な要件があるときだけ足します。

1. **標準 S3 バケットへのコピー**: FSx for ONTAP の S3 Access Points が対応しないバケットの機能（イベント通知、バージョニング、Object Lock、ライフサイクル）や、別アカウントの集約バケットが必要なとき。AWS はアクセスポイントからバケットへのサーバーサイドコピーを記載していますが、**Hub は 2026-12-21 に試した 9 条件のすべてで `403 AccessDenied` を測定し、2027-01-01 の再実行も再び 403 でした**。再試験でコピーが通ると分かるまでは、`GetObject` で読み、`PutObject` で書くコピー処理として設計します。
2. **スナップショットから作った FlexClone と、専用のアクセスポイント**: 本番の監査ボリュームと本番のアクセスポイントに触れずに、本番規模の監査データでパイプラインの再処理、バックフィル、試験をしたいとき。Hub は、FSx API でクローンの作成からアクセスポイントのアタッチまでが約 62〜71 秒だったと測定しています。
3. **SnapMirror 宛先ボリュームと、専用のアクセスポイント**: 収集をレプリカから読ませたいとき。姉妹リポジトリが、マウントした宛先ボリュームを SnapMirror の稼働中にアクセスポイント経由で読めることを測定しています。レプリケーション遅延は、パイプラインの鮮度の指標にできます。

これらの結果は、このリポジトリの実行ではなく、Hub と姉妹リポジトリの記録です。設計を変えるのは、コピーの 403 です。パターン B を参照してください。

## この文書で判断できること

- 4 つのイベントソースが、それぞれどこへ着地するか。このリポジトリに今ある経路はどれか。
- 読み取りの途中に標準 S3 バケットが必要かどうか。
- スナップショット、クローン、SnapMirror をオブザーバビリティの設計に入れるべきか。それらを制約するクォータは何か。
- どの連携先（CloudWatch Logs、S3 と Athena、SaaS 基盤）が、どの問いに合うか。収集経路そのもの（CloudWatch、Harvest と Prometheus、SaaS、ONTAP REST）の選択は [Adoption Playbook のオブザーバビリティ](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/observability/README.md)で行います。このページは、その選択のあとから始まります。

## イベントソースと着地点

| # | ソース | 収集経路 | AWS 内の着地点 | このリポジトリでの状況 |
|---|--------|----------|----------------|------------------------|
| 1 | ファイルアクセス監査ログ（監査ボリューム上の EVTX または XML） | FSx for ONTAP S3 Access Points を Lambda が読む | Lambda のメモリ、のちにベンダーまたは CloudWatch Logs | 9 ベンダーで実測済み（パターン A） |
| 2 | 管理者操作の監査ログ | CloudWatch Logs の VPC エンドポイントへ syslog | CloudWatch Logs | 検証中（[ページ](architecture-evolution-syslog-vpce.md)）（パターン D） |
| 3 | EMS イベント | Amazon API Gateway への Webhook、または Amazon EventBridge | Lambda、のちにベンダー | 実測済み（[ページ](ems-detection-capabilities.md)） |
| 4 | FPolicy イベント | Amazon ECS Fargate タスクへ TCP、Amazon SQS | Lambda、のちにベンダー | 実測済み（[ページ](fpolicy-operational-guide.md)） |
| 5 | データ保護のコントロールプレーン（スナップショット、クローン、SnapMirror の変更） | AWS CloudTrail に記録される Amazon FSx API 呼び出し | CloudTrail、のち Amazon EventBridge | クローン作成の CloudTrail 記録は Hub が観測済み。通知は未実行（パターン C4） |

ソース 3 と 4 は、このページで変わりません。ソース 5 は、それらの操作を FSx API で行えるようになったため、範囲に加えました。

## アーキテクチャ全体像

```mermaid
flowchart LR
  subgraph FSX["FSx for ONTAP"]
    AV["監査ボリューム<br/>(ローテート済み EVTX / XML)"]
    SNAP["スナップショット"]
    CLONE["FlexClone ボリューム"]
    DP["SnapMirror 宛先<br/>(DP ボリューム)"]
    AV --> SNAP --> CLONE
    AV -- SnapMirror --> DP
  end
  AV -- "アクセスポイント A" --> L1["Lambda ポーラー"]
  CLONE -- "アクセスポイント C1" --> L2["再処理・試験パイプライン"]
  DP -- "アクセスポイント C3" --> L3["Lambda ポーラー (レプリカ)"]
  AV -- "GetObject + PutObject<br/>(CopyObject は 403)" --> B["標準 S3 バケット"]
  B -- "バケットのイベント" --> L4["Lambda または Firehose"]
  L1 --> CWL["CloudWatch Logs"]
  L1 --> SAAS["SaaS 基盤"]
  L3 --> SAAS
  L4 --> SAAS
  L4 --> ATH["Athena (Parquet)"]
  SYS["管理監査 syslog"] --> CWL
  CWL -- "サブスクリプションフィルター" --> SAAS
  API["FSx API 呼び出し"] --> CT["CloudTrail"] --> EB["EventBridge"]
```

## パターン A: S3 Access Points 経由の直接読み取り

`integrations/<vendor>/` に実装済みの経路です。EventBridge Scheduler が一定間隔で Lambda 関数を起動します。関数はアクセスポイントを一覧し、ローテート済みのファイル（`audit_*.evtx` または `audit_*.xml`）だけを読み、解析したイベントを送り、チェックポイントを進めます。データのコピーはありません。

このページのほかのパターンの形を決める制約は次のとおりです。

- FSx for ONTAP の S3 Access Points はバケット通知の設定に対応しないため、トリガーはオブジェクト作成イベントではなくスケジュールです（[互換性の表](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/access-points-for-fsxn-object-api-support.html)）。
- 書き込み中のファイル（`audit.evtx`）は、不完全な場合があるため読みません。[ONTAP 監査設定ガイド](ontap-audit-setup.md)を参照してください。
- アクセスポイントを付けられるのは、マウント済み（ジャンクションパスのある）ボリュームだけです。ファイルシステムと同じリージョン・同じアカウントで、ONTAP 9.17.1 以降が必要です（[制約](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/access-point-for-fsxn-restrictions-limitations-naming-rules.html)）。
- Active Directory に参加した SVM では、すべてのデータ操作にドメインコントローラーへの到達性が必要です。[S3 Access Points ナレッジベース](s3-access-points-knowledge.md)を参照してください。
- アクセスポイント経由の読み取りは、ONTAP の監査ログに要求元の情報なしで記録され、FPolicy は発火しません。[S3 Access Points の監視範囲](s3ap-monitoring-coverage-implications.md)を参照してください。

> **運用に関する補足**: アクセスポイント経由で監査ボリュームを読むと、クライアントにサービスを提供している同じファイルシステムに読み取り負荷が加わります。監査ボリュームが満杯になると、監視だけでなくクライアントのアクセスが止まります。パターン B と C は、読み取り負荷と実験をこのボリュームから遠ざけるためのものでもあります。

## パターン B: 標準 S3 バケットへのサーバーサイドコピー

### Hub の測定結果

2026-12-21、`ap-northeast-1` の第 1 世代 `SINGLE_AZ_1`（ONTAP 9.19.1P4D3）で、アクセスポイントをコピー元、同じリージョンの標準バケットをコピー先とする `CopyObject`、`UploadPartCopy`、`aws s3 cp` は、試した 9 条件（Internet 起点と VPC 起点、UNIX と Windows の ID、複数のコピーのパラメータ）のすべてで `403 AccessDenied` になりました。同じ日に、アクセスポイントからの `GetObject`、バケットからアクセスポイントへのコピー、同じアクセスポイントの中のコピーは成功しました。拒否は ONTAP より手前で起き、ONTAP の監査ログには記録がありません。`GetObject` のあとに `PutObject`（大きいファイルはマルチパート）を行う方法は、2 ファイルで SHA-256 が一致しました。同じ向きの成功は 2026-12-06 と 2026-12-08 の CloudTrail にあり、その日から 12-21 の間に挙動が変わっています。原因と、その後の変化は不明と、Hub は書いています。2027-01-01 に Client Access Patterns リポジトリで再実行したところ（同じリージョンと世代のファイルシステム、Internet 起点のアクセスポイント 1 つ、64 MiB のオブジェクト、各操作 1 回）、`CopyObject` と `aws s3 cp`（`UploadPartCopy`）は再び `AccessDenied` になり、`get-object` とバケットからアクセスポイントへのコピーは成功しました。2026-11-27 の成功は再現しませんでした。この再実行は、`GetObject` のあとに `PutObject` を行う方法を試していません（[再実行の記録](https://github.com/Yoshiki0705/FSx-for-ONTAP-S3AccessPoints-Client-Access-Patterns/blob/main/benchmarks/records/2027-01-01-ap-to-bucket-copy-recheck.md)、[Hub のノート](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/data-utilization/notes/access-point-to-bucket-copy-denied.md)）。

このページへの影響は 2 つです。1 つ目に、以下のコピーの例は AWS が記載している内容で、2026-12-21 のその環境で動いた内容ではありません。2 つ目に、Hub の自環境での確認手順（`get-object` で読み、`copy-object` を試し、403 なら `put-object` を使い、SHA-256 を比べる）を、パターン B を作る前の最初の手順にします。今のアカウントとリージョンでコピーが通るかどうかは、このリポジトリでは再確認していません。AWS のドキュメントは仕様であり、ここでは誤りとして扱いません。403 は観測された既知のエラーで、AWS サポートへの問い合わせが進行中です。

### AWS ドキュメントの記載

FSx for ONTAP ボリュームに付けたアクセスポイントに対して、`CopyObject` と `UploadPartCopy` を、同一 AWS リージョン内で 3 方向に使えます。標準バケットからアクセスポイントへ、アクセスポイントから標準バケットへ、FSx ボリュームに付けた 2 つのアクセスポイントの間（FSx for ONTAP と FSx for OpenZFS の間を含む）です。アカウントをまたぐコピーも使えます（[Copying objects](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/access-points-for-fsxn-object-api-support.html)）。

- コピー先がアクセスポイントのとき、オブジェクトは SSE-FSX で暗号化され、ほかのサーバーサイド暗号化の指定は `400 InvalidArgument` になります。
- コピー先がバケットのとき、リクエストで指定した暗号化、またはバケットの既定の暗号化が使われます。
- `aws s3 cp` は大きなファイルに `UploadPartCopy` を使うため、5 GB を超えるファイルも扱えます。`aws s3 mv` はコピーしたあと、**ボリューム上のコピー元を削除します**。
- アクセスポイント経由のアップロードは、1 オブジェクトあたり 50 GiB までです。ダウンロードはそれより大きくても可能です。

403 より前の Hub の測定（2026-11-24、各 1 回）では、さらに 4 つの制約が分かっています。コピーされるのは中身だけで（所有者、パーミッション、更新時刻は引き継がれません）、1 回の `CopyObject` は 5 GiB まで（それより大きいファイルは `UploadPartCopy`）、50 GiB を超えるファイルはアクセスポイント経由でボリュームへ書けず、S3 Glacier Flexible Retrieval と Deep Archive のオブジェクトは先にバケット側で復元が要ります（[ノート](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/data-utilization/notes/s3-access-points-server-side-copy-use-cases.md)）。

```bash
# Copy one rotated audit file from the access point alias to a standard bucket.
# Use cp, not mv: mv deletes the file from the audit volume.
aws s3 cp \
  s3://<access-point-alias>/audit/audit_20260115120000.evtx \
  s3://<central-audit-bucket>/fsxn/<svm-name>/2026/01/15/audit_20260115120000.evtx
```

### 追加されることと変わらないこと

| 観点 | 標準バケットへコピーした場合の影響 |
|------|------------------------------------|
| 直接読める読み手 | コピー不要: Amazon Athena、AWS Glue、Amazon Bedrock Knowledge Bases はアクセスポイントを直接読めます。コピーすると正本が 2 か所になります。 |
| イベント駆動の処理 | 追加: バケットでは S3 イベント通知と EventBridge が使えます。ただしアクセスポイントはイベントを出さないため、コピー自体は自分のコードがスケジュールで起動します。 |
| バージョニング、Object Lock、ライフサイクル | 追加: アクセスポイントは対応しませんが、バケットは対応します。 |
| 集約バケット、別アカウントのバケット | 追加: アカウントをまたぐコピーに対応します。 |
| 解析 | 変更なし: バケットにあるのは生の EVTX または XML です。ベンダーや Athena がレコードを見る前に、解析の処理が必要です。 |
| ネットワーク起点 | 変更なし: コピーのリクエストは今もアクセスポイントへ送るため、その呼び出し元にはアクセスポイントのネットワーク起点の規則が適用されます。 |
| ストレージ | 費用: 監査データがボリュームとバケットの両方に存在します。 |

> **コストに関する補足**: パターン A は 1 つのコピーだけを持ちます。パターン B はバケットの保管料と S3 のリクエスト料金が加わります。この差額は、このリポジトリでは試算していません。

> **完全性に関する補足**: AWS は、アップロード時に指定したチェックサムはボリュームに保存されず後から返らないこと、アクセスポイント上のオブジェクトの ETag は MD5 ではないことを述べています。コピーが完全であることの証明に ETag や保存済みチェックサムを使わないでください。オブジェクトのサイズを比べ、証跡としての品質が必要なときは、コピー元とコピー先を自分でハッシュして比較します。

### 設計の概略

1. EventBridge Scheduler がコピー用の Lambda 関数を起動します。
2. 関数はアクセスポイントを一覧し、オブジェクト単位の台帳（`shared/python/object_ledger.py`）に未記録のローテート済みファイルを選んで、コピーします。サーバーサイドコピーが使える間は、アクセスポイントのエイリアスをコピー元にして `CopyObject` または `UploadPartCopy` を呼び、ファイルの中身は関数を通りません。コピーが 403 になる間は、`GetObject` で読み、`PutObject`（大きいファイルはマルチパート）で書きます。この場合は中身が関数を通るため、Lambda のメモリと実行時間の上限が適用されます。
3. バケットのイベント通知が、既存の解析・送信処理、または[レイクハウス長期保管](lakehouse-long-term-retention.md)の経路を起動します。

> **信頼性に関する補足**: 監査ボリュームが満杯になると、ONTAP は最も古いローテート済みファイルを削除します（[ONTAP 監査設定ガイド](ontap-audit-setup.md)を参照）。コピーの間隔は、ボリュームが満杯になるまでの時間より短くします。そうしないと、コピーする前にファイルが失われます。

## パターン C: スナップショット・FlexClone・SnapMirror と S3 Access Points

### AWS ツールによる管理

2026-11-23、AWS は、スナップショット、ボリュームクローン、SnapMirror レプリケーションを、Amazon FSx コンソール、Amazon FSx API、AWS CloudFormation から管理できるようにしたと発表しました。FSx for ONTAP が使えるすべてのリージョンが対象です。それ以前は ONTAP CLI または REST API だけでした（[What's New](https://aws.amazon.com/about-aws/whats-new/2026/11/amazon-fsx-for-netapp-ontap-additional-resources/)）。

| リソース | コンソール | FSx API | CloudFormation |
|----------|-----------|---------|----------------|
| スナップショット（SnapMirror ラベルと有効期限を任意で指定） | 可 | `CreateSnapshot`、`DescribeSnapshots` | `AWS::FSx::Snapshot` |
| ボリュームクローン | 可 | `CreateVolume` と `CreateCloneConfiguration`（`ParentVolumeId`、任意の `SnapshotId`） | `AWS::FSx::Volume`、`OntapConfiguration.CloneConfiguration` |
| SnapMirror リレーションシップとポリシー | 可 | `DescribeSnapmirrorRelationships` が `State`、`Healthy`、`LagTimeInMinutes`、`TransferState` を返す | `AWS::FSx::SnapmirrorRelationship` |
| ボリュームへの S3 アクセスポイント | 可 | `CreateAndAttachS3AccessPoint` | 未確認 |

> **Infrastructure as Code に関する補足**: クローンから親ボリュームとスナップショットを `Ref` または `Fn::GetAtt` で参照します。すると CloudFormation は親より先にクローンを削除します。クローンがある間は親を削除できない、という規則と一致します。

### C1: クローン上での再処理・バックフィル・パイプライン試験

クローンは、書き込み可能な時点コピーです。親とブロックを共有し、データが変わった分だけ追加の容量を使います。親と同じ SVM に、現在の状態またはスナップショットから作ります（[Volume clones](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/managing-volumes.html)）。

1. 監査ボリュームのスナップショットを作ります（`CreateSnapshot`）。
2. そのスナップショットからクローンを作り、マウントされるようにジャンクションパスを付けます。
3. クローンに、読み取り専用のファイルシステム ID で別のアクセスポイントを付けます。
4. 新しいアクセスポイントに、専用のチェックポイントを持つ試験用またはバックフィル用のパイプラインを向けます。
5. 終わったらアクセスポイントとクローンを削除します。

本番の監査ボリューム、本番のアクセスポイント、本番のチェックポイントには触れません。スナップショットは固定されているため、2 回の実行（たとえば 2 つのパーサーの版、または 2 つの連携先）は同一の入力を読みます。パターン A と同じ理由で、クローン内の `audit.evtx` のコピーは読みません。

クローンにアクセスポイントを付けられることは、AWS のドキュメントに記載がありません。Hub が測定しています（[ノート](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/data-utilization/notes/a-console-clone-attaches-s3-access-points-in-minutes.md)）。環境は `ap-northeast-1`、第 1 世代 `SINGLE_AZ_1`、128 MBps、親ボリュームは約 1 GiB です。

- コンソールで「既存のボリュームからクローン」と「S3 アクセス: 有効」を選ぶと、1 回の操作で両方が作られます。CloudTrail には `cloneConfiguration.parentVolumeId` を持つ `CreateVolume` と、その 1 秒後の `CreateAndAttachS3AccessPoint` が残ります。
- SDK では、`CreateVolume` の直後にアクセスポイントを付けた場合、`CreateVolume` から `AVAILABLE` までが 62.3〜70.9 秒でした（3 回）。クローンが `CREATED` になってから付けた場合は、合計 68.5〜70.6 秒でした（3 回）。コンソールの 1 回は約 93 秒でした。
- クローンを ONTAP CLI や REST API で作ると、ボリュームが FSx API に現れるまで数百秒から千秒を超える時間がかかりました。クローンは FSx API かコンソールで作ります。
- NTFS ボリュームのクローンには、アクセスポイント用の Windows ユーザーが必要です。

> **試験に関する補足**: 試験結果ごとに、スナップショット名を記録します。2 つのパーサーや 2 つの連携先の結果を比べられるのは、同じスナップショットを読んだ場合だけです。

### C2: 証跡の保全

スナップショットには有効期限を付けられ、その時刻が過ぎるまでスナップショットを削除できません（[Creating a snapshot](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/creating-snapshots.html)）。スナップショットを CloudFormation スタックに `AWS::FSx::Snapshot` として定義すると、レビュー済みのインフラコードに結びつけられます。スナップショットはストレージも消費します。監査ボリュームが満杯になるとクライアントのアクセスが止まるため、スナップショットの分を見込んで容量を決めてください。

> **ガバナンスに関する補足**: 有効期限はストレージの設定です。監査証跡を何年保存すべきかは、コンプライアンスの責任者が決めることで、このページが決めることではありません。

### C3: SnapMirror 宛先からの読み取り

DP ボリュームは、SnapMirror の読み取り専用の宛先です。AWS は、アクセスポイントを付ける前に DP ボリュームがマウントされている必要があると述べています（[トラブルシューティング](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/troubleshooting-access-points-for-fsxn.html)）。姉妹リポジトリが、ONTAP 9.18.1P5 の同一リージョン内でこれを測定しています。ONTAP でマウントした宛先ボリュームにアクセスポイントが付き、SnapMirror の転送が続く間も読め、書き込みは拒否されました。注意点が 2 つあります。FSx API（`UpdateVolume`）で DP ボリュームに指定したジャンクションパスは、200 を返したまま黙って捨てられました。ONTAP でマウントし、`DescribeVolumes` で読み直します。また、宛先のスナップショットから作ったクローンにもアクセスポイントが付いて書き込めますが、そのスナップショットの時点で固定されます（[記録](https://github.com/Yoshiki0705/FSx-for-ONTAP-Lakehouse-Integrations/blob/main/docs/en/s3ap-flexcache-snapmirror-considerations.md)、英語。Hub の要約は日本語）。

アクセスポイントはそのボリュームと同じリージョンに作る必要があるため、別リージョンの宛先には、そのリージョンで別のアクセスポイントと別の収集処理を用意します。リージョンをまたぐ読み取りは測定されていません。

`DescribeSnapmirrorRelationships` は `Healthy` と `LagTimeInMinutes` を返します。これらをメトリクスとして発行すれば、レプリカがコピー元より何分遅れているかという鮮度の値を収集処理に与えられます。これは設計の提案で、実装済みの機能ではありません。

> **ネットワークに関する補足**: アクセスポイントは 1 つの VPC に限定できます。限定されたアクセスポイントを読む収集処理は、その VPC の中で動かす必要があります。

### C4: CloudTrail のコントロールプレーン記録

AWS は、Amazon FSx の API 呼び出しがすべて CloudTrail に記録されると述べています（[CloudTrail](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/logging-using-cloudtrail-win.html)）。FSx API で行ったスナップショット、クローン、SnapMirror の変更には、呼び出し元の ID と時刻が残り、EventBridge のルールで削除を通知できます。同じ操作を ONTAP CLI や REST API で行った場合は FSx API の呼び出しではないため、ONTAP の管理者監査ログに現れます（パターン D）。

> **パイプラインの健全性に関する補足**: パイプライン自体のアラーム（チェックポイントの古さ、デッドレターキューの深さ）は[パイプライン SLO](pipeline-slo.md)で定義されています。同じアラーム群に、アクセスポイントの状態と、パターン C3 では SnapMirror の遅延を加えます。

### パターン C を制約するクォータ

[Quotas](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/limits.html) のページを 2027-01-01 に読んだ内容です。

| クォータ | 値 | ここで関係する理由 |
|----------|----|--------------------|
| S3 アクセスポイントを使うときのファイルシステムあたりのボリューム数 | 491（第 2・第 3 世代の 1 HA ペア、および第 1 世代）、975（2 HA ペア）、903（12 HA ペア） | クローンは 1 ボリュームと数えられます。 |
| ボリュームあたりのスナップショット数 | 1,023 | 監査ボリュームを頻繁にスナップショットすると到達します。 |
| アカウント・リージョンあたりの S3 アクセスポイント数（ボリュームあたりも同じ） | 10,000（引き上げ可能） | クローンごとのアクセスポイントが積み上がります。 |
| 親の削除 | クローンがある間は不可。コピー元のスナップショットも削除不可 | 親やスナップショットより先にクローンを削除します。 |
| クローンの分割 | 共有ブロックをコピーするため、クローンが自分の容量を使う | クローンを親より長く残す必要があるときだけ分割します。 |

> **セキュリティに関する補足**: 追加するアクセスポイントごとに、読み取り専用のファイルシステム ID と VPC の制限を付けます。クローンは本番と同じ監査データを持つため、同じアクセス制御と同じ保持期間の判断が必要です。

## パターン D: syslog 経由の管理監査ログ

CloudWatch Logs は、エージェントなしで、VPC エンドポイントへの TCP、TLS 付き TCP、UDP の syslog を受け付けます。2026-06-23 の発表時点で、中東（UAE）、中東（バーレーン）、イスラエル（テルアビブ）を除くすべての商用リージョンが対象です（[What's New](https://aws.amazon.com/about-aws/whats-new/2026/06/amazon-cloudwatch-syslog-ingestion/)）。ONTAP 側の設定は[アーキテクチャ進化](architecture-evolution-syslog-vpce.md)にあり、そのページはまだ検証中と表示されています。CloudWatch Logs からは、サブスクリプションフィルターで Lambda、Amazon Data Firehose、OpenTelemetry Collector へ分岐できます。

## AWS 内と AWS 外の連携先

### AWS 内

| 連携先 | 向く用途 | 経路 | 根拠 |
|--------|----------|------|------|
| CloudWatch Logs と Logs Insights | 保持期間内の検索、アラーム | パターン A または D | 実測済み（[ページ](verification-results-cloudwatch-monitoring.md)） |
| S3 の Parquet と Athena | 複数年の SQL | パターン B、のち Firehose | 合成レコード 500 件で実測済み（[ページ](lakehouse-long-term-retention.md)） |
| EventBridge と Lambda | 自動対応 | パターン C4、EMS、FPolicy | [自動対応ガイド](automated-response-guide.md)を参照 |

### AWS 外

プラットフォームごとの配信方式とバッチ上限は[ベンダー比較](vendor-comparison.md)にあります。9 つのベンダー連携（Datadog、New Relic、Grafana Cloud、Splunk、CrowdStrike Falcon LogScale、Elastic、Dynatrace、Sumo Logic、Honeycomb）と OpenTelemetry Collector は、パターン A で読んでいます。読み取り部分だけを入れ替えれば、パターン B または C3 を入力にもできます。Snowflake は、レイクハウス経路の Parquet バケットを読みます。

## 経路の選び方

```mermaid
flowchart TD
  S["ボリューム外でファイルアクセス監査ログが必要"] --> Q1{"バケットの機能が必要か<br/>イベント、バージョニング、Object Lock、<br/>ライフサイクル、別アカウント"}
  Q1 -- はい --> B["パターン B: サーバーサイドコピー"]
  Q1 -- いいえ --> Q2{"本番規模のデータで<br/>再処理・バックフィル・試験をするか"}
  Q2 -- はい --> C1["パターン C1: スナップショット、クローン、専用アクセスポイント"]
  Q2 -- いいえ --> Q3{"レプリカまたは<br/>別リージョンから読むか"}
  Q3 -- はい --> C3["パターン C3: DP ボリュームのアクセスポイント"]
  Q3 -- いいえ --> A["パターン A: 直接読み取り"]
```

## 障害シナリオと対策

| シナリオ | 影響 | 対策 |
|----------|------|------|
| コピーの間隔が、ボリュームが満杯になるまでの時間より長い | コピー前に最も古いローテート済みファイルが削除される | 監査ボリュームの使用率にアラームを設定し、間隔を短くする |
| 大きなファイルのコピーが途中で失敗する | バケットに不完全なオブジェクトが残る | `aws s3 cp` 経由の `UploadPartCopy` を使い、台帳へ記録する前にサイズを比べる |
| アクセスポイントからのサーバーサイドコピーが 403 になる | パターン B のコピー処理が止まる | `GetObject` と `PutObject` に切り替える。403 の件数にアラームを設定し、のちに直ったことに気づけるようにする |
| アクセスポイントが `MISCONFIGURED` になる | 読み取りが失敗する | AWS は、ファイルシステム ID を解決できないとき、またはボリュームがオフラインかアンマウントのときに起き、解消すると自動で戻ると述べています。この状態にアラームを設定する |
| クローンが残る | 親とスナップショットを削除できない。ボリュームのクォータを消費する | クローンに所有者と期限をタグ付けし、定期的に削除する |
| SnapMirror の遅延が伸びる | レプリカの収集処理が古いデータを読む | `LagTimeInMinutes` と `Healthy` にアラームを設定する |
| ボリュームのクォータ（491 など）に到達する | 新しいクローンやボリュームの作成が失敗する | クローンを数え、試験ごとにクローンを 1 つ使い回す |

## 導入手順

1. 連携先に対してパターン A を動かします。実測済みの基準です。
2. バケットの機能が必要なら、Hub の確認手順（`get-object`、`copy-object`、コピーが 403 なら `put-object`）を自分のアカウントで実行します。そのうえで 1 つの SVM でパターン B を 1 日動かし、コピー元とバケットのファイル一覧、サイズ、ハッシュを比べます。
3. パターン C1 では、FSx API かコンソールでクローンを作り、アクセスポイントを付け、ローテート済みファイルを 1 つ読みます。Hub の測定は 1 つのファイルシステムです。自分の環境で確かめます。
4. パターン C3 では、ONTAP で SnapMirror 宛先をマウントし、アクセスポイントを付け、転送が動いている間にローテート済みファイルを 1 つ読みます。
5. 手動の実行が成功したら、スナップショット、クローン、リレーションシップを CloudFormation で定義します。

## よくある質問

**サーバーサイドコピーで、スケジュール起動は不要になりますか。** 不要にはなりません。アクセスポイントはイベントを出さないため、コピーごとに何かが起動する必要があります。

**アクセスポイントからバケットへのサーバーサイドコピーは、今動きますか。** AWS は記載しています。Hub は 2026-12-21 に 403 を測定し、2027-01-01 に Client Access Patterns リポジトリでの再実行も 403 でした（1 つの環境、各操作 1 回）。自分のアカウントで確認手順を実行してください。

**`aws s3 mv` で監査ボリュームを空にできますか。** コピー後にコピー元を削除します。監査ボリュームでは `cp` を使い、容量の管理は ONTAP のローテーションに任せます。

**FlexClone はバックアップですか。** いいえ。分割するまでは親のブロックに依存します。保護にはバックアップまたは SnapMirror を使います。

**クローンは S3 アクセスポイント使用時のボリューム数の上限に数えられますか。** Quotas のページはボリュームを数え、クローンはボリュームです。ページはクローンを別に挙げていません。

**クローンや SnapMirror 宛先にアクセスポイントを付けられますか。** Hub と姉妹リポジトリの測定では付けられました（各 1 つのファイルシステム）。宛先は ONTAP でマウントする必要があります。

**これらのリソースで、収集経路の選択は変わりますか。** 変わりません。その判断は Hub にあり、このページはそのあとから始まります。

## この文書が扱わないことと理由

| 項目 | 理由 |
|------|------|
| このリポジトリ自身の環境での各パターンの実行 | このページは Hub と姉妹リポジトリの測定を対応づけたもので、このリポジトリでは実行していない（時間） |
| 2027-01-01 より後にアクセスポイントからのコピーの 403 が起きるか、ほかのアカウント・リージョン・世代で起きるか | どちらの記録も `ap-northeast-1` の 1 つのファイルシステム。ほかの構成のファイルシステムで確認手順を再実行する必要がある（時間） |
| アカウントやリージョンをまたぐサーバーサイドコピー | 記載があるのは同一リージョンのコピーだけで、Hub の試験は 1 アカウント（範囲外） |
| SnapMirror 宛先をアクセスポイント経由でリージョンをまたいで読むこと | 姉妹リポジトリが測っていない（予算） |
| A と B の価格比較 | 監査データの量に依存し、測っていない（時間） |
| アクセスポイントの CloudFormation リソース | 読んだページでは確認していない（時間） |
| 連携先としての Amazon OpenSearch Service と Amazon Security Lake | このリポジトリに連携がない（範囲外） |

## 一次情報

2027-01-01 に読んだページです。

- [Access point compatibility](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/access-points-for-fsxn-object-api-support.html)
- [Access point restrictions](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/access-point-for-fsxn-restrictions-limitations-naming-rules.html) と [troubleshooting](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/troubleshooting-access-points-for-fsxn.html)
- [Managing volumes](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/managing-volumes.html)、[Creating a snapshot](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/creating-snapshots.html)、[Creating a SnapMirror policy](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/creating-snapmirror-policies.html)
- [Quotas](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/limits.html)
- [What's New 2026-11-23](https://aws.amazon.com/about-aws/whats-new/2026/11/amazon-fsx-for-netapp-ontap-additional-resources/)
- [AWS::FSx::Snapshot](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-fsx-snapshot.md)、[AWS::FSx::SnapmirrorRelationship](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-fsx-snapmirrorrelationship.md)、[AWS::FSx::Volume OntapConfiguration](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-properties-fsx-volume-ontapconfiguration.md)
- [DescribeSnapmirrorRelationships](https://docs.aws.amazon.com/fsx/latest/APIReference/API_DescribeSnapmirrorRelationships.html) と [CreateCloneConfiguration](https://docs.aws.amazon.com/fsx/latest/APIReference/API_CreateCloneConfiguration.html)
- [FSx の CloudTrail ログ](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/logging-using-cloudtrail-win.html)
- [CloudWatch Logs の syslog 取り込み](https://aws.amazon.com/about-aws/whats-new/2026/06/amazon-cloudwatch-syslog-ingestion/)

## 読んだ Hub と姉妹リポジトリの記録

各リポジトリの `origin/main` から 2027-01-01 に読みました。

- Client Access Patterns、[アクセスポイントからのコピーの再実行](https://github.com/Yoshiki0705/FSx-for-ONTAP-S3AccessPoints-Client-Access-Patterns/blob/main/benchmarks/records/2027-01-01-ap-to-bucket-copy-recheck.md)（2027-01-01 測定）
- Hub、[アクセスポイントからのコピーが 403 になった記録](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/data-utilization/notes/access-point-to-bucket-copy-denied.md)（2026-12-21 測定）
- Hub、[サーバー側コピーを使う用途と使わない用途](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/data-utilization/notes/s3-access-points-server-side-copy-use-cases.md)（2026-11-24 測定）
- Hub、[クローンとアクセスポイントのアタッチ時間](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/data-utilization/notes/a-console-clone-attaches-s3-access-points-in-minutes.md)（2026-11-22 と 2026-12-20 測定）
- Hub、[複製先を S3 API で読む](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/data-utilization/notes/serving-a-replication-destination-over-s3.md)。[Lakehouse Integrations の記録](https://github.com/Yoshiki0705/FSx-for-ONTAP-Lakehouse-Integrations/blob/main/docs/en/s3ap-flexcache-snapmirror-considerations.md)（英語）を引いています

## 関連文書

- [アーキテクチャ](architecture.md)、[アーキテクチャ進化（syslog VPCE）](architecture-evolution-syslog-vpce.md)、[イベントソース](event-sources.md)
- [ONTAP 監査設定ガイド](ontap-audit-setup.md)、[S3 Access Points ナレッジベース](s3-access-points-knowledge.md)、[S3 Access Points 仕様](s3ap-fsxn-specification.md)
- [レイクハウス長期保管](lakehouse-long-term-retention.md)、[クロスリージョンレプリケーション](cross-region-replication.md)、[ベンダー比較](vendor-comparison.md)
