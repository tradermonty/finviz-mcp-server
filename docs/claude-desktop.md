# Finviz MCP Server for Claude Desktop

[English](#english) · [日本語](#日本語)

## English

Use the current Claude Desktop app on macOS or Windows. The extension runs locally. On first launch, Claude Desktop uses `uv` to download Python as needed and install dependencies. Keep your computer online during setup.

1. Download [finviz-mcp-server-1.0.1.mcpb](https://github.com/tradermonty/finviz-mcp-server/releases/download/mcpb-v1.0.1/finviz-mcp-server-1.0.1.mcpb) from [GitHub Releases](https://github.com/tradermonty/finviz-mcp-server/releases). Keep the `.mcpb` file intact. The `.sha256` file is an optional checksum. The source archives are for developers.
2. In Claude Desktop, open **Settings → Desktop app** and choose **Manage** next to **Extensions**. Older versions use **Settings → Extensions**.
3. In **Advanced settings → Extension Developer**, choose **Install Extension…**, select the `.mcpb` file and follow the prompts.
4. Leave both settings blank to create public links and explore fields. Enter sensitive values only in the extension settings. Keep them out of chat.

| Optional setting | When to fill it in |
| --- | --- |
| Finviz Elite API key | To fetch Finviz data directly in Claude, enter the key from your Elite subscription. |
| SEC EDGAR user agent | For EDGAR API tools, supply your name and contact email on one line in ASCII, such as `Alex Smith alex@example.com`. |

Try this in a new conversation.

> Use `build_finviz_screener_url` to create a public Finviz link for small-cap stocks with a dividend yield above 3%.

Open the link in a browser to see the results. If tools are missing, check that the extension is enabled and restart Claude Desktop. If tools appear twice, disable the previous manual registration. Avoid running `finviz-mcp-server setup` alongside the extension.

To update, install the newer bundle and check the settings again. To remove it, select Finviz MCP Server in **Extensions** and uninstall it. If custom installs are unavailable, check your organization's policy and [Claude's installation guide](https://support.claude.com/en/articles/10949351-getting-started-with-local-mcp-servers-on-claude-desktop).

## 日本語

macOSまたはWindowsの最新版Claude Desktopを使います。拡張機能は自分のパソコンで動きます。初回起動時はClaude Desktopが `uv` を使って必要に応じてPythonを取得し、依存パッケージをインストールするため、ネット接続が必要です。

1. [GitHub Releases](https://github.com/tradermonty/finviz-mcp-server/releases) から [finviz-mcp-server-1.0.1.mcpb](https://github.com/tradermonty/finviz-mcp-server/releases/download/mcpb-v1.0.1/finviz-mcp-server-1.0.1.mcpb) をダウンロードします。ファイルは展開せず、そのまま使います。`.sha256` は照合用、ソースコードのZIPは開発者用です。
2. Claude Desktopの **Settings → Desktop app** で **Extensions** の隣にある **Manage** を選びます。旧画面では **Settings → Extensions** を開きます。
3. **Advanced settings → Extension Developer** の **Install Extension…** を選び、`.mcpb` ファイルを指定して画面の案内に従います。
4. 公開リンクの作成や検索項目の確認だけなら、設定は両方とも空欄で使えます。APIキーや連絡先は拡張機能の設定画面にだけ入力し、チャットには貼り付けないでください。

| 任意の設定 | 入力する場合 |
| --- | --- |
| Finviz Elite API key | ClaudeでFinvizのデータを直接取得する場合は、Elite契約のAPIキーを入力します。 |
| SEC EDGAR user agent | EDGAR APIを利用する場合は氏名（ローマ字）と連絡先メールを半角英数字で1行に入力します（例 `Taro Yamada taro@example.com`）。 |

新しい会話で次のように依頼してみてください。

> `build_finviz_screener_url` を使って、小型株で配当利回りが3%を超える銘柄を検索するFinvizの公開リンクを作って。

返されたリンクをブラウザで開くと検索結果が表示されます。ツールが見つからない場合は拡張機能が有効か確認し、Claude Desktopを再起動してください。ツールが重複した場合は以前の手動登録を解除してください。拡張機能を使う場合、`finviz-mcp-server setup` の実行は不要です。

更新時は新しいファイルをインストールし、設定を再確認します。削除するには **Extensions** でFinviz MCP Serverを選び、アンインストールします。インストール項目が表示されない場合は組織の利用制限と[Claudeの公式ガイド](https://support.claude.com/en/articles/10949351-getting-started-with-local-mcp-servers-on-claude-desktop)をご確認ください。
