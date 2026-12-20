# Finviz MCP Server セットアップガイド

## 1. 前提条件

- Python 3.11以上
- Finviz Elite契約とAPIキー（Finvizからのデータ取得に必要）
- EDGAR APIツールを使う場合は `EDGAR_USER_AGENT`（SECが要求するUser-Agent）

## 2. インストール

Python 3.11以上、Git、[pipx](https://pipx.pypa.io/stable/installation/) を用意してください。PyPIでの初回公開までは、GitHubから直接インストールできます。

```bash
pipx install "git+https://github.com/tradermonty/finviz-mcp-server.git@main"
```

Eliteを使う場合は3.5に進みます。コマンドが見つからない場合は `pipx ensurepath` を実行し、ターミナルを開き直してください。

### ソースから導入する場合（開発用）

```bash
git clone https://github.com/tradermonty/finviz-mcp-server.git
cd finviz-mcp-server

python3.11 -m venv venv
source venv/bin/activate  # macOS/Linux
# Windows: venv\Scripts\activate

pip install -e .
```

## 無料で検索リンクを作る

APIキーは不要です。次の2行を実行してClaude Desktopを再起動します。

```bash
finviz-mcp-server setup --free --client claude-desktop
finviz-mcp-server doctor --free --client claude-desktop
```

> 小型株で配当利回り3%超の銘柄を探したい。build_finviz_screener_url でFinvizのリンクを作って。

返されたリンクをブラウザで開き、適用された条件を確認してください。検索結果はAIに送信されません。一部の条件はElite限定です。既存のAPIキーは保持されます。

## AIエージェント向けスキル

[スキルの導入手順と利用例](../README_ja.md#aiエージェント向けスキルとmcpプロンプト)を参照してください。Claude Code は `setup --client claude-code --with-skill` で登録と導入をまとめて実行できます。Codex ではMCP登録とスキル導入を別々に行います。

## 3. ソースから導入して手動設定する場合

```bash
cp .env.example .env
# .env を編集して FINVIZ_API_KEY を設定
```

```env
FINVIZ_API_KEY=your_finviz_elite_api_key_here
```

## 3.5 ワンコマンドセットアップ（推奨）

```bash
finviz-mcp-server setup
```

APIキーを対話入力または `FINVIZ_API_KEY` から読み取り、対応MCPクライアントの設定を自動更新します。既存設定はバックアップされます。

```bash
finviz-mcp-server setup --dry-run
finviz-mcp-server doctor
finviz-mcp-server uninstall --client claude-desktop
```

## 4. 動作確認

```bash
finviz-mcp-server doctor --client claude-desktop
```

## 5. サーバー起動

```bash
# インストール済みエントリーポイント（stdio）
finviz-mcp-server

# 代替
python -m src.server
python run_server.py
```

## 6. MCPクライアント接続

Claude Desktop の `claude_desktop_config.json` 例:

```json
{
  "mcpServers": {
    "finviz": {
      "command": "/absolute/path/to/finviz-mcp-server/venv/bin/finviz-mcp-server",
      "args": [],
      "cwd": "/absolute/path/to/finviz-mcp-server",
      "env": {
        "FINVIZ_API_KEY": "your_finviz_elite_api_key"
      }
    }
  }
}
```

## 7. 主なツール

- スクリーニング: `earnings_screener`, `volume_surge_screener`, `trend_reversion_screener`, `uptrend_screener`, `dividend_growth_screener`, `etf_screener`, `custom_screener`
- 決算: `earnings_premarket_screener`, `earnings_afterhours_screener`, `earnings_trading_screener`, `earnings_winners_screener`, `upcoming_earnings_screener`
- ファンダメンタル: `get_stock_fundamentals`, `get_multiple_stocks_fundamentals`, `get_moving_average_position`
- ニュース/市場: `get_stock_news`, `get_market_news`, `get_sector_news`, `get_sector_performance`, `get_industry_performance`, `get_country_performance`, `get_capitalization_performance`, `get_market_overview`, `get_relative_volume_stocks`
- SEC/EDGAR: `get_sec_filings`, `get_major_sec_filings`, `get_insider_sec_filings`, `get_sec_filing_summary`, `get_edgar_company_filings`, `get_edgar_company_facts`, `get_edgar_company_concept`, `get_edgar_filing_content`, `get_multiple_edgar_filing_contents`
- フィールド探索: `list_available_fields`, `get_field_categories`, `describe_field`, `search_fields`, `validate_fields`

全ツールの引数は [tools_reference.md](tools_reference.md) を参照してください。

## 8. トラブルシューティング

- **認証エラー**: `FINVIZ_API_KEY` が未設定または拒否されています。Finviz Eliteの有効なキーを設定してください。
- **EDGARエラー**: `EDGAR_USER_AGENT` に名前と連絡先を含む文字列を設定してください。
- **レート制限**: `RATE_LIMIT_REQUESTS_PER_MINUTE` を調整してください。
- **ログ確認**: `LOG_LEVEL=DEBUG` を設定すると詳細ログがstderrに出力されます。

## 注意事項

本ツールは教育・研究目的です。投資判断はご自身の責任で行い、Finvizの利用規約を遵守してください。
