# re:Invent 2026 期間のオブザーバビリティ関連アップデートと、このリポジトリへの影響

🌐 **日本語** (このページ) | [English](../en/reinvent-2026-observability-updates.md)

re:Invent 2026（2026-11-30〜12-04）の前後に、Amazon CloudWatch と Splunk の連携、Amazon FSx for NetApp ONTAP の管理面に関わる告知がいくつか出ました。このページは、それぞれがこのリポジトリの監査ログ配信（FSx for ONTAP → S3 Access Points → Lambda → 各ベンダー）のどこを変えるかを整理します。Splunk への配信経路を見直している人、CloudWatch Logs に集めたログを OpenTelemetry 対応の基盤へ送りたい人を想定しています。

## 結論

- **CloudWatch Logs のサブスクリプションフィルターが OTLP の HTTPS エンドポイントへ直接送れるようになりました。** Splunk Enterprise に Splunk 公式の OTLP 入力アドオンを入れると、Lambda も OTel Collector も挟まずにログが Splunk に入ることを、東京リージョンで確かめました（2026-12-24）。認証は「API キー」方式で、ヘッダー名を `Authorization`、シークレットの値を `Splunk <HEC トークン>` にします。「Bearer トークン」方式では作成時のテスト送信で拒否されました。
- **このリポジトリの監査ログは CloudWatch Logs を通りません。** S3 Access Points から読んだ監査ログを Lambda が HEC へ送ります。サブスクリプションフィルターの経路が使えるのは、ログがすでに CloudWatch Logs にある場合（Lambda 自身のログ、EMS の Webhook を受ける関数のログ、監査ログを一度ロググループへ書く構成）です。HEC へ直接送る既存の経路を置き換えるものではありません。
- **宛先のポートは 443 番だけです。** 検証した 2026-12-24 の AWS のドキュメントは 443 番と 4318 番を許可していましたが、4318 番ではデータが届かず、同じ Splunk の入力を 443 番で公開すると届きました。2026-12-26 に読み直した現行のドキュメントは、443 番だけを許可すると書いています（詳細は「[Splunk への OTLP 配信の検証結果](#splunk-への-otlp-配信の検証結果)」）。
- Splunk SecOps on AWS（ベータ）と CloudWatch Omni の更新は、このリポジトリの実装を変えません。FSx for ONTAP 側の更新（第 3 世代、S3 Access Points のサーバー側コピー、スナップショットと SnapMirror の CloudFormation 対応）は、監査ログの読み取り方を変えません。

## アップデートの一覧

表の「告知の内容」は各告知の本文に基づきます。「このリポジトリへの影響」のうち日付を書いた箇所は、実機で確かめた結果です。

| 告知（掲載日） | 告知の内容 | このリポジトリへの影響 |
|---|---|---|
| [CloudWatch Logs のサブスクリプションフィルターが OTLP での配信に対応](https://aws.amazon.com/about-aws/whats-new/2026/12/cloudwatch-logs-otlp-delivery/)（2026-12） | ログとトレースを OTLP の HTTP エンドポイントへ直接送る。OpenTelemetry 形式でないログは OTLP のログレコードに変換し、ロググループ名とログストリーム名を属性に付ける。中東（バーレーン）と中東（UAE）を除く商用リージョン | CloudWatch Logs にあるログを Splunk へ送る経路が 1 つ増える。Splunk Enterprise と OTLP 入力アドオンの組み合わせで、届くことを確かめた（2026-12-24、`ap-northeast-1`） |
| [Splunk Platform のネイティブな OTLP ログ取り込み](https://www.splunk.com/en_us/blog/platform/expanding-log-ingestion-options-with-opentelemetry.html)（2026-04-30、Splunk のブログ） | Splunk Distribution of OpenTelemetry Collector から OTLP でログを取り込む。受け口は [Splunk Connect for OTLP](https://github.com/splunk/splunk-connect-for-otlp) アドオンで、HEC トークンで認証する | 上の行の受け口になる。アドオンのリポジトリは非推奨で、`signalfx/splunk-otel-collector` の `packaging/otlpinput` へ移るとリポジトリの README が書いている |
| [Splunk SecOps on AWS](https://www.splunk.com/en_us/blog/security/meet-splunk-secops-on-aws.html)（ベータ、re:Invent 期間） | CloudWatch のロググループに対するストリーミング検知、GuardDuty と Security Hub の検出結果の取り込み、OCSF への正規化。一般提供は 2027 年の予定と報道されている | 監査ログを CloudWatch Logs に置く構成なら対象になりうる。ベータのため試していない |
| [CloudWatch Omni にエージェントの実験、コスト、SLO が追加](https://aws.amazon.com/about-aws/whats-new/2026/12/cloudwatch-omni-agent-observability-v2/)（2026-12） | AI エージェントの品質の回帰検出、コストの可視化（プレビュー）、SLO | 影響なし。このリポジトリは AI エージェントを観測していない |
| [CloudWatch が AWS Config の構成アイテムを取り込む](https://aws.amazon.com/about-aws/whats-new/2026/12/cloudwatch-aws-config-items/)（2026-12） | 構成アイテムをロググループへ配信し、Logs Insights や CloudWatch Omni で変更履歴を引く | セキュリティグループや Secrets Manager の変更を、監査ログと同じ CloudWatch Logs で突き合わせられる。試していない |
| [FSx for ONTAP の第 3 世代ファイルシステム](https://aws.amazon.com/about-aws/whats-new/2026/11/amazon-fsx-for-netapp-ontap-third-generation/)（2026-11） | HA ペアあたり最大 18 GB/s、ファイルシステムあたり最大 216 GB/s | 監査ログの書き出し先と読み取り方は変わらない。監査ログの量が増える場合は、[パイプライン SLO](pipeline-slo.md) のバッチ設計を見直す |
| [S3 Access Points で S3 と FSx の間のサーバー側コピー](https://aws.amazon.com/about-aws/whats-new/2026/11/s3-access-points-server-side-copy-fsx/)（2026-11） | `CopyObject` と `UploadPartCopy` で、汎用バケットと FSx のファイルシステムの間をコピーする | 監査ログを S3 バケットへ保管する処理で、ダウンロードとアップロードを省ける可能性がある。試していない |
| [スナップショット、クローン、SnapMirror の Console と CloudFormation 対応](https://aws.amazon.com/about-aws/whats-new/2026/11/amazon-fsx-for-netapp-ontap-additional-resources/)（2026-11） | 従来の ONTAP CLI と REST API に加えて、Amazon FSx の API と CloudFormation から作れる | 自動応答（`shared/python/ontap_response.py`）は ONTAP REST API でスナップショットを取る。挙動は変わらない |

CloudWatch Observations（プレビュー）と CloudWatch Profiles（プレビュー）は、発表を伝える記事はありましたが、AWS の告知本文を見つけられなかったので表に入れていません。

## 経路の選び方

```mermaid
flowchart TD
  A[ログはどこにあるか] -->|FSx for ONTAP の監査ログ<br/>S3 Access Points で読む| B[既存の Lambda → HEC<br/>この README の構成]
  A -->|CloudWatch Logs のロググループ| C{送り先は OTLP を<br/>HTTPS で受けるか}
  C -->|Splunk Enterprise と<br/>OTLP 入力アドオン| D[サブスクリプションフィルターの<br/>OTLP 配信。ポートは 443]
  C -->|HEC だけ| E[Firehose の Splunk 宛先、<br/>または Lambda]
  B --> F{毎秒 1,000 件を超えるか}
  F -->|超える| G[Firehose 経路]
  F -->|超えない| B
```

## Splunk への OTLP 配信の検証結果

### 構成

| 項目 | 値 |
|---|---|
| 日時 | 2026-12-24 15:08〜16:05（日本時間） |
| リージョン | `ap-northeast-1` |
| Splunk | Docker の `splunk/splunk:9.4`（9.4.18）を EC2（t3.large、Amazon Linux 2023）で起動 |
| OTLP の受け口 | Splunk Connect for OTLP v0.4.1。TLS 有効、証明書は Let's Encrypt |
| CloudWatch Logs の操作 | boto3 1.45.8。AWS CLI 2.38.3 と boto3 1.43.93 は `otlpDestination` を持たなかった |
| 送ったログ | `PutLogEvents` で書いた、FSx for ONTAP の監査イベントを模した JSON 1〜2 件。実機の監査ログではない |

Splunk の `SPLUNK_APPS_URL` でアドオンを入れたところ、アドオンのディレクトリには `local/` しか作られず、4318 番では TLS の接続が成立しませんでした。リリースの `.tgz` をコンテナ内で展開し直すと、受け口が起動しました。

### 結果

| 試したこと | 結果 |
|---|---|
| 「API キー」方式、ヘッダー名 `Authorization`、シークレットの値 `Splunk <HEC トークン>`、ポート 443 | 作成時のテスト送信が通り、3 回とも Splunk で検索できた（Splunk を直接公開した 2 回、TLS を終端する中継を挟んだ 1 回） |
| 「Bearer トークン」方式、同じシークレット | `PutSubscriptionFilter` が `InvalidParameterException: Could not deliver test message to HTTP endpoint` で失敗した。CloudWatch Logs は `Authorization: Bearer <値>` を送り、アドオンは `Splunk` 方式を求める |
| 「API キー」方式、ポート 4318 | フィルターの作成は通り、作成時の確認メッセージ（`CWL CONTROL MESSAGE: Checking health of destination OTLP endpoint.`）は Splunk に入った。その後のログは 4 回とも届かず、CloudWatch のメトリクス `DeliveryErrors` に `ErrorType=DESTINATION_UNREACHABLE` が記録された。CloudWatch Logs が送った本文をそのまま `curl` で 4318 番へ送ると、HTTP 200 が返った |

443 番で届いていた時間帯にも、`DeliveryErrors` は 1 分あたり 1〜2 件記録されました。何の送信が失敗したのかは、メトリクスからは分かりませんでした。

![CloudWatch Logs のサブスクリプションフィルターの作成メニュー。OTLP の宛先が 5 番目の選択肢にある](../../integrations/splunk-serverless/screenshots/cwl-otlp-01-create-menu.png)

![OTLP の宛先の作成画面。シグナル、エンドポイント URL、認証方式を選ぶ。URL は example.com に置き換えてある](../../integrations/splunk-serverless/screenshots/cwl-otlp-02-create-form.png)

### Splunk に入ったイベントの形

| Splunk のフィールド | 値 |
|---|---|
| `_raw` | CloudWatch Logs のログメッセージそのもの（例: `{"EventID":4663,"user":"..."}`）。CloudWatch Logs は JSON を解釈しない |
| `aws.log.group.names`、`aws.log.stream.names`、`aws.log.group.arns`、`aws.log.stream.arns` | CloudWatch Logs が付けた resource 属性。インデックス時のフィールドになる |
| `index` | `main`。HEC トークンの既定のインデックス（`fsxn_audit`）は使われなかった |
| `host` | `unknown` |
| `sourcetype`、`source` | `splunk-connect-for-otlp`、`splunk-connect-for-otlp://otlp-connector` |

アドオンは resource 属性 `com.splunk.index` でインデックスを選びます。CloudWatch Logs のサブスクリプションフィルターは追加のヘッダーしか設定できず、resource 属性は足せません。`fsxn_audit` などのインデックスへ振り分けるには、Splunk 側の `props.conf` と `transforms.conf` で `aws.log.group.names` を見て振り分ける必要があります（この設定は試していません。理由: 時間）。このリポジトリの検索例（`index=fsxn_audit`）とダッシュボードは、このままでは使えません。

> **セキュリティに関する補足**: CloudWatch Logs の送信元 IP アドレスの範囲は公開されていないため、受け口のセキュリティグループは 443 番を `0.0.0.0/0` に開けました。受け口を守るのは HEC トークンと TLS だけです。トークンは Secrets Manager に置き、カスタマー管理の KMS キーで暗号化し、シークレットのリソースポリシーとキーポリシーで `logs.amazonaws.com` に読み取りを許可します（AWS 管理キー `aws/secretsmanager` は使えないと [API リファレンス](https://docs.aws.amazon.com/AmazonCloudWatchLogs/latest/APIReference/API_HttpAuthentication.html)にあります）。

> **運用に関する補足**: コンソールの作成画面の追加ヘッダーの欄は「You can add up to 10 more headers」と表示しました。[API リファレンス](https://docs.aws.amazon.com/AmazonCloudWatchLogs/latest/APIReference/API_OtlpDestinationConfiguration.html)の上限は 20 個です。コンソールと API のどちらが正しいかは確かめていません（理由: 時間。11 個以上のヘッダーで作成を試せば判定できる）。

### 測っていないこと

| 項目 | 理由 |
|---|---|
| Splunk Cloud Platform への配信 | 対象外の製品。Splunk Cloud が OTLP の受け口を公開しているかを、Splunk のドキュメントで確認できなかった。トライアルでは HEC の DNS レコードも払い出されない（[Splunk の検証結果](verification-results-splunk.md)） |
| 4318 番で届かなかった理由 | 時間。CloudWatch Logs の側で何が起きているかは利用者から見えない。2026-12-24 に AWS サポートへ問い合わせた。2026-12-26 時点の公開ドキュメントは、許可するポートを 443 番だけに改めている |
| 実機の FSx for ONTAP 監査ログ | 範囲外。このリポジトリの監査ログは CloudWatch Logs を通らない |
| 配信の遅延とスループット | 時間。1〜2 件のイベントしか送っていない |
| Firehose の Splunk 宛先との費用比較 | 時間 |

## よくある質問

**Q. 監査ログの配信をこの経路に切り替えると、監査ログの Lambda は要らなくなりますか。**
A. なりません。FSx for ONTAP の監査ログは S3 Access Points から読む必要があり、CloudWatch Logs に自動では入りません。この経路が使えるのは、ログを CloudWatch Logs に書いてからです。

**Q. Splunk Cloud でも使えますか。**
A. 確かめていません（理由: 対象外の製品。有償のスタックが要る）。サブスクリプションフィルターの送信先は、OTLP を HTTPS の 443 番で受けるエンドポイントで、公開 DNS 名が必要です（2026-12-26 時点のドキュメント）。Splunk Cloud の HEC は HEC の形式を受けます。

**Q. 4318 番を使えますか。**
A. 使えません。2026-12-26 に読んだ[現行のドキュメント](https://docs.aws.amazon.com/AmazonCloudWatch/latest/logs/subscription-concepts.html)は、許可するポートを 443 番だけと書いています。2026-12-24 の検証では、4318 番を許可していた当時のドキュメントに従って設定しても、データは届きませんでした。443 番で受けてください。受け口のホスト側で 443 番を 4318 番へ転送する構成（`iptables` の `REDIRECT`）で、届くことを確かめています。

**Q. Bearer トークン方式を使えるバックエンドはありますか。**
A. `Authorization: Bearer` を受けるバックエンドなら使えます。Splunk の OTLP 入力アドオンは `Splunk` 方式を求めるので、API キー方式で `Authorization` ヘッダーを名指しします。

## 自環境での確認手順

1. Splunk Enterprise に [Splunk Connect for OTLP](https://github.com/splunk/splunk-connect-for-otlp/releases) を入れ、HTTP の受け口（`http_port`）を TLS で公開する。証明書は公開 DNS 名に対して発行する。
2. HEC トークンを作り、`Splunk <トークン>` という平文の値で Secrets Manager にシークレットを作る。カスタマー管理の KMS キーで暗号化し、`logs.amazonaws.com` に `secretsmanager:GetSecretValue` と `kms:Decrypt` を許可する。
3. CloudWatch コンソールでロググループを開き、「Subscription filters」タブの「Create」から「Create OTLP endpoint destination subscription filter」を選ぶ。
4. シグナルは「Logs」だけにし、エンドポイント URL を `https://<ホスト名>:443`、認証を「API key」、ヘッダー名を `Authorization`、シークレットの ARN を入力して「Start streaming」を選ぶ。
5. ロググループにログを書き、CloudWatch のメトリクス `AWS/Logs` の `ForwardedLogEvents`（ディメンション `DestinationType=HTTP_OTLP`）が増えること、Splunk で `source="splunk-connect-for-otlp://*"` を検索してイベントが出ることを確かめる。

## 関連ドキュメント

- [Splunk Serverless 統合 動作確認結果](verification-results-splunk.md)
- [Splunk Serverless 統合 README](../../integrations/splunk-serverless/README.md)
- [ベンダー比較](vendor-comparison.md)
- [OTel Collector 統合 E2E 検証結果](verification-results-otel-collector.md)
- [CloudWatch Logs のサブスクリプションフィルターの考え方（AWS ドキュメント）](https://docs.aws.amazon.com/AmazonCloudWatch/latest/logs/subscription-concepts.html)
- [OTLP で送るログに付く属性（AWS ドキュメント）](https://docs.aws.amazon.com/AmazonCloudWatch/latest/logs/Subscriptions-otlp-attributes.html)
