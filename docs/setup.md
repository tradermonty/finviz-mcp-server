# Finviz MCP Server セットアップガイド

## 1. インストール

Python 3.11以上と[pipx](https://pipx.pypa.io/stable/installation/)を用意し、[PyPI](https://pypi.org/project/finviz-mcp-server/)からインストールします。Gitや仮想環境の手動作成は不要です。

```bash
pipx install finviz-mcp-server
```

コマンドが見つからない場合は `pipx ensurepath` を実行し、ターミナルを開き直してください。
[無料で検索リンクを作る](#無料で検索リンクを作る)か、[Eliteでデータを取得する](#eliteでデータを取得する)かを選びます。Claude Desktop以外では `claude-desktop` を `claude-code`、`cursor`、`windsurf` のいずれかに置き換えます。

## 2. Claude Desktopに登録する

### Eliteでデータを取得する

```bash
finviz-mcp-server setup --client claude-desktop
finviz-mcp-server doctor --client claude-desktop
```

最初のコマンドでAPIキーを入力します。既存の設定はバックアップされます。診断に成功したらClaude Desktopを再起動し、新しいチャットで試してください。

> get_market_overview で SPY と QQQ の価格と前日比を教えてください。

SEC EDGARを使う場合は、別途 `EDGAR_USER_AGENT` に氏名と連絡先を設定します。

### 無料で検索リンクを作る

APIキーは不要です。次の2行を実行してClaude Desktopを再起動します。

```bash
finviz-mcp-server setup --free --client claude-desktop
finviz-mcp-server doctor --free --client claude-desktop
```

> 小型株で配当利回り3%超の銘柄を探したい。build_finviz_screener_url でFinvizのリンクを作って。

返されたリンクをブラウザで開き、適用された条件を確認してください。検索結果はAIに送信されません。一部の条件はElite限定です。既存のAPIキーは保持されます。

## AIエージェント向けスキル

[スキルの導入手順と利用例](../README_ja.md#aiエージェント向けスキルとmcpプロンプト)を参照してください。Claude Code は `setup --client claude-code --with-skill` で登録と導入をまとめて実行できます。Codex ではMCP登録とスキル導入を別々に行います。

> **バージョン注意:** `install-skill`、`setup --with-skill`、接続時のツール案内、MCPプロンプトは 1.0.2 以降で利用できます。PyPI 1.0.1 には `setup`、`doctor`、`serve`/`run`、`uninstall` のみ含まれます。1.0.1 では、リポジトリの `skills/finviz-mcp` フォルダを `~/.claude/skills/finviz-mcp`（Claude Code）または `~/.agents/skills/finviz-mcp`（Codex）へコピーして導入してください。

コマンド・フラグ・環境変数の一覧は [CLI リファレンス](cli.md) を参照してください。

## 3. ソースから導入して手動設定する場合

この節は開発者向けです。pipxで登録済みの方は手動設定は不要です。

```bash
git clone https://github.com/tradermonty/finviz-mcp-server.git
cd finviz-mcp-server

python3.11 -m venv venv
source venv/bin/activate  # macOS/Linux
# Windows: venv\Scripts\activate

pip install -e .
cp .env.example .env
# .env を編集して FINVIZ_API_KEY を設定
```

```env
FINVIZ_API_KEY=your_finviz_elite_api_key_here
```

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

## 4. 確認と更新

```bash
pipx list
pipx upgrade finviz-mcp-server
```

更新後はMCPクライアントを再起動します。GitHub版からPyPI版に切り替える場合は、インストール元を `pipx list --json` で確認し、`pipx install --force finviz-mcp-server` で入れ替えます。切り替え後は、利用するモードの `doctor` で設定を確認してください。

1.0.2 以降のコマンド（`install-skill`、`setup --with-skill`）やMCPプロンプトを使うには `pipx upgrade finviz-mcp-server` で更新します。Claude Desktop 拡張（MCPB）は [GitHub Releases](https://github.com/tradermonty/finviz-mcp-server/releases) から新しい版をダウンロードして入れ替えてください。

## 5. 登録解除とアンインストール

クライアントの登録を解除する場合は1行目を実行します。複数のクライアントを使っている場合はそれぞれで解除してください。アプリ本体も削除する場合に限り、最後に2行目を実行します。

```bash
finviz-mcp-server uninstall --client claude-desktop
pipx uninstall finviz-mcp-server
```

## 6. 主なツール

- 無料で検索リンクを生成する `build_finviz_screener_url`
- スクリーニング: `earnings_screener`, `volume_surge_screener`, `trend_reversion_screener`, `uptrend_screener`, `dividend_growth_screener`, `etf_screener`, `custom_screener`
- 決算: `earnings_premarket_screener`, `earnings_afterhours_screener`, `earnings_trading_screener`, `earnings_winners_screener`, `upcoming_earnings_screener`
- ファンダメンタル: `get_stock_fundamentals`, `get_multiple_stocks_fundamentals`, `get_moving_average_position`
- ニュース/市場: `get_stock_news`, `get_market_news`, `get_sector_news`, `get_sector_performance`, `get_industry_performance`, `get_country_performance`, `get_capitalization_performance`, `get_market_overview`, `get_relative_volume_stocks`
- SEC/EDGAR: `get_sec_filings`, `get_major_sec_filings`, `get_insider_sec_filings`, `get_sec_filing_summary`, `get_edgar_company_filings`, `get_edgar_company_facts`, `get_edgar_company_concept`, `get_edgar_filing_content`, `get_multiple_edgar_filing_contents`
- フィールド探索: `list_available_fields`, `get_field_categories`, `describe_field`, `search_fields`, `validate_fields`

全ツールの引数は [tools_reference.md](tools_reference.md) を参照してください。

## 7. トラブルシューティング

- **認証エラー**: `FINVIZ_API_KEY` が未設定または拒否されています。Finviz Eliteの有効なキーを設定してください。
- **EDGARエラー**: `EDGAR_USER_AGENT` に名前と連絡先を含む文字列を設定してください。
- **レート制限**: `RATE_LIMIT_REQUESTS_PER_MINUTE` を調整してください。
- **ログ確認**: `LOG_LEVEL=DEBUG` を設定すると詳細ログがstderrに出力されます。

## 注意事項

本ツールは教育・研究目的です。投資判断はご自身の責任で行い、Finvizの利用規約を遵守してください。
