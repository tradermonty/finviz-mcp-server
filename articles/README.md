# Finviz MCP Server Documentation

This directory contains documentation and guides for the Finviz MCP Server project.

> Note: this `articles/` directory is the GitHub Pages publish root (see `.github/workflows/deploy-pages.yml`). Anything placed here will be served at `https://tradermonty.github.io/finviz-mcp-server/`. Keep internal-only files (drafts, private checklists, etc.) outside this directory and add them to `.gitignore` so they are excluded from both the repository and the published site.

## Structure

- `html/` - Published HTML articles
- `markdown/` - Source markdown files
- `media/` - Screenshots and images for documentation
- `index.html` - Main site index page

## Live Site

Visit the documentation at: [https://tradermonty.github.io/finviz-mcp-server/](https://tradermonty.github.io/finviz-mcp-server/)

## Documentation

### Setup & Usage Guides

- **[Finviz MCP Server Usage Guide (EN)](html/finviz-mcp-server-usage-guide-en.html)** - This 48-tool guide covers installation from PyPI, authentication, benchmark-relative screening, earnings, ETFs, fundamentals, news, sectors, SEC/EDGAR, field discovery, Docker/SSE security, troubleshooting, and prompts.
- **[finviz-mcp-server 活用ガイド (JA)](html/finviz-mcp-server-usage-guide-ja.html)** - 全48ツールの活用ガイド。PyPIからのセットアップ、認証、ベンチマークとの比較による銘柄抽出、Docker/SSE、セキュリティ、プロンプト集を解説。
- **[How I Automated Stock Screening with AI and Finviz](html/how-i-automated-stock-screening-with-ai-and-finviz.html)** - Background story and intro to the Finviz MCP Server.

## Development

The documentation site is automatically deployed to GitHub Pages via GitHub Actions when changes are pushed to the `articles/` directory.

## Project Links

- **Main Repository**: [finviz-mcp-server](https://github.com/tradermonty/finviz-mcp-server)
- **Installation Guide**: [README.md](https://github.com/tradermonty/finviz-mcp-server#install-with-pipx)
- **Developer**: [@monty_investor](https://x.com/monty_investor)
