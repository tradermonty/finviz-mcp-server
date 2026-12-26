# Finviz MCP Server リファクタリング TODO

## 📋 概要

このドキュメントは、Finviz MCP Server のリファクタリング状況と残作業を管理します。最終更新: 2026-12-20。
モジュールの責任分担とサイズ目標は [docs/dev/module-architecture.md](docs/dev/module-architecture.md) を正とし、本ドキュメントは進捗と残タスクの一覧です。

**コードベース規模（2026-12-20 時点）**: 約 17,400 行（`src/`）+ 約 14,600 行（`tests/`）+ 約 6,100 行（`docs/`）

---

## ✅ 完了済み

- [x] `_convert_filters_to_finviz` を `src/finviz_client/filter_builder.py` へ分離（`FinvizFilterBuilderMixin`）
- [x] 重複したレンジフィルタ分岐を `_append_range_filter` に統合、`cap_mapping` を `CAP_MAPPING` に集約
- [x] レスポンス整形を `src/server_formatters.py` へ分離（`server.py` から再エクスポート維持）
- [x] CLI を `src/cli.py` に分離（setup / doctor / uninstall / install-skill / serve）
- [x] transport security を `src/transport_security.py` に分離
- [x] per-request キーを `src/request_context.py` に分離
- [x] skill インストーラを `src/skill_installer.py` に分離
- [x] エラーポリシーを FastMCP 境界の `raise` に統一
- [x] EDGAR クライアントを lazy init 化（`EDGAR_USER_AGENT` 必須）
- [x] mypy strict / black / isort / flake8 を CI hard gate 化
- [x] カバレッジゲート（75%、実測 82.8%）を CI に導入
- [x] MCP stdio の stdout 汚染除去、`LOG_LEVEL` / `RATE_LIMIT_REQUESTS_PER_MINUTE` / transport 環境変数の整備
- [x] Python 3.11+ 対応・パッケージ/Docker ビルド検証

---

## 🔴 残タスク（High Priority）

### 1. `src/server.py` の追加分割（4,647 行 → 目標 ~1,500 行）

`docs/dev/module-architecture.md` の目標に対して依然として大きい。ドメイン別に tool 登録を分割する。

- [x] SEC/EDGAR ツールハンドラ 9 本を `src/tools/sec_edgar.py` へ抽出（#141、公開契約・登録順・48 ツール数は不変）
- [ ] 次の候補: fundamentals（`get_stock_fundamentals` / `get_multiple_stocks_fundamentals` / `_etf_fundamental_lines`）を `src/tools/fundamentals.py` へ抽出
- [ ] 残りのドメインを `src/tools/screeners.py`、`src/tools/earnings.py` などへ抽出
- [ ] `src/server.py` は FastMCP インスタンス生成・共通ヘルパー・import 再エクスポートに限定
- [x] 公開 MCP ツール名・シグネチャ・出力形式の回帰テストを維持（既存テストで pin）
- [x] 行数とモジュール責任を `docs/dev/module-architecture.md` に反映

### 2. スクリーナー間のレポート整形の共通化

新規スクリーナー 7 本（`garp.py` / `institutional_flow.py` / `kanchi_dividend.py` / `canslim.py` / `dividend_growth_pullback.py` / `earnings_trade_analyzer.py` / `relative_strength.py`）で、表整形・スコア帯・チャート URL 生成が重複している。

- [ ] 共通ヘルパー（表レンダリング、Finviz チャート URL、スコア帯変換）を抽出
- [ ] 各スクリーナーの出力が byte 単位で変わらないことを差分テストで確認

---

## 🔶 残タスク（Medium Priority）

### 3. `src/finviz_client/base.py` のさらなる分離（1,494 行）

目標内だが、HTTP/リトライと CSV パース/フィールドマッピングを分離できる余地がある。

- [ ] HTTP セッション・リトライ・レート制限の抽出
- [ ] CSV 契約検証・フィールドマッピングの抽出

### 4. hosted cloud（`deploy/cloud/`）の PoC 卒業

- [ ] FastMCP 内部属性パッチの解消または契約テストでの固定
- [x] トークン失効 / ローテーション手順の整備（`deploy/cloud/LIMITS_REVOCATION.md`）
- [x] Redis ベースの全体レート制限（共有スライディングウィンドウ + スコープ付き失効、2 インスタンスで検証）
- [ ] Claude / ChatGPT での OAuth 実機フロー確認（staging 環境・オーナー承認待ち）

### 5. テストカバレッジ 82.8% → 90%

- [ ] `src/utils/exceptions.py`（0%）、`src/institutional_flow.py`（87%）、`src/finviz_client/edgar_client.py`（88%）、`src/dividend_growth_pullback.py`（90%）等を補強
- [ ] `fail_under` を 85 → 90 へ段階的に引き上げ

---

## 🟢 残タスク（Low Priority）

- [ ] `docs/finviz_mcp_server_design.md` / `docs/finviz_screening_parameters.md` の経年整理（原典として注記済み）
- [ ] 本ドキュメントをリリースごとに更新する運用の定着

---

## 参照

- モジュール責任とサイズ目標: [docs/dev/module-architecture.md](docs/dev/module-architecture.md)
- 開発手順: [docs/development_guide.md](docs/development_guide.md)
- 直近の評価とタスク: `reviews/project-completeness-review-2026-12-20.md`
- GitHub Issues: https://github.com/tradermonty/finviz-mcp-server/issues
