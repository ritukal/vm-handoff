# vm-handoff

複数のエージェントが同じ案件を扱うとき、引き継ぎ候補を正本のスナップショットから判定する読み取り専用ツールです。すべての結果で `executable=false` を返します。担当の変更、通信、ファイルへの書き込みは行いません。

## 動かし方

Python 3.10 以上。追加依存はありません。リポジトリ直下で実行します。

```sh
python -B -m unittest -v
python -B -c "import json; from pathlib import Path; from handoff import evaluate; data = json.loads(Path('examples/example.json').read_text(encoding='utf-8')); print(evaluate(**data, now='2025-01-01T00:03:00Z'))"
```

固定日時の例は `proposed` を返します。CLI の `python -B handoff.py` は標準入力から UTF-8 JSON（BOM 可）を読み、標準出力に UTF-8 JSON を返します。現在時刻で判定するため、固定例を直接渡すと古い観測として保留になります。終了コードは `proposed` が 0、それ以外が 2 です。

## 入力と判定

`evaluate(claims, limits, observation, now=None)` に [入力例](examples/example.json) と同じ構造を渡します。日時はタイムゾーン付き ISO 8601 です。

- `claims.claims` は正本の全件。案件 ID の重複、引き継ぎ記録、進捗と次の行動、リースを確認します。作業中の担当は、リースが切れても自動で交代しません。
- `limits.seats` は担当者ごとの観測。元担当には案件更新以降の停止記録を求めます。候補には空き状況と利用枠の確認を求めます。観測の上限は60分です。
- `observation` は信頼済みの取得側が生成します。正本を直接かつ全件取得した場合に `source=direct:claims.json`、`complete=true` を設定し、取得日時 `read_at`（5分以内）、案件 ID、別途適格性を確認した候補者を渡します。
- `receipt` は候補者本人の受領を上流で認証して生成します。案件 ID、候補者、対象レコードの `updated` と一致する版、案件更新以降かつ5分以内の受領日時が必要です。**レビュー返信は担当引受の証拠にしません。**

この関数は署名、本人性、取得経路を検証しません。信頼できる取得経路を確認できない場合は `observation=None` を渡します。受領の真正性を確認できない場合は `receipt` を省きます。自由入力の自己申告を信頼済みの情報として渡さないでください。

| 状態 | 意味 |
| --- | --- |
| `hold` | 条件不足のため保留 |
| `await_ack` | 候補者本人の受領待ち |
| `proposed` | 受領済み。更新前の再確認へ進める候補 |

## 更新直前に再読し、競合時は停止する

担当更新を行う別の仕組みでは、正本の再読と案件の版、元担当、期限、候補者、受領、実行権限の確認を、同じロック内または条件付き更新で行います。同一作業に別 ID が付く場合は、業務キーの一意性も更新側で確認します。競合を検出したらその更新を停止し、最新の正本から再判定します。更新の成否が不明なら再送せず、正本で確認します。新担当の記録を確認してから作業に着手します。

## English summary

vm-handoff evaluates a trusted task snapshot and an authenticated acceptance record. It returns `hold`, `await_ack`, or `proposed`, always with `executable=false`. A review reply does not establish acceptance. Re-read the authoritative record before updating it, use locking or a conditional write, and stop on conflicts. Requires Python 3.10+ and uses only the standard library.

MIT licensed.
