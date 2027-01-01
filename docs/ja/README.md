# FSx for ONTAP Observability Integrations

[![CI](https://github.com/Yoshiki0705/FSx-for-ONTAP-Observability-integrations/actions/workflows/ci.yaml/badge.svg)](https://github.com/Yoshiki0705/FSx-for-ONTAP-Observability-integrations/actions/workflows/ci.yaml)
[![OpenSSF Scorecard](https://api.scorecard.dev/projects/github.com/Yoshiki0705/FSx-for-ONTAP-Observability-integrations/badge)](https://scorecard.dev/viewer/?uri=github.com/Yoshiki0705/FSx-for-ONTAP-Observability-integrations)

🌐 **日本語** | [English](../en/README.md)

> Amazon FSx for NetApp ONTAP の監査ログを 9 つの Observability ベンダーへ、さらに EMS イベントと FPolicy ファイル操作をそのうち 9 ベンダーへ（うち 3 経路が E2E 検証済み）、EC2 不要で配信するサーバーレスパターン集。FSx for ONTAP S3 Access Points 経由。AWS + ストレージ運用チーム向けコミュニティリファレンス実装。ベンダーごとの内訳は[テレメトリ経路のカバレッジ](#テレメトリ経路のカバレッジ)を参照。

## はじめ方

やりたいことに近いカテゴリの表から、最初に開くページを選んでください。方式がまだ決まっていなければ、最初の表から始めます。

### 方式の決定

| やりたいこと | ガイド | 所要時間 |
|---|---|---|
| **そもそも FSx for ONTAP をどう監視するか決める** — 方式が未決の場合 | [Adoption Playbook — 可観測性](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/observability/README.md) | 10 分 |

### CloudWatch による監視の構築

どちらの経路も CloudWatch のダッシュボードとアラームを作ります。選ぶ基準はインフラの管理方法で、既に Terraform で state を持っているなら Terraform、スタックや StackSets でデプロイしているなら CloudFormation です。CloudFormation テンプレートがあるのはダッシュボードと容量アラーム（T1）、Qtree クォータ（T2 の一部）、ログアラーム（T3）で、SnapMirror のコレクターと SSD 自動拡張のサンプル（T4）は Terraform にしかありません。どちらを選んでも、監査ログを CloudWatch Logs へ届ける syslog の配信経路は CloudFormation テンプレートです。

| やりたいこと | ガイド | 所要時間 |
|---|---|---|
| CloudWatch による FSx for ONTAP の監視を Terraform で設定 | [Terraform による監視の展開ガイド](terraform-monitoring-guide.md)（[モジュールの一覧](terraform-monitoring-guide.md#モジュールの一覧)・[推奨する展開の順序](terraform-monitoring-guide.md#推奨する展開の順序)・[確認済みの範囲と未確認の範囲](terraform-monitoring-guide.md#確認済みの範囲と未確認の範囲)） | — |
| CloudWatch による FSx for ONTAP の監視を CloudFormation で設定 | [監視設計の「CloudWatch による監視」](monitoring-design.md#cloudwatch-による監視)（[性能・容量ダッシュボード](monitoring-design.md#性能容量ダッシュボード)・[Qtree 単位のクォータ監視](monitoring-design.md#qtree-単位のクォータ監視)・[ログベースアラーム](monitoring-design.md#ログベースアラーム)） · [監査ログの配信経路のセットアップガイド](syslog-vpce-setup-guide.md) | — |

### ベンダーへのログ配信

| やりたいこと | ガイド | 所要時間 |
|---|---|---|
| パイプラインを E2E で検証（初回） | [最小テストパス](quick-start-minimum.md) | 15 分 |
| ベンダー統合を本番デプロイ | [デプロイガイド](deployment-guide.md) | 30 分 |
| 複数バックエンドにリダクション付きルーティング | [OTel Collector のセットアップガイド](../../integrations/otel-collector/docs/ja/setup-guide.md) · [ルーティングとフィルタリングの例](../../integrations/otel-collector/docs/ja/routing-filtering-examples.md) | 45 分 |

> **ワンコマンドセットアップ**: `bash integrations/<vendor>/scripts/setup-full-observability.sh`

### セキュリティ対応と管理

| やりたいこと | ガイド | 所要時間 |
|---|---|---|
| ランサムウェアにストレージ層で対応 | [自動インシデント対応](automated-response-guide.md) | 20 分 |
| EMS Webhook 経由で届いた ARP（Autonomous Ransomware Protection）のアラートに対応 | [ARP インシデント対応ガイド](arp-incident-response-guide.md) | — |
| リアルタイムのファイル操作（FPolicy）を転送し、パイプラインを運用 | [FPolicy 運用ガイド](fpolicy-operational-guide.md) | — |
| S3 Access Points 経由のアクセス（アプリケーションや AI エージェント）を、監査ログと FPolicy がどこまで記録するか確認 | [S3 Access Points の監視カバレッジ](s3ap-monitoring-coverage-implications.md) | — |
| 監査ログを標準 S3 バケットへコピーするか判断（Object Lock、バージョニング、ライフサイクル） | [監査ログの出力先別の統合](audit-log-integration-by-destination.md) | — |
| 監査ログの保存期間と証跡を ISMAP、FISC、SOC 2 に対応づける | [保存期間ポリシーの対応表](retention-policy-matrix.md) · [コンプライアンス証跡パック](compliance-evidence-pack.md) | — |
| ブラウザ GUI で FSx for ONTAP を管理（AWS ネイティブが既定） | [セルフホスト Management Console のセットアップガイド](../../management-console/docs/ja/setup-guide.md) · [Amplify Gen2 ファイルポータル（姉妹リポジトリ）](https://github.com/Yoshiki0705/FSx-for-ONTAP-S3AccessPoints-Serverless-Patterns/tree/main/solutions/amplify-portal) · [管理プレーンの Decision Tree](decision-tree-management-monitoring.md) | 30 分 |

> **GUI 経路は AWS ネイティブが既定**: 本プロジェクトの既定の GUI 選択肢は AWS ネイティブです — セルフホストの [Management Console](../../management-console/)（Cognito/IAM）と、姉妹リポジトリで構築された [Amplify Gen2 ファイルポータル](https://github.com/Yoshiki0705/FSx-for-ONTAP-S3AccessPoints-Serverless-Patterns/tree/main/solutions/amplify-portal)。NetApp Console は、既に NetApp SaaS を利用しているチームに適した代替手段として有効です。それぞれにトレードオフがあり、ネイティブ側は自分でデプロイ・運用するアプリ、NetApp Console はマネージド SaaS です。選び方は [管理プレーンの Decision Tree](decision-tree-management-monitoring.md) を参照してください。

### パートナー PoC

| やりたいこと | ガイド | 所要時間 |
|---|---|---|
| パートナー PoC を成功基準付きで実施 | [PoC 成功基準](poc-success-criteria.md) · [Solution Brief](partner-solution-brief.md) | — |

## 本リポジトリが答えるものと答えないもの

本リポジトリは 2 つで対をなす構成の**実装側**です。テレメトリ経路を*どう作り、どう運用するか*に、
テンプレート・ハンドラ実装・実環境での実測値で答えます。*その経路を選ぶべきか*には答えません。
選択にはトレードオフがあり、ここに置くと 1 つの経路を実装しているリポジトリが他の経路を裁定する
形になります。

| 問い | 答えのある場所 |
|------|--------------|
| 監査ログ / EMS イベント / FPolicy ファイル操作を自分のプラットフォームへ届ける方法 | **ここ。**[デプロイガイド](deployment-guide.md) |
| CloudWatch の監視設計を Terraform で展開する手順と順序 | **ここ**。[Terraform による監視の展開ガイド](terraform-monitoring-guide.md) |
| 最初に壊れるものと、実際にかかった費用 | **ここ**。環境と日付つきの実測 — [S3 AP スループット](s3ap-throughput-benchmark.md)、[コストモデル](cost-model.md) |
| どの収集経路が自分の制約に合うか（CloudWatch / Harvest + Prometheus / SaaS / ONTAP REST） | [Adoption Playbook — 可観測性](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/observability/README.md) |
| 監査ベースの可観測性の限界（採用を決める前に知るべきもの） | Playbook。**監査ログの保存先が枯渇するとクライアントアクセスが停止する**（監視の劣化ではない）ことを含む |
| 容量・性能・セキュリティガバナンス・ブロックストレージの設計判断 | Playbook のドメイン別。本リポジトリは可観測性のみ |
| そもそも FSx for ONTAP が適切なストレージサービスか | Playbook。本リポジトリが答えられる立場にある問いではありません |

**何も決まっていない状態から読む順序**: Playbook で経路を選び、選んだ経路の実装を取りにここへ
戻る。ここにあるものの 8 割程度は、その選択が済んでから初めて意味を持ちます。

> **根拠の分担**: ここでの主張は環境を明記した実行に基づき、そうでないものはそう明記しています。
> Playbook の可観測性モジュールは全体が `documented` で、ベンダーおよび AWS のドキュメントを出典と
> し、著者による実測は含みません。**拠点をまたぐ**収集構成はどちらの側でも測定しておらず、双方が
> そう書いています。

## アーキテクチャ

```
               ┌─────────────────────────────────────────────────┐
               │              FSx for ONTAP                      │
               │  audit volume ──► S3 Access Point (S3 API)      │
               └────────┬──────────────┬──────────────┬──────────┘
                        │              │              │
            監査ログ (poll)      EMS (webhook)   FPolicy (TCP)
                        │              │              │
                        ▼              ▼              ▼
              EventBridge       API Gateway      ECS Fargate
              Scheduler              │           → SQS
                   │                 │              │
                   ▼                 ▼              ▼
               Lambda ──────────► ベンダー API / OTel Collector
```

**トリガーモデル**: AWS は FSx for ONTAP S3 Access Points で `GetBucketNotificationConfiguration` を非対応と記載しているため、本プロジェクトは S3 Event Notifications を前提にしません。代わりに EventBridge Scheduler ポーリング + SSM チェックポイントを使用。詳細は [アーキテクチャ](architecture.md) を参照。

<details><summary>📂 対応ベンダー一覧（14 統合）</summary>

| ベンダー | ステータス | 配信方式 |
|--------|--------|------|
| [Datadog](../../integrations/datadog/docs/ja/setup-guide.md) | ✅ E2E 検証済み | Logs API v2 via Lambda |
| [New Relic](../../integrations/new-relic/docs/ja/setup-guide.md) | ✅ E2E 検証済み | Log API v1 via Lambda |
| [Splunk (Serverless)](../../integrations/splunk-serverless/docs/ja/setup-guide.md) | ✅ E2E 検証済み | HEC via Lambda |
| [OTel Collector](../../integrations/otel-collector/docs/ja/setup-guide.md) | ✅ E2E 検証済み | ベンダーニュートラル OTLP/HTTP（マルチバックエンド） |
| [Grafana Cloud](../../integrations/grafana/docs/ja/setup-guide.md) | ✅ E2E 検証済み | OTLP Gateway（Loki フォールバック） |
| [Elastic](../../integrations/elastic/docs/ja/setup-guide.md) | ✅ E2E 検証済み | Bulk API |
| [Dynatrace](../../integrations/dynatrace/docs/ja/setup-guide.md) | ✅ E2E 検証済み | Log Ingest API v2 |
| [Sumo Logic](../../integrations/sumo-logic/docs/ja/setup-guide.md) | ✅ E2E 検証済み | HTTP Source |
| [Honeycomb](../../integrations/honeycomb/docs/ja/setup-guide.md) | ✅ E2E 検証済み | Events Batch API |
| [CrowdStrike Falcon LogScale](../../integrations/crowdstrike/docs/ja/setup-guide.md) | ✅ HEC 検証済み | Splunk HEC 互換 |
| [セルフホスト Management Console](../../management-console/docs/ja/setup-guide.md) | ✅ 検証済み | AWS ネイティブ GUI（Cognito/IAM）— **既定の GUI 経路** |
| [NetApp Console<!-- allow:naming -->](../../integrations/netapp-console/)（英語） | ✅ 検証済み | GUI 管理（SaaS）— 既存 NetApp SaaS 利用チーム向けの代替 |
| [自動インシデント対応](automated-response-guide.md) | ✅ E2E 検証済み | ストレージ層 block/snapshot |
| [Mackerel](../../integrations/mackerel/docs/ja/setup-guide.md) | ✅ E2E 検証済み（2026年7月18日、β期間中） | OTLP/HTTP ログ |

> AWS ネイティブの **GUI/ファイル管理** の既定は、セルフホストの [Management Console](../../management-console/) と、姉妹リポジトリで実装された [Amplify Gen2 ファイルポータル](https://github.com/Yoshiki0705/FSx-for-ONTAP-S3AccessPoints-Serverless-Patterns/tree/main/solutions/amplify-portal)（React + Amplify Gen2、Cognito 認証、S3 Access Points を介した参照・処理・閲覧）です。本リポジトリ自身の [integrations/amplify-portal/](../../integrations/amplify-portal/) 監査相関モジュールはそのアプリを参照しますが、**まだ E2E 検証は済んでいません**。

### テレメトリ経路のカバレッジ

FSx for ONTAP は 3 種類のテレメトリを出力し、それぞれ専用のハンドラが必要です。
監査ログは全ベンダーで対応済みかつ検証済みです。EMS と FPolicy のハンドラは 9 ベンダー
分ありますが、実際にベンダーアカウントへ届くところまで確認できているのはそのうち 3 経路
だけです。そのためこの表では「実装済み」と「検証済み」を別の記号で区別しています。

| ベンダー | 監査ログ | EMS イベント | FPolicy ファイル操作 |
|----------|:--------:|:------------:|:--------------------:|
| [Datadog](../../integrations/datadog/docs/ja/setup-guide.md) | ✅ | ✅ | ✅ |
| [OTel Collector](../../integrations/otel-collector/docs/ja/setup-guide.md) | ✅ | ✅ | ✅ |
| [Grafana Cloud](../../integrations/grafana/docs/ja/setup-guide.md) | ✅ | ✅ | ✅ |
| [Splunk (Serverless)](../../integrations/splunk-serverless/docs/ja/setup-guide.md) | ✅ | 🔧 | 🔧 |
| [New Relic](../../integrations/new-relic/docs/ja/setup-guide.md) | ✅ | 🔧 | 🔧 |
| [Elastic](../../integrations/elastic/docs/ja/setup-guide.md) | ✅ | 🔧 | 🔧 |
| [Dynatrace](../../integrations/dynatrace/docs/ja/setup-guide.md) | ✅ | 🔧 | 🔧 |
| [Sumo Logic](../../integrations/sumo-logic/docs/ja/setup-guide.md) | ✅ | 🔧 | 🔧 |
| [Honeycomb](../../integrations/honeycomb/docs/ja/setup-guide.md) | ✅ | 🔧 | 🔧 |
| [CrowdStrike Falcon LogScale](../../integrations/crowdstrike/docs/ja/setup-guide.md) | ✅ | — | — |

| 記号 | 意味 |
|:----:|------|
| ✅ | **E2E 検証済み**。テレメトリがベンダー UI に到達することを確認済みで、スクリーンショットまたは記入済みの検証記録（`verification-results-*.md`）があります。 |
| 🔧 | **実装済み・E2E 未検証**。ハンドラと CloudFormation スタックは提供済みでユニットテストも通りますが、その経路について実ベンダーアカウントに対する実行記録がありません。壊れているという意味ではなく、未テストという意味です。 |
| — | **未実装**。その経路のハンドラが存在しません。 |

EMS / FPolicy 列の ✅ の根拠: Datadog（実 ONTAP ファイルシステムに対する検証記録、ステップ
E1〜E4）、Grafana Cloud（スクリーンショット証跡。[検証記録](verification-results-grafana.md)に索引化）、
OTel Collector（検証記録。ただし EMS のステップはローカル Collector に対するサンプル OTLP
ペイロードで実施しており、実 ONTAP の Webhook ではありません）。

🔧 の経路については、各ベンダーの記録が沈黙せず明示しています。例として
[Splunk の記録](verification-results-splunk.md)は、検証済みの監査ログ経路と未記録の
EMS / FPolicy / Firehose 経路を分けて記載しています。

`—` の経路については `scripts/deploy.sh` が該当スタックをスキップして理由を出力します。
プレースホルダ Lambda をデプロイするとイベントを受け取ったうえで全件破棄することになる
ためです。

CrowdStrike は `template-ems.yaml` / `template-fpolicy.yaml` 自体を持たないため、
スキップ対象もありません。現時点で EMS / FPolicy イベントを送る場合は、
[OTel Collector](../../integrations/otel-collector/docs/ja/setup-guide.md) 統合を取り込み口として使い、
LogScale を OTLP エクスポータのバックエンドとして設定してください。

EMS / FPolicy ハンドラを提供する 9 ベンダーは共通の実装を共有しています。`shared/python/ems_event.py`
が API Gateway からの抽出とパーサ委譲、`shared/python/fpolicy_event.py` が SQS の
バッチ管理と `batchItemFailures`、`shared/python/vendor_shipper.py` がリトライ方針・
資格情報キャッシュ・バッチ分割を担当し、各ベンダーはペイロード形式とエンドポイント
だけを提供します。

</details>

<details><summary>⚠️ 制約・注意事項</summary>

| 制約 | 影響 | 回避策 |
|---|---|---|
| S3 Event Notifications は使わない（AWS はアクセスポイントで `GetBucketNotificationConfiguration` を非対応と記載） | アクセスポイントを起点にしたプッシュトリガーは作らない | EventBridge Scheduler ポーリング |
| AD 参加 SVM は S3 AP データ操作に AD DC 到達性が必要 | AD 停止時 `AccessDenied` | 事前 AD 接続性チェック |
| VPC Lambda + Gateway Endpoint は Internet-origin AP でタイムアウトの可能性 | デプロイが無言で失敗 | VPC 外 Lambda または NAT 使用 |
| アクセスポイント経由のアップロードは 1 オブジェクト 50 GiB まで。ダウンロードはそれ以上も可能（AWS、2027-01-01 に確認） | 50 GiB を超えるオブジェクトはアクセスポイント経由では書き込めない | 50 GiB までのオブジェクトはマルチパートアップロード |
| アクセスポイントでは Object Lock、Object Versioning、Object Lifecycle が非対応（AWS の対応表、2027-01-01 に確認） | アクセスポイント経由で読み書きするデータに S3 Object Lock は使えない | ボリューム上のデータの WORM はボリューム単位の機能（SnapLock）。[Adoption Playbook](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/data-protection/notes/snaplock-and-layered-ransomware-readiness.md) を参照。バケット側の選択肢は [監査ログの出力先別の統合](audit-log-integration-by-destination.md) |
| アクセスポイントから標準 S3 バケットへの `CopyObject` と `UploadPartCopy` が、Hub の 2026-12-21 の測定で `403 AccessDenied`（AWS は対応と記載） | その環境では、ボリュームの外へのサーバー側コピーが動かなかった | 既知のエラーで、AWS サポートに問い合わせ済み。`GetObject` で読み、`PutObject` で書く: [パターン B](audit-log-integration-by-destination.md) |

詳細: [S3 AP 仕様](s3ap-fsxn-specification.md) · [デプロイガイド — VPC Endpoint マトリクス](deployment-guide.md)

</details>

<details><summary>📚 ドキュメント・関連リソース</summary>

### ドキュメント

| カテゴリ | 主要ドキュメント |
|----------|--------------|
| はじめに | [前提条件](prerequisites.md) · [ベンダー統合のデプロイ](vendor-deployment-common.md) · [デプロイガイド](deployment-guide.md) · [ONTAP 監査設定](ontap-audit-setup.md) |
| アーキテクチャ | [アーキテクチャ](architecture.md) · [イベントソース](event-sources.md) · [S3 AP 仕様](s3ap-fsxn-specification.md) |
| 運用 | [パイプライン SLO](pipeline-slo.md) · [運用ガイド](operational-guide.md) · [Runbook](runbooks/) |
| セキュリティ | [サイバーレジリエンスマップ](cyber-resilience-capability-map.md) · [自動インシデント対応](automated-response-guide.md) · [データ分類](data-classification.md) |
| エンタープライズ | [マルチアカウント](multi-account-deployment.md) · [クロスリージョン DR](cross-region-replication.md) · [PII リダクション](../../integrations/otel-collector/docs/ja/pii-redaction-cookbook.md) |
| 監視 | [CloudWatch Log Alarm](cloudwatch-log-alarm.md) · [EMS 検知機能](ems-detection-capabilities.md) · [検知ユースケース](detection-use-cases.md) |

<!-- docs-index:start -->

### ドキュメント一覧

このディレクトリの全ドキュメントをカテゴリ別に掲載しています。`shared/scripts/generate-docs-index.py` が単一のカテゴリ表から生成するため、
日本語版と英語版は常に同じ集合を列挙します。

#### はじめに

- [はじめに](getting-started.md)
- [前提条件とリソースデプロイガイド](prerequisites.md)
- [最小テストパス](quick-start-minimum.md)
- [ベンダー統合のデプロイ](vendor-deployment-common.md)
- [デプロイメントガイド — 既存 FSx for ONTAP 環境への統合](deployment-guide.md)
- [ONTAP 監査設定ガイド](ontap-audit-setup.md)

#### アーキテクチャ・リファレンス

- [アーキテクチャ](architecture.md)
- [アーキテクチャ進化: CloudWatch Logs Syslog VPCE による管理監査ログ配信](architecture-evolution-syslog-vpce.md)
- [連携先別の監査ログ連携: S3 Access Points、サーバーサイドコピー、スナップショット、FlexClone](audit-log-integration-by-destination.md)
- [イベントソースガイド](event-sources.md)
- [正規化イベントスキーマ](normalized-event-schema.md)
- [FSx for ONTAP S3 Access Points 仕様書](s3ap-fsxn-specification.md)
- [S3 Access Points for FSx for ONTAP — 知見集](s3-access-points-knowledge.md)
- [ONTAP REST API クイックリファレンス (FSx for ONTAP)](ontap-rest-api-reference.md)

#### 運用

- [運用ガイド](operational-guide.md)
- [Pipeline SLO 定義](pipeline-slo.md)
- [配信保証パターン](delivery-guarantees.md)
- [保持ポリシーマトリクス](retention-policy-matrix.md)
- [PagerDuty エスカレーション連携ガイド](pagerduty-escalation-guide.md)
- [Syslog VPC Endpoint セットアップガイド — FSx for ONTAP 管理監査ログ → CloudWatch Logs](syslog-vpce-setup-guide.md)
- [CloudWatch Log Alarm — FSx for ONTAP 監査ログからのダイレクトアラーム](cloudwatch-log-alarm.md)

#### Runbook

- [Runbook: DLQ リプレイ](runbooks/dlq-replay.md)
- [Runbook: Lambda エラーアラーム](runbooks/lambda-errors.md)
- [Runbook: Checkpoint 滞留](runbooks/checkpoint-stale.md)
- [Runbook: CloudWatch Log Alarm 発火時の対応手順](runbooks/log-alarm-triggered.md)

#### セキュリティ・検知

- [FSx for ONTAP Observability Integrations セキュリティベストプラクティス](security-best-practices.md)
- [セキュリティレビューチェックリスト](security-review-checklist.md)
- [セキュリティ監視 & インシデント対応 — ドキュメントナビゲーション](security-monitoring-index.md)
- [検知ユースケース](detection-use-cases.md)
- [EMS イベント検知機能 — リファレンスガイド](ems-detection-capabilities.md)
- [サイバーレジリエンス機能マップ — NIST CSF 2.0 機能マッピング](cyber-resilience-capability-map.md)
- [EMS Webhook セキュリティガイド](webhook-security.md)

#### 自動インシデント対応

- [自動インシデント対応ガイド — ONTAP REST API によるユーザー/IP ブロック](automated-response-guide.md)
- [自動応答 — セキュリティ & インシデント対応補遺](automated-response-security-addendum.md)
- [ARP（Autonomous Ransomware Protection）インシデント対応ガイド](arp-incident-response-guide.md)
- [検証済みクリーン復旧ポイントガイド — CSF 2.0 RC.RP のギャップを埋める](verified-recovery-point-guide.md)
- [コンテンツレベル PII 分類スキャナー — CSF 2.0 Identify のギャップを埋める](content-classification-scanner.md)

#### FPolicy

- [FPolicy パイプライン — クイックデプロイガイド](fpolicy-quick-deploy.md)
- [FPolicy パイプライン運用ガイド](fpolicy-operational-guide.md)
- [FPolicy 本番アーキテクチャパターン](fpolicy-production-architecture-patterns.md)
- [FPolicy PoC チェックリスト](fpolicy-poc-checklist.md)
- [FPolicy 運用ノート](operational-notes-fpolicy.md)
- [AI エージェントアクセスログ × ONTAP FPolicy 監査ログ 統合パターン](agent-fpolicy-correlation-pattern.md)

#### ガバナンス・コンプライアンス

- [ガバナンスとコンプライアンスに関する考慮事項](governance-and-compliance.md)
- [コンプライアンスエビデンスパックテンプレート](compliance-evidence-pack.md)
- [FSx for ONTAP 監査ログのデータ分類ガイド](data-classification.md)
- [データレジデンシーマトリクス](data-residency.md)

#### エンタープライズ・スケール

- [AWS Organizations を使用したマルチアカウントデプロイ](multi-account-deployment.md)
- [監査ログ DR のためのクロスリージョンレプリケーション](cross-region-replication.md)
- [FSx for ONTAP 監査ログの Lakehouse 長期保管パターン](lakehouse-long-term-retention.md)
- [レイクハウス監視パターン](lakehouse-monitoring-patterns.md)

#### ストレージ統合パターン

- [FSx for ONTAP によるオブザーバビリティ基盤ストレージの統合](observability-storage-patterns/README.md)
- [パターン1: MQTT → 時系列 DB → ライブダッシュボード](observability-storage-patterns/pattern-1-mqtt-tsdb-live-dashboard.md)
- [パターン2: Prometheus + remote-write](observability-storage-patterns/pattern-2-prometheus-remote-write.md)
- [パターン3: マネージド IoT → Timestream](observability-storage-patterns/pattern-3-managed-iot-timestream.md)
- [パターン4: Kafka + OTel Collector + 時系列 DB](observability-storage-patterns/pattern-4-kafka-otel-collector.md)
- [パターン5: 組み込み/列指向 時系列 DB(QuestDB、ClickHouse、TimescaleDB)](observability-storage-patterns/pattern-5-embedded-columnar-tsdb.md)
- [オブザーバビリティ基盤ストレージのためのオンプレミス/マルチクラウド ONTAP 事例集](observability-storage-patterns/onprem-and-fsxn-case-studies.md)

#### パイプライン検証記録

- [検証記録テンプレート(パイプラインパターン)](observability-storage-patterns/verification/verification-record-template.md)
- [検証記録: パターン 1(MQTT → InfluxDB → Grafana Live)](observability-storage-patterns/verification/verification-results-pattern-1.md)
- [検証記録: パターン 2(Prometheus + remote_write)](observability-storage-patterns/verification/verification-results-pattern-2.md)
- [検証記録: パターン 3(マネージド IoT → S3/分析テール)](observability-storage-patterns/verification/verification-results-pattern-3.md)
- [検証記録: パターン 4(Kafka + AutoMQ WAL-on-FSx-for-ONTAP)](observability-storage-patterns/verification/verification-results-pattern-4.md)
- [検証記録: パターン 5(QuestDB / TimescaleDB)](observability-storage-patterns/verification/verification-results-pattern-5.md)

#### アプローチの選択

- [Amazon FSx for NetApp ONTAP の監視設計](monitoring-design.md)
- [Terraform で FSx for ONTAP の CloudWatch 監視を構成する](terraform-monitoring-guide.md)
- [Amazon FSx for NetApp ONTAP の監視のためのサイジングとヘッドルーム](sizing-and-headroom.md)
- [Amazon FSx for NetApp ONTAP の監視を起点にした容量自動化](capacity-automation.md)
- [Amazon FSx for NetApp ONTAP の T4 ガード付き SSD 自動拡張の実装設計](capacity-automation-t4-design.md)
- [FSx for ONTAP 管理・監視 Decision Tree](decision-tree-management-monitoring.md)
- [AWS ネイティブ代替マトリクス — System Manager / Workload Factory / DII](native-alternative-matrix.md)
- [ベンダー比較](vendor-comparison.md)
- [re:Invent 2026 期間のオブザーバビリティ関連アップデートと、このリポジトリへの影響](reinvent-2026-observability-updates.md)
- [EC2 ベースパターンとサーバーレスパターンの比較](ec2-comparison.md)
- [既存監査ツールとの共存ガイド](existing-audit-tool-coexistence.md)
- [ファイルアクセス監査ログ — フォーマット比較 & アーキテクチャ選択肢](file-access-audit-format-comparison.md)
- [ONTAP System Manager GUI 操作ガイド](system-manager-gui-guide.md)
- [Observability 統合補遺 — 高度なパターン & リファレンス](observability-integration-addendum.md)

#### コスト

- [コストモデル — Direct Send vs Collector vs Firehose](cost-model.md)
- [コスト検証: 見積もり vs 実績](cost-validation.md)
- [S3 Access Point 読み取りスループットベンチマーク](s3ap-throughput-benchmark.md)

#### パートナー・ワークショップ

- [パートナーソリューション概要: FSx for ONTAP サーバーレス Observability](partner-solution-brief.md)
- [パートナー FAQ: FSx for ONTAP Observability Integrations](partner-faq.md)
- [PoC 成功基準](poc-success-criteria.md)
- [PoC 提案テンプレート: FSx for ONTAP Observability 統合](poc-proposal-template.md)
- [ワークショップアジェンダ: FSx for ONTAP サーバーレス Observability](workshop-agenda.md)
- [Workshop Hands-On Guide（半日、3.5 時間）](workshop-hands-on-half-day.md)

#### デモ・スクリーンショット

- [デモシナリオ集](demo-scenarios.md)
- [自動応答デモ手順書](demo-automated-response.md)
- [ARP インシデント対応 デモ手順書](demo-arp-incident-response.md)
- [コンテンツ分類スキャナー デモ手順書](demo-content-classification.md)
- [EMS/FPolicy スクリーンショット撮影ガイド](screenshot-capture-guide-ems-fpolicy.md)

#### 検証結果

- [Datadog 統合 動作確認結果](verification-results-datadog.md)
- [Splunk Serverless 統合 動作確認結果](verification-results-splunk.md)
- [OTel Collector 統合 E2E 検証結果](verification-results-otel-collector.md)
- [Grafana Cloud 統合 動作確認結果](verification-results-grafana.md)
- [New Relic 統合 動作確認結果](verification-results-new-relic.md)
- [Elastic 統合 動作確認結果](verification-results-elastic.md)
- [Dynatrace 統合 動作確認結果](verification-results-dynatrace.md)
- [Sumo Logic 統合 動作確認結果](verification-results-sumo-logic.md)
- [Honeycomb 統合 動作確認結果](verification-results-honeycomb.md)
- [EMS/FPolicy E2E 動作確認結果](verification-results-ems-fpolicy.md)
- [Create an event per candidate, deleting the ones that succeed to leave the cluster as found](verification-results-fpolicy-s3ap-and-session.md)
- [CloudWatch 監視の動作確認結果（ダッシュボードテンプレート、Terraform モジュール、Qtree クォータ監視）](verification-results-cloudwatch-monitoring.md)
- [support-inquiry-s3ap-audit-coverage](support-inquiry-s3ap-audit-coverage.md)
- [s3ap-monitoring-coverage-implications](s3ap-monitoring-coverage-implications.md)

#### プロジェクト

- [CI ポリシーと品質ゲート](ci-policy.md)

<!-- docs-index:end -->
### 関連リポジトリ

| リポジトリ | 説明 |
|-----------|------|
| [FSx-for-ONTAP-S3AccessPoints-Serverless-Patterns](https://github.com/Yoshiki0705/FSx-for-ONTAP-S3AccessPoints-Serverless-Patterns) | FPolicy パイプライン含む 17 業界ユースケース — [Amplify Gen2 ファイルポータル](https://github.com/Yoshiki0705/FSx-for-ONTAP-S3AccessPoints-Serverless-Patterns/tree/main/solutions/amplify-portal)（NAS データ向け AWS ネイティブ GUI）を含む |
| [FSx-for-ONTAP-Lakehouse-Integrations](https://github.com/Yoshiki0705/FSx-for-ONTAP-Lakehouse-Integrations) | S3 AP 経由の Data Lake / Lakehouse 統合 |
| [FSx-for-ONTAP-Agentic-Access-Aware-RAG](https://github.com/Yoshiki0705/FSx-for-ONTAP-Agentic-Access-Aware-RAG) | Bedrock によるアクセス制御対応 Agentic RAG |
| [FSx-for-ONTAP-Adoption-Playbook — 可観測性](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/observability/README.md) | **どの収集経路を選ぶか**。作り始める前に読むもの |

最後のリンクはモジュールのハブで、個別ノートではありません（ノートは改名されます）。リンク先は
ハブの日本語ページで、[英語版](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/en/domains/observability/README.md)もあります。経路を
決めていない段階なら先に読んでください。本リポジトリが実装するのは 4 経路のうちの 1 つ
（すでに運用している可観測性プラットフォームへログを送る形）であり、それが全ての状況で最適だと
主張するものではありません。ハブには、転送経路を動かし始めてから現れる制約も記録されています。
**監査ログの保存先が枯渇するとクライアントアクセスが停止します**（監視の劣化ではなく停止です）、
SMB アクセス監査はオブジェクトごとに最初の読み取りと最初の書き込みしか記録しない、p99 レイテンシは
CloudWatch のボリュームメトリクスからは導出できない、の 3 点です。

### 記事

- [AWS Blog: FSx for ONTAP + Splunk 監査](https://aws.amazon.com/jp/blogs/news/auditing-user-and-administrative-actions-on-amazon-fsx-for-netapp-ontap-using-splunk/)（EC2 アプローチ — 本プロジェクトは EC2 不要の代替）

</details>

<details><summary>🔧 開発者向け</summary>

```bash
npm install                  # Install dependencies
npm test                     # TypeScript tests
python -m pytest integrations/*/tests/ shared/lambda-layers/ems-parser/tests/ -v  # All Python tests
cfn-lint integrations/*/template.yaml   # Validate CloudFormation
```

| 項目 | 内容 |
|------|------|
| 技術スタック | CloudFormation (YAML) · Terraform（[Terraform による監視の展開ガイド](terraform-monitoring-guide.md)、[ダッシュボードのモジュール](../../terraform/fsxn-monitoring-dashboard/README.ja.md)、[カスタムメトリクスのモジュール](../../terraform/fsxn-ontap-custom-metrics/README.ja.md)、[ログアラームのモジュール](../../terraform/fsxn-log-alarm/README.ja.md)、[SSD 自動拡張のモジュール](../../terraform/fsxn-ssd-auto-increase/README.ja.md)） · Python 3.12 Lambda · TypeScript · GitHub Actions CI |
| コントリビュート | [CONTRIBUTING.md](../../CONTRIBUTING.md)（英語）参照 |
| 変更履歴 | [CHANGELOG.md](../../CHANGELOG.md)（英語）参照 |
| ロードマップ | [ROADMAP.md](../../ROADMAP.md)（英語）参照 |

</details>

## License

MIT

---

🌐 **日本語** | [English](../en/README.md)
