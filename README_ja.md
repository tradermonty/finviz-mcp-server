# Finviz MCP Server

[English](README.md) | **日本語**

株式・ETFのスクリーニング、ファンダメンタル分析、ニュース、セクター分析、SECファイリング、EDGARデータをAIアシスタントから利用するためのModel Context Protocol（MCP）サーバーです。

**[簡単利用ガイド（日本語）](https://tradermonty.github.io/finviz-mcp-server/html/finviz-mcp-server-usage-guide-ja.html)** · **[Quick Start Guide](https://tradermonty.github.io/finviz-mcp-server/html/finviz-mcp-server-usage-guide-en.html)**

[PyPI](https://pypi.org/project/finviz-mcp-server/) · [インストール手順](#pipxでインストール)

**Claude Desktop（macOS・Windows）** · [MCPBをダウンロード](https://github.com/tradermonty/finviz-mcp-server/releases/download/mcpb-v1.0.1/finviz-mcp-server-1.0.1.mcpb) · [インストール手順](docs/claude-desktop.md#日本語)。以下のpipxの手順はスキップできます。

## 機能

- **48個のMCPツール**：株式/ETFスクリーニング、ファンダメンタル、ニュース、セクター分析、SEC/EDGAR、フィールド探索、カスタム生フィルタ
- **Finviz Elite連携**：CSVエクスポートとクォートデータ
- **株式/ETFの明示的なルーティング**：`type=stocks` / `type=etf` を指定したエクスポート
- **拡張ファンダメンタル項目**：AUM、経費率、NAV、フロー、テクニカル指標など
- **SEC/EDGAR対応**：Finviz SEC一覧とSEC EDGAR API
- **柔軟なカスタムスクリーナー**：Finvizの生フィルタコードを指定可能
- **安全な診断出力**：資格情報をMCP応答やログに出力しない

全ツールのリファレンスは [docs/tools_reference.md](docs/tools_reference.md) を参照してください。

## 必要環境

- Python 3.11以上
- **Finviz Elite契約とAPIキー**（Finvizからのデータ取得に必要）
- EDGAR APIツール5個には `EDGAR_USER_AGENT` が必要（例: `"Your Name your.email@example.com"`）

公開リンクの生成、EDGAR API、フィールド探索はFinvizキーなしで使えます。キー未設定でもサーバーは起動できますが、Finviz呼び出しは明確な認証エラーを返します。

## pipxでインストール

Python 3.11以上と[pipx](https://pipx.pypa.io/stable/installation/)を用意し、[PyPI](https://pypi.org/project/finviz-mcp-server/)からインストールします。Gitや仮想環境の手動作成は不要です。

```bash
pipx install finviz-mcp-server
```

インストール後は、ブラウザで結果を見るなら**無料**、Claudeに銘柄データを取得させるなら**Elite**の手順を選んでください。

コマンドが見つからない場合は `pipx ensurepath` を実行してターミナルを開き直します。PyPI版の更新には `pipx upgrade finviz-mcp-server` を使います。

<details><summary>開発用にソースからインストールする場合</summary>

```bash
git clone https://github.com/tradermonty/finviz-mcp-server.git
cd finviz-mcp-server

python3.11 -m venv venv
source venv/bin/activate  # macOS/Linux
# Windows: venv\Scripts\activate

pip install -e .
```

</details>

## 無料で検索リンクを作る

APIキーは不要です。次の2行を実行してClaude Desktopを再起動します。

```bash
finviz-mcp-server setup --free --client claude-desktop
finviz-mcp-server doctor --free --client claude-desktop
```

> 小型株で配当利回り3%超の銘柄を探したい。build_finviz_screener_url でFinvizのリンクを作って。

返されたリンクをブラウザで開き、適用された条件を確認してください。検索結果はAIに送信されません。一部の条件はElite限定です。既存のAPIキーは保持されます。

## AIエージェント向けスキルとMCPプロンプト

> **バージョン注意:** `install-skill`、`setup --with-skill`、接続時のツール案内、以下のMCPプロンプトは **1.0.2 以降**が必要です。PyPI 1.0.1 には `setup`、`doctor`、`serve`/`run`、`uninstall` のみ含まれます。1.0.1 では、リポジトリの [`skills/finviz-mcp`](https://github.com/tradermonty/finviz-mcp-server/tree/main/skills/finviz-mcp) フォルダを `~/.claude/skills/finviz-mcp`（Claude Code）または `~/.agents/skills/finviz-mcp`（Codex）へコピーして導入し、MCPプロンプトの代わりにツールを直接依頼してください（例: `build_finviz_screener_url`）。

接続時に、サーバーがツールの選び方をクライアントに伝えます（1.0.2+）。[finviz-mcp スキル](skills/finviz-mcp/SKILL.md)を追加すると、検索条件の指定例、複数のツールを使った分析手順、結果を読む際の注意点も参照できます。

**Claude Code** では、次のコマンドでローカルサーバーの登録とスキルの導入ができます。Eliteを使う場合は `--free` を外してください。

```bash
finviz-mcp-server setup --client claude-code --with-skill --free
```

**Codex CLI** では、サーバーが未登録の場合のみ1行目を実行し、2行目でスキルを導入します。

```bash
codex mcp add finviz -- finviz-mcp-server
finviz-mcp-server install-skill --client codex
```

Claude Codeでサーバーを登録済みなら、`finviz-mcp-server install-skill --client claude-code` だけで導入できます。`install-skill` はMCP設定を変更せず、APIキーの入力も不要です。`--dry-run` を付けると書き込む前に導入先を確認できます。

| クライアント | ユーザー別の導入先 | 新しいセッションで試す例 |
| --- | --- | --- |
| Claude Code | `~/.claude/skills/finviz-mcp` | `/finviz-mcp 配当利回り3%超の小型株を探すリンクを作って` |
| Codex | `~/.agents/skills/finviz-mcp` | `$finviz-mcp 配当利回り3%超の小型株を探すリンクを作って` |

同じ内容なら再実行しても変わりません。差分があると上書きせずに停止します。更新時は既存のフォルダをスキルの検索先から退避して再実行してください。スキルだけを削除するには同フォルダを移動します。`uninstall` はMCP登録だけを解除します。

MCPプロンプトに対応するクライアントでは、スキルを導入しなくても、無料検索リンク作成用の `free_screener_link(criteria)`、決算後の分析用の `post_earnings_review()`、増配株の押し目分析用の `dividend_pullback_review()` を選択できます（1.0.2+）。プロンプトは分析手順を提供します。Finvizのデータ取得にはEliteが必要です。

## Elite用セットアップ

```bash
finviz-mcp-server setup --client claude-desktop
finviz-mcp-server doctor --client claude-desktop
```

`setup` はFinviz Elite APIキーを入力（または `FINVIZ_API_KEY` を読み取り）して検証し、Claude Desktop / Claude Code / Cursor / Windsurf の既存設定を検出して、バックアップを作成したうえで `finviz` エントリを書き込みます。

コマンド・フラグ・環境変数の一覧は [docs/cli.md](docs/cli.md) を参照してください。ホスト版サーバーの設定は別です（[deploy/cloud/README.md](deploy/cloud/README.md)）。

便利なコマンド:

```bash
# --dry-run はライブAPI検証を省略し、変更予定だけを表示
finviz-mcp-server setup --dry-run
finviz-mcp-server setup --client cursor
finviz-mcp-server doctor
finviz-mcp-server uninstall --client claude-desktop
```

生成される設定には `FINVIZ_API_KEY` が保存されます（対応環境ではユーザー限定権限に設定）。設定後はMCPクライアントを再起動してください。

- `setup` はローカル起動の設定を `MCP_TRANSPORT=stdio` に固定します。既存の `finviz` がリモート接続の場合は上書きせずに停止します。
- `doctor` は環境変数を優先します。`doctor --client cursor` のように対象を指定すると、環境変数にキーがあっても対象の設定を直接検査します。`--config-path` はクライアントを1つ指定して使用してください。
- `setup` と `uninstall` はシンボリックリンクを維持して参照先を更新します。リンク切れの場合は書き込みません。参照先と同じディレクトリに日時付きのバックアップを5世代保持します。バックアップには以前のAPIキーが残る場合があります。

## ソースから導入する場合の手動設定

`.env.example` を `.env` にコピーし、Finviz Elite APIキーを設定します。

```bash
cp .env.example .env
```

```env
FINVIZ_API_KEY=your_finviz_elite_api_key_here
```

環境変数:

- `FINVIZ_API_KEY`: Finviz Elite APIキー（Finvizからのデータ取得に必要）
- `EDGAR_USER_AGENT`: EDGAR APIツール用のSEC必須User-Agent（`get_edgar_filing_content`、`get_multiple_edgar_filing_contents`、`get_edgar_company_filings`、`get_edgar_company_facts`、`get_edgar_company_concept`）
- `MCP_TRANSPORT`: トランスポート（デフォルト `stdio`、`sse`、`streamable-http`）
- `MCP_HOST`: HTTP/SSEバインドホスト（デフォルト `127.0.0.1`）
- `MCP_PORT`: HTTP/SSEポート（デフォルト `8000`）
- `MCP_ALLOWED_HOSTS`: HTTP/SSEで許可する追加Hostヘッダー（カンマ区切り）
- `MCP_ALLOWED_ORIGINS`: HTTP/SSEで許可する追加Originヘッダー（カンマ区切り）
- `LOG_LEVEL`: ログレベル（`INFO`、`DEBUG`、`WARNING`、`ERROR`。デフォルト `INFO`）
- `RATE_LIMIT_REQUESTS_PER_MINUTE`: 各リクエストの試行前に 60 ÷ 設定値 秒待機します（既定値 100 で 0.6 秒）。並行リクエスト全体の上限は制御しません。

Finviz SEC一覧ツール（`get_sec_filings`、`get_major_sec_filings`、`get_insider_sec_filings`、`get_sec_filing_summary`）はFinvizキーのみを使用し、`EDGAR_USER_AGENT` は不要です。

## サーバー起動

```bash
# インストール済みエントリーポイント（stdio）
finviz-mcp-server

# モジュールとして起動
python -m src.server

# 補助スクリプト
python run_server.py
```

### Claude Desktop

`claude_desktop_config.json` に追加します。

```json
{
  "mcpServers": {
    "finviz": {
      "command": "/absolute/path/to/finviz-mcp-server/venv/bin/finviz-mcp-server",
      "args": [],
      "cwd": "/absolute/path/to/finviz-mcp-server",
      "env": {
        "FINVIZ_API_KEY": "your_api_key_here",
        "LOG_LEVEL": "INFO",
        "RATE_LIMIT_REQUESTS_PER_MINUTE": "100"
      }
    }
  }
}
```

### Docker（SSE / Streamable HTTP）

```bash
docker build -t finviz-mcp-server .

# ローカルホスト限定で公開（推奨）
docker run -d -p 127.0.0.1:8000:8000 \
  -e MCP_TRANSPORT=sse \
  -e MCP_HOST=0.0.0.0 \
  -e MCP_PORT=8000 \
  -e FINVIZ_API_KEY=your_key \
  finviz-mcp-server
```

ホスト上で直接実行する場合、`MCP_HOST` のデフォルトは `127.0.0.1` です。`MCP_HOST=0.0.0.0` は外部公開が本当に必要な場合のみ設定し、ホスト側のファイアウォールやリバースプロキシでアクセスを制限してください。HTTP/SSEではDNSリバインディング対策としてHost/Origin検証を行い、loopbackのHostはデフォルト許可、外部ホスト名・Originは `MCP_ALLOWED_HOSTS` / `MCP_ALLOWED_ORIGINS` にカンマ区切りで指定します。

## ツール例

### 株式・ETFスクリーニング

```python
# 決算発表銘柄
earnings_screener(
    earnings_date="today_after",
    market_cap="large",
    min_price=10,
    min_volume=1000000,
    sectors=["Technology", "Healthcare"],
)

# 固定条件スクリーナーは引数なし
volume_surge_screener()
uptrend_screener()
earnings_premarket_screener()
earnings_afterhours_screener()
earnings_trading_screener()

# ETF
etf_screener(asset_class="equity", min_aum=1_000_000_000, max_expense_ratio=0.5)

# カスタム生フィルタ
custom_screener(filters="cap_large,fa_div_o3,fa_roe_o15", order="-marketcap")
```

### ファンダメンタル・テクニカル

```python
get_stock_fundamentals(
    ticker="AAPL",
    data_fields=["price", "pe_ratio", "eps", "dividend_yield", "market_cap"],
)

get_multiple_stocks_fundamentals(
    tickers=["AAPL", "MSFT", "GOOGL"],
    data_fields=["price", "market_cap", "pe_ratio"],
)

# 現在株価とSMA 20/50/200の位置関係
get_moving_average_position(ticker="AAPL")
```

### ニュース・セクター・SEC・EDGAR

```python
get_stock_news(tickers="AAPL", days_back=7)
get_market_news(days_back=3, max_items=20)
get_sector_news(sector="Technology", days_back=5, max_items=15)

get_sector_performance()
get_industry_performance()
get_country_performance()
get_capitalization_performance()

get_sec_filings(ticker="AAPL", days_back=30)
get_major_sec_filings(ticker="AAPL", days_back=90)
get_insider_sec_filings(ticker="AAPL", days_back=30)
get_sec_filing_summary(ticker="AAPL", days_back=90)

# EDGAR_USER_AGENT が必要
get_edgar_company_filings(ticker="AAPL", form_types=["10-K", "10-Q"], max_count=5)
get_edgar_company_facts(ticker="AAPL")
get_edgar_company_concept(ticker="AAPL", concept="Assets", taxonomy="us-gaap")
```

### フィールド探索

```python
list_available_fields()
get_field_categories()
describe_field(field_name="pe_ratio")
search_fields(keyword="dividend")
validate_fields(field_names=["price", "pe_ratio", "unknown_field"])
```

## 開発

```bash
pip install -e ".[dev]"

# オフラインテスト（ライブ/E2Eはデフォルトでスキップ）
pytest -q

# カバレッジ計測（ベースライン85%のゲート）
pytest -m "not e2e" -q --cov=src --cov-report=term-missing

# Lint・フォーマット
black --check --line-length=88 src/ tests/
isort --check-only --profile=black --line-length=88 src/ tests/
flake8 src/ tests/

# 任意: ライブテスト
pytest --run-e2e -m e2e

# 主要プロバイダーのライブスモーク
pytest --run-e2e -m e2e tests/test_live_mcp_smoke.py -q
```

### CI とライブプロバイダー検査

- [CI ワークフローの履歴](https://github.com/tradermonty/finviz-mcp-server/actions/workflows/ci.yml) — lint、型チェック、Python 3.11/3.12 と macOS/Windows のオフラインテスト、パッケージング、デスクトップバンドル、ホスト版サーバーのジョブを実行します。最新の `Test (Python 3.11)` ジョブを開き、`coverage-xml` アーティファクトをダウンロードするとカバレッジレポートを確認できます。
- [Live provider smoke の履歴](https://github.com/tradermonty/finviz-mcp-server/actions/workflows/live-smoke.yml) — 手動または月〜金の 22:00 UTC に実行されます。リポジトリのシークレットに `FINVIZ_API_KEY` と `EDGAR_USER_AGENT` を個別に登録してください。実行を開き、ジョブ概要の表（`Provider path | Result | Rows or tools | Required fields`）を読みます。大型株・ETFの検索やAAPLの確認で結果が空の場合は失敗とし、応答の生データは出力しません。

ライブスモーク概要の読み方:

| 概要の状態 | 意味 |
|---|---|
| `Passed` | 設定済みプロバイダーの必須項目を確認できました。 |
| `Skipped (missing FINVIZ_API_KEY)` / `Skipped (missing EDGAR_USER_AGENT)` | 資格情報が未設定です。合格ではなく、リポジトリのシークレットを設定するまでその経路は確認されていません。 |
| 失敗の文言（例: `Missing or invalid required fields`） | 検査は実行され、失敗しました。 |
| ワークフロー履歴に実行がない | まだ一度も実行されていません（プロバイダーの状態は不明です）。 |

ワークフローが成功終了しても、設定済みの検査が失敗しなかったことを示すだけです。スキップや未実行の検査は、プロバイダーが正常であることを意味しません。

詳細:

- [開発ガイド](docs/development_guide.md)
- [セットアップガイド](docs/setup.md)
- [ツールリファレンス](docs/tools_reference.md)
- [Finvizエクスポート移行メモ](docs/dev/finviz-export-migration.md)
- [GitHub Pages活用ガイド](https://tradermonty.github.io/finviz-mcp-server/)
- [変更履歴](CHANGELOG.md)
- [コントリビューションガイド](CONTRIBUTING.md)
- [セキュリティポリシー](SECURITY.md)

## エラーハンドリングとセキュリティ

- Finviz資格情報の未設定・拒否時は空結果ではなく明確な認証エラーを返します。
- 資格情報は送信リクエスト内に限定し、診断情報やMCPエラーメッセージからはマスクします。
- HTTP失敗は指数バックオフでリトライし、認証失敗はリトライしません。
- ログはstderrに出力し、MCP stdioプロトコルを汚染しません。

## ライセンス

MIT License。[LICENSE](LICENSE) を参照してください。

## 免責事項

本ツールは教育・研究目的です。投資助言ではなく、投資判断はご自身の責任で行ってください。
