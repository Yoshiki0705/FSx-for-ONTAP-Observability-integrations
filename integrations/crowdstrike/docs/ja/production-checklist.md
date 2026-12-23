# CrowdStrike Falcon LogScale 統合: 本番チェックリスト

🌐 **日本語** (このページ) | [English](../en/production-checklist.md)

FSx for ONTAP から LogScale への配信を、試用から本番へ移す前に使うチェックリストです。各項目は、2026-12-23 時点の `origin/main` にある `integrations/crowdstrike/lambda/handler.py` と `integrations/crowdstrike/template.yaml`、または引用した LogScale のページと照らして書いています。このリポジトリでは実際の LogScale への取り込みを確認していません（有料ライセンスが必要です。[README](../../README.md) を参照）。そのため、どの項目も LogScale に対して通しで実行した結果ではありません。

Datadog 向けは [Datadog 本番チェックリスト](../../../datadog/docs/ja/production-checklist.md)、構築手順は[セットアップガイド](setup-guide.md)を参照してください。

## 最初の配信の前

- [ ] CrowdStrike に、テナントで HEC 取り込みが使えること、1 日の取り込み上限と保持期間を確認する。README には、確認に使った試用版ではデータコネクタが使えなかったと記録しています。
- [ ] 専用のリポジトリと、パーサーを選んだ取り込みトークンを作る。LogScale の HEC ページには、公開エンドポイントでは `index` がトークンのリポジトリと一致している必要があると書かれています（[HEC API](https://library.humio.com/logscale-api/api-ingest-ingest-hec-post.html)）。handler は `INDEX`（テンプレートでは `fsxn_audit`）を送るので、リポジトリ名をそれに合わせるか、パラメータを変えます。
- [ ] トークンを Secrets Manager に保存する。handler は文字列そのもの、または `ingest_token` か `token` キーを持つ JSON を受け付けます（`get_ingest_token`）。
- [ ] トークンのローテーションと緊急の失効の担当者を決める。handler はトークンを Lambda の実行環境の寿命のあいだメモリに保持し（`_token_cache`）、401 や 403 でも再読込しません。シークレットを入れ替えたあと、新しいトークンが使われるのを期待する前に、関数の設定を更新するなどして実行環境を作り直します。
- [ ] 監査イベントを LogScale のエンドポイントへ送ってよいと承認されていることを確認する（データ分類、外向き通信の方針）。

## handler の挙動のうち、判断が要るもの

- [ ] **リクエストのサイズ。** handler は 1 つの監査ファイルの新しいイベントをすべて 1 回の HEC POST で送り、サイズで分割しません。LogScale の HEC ページは応答コードに 413（本文が大きすぎる）を挙げています。これに当たるファイルがあると、毎回の実行がそのファイルで止まります（issue #211 で追跡）。ONTAP の監査ログのローテーションサイズを小さくして、ローテート後のファイルを小さく保ち、`HecFailure` アラームを監視します。
- [ ] **実行の重なり。** テンプレートは予約済みの同時実行数を設定しません。チェックポイントは実行の開始時に読み、終了時に書くので、2 つの実行が重なると同じファイルを 2 回送ることがあります。重複が困る場合は、関数の予約済み同時実行数を 1 にします。
- [ ] **バックログ。** `MaxKeysPerRun`（既定 100、設定できる範囲は 1〜1000）が 1 回の実行で扱うファイル数を制限し、handler はタイムアウトまで残り 30 秒になると新しいファイルを始めません。大きなバックログは複数回の実行で消化されます。スケジュール間隔とタイムアウトが、ファイルの到着の頻度に合うかを確認します。
- [ ] **タイムスタンプ。** handler は、監査レコードのタイムスタンプを解釈できるとき、それを HEC の最上位の `time` に設定します。解釈できないレコードは取り込み時刻で索引されます。
- [ ] **XML の解析。** handler は XML を `defusedxml` ではなく標準ライブラリの `xml.etree.ElementTree` で解析します。バケット内の監査ログの内容を信頼できるかを決めてから、この状態に頼ります。
- [ ] **チェックポイントの名前。** テンプレートのチェックポイントのパラメータ名（`.../last-processed-key`）と説明は今も「キー」と書いていますが、handler が保存するのはレコードのタイムスタンプです（issue #212）。パラメータの値を S3 キーとして読まないでください。

## アラームとダッシュボード

テンプレートは 4 つのアラームを作ります。`AlarmNotificationTopicArn` を設定したときだけ通知します。

| アラーム | メトリクス | 条件 |
|---|---|---|
| `*-errors` | Lambda `Errors` | 10 分間の合計が 5 を超える |
| `*-dlq-depth` | SQS `ApproximateNumberOfMessagesVisible` | 5 分間で 0 を超える |
| `*-hec-failure` | `FSxONTAP/CrowdStrike/Pipeline` の `HecFailure` | 5 分間の合計が 0 を超える |
| `*-delivery-latency` | 同じ名前空間の `DeliveryLatencyMs` | 最大値が 60,000 ms を 2 期間にわたって超える |

- [ ] `AlarmNotificationTopicArn` に、誰かが読むトピックを設定する。
- [ ] ファイルの経過時間やチェックポイントの経過時間にアラームが要るかを決める。handler は `LogFileAgeSeconds` を出力しますが、テンプレートにはそれに対するアラームも、チェックポイントに対するアラームもありません。
- [ ] 失敗を 1 回試す。本番ではないスタックでトークンを無効にし、`HecFailure` が発報し、チェックポイントが進まないことを確認します。

## 復旧

- [ ] [DLQ 再処理ランブック](../../../../docs/ja/runbooks/dlq-replay.md)を読む。DLQ が 14 日間（`MessageRetentionPeriod: 1209600`）保持するのはスケジューラの呼び出し入力で、HEC のペイロードではありません。再処理はポーラーの再実行になります。
- [ ] 何時間の障害から復旧する必要があるかを決め、本番ではないスタックで 1 回予行する。このリポジトリには、その予行の記録はありません。

## 監査ログの保持

- [ ] ONTAP の元の監査ファイルをどこにどれだけ保持するかを、LogScale の保持とは別に決める。そのコピーに S3 Object Lock などの不変化の機能を適用する場合、モードと保持期間は人が選びます。このチェックリストは値を示さず、この操作は元に戻せません。
- [ ] 監査ログの出力先（`vserver audit show` の `-destination`）が、SVM のルートボリュームではなく専用の監査ボリュームであることを確認する（[はじめに](../../../../docs/ja/getting-started.md)）。ルートボリュームの内容が SVM の災害復旧の対象になるかは、ここでは確認していません。配置を決める前に ONTAP のドキュメントで確認してください。監査形式と出力先の選び方は[既存の監査ツールとの共存](../../../../docs/ja/existing-audit-tool-coexistence.md)を参照してください。
