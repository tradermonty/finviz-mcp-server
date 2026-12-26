"""SEC filing and EDGAR MCP tool handlers.

Extracted from ``src/server.py`` to keep the server module focused on
composition. The handlers keep their original names, schemas, descriptions and
error mappings; ``src.server`` re-exports the functions and registers them in
the original position so existing imports and MCP contracts stay unchanged.
"""

from __future__ import annotations

import logging
from typing import Any, Callable, Dict, List, Optional, cast

from pydantic import StrictInt

from mcp.types import TextContent

from ..utils.diagnostics import sanitize_diagnostics
from ..utils.validators import validate_ticker

logger = logging.getLogger(__name__)


def _unconfigured() -> Any:
    raise RuntimeError("SEC/EDGAR tools are not configured")  # pragma: no cover


_get_finviz_sec: Callable[[], Any] = _unconfigured
_get_edgar_client: Callable[[], Any] = _unconfigured
_known_finviz_secrets: Callable[[], tuple[str, ...]] = _unconfigured
_safe_error_text: Callable[[BaseException], str] = cast(Any, _unconfigured)
_raise_if_sensitive: Callable[[BaseException], None] = cast(Any, _unconfigured)


def configure_sec_edgar_tools(
    *,
    get_finviz_sec: Callable[[], Any],
    get_edgar_client: Callable[[], Any],
    known_secrets: Callable[[], tuple[str, ...]],
    safe_error_text: Callable[[BaseException], str],
    raise_if_sensitive: Callable[[BaseException], None],
) -> None:
    """Bind the server's SEC/EDGAR clients and diagnostics helpers."""
    global _get_finviz_sec, _get_edgar_client, _known_finviz_secrets
    global _safe_error_text, _raise_if_sensitive
    _get_finviz_sec = get_finviz_sec
    _get_edgar_client = get_edgar_client
    _known_finviz_secrets = known_secrets
    _safe_error_text = safe_error_text
    _raise_if_sensitive = raise_if_sensitive


def get_sec_filings(
    ticker: str,
    form_types: Optional[List[str]] = None,
    days_back: StrictInt = 30,
    max_results: StrictInt = 50,
    sort_by: str = "filing_date",
    sort_order: str = "desc",
) -> List[TextContent]:
    """
    指定銘柄のSECファイリングデータを取得

    Args:
        ticker: 銘柄ティッカー
        form_types: フォームタイプフィルタ (例: ["10-K", "10-Q", "8-K"])
        days_back: 過去何日分のファイリング (デフォルト: 30日)
        max_results: 最大取得件数 (デフォルト: 50件)
        sort_by: ソート基準 ("filing_date", "report_date", "form")
        sort_order: ソート順序 ("asc", "desc")
    """
    try:
        # Validate ticker and limits before contacting Finviz
        if not validate_ticker(ticker):
            raise ValueError(f"Invalid ticker: {ticker}")
        if (
            isinstance(days_back, bool)
            or not isinstance(days_back, int)
            or days_back <= 0
        ):
            raise ValueError("days_back must be a positive integer")
        if (
            isinstance(max_results, bool)
            or not isinstance(max_results, int)
            or max_results <= 0
        ):
            raise ValueError("max_results must be a positive integer")

        # Get SEC filings data
        filings = _get_finviz_sec().get_sec_filings(
            ticker=ticker,
            form_types=form_types,
            days_back=days_back,
            max_results=max_results,
            sort_by=sort_by,
            sort_order=sort_order,
        )

        if not filings:
            return [
                TextContent(
                    type="text",
                    text=f"No SEC filings found for {ticker} in the last {days_back} days.",
                )
            ]

        # Format output
        form_filter_text = f" (Forms: {', '.join(form_types)})" if form_types else ""
        output_lines = [
            f"📄 SEC Filings for {ticker}{form_filter_text}:",
            f"📅 Period: Last {days_back} days | Results: {len(filings)} filings",
            "=" * 80,
            "",
        ]

        for filing in filings:
            output_lines.extend(
                [
                    f"📅 Filing Date: {filing.filing_date} | Report Date: {filing.report_date}",
                    f"📋 Form: {filing.form}",
                    f"📝 Description: {filing.description}",
                    f"🔗 Filing URL: {filing.filing_url}",
                    f"📄 Document URL: {filing.document_url}",
                    "-" * 60,
                    "",
                ]
            )

        return [TextContent(type="text", text="\n".join(output_lines))]

    except (ValueError, TypeError) as e:
        _raise_if_sensitive(e)
        logger.error(f"Validation error in get_sec_filings: {str(e)}")
        raise e
    except Exception as e:
        _raise_if_sensitive(e)
        logger.error(f"Error in get_sec_filings: {str(e)}")
        raise


def get_major_sec_filings(ticker: str, days_back: StrictInt = 90) -> List[TextContent]:
    """
    主要なSECファイリング（10-K, 10-Q, 8-K等）を取得

    Args:
        ticker: 銘柄ティッカー
        days_back: 過去何日分のファイリング (デフォルト: 90日)
    """
    try:
        # Validate ticker and days_back before contacting Finviz
        if not validate_ticker(ticker):
            raise ValueError(f"Invalid ticker: {ticker}")
        if (
            isinstance(days_back, bool)
            or not isinstance(days_back, int)
            or days_back <= 0
        ):
            raise ValueError("days_back must be a positive integer")

        # Get major filings
        filings = _get_finviz_sec().get_major_filings(ticker, days_back)

        if not filings:
            return [
                TextContent(
                    type="text",
                    text=f"No major SEC filings found for {ticker} in the last {days_back} days.",
                )
            ]

        # Format output
        output_lines = [
            f"📊 Major SEC Filings for {ticker}:",
            f"📅 Period: Last {days_back} days | Results: {len(filings)} filings",
            "=" * 80,
            "",
            "📋 Form Types: 10-K (Annual), 10-Q (Quarterly), 8-K (Current), DEF 14A (Proxy), SC 13G/D (Ownership)",
            "",
            "=" * 80,
            "",
        ]

        # Group by form type for better organization
        forms_dict: Dict[str, List[Any]] = {}
        for filing in filings:
            form_type = filing.form
            if form_type not in forms_dict:
                forms_dict[form_type] = []
            forms_dict[form_type].append(filing)

        for form_type, form_filings in forms_dict.items():
            output_lines.extend(
                [f"📋 Form {form_type} ({len(form_filings)} filings):", "-" * 40, ""]
            )

            for filing in form_filings:
                output_lines.extend(
                    [
                        f"  📅 {filing.filing_date} | Report: {filing.report_date}",
                        f"  📝 {filing.description}",
                        f"  🔗 Filing: {filing.filing_url}",
                        f"  📄 Document: {filing.document_url}",
                        "",
                    ]
                )

            output_lines.append("")

        return [TextContent(type="text", text="\n".join(output_lines))]

    except (ValueError, TypeError) as e:
        _raise_if_sensitive(e)
        logger.error(f"Validation error in get_major_sec_filings: {str(e)}")
        raise e
    except Exception as e:
        _raise_if_sensitive(e)
        logger.error(f"Error in get_major_sec_filings: {str(e)}")
        raise


def get_insider_sec_filings(
    ticker: str, days_back: StrictInt = 30
) -> List[TextContent]:
    """
    インサイダー取引関連のSECファイリング（フォーム3, 4, 5等）を取得

    Args:
        ticker: 銘柄ティッカー
        days_back: 過去何日分のファイリング (デフォルト: 30日)
    """
    try:
        # Validate ticker and days_back before contacting Finviz
        if not validate_ticker(ticker):
            raise ValueError(f"Invalid ticker: {ticker}")
        if (
            isinstance(days_back, bool)
            or not isinstance(days_back, int)
            or days_back <= 0
        ):
            raise ValueError("days_back must be a positive integer")

        # Get insider filings
        filings = _get_finviz_sec().get_insider_filings(ticker, days_back)

        if not filings:
            return [
                TextContent(
                    type="text",
                    text=f"No insider SEC filings found for {ticker} in the last {days_back} days.",
                )
            ]

        # Format output
        output_lines = [
            f"👥 Insider SEC Filings for {ticker}:",
            f"📅 Period: Last {days_back} days | Results: {len(filings)} filings",
            "=" * 80,
            "",
            "📋 Form Types:",
            "  • Form 3: Initial ownership statement",
            "  • Form 4: Statement of changes in beneficial ownership",
            "  • Form 5: Annual statement of changes in beneficial ownership",
            "  • 11-K: Annual reports of employee stock purchase plans",
            "",
            "=" * 80,
            "",
        ]

        for filing in filings:
            # Determine filing type explanation
            form_explanation = {
                "3": "Initial ownership statement",
                "4": "Changes in beneficial ownership",
                "5": "Annual ownership changes",
                "11-K": "Employee stock purchase plan report",
            }.get(filing.form, "Insider-related filing")

            output_lines.extend(
                [
                    f"📋 Form {filing.form} - {form_explanation}",
                    f"📅 Filing: {filing.filing_date} | Report: {filing.report_date}",
                    f"📝 {filing.description}",
                    f"🔗 Filing: {filing.filing_url}",
                    f"📄 Document: {filing.document_url}",
                    "-" * 60,
                    "",
                ]
            )

        return [TextContent(type="text", text="\n".join(output_lines))]

    except (ValueError, TypeError) as e:
        _raise_if_sensitive(e)
        logger.error(f"Validation error in get_insider_sec_filings: {str(e)}")
        raise e
    except Exception as e:
        _raise_if_sensitive(e)
        logger.error(f"Error in get_insider_sec_filings: {str(e)}")
        raise


def get_sec_filing_summary(ticker: str, days_back: StrictInt = 90) -> List[TextContent]:
    """
    指定期間のSECファイリング概要とサマリーを取得

    Args:
        ticker: 銘柄ティッカー
        days_back: 過去何日分の概要 (デフォルト: 90日)
    """
    try:
        # Validate ticker and days_back before contacting Finviz
        if not validate_ticker(ticker):
            raise ValueError(f"Invalid ticker: {ticker}")
        if (
            isinstance(days_back, bool)
            or not isinstance(days_back, int)
            or days_back <= 0
        ):
            raise ValueError("days_back must be a positive integer")

        # Get filing summary
        summary = _get_finviz_sec().get_filing_summary(ticker, days_back)

        if "error" in summary:
            return [
                TextContent(
                    type="text",
                    text=f"Error getting filing summary for {ticker}: {sanitize_diagnostics(summary['error'], _known_finviz_secrets())}",
                )
            ]

        if summary.get("total_filings", 0) == 0:
            return [
                TextContent(
                    type="text",
                    text=f"No SEC filings found for {ticker} in the last {days_back} days.",
                )
            ]

        # Format output
        output_lines = [
            f"📊 SEC Filing Summary for {ticker}:",
            f"📅 Period: Last {summary['period_days']} days",
            f"📄 Total Filings: {summary['total_filings']}",
            f"📅 Latest Filing: {summary.get('latest_filing_date', 'N/A')} ({summary.get('latest_filing_form', 'N/A')})",
            "=" * 60,
            "",
            "📋 Filing Breakdown by Form Type:",
            "-" * 40,
        ]

        # Sort forms by count (descending)
        forms = summary.get("forms", {})
        sorted_forms = sorted(forms.items(), key=lambda x: x[1], reverse=True)

        for form_type, count in sorted_forms:
            percentage = (
                (count / summary["total_filings"] * 100)
                if summary["total_filings"] > 0
                else 0
            )
            output_lines.append(
                f"  📋 {form_type}: {count} filings ({percentage:.1f}%)"
            )

        output_lines.extend(
            [
                "",
                "📝 Common Form Types:",
                "  • 10-K: Annual report (comprehensive overview)",
                "  • 10-Q: Quarterly report (financial updates)",
                "  • 8-K: Current report (material events)",
                "  • DEF 14A: Proxy statement (shareholder meetings)",
                "  • 4: Insider trading activities",
                "  • SC 13G/D: Beneficial ownership (>5% ownership changes)",
            ]
        )

        return [TextContent(type="text", text="\n".join(output_lines))]

    except (ValueError, TypeError) as e:
        _raise_if_sensitive(e)
        logger.error(f"Validation error in get_sec_filing_summary: {str(e)}")
        raise e
    except Exception as e:
        _raise_if_sensitive(e)
        logger.error(f"Error in get_sec_filing_summary: {str(e)}")
        raise


def get_edgar_filing_content(
    ticker: str, accession_number: str, primary_document: str, max_length: int = 50000
) -> List[TextContent]:
    """
    EDGAR API経由でSECファイリングドキュメント内容を取得

    Args:
        ticker: 銘柄ティッカー
        accession_number: SEC accession number (with dashes)
        primary_document: Primary document filename
        max_length: 最大コンテンツ長 (デフォルト: 50,000文字)
    """
    try:
        # Validate ticker
        if not validate_ticker(ticker):
            raise ValueError(f"Invalid ticker: {ticker}")

        logger.info(
            f"Fetching EDGAR document content for {ticker}: {accession_number}/{primary_document}"
        )

        # Get document content via EDGAR API
        content_data = _get_edgar_client().get_filing_document_content(
            ticker=ticker,
            accession_number=accession_number,
            primary_document=primary_document,
            max_length=max_length,
        )

        if content_data.get("status") == "error":
            return [
                TextContent(
                    type="text",
                    text=f"Error: {sanitize_diagnostics(content_data.get('error', 'Unknown error'), _known_finviz_secrets())}",
                )
            ]

        # Format output
        metadata = content_data.get("metadata", {})
        content = content_data.get("content", "")

        output_lines = [
            f"📄 SEC Filing Document Content for {ticker}:",
            f"🔗 Document: {accession_number}/{primary_document}",
            f"📅 Retrieved: {metadata.get('retrieved_at', 'N/A')}",
            f"📊 Content Length: {metadata.get('content_length', 0):,} characters",
            "=" * 80,
            "",
            content[:max_length] if len(content) > max_length else content,
        ]

        if len(content) > max_length:
            output_lines.extend(
                [
                    "",
                    "=" * 80,
                    f"[Content truncated - showing first {max_length:,} characters]",
                ]
            )

        return [TextContent(type="text", text="\n".join(output_lines))]

    except (ValueError, TypeError) as e:
        _raise_if_sensitive(e)
        logger.error(f"Validation error in get_edgar_filing_content: {str(e)}")
        raise e
    except Exception as e:
        _raise_if_sensitive(e)
        logger.error(f"Error in get_edgar_filing_content: {str(e)}")
        raise


def get_multiple_edgar_filing_contents(
    ticker: str, filings_data: List[Dict[str, str]], max_length: int = 20000
) -> List[TextContent]:
    """
    複数のSECファイリングドキュメント内容をEDGAR API経由で一括取得

    Args:
        ticker: 銘柄ティッカー
        filings_data: ファイリングデータのリスト [{"accession_number": "...", "primary_document": "..."}]
        max_length: 各ドキュメントの最大コンテンツ長 (デフォルト: 20,000文字)
    """
    try:
        # Validate ticker
        if not validate_ticker(ticker):
            raise ValueError(f"Invalid ticker: {ticker}")

        if not filings_data:
            return [TextContent(type="text", text="No filing data provided.")]

        logger.info(
            f"Fetching {len(filings_data)} EDGAR document contents for {ticker}"
        )

        # Prepare filing data with ticker
        filings_with_ticker = []
        for filing in filings_data:
            filing_copy = filing.copy()
            filing_copy["ticker"] = ticker
            filings_with_ticker.append(filing_copy)

        # Get multiple document contents via EDGAR API
        results = _get_edgar_client().get_multiple_filing_contents(
            filings_data=filings_with_ticker, max_length=max_length
        )

        if not results:
            return [
                TextContent(
                    type="text", text=f"No document contents retrieved for {ticker}."
                )
            ]

        # Format output
        output_lines = [
            f"📄 Multiple SEC Filing Document Contents for {ticker}:",
            f"📊 Retrieved: {len(results)} documents",
            "=" * 80,
            "",
        ]

        for i, result in enumerate(results, 1):
            metadata = result.get("metadata", {})
            content = result.get("content", "")
            status = result.get("status", "unknown")

            output_lines.extend(
                [
                    f"📋 Document {i}/{len(results)}:",
                    f"   📄 File: {metadata.get('accession_number', 'N/A')}/{metadata.get('primary_document', 'N/A')}",
                    f"   📅 Retrieved: {metadata.get('retrieved_at', 'N/A')}",
                    f"   📊 Length: {metadata.get('content_length', 0):,} characters",
                    f"   ✅ Status: {status}",
                    "",
                ]
            )

            if status == "error":
                error_msg = sanitize_diagnostics(
                    result.get("error", "Unknown error"), _known_finviz_secrets()
                )
                output_lines.extend([f"   ❌ Error: {error_msg}", ""])
            else:
                # Show first 500 characters of content
                preview_length = min(500, len(content))
                preview = content[:preview_length]
                output_lines.extend(
                    [
                        f"   📝 Content Preview ({preview_length} chars):",
                        f"   {preview}",
                        "",
                    ]
                )

                if len(content) > preview_length:
                    output_lines.append(
                        f"   [... {len(content) - preview_length:,} more characters]"
                    )
                    output_lines.append("")

            output_lines.extend(["-" * 60, ""])

        return [TextContent(type="text", text="\n".join(output_lines))]

    except (ValueError, TypeError) as e:
        _raise_if_sensitive(e)
        logger.error(
            f"Validation error in get_multiple_edgar_filing_contents: {str(e)}"
        )
        raise e
    except Exception as e:
        _raise_if_sensitive(e)
        logger.error(f"Error in get_multiple_edgar_filing_contents: {str(e)}")
        raise


def get_edgar_company_filings(
    ticker: str,
    form_types: Optional[List[str]] = None,
    max_count: int = 50,
    days_back: int = 365,
) -> List[TextContent]:
    """
    EDGAR API経由で企業のファイリング一覧を取得

    Args:
        ticker: 銘柄ティッカー
        form_types: フォームタイプフィルタ (例: ["10-K", "10-Q", "8-K"])
        max_count: 最大取得件数 (デフォルト: 50)
        days_back: 過去何日分 (デフォルト: 365日)
    """
    try:
        # Validate ticker
        if not validate_ticker(ticker):
            raise ValueError(f"Invalid ticker: {ticker}")

        logger.info(f"Fetching EDGAR filings for {ticker} via EDGAR API")

        # Calculate date range
        from datetime import datetime, timedelta

        date_to = datetime.now().strftime("%Y-%m-%d")
        date_from = (datetime.now() - timedelta(days=days_back)).strftime("%Y-%m-%d")

        # Get company filings via EDGAR API
        filings = _get_edgar_client().get_company_filings(
            ticker=ticker,
            form_types=form_types,
            date_from=date_from,
            date_to=date_to,
            max_count=max_count,
        )

        if not filings:
            form_filter_text = (
                f" (forms: {', '.join(form_types)})" if form_types else ""
            )
            return [
                TextContent(
                    type="text",
                    text=f"No EDGAR filings found for {ticker}{form_filter_text} in the last {days_back} days.",
                )
            ]

        # Format output
        output_lines = [
            f"📊 EDGAR Company Filings for {ticker}:",
            f"📅 Period: {date_from} to {date_to} ({days_back} days)",
            f"📄 Results: {len(filings)} filings",
        ]

        if form_types:
            output_lines.append(f"📋 Form Filter: {', '.join(form_types)}")

        output_lines.extend(
            [
                "=" * 80,
                "",
                "📋 Available Form Types:",
                "  • 10-K: Annual report",
                "  • 10-Q: Quarterly report",
                "  • 8-K: Current report (material events)",
                "  • DEF 14A: Proxy statement",
                "  • 4: Statement of changes in beneficial ownership",
                "",
                "=" * 80,
                "",
            ]
        )

        for filing in filings:
            output_lines.extend(
                [
                    f"📋 Form {filing['form']} - {filing.get('description', 'N/A')}",
                    f"📅 Filing: {filing['filing_date']} | Report: {filing['report_date']}",
                    f"📄 Document: {filing['accession_number']}/{filing['primary_document']}",
                    f"🔗 Filing URL: {filing['filing_url']}",
                    f"📄 Document URL: {filing['document_url']}",
                    "-" * 60,
                    "",
                ]
            )

        output_lines.extend(
            [
                "",
                "💡 To get document content, use get_edgar_filing_content with:",
                "   ticker, accession_number, and primary_document from above",
            ]
        )

        return [TextContent(type="text", text="\n".join(output_lines))]

    except (ValueError, TypeError) as e:
        _raise_if_sensitive(e)
        logger.error(f"Validation error in get_edgar_company_filings: {str(e)}")
        raise e
    except Exception as e:
        _raise_if_sensitive(e)
        logger.error(f"Error in get_edgar_company_filings: {str(e)}")
        raise


def get_edgar_company_facts(ticker: str) -> List[TextContent]:
    """
    EDGAR API経由で企業の基本情報とファクトデータを取得

    Args:
        ticker: 銘柄ティッカー
    """
    try:
        # Validate ticker
        if not validate_ticker(ticker):
            raise ValueError(f"Invalid ticker: {ticker}")

        logger.info(f"Fetching EDGAR company facts for {ticker}")

        # Get CIK from ticker first
        cik = _get_edgar_client()._get_cik_from_ticker(ticker)
        if not cik:
            return [
                TextContent(
                    type="text",
                    text=f"Could not find CIK for ticker {ticker}. Please verify the ticker symbol.",
                )
            ]

        # Get company facts via EDGAR API
        try:
            company_facts = _get_edgar_client().client.get_company_facts(cik)
        except Exception as e:
            return [
                TextContent(
                    type="text",
                    text=f"Error fetching company facts for {ticker}: {_safe_error_text(e)}",
                )
            ]

        if not company_facts:
            return [
                TextContent(type="text", text=f"No company facts found for {ticker}.")
            ]

        # Extract basic information
        cik = company_facts.get("cik", "N/A")
        entity_name = company_facts.get("entityName", "N/A")

        # Format output
        output_lines = [
            f"🏢 EDGAR Company Facts for {ticker}:",
            f"📊 Entity Name: {entity_name}",
            f"🔢 CIK: {cik}",
            "=" * 60,
            "",
        ]

        # Show available facts/concepts
        facts = company_facts.get("facts", {})
        if facts:
            output_lines.extend(["📋 Available Financial Concepts:", ""])

            # Group by taxonomy
            for taxonomy, concepts in facts.items():
                if concepts:
                    output_lines.extend(
                        [
                            f"📊 {taxonomy.upper()} Taxonomy:",
                            f"   📈 Available concepts: {len(concepts)}",
                            "",
                        ]
                    )

                    # Show first few concepts as examples
                    concept_names = list(concepts.keys())[:5]
                    for concept in concept_names:
                        concept_data = concepts[concept]
                        description = concept_data.get("description", concept)
                        output_lines.append(f"   • {concept}: {description}")

                    if len(concepts) > 5:
                        output_lines.append(
                            f"   ... and {len(concepts) - 5} more concepts"
                        )

                    output_lines.append("")

        output_lines.extend(
            [
                "💡 To get specific concept data, use get_edgar_company_concept with:",
                f"   ticker='{ticker}', concept='Assets', taxonomy='us-gaap'",
            ]
        )

        return [TextContent(type="text", text="\n".join(output_lines))]

    except (ValueError, TypeError) as e:
        _raise_if_sensitive(e)
        logger.error(f"Validation error in get_edgar_company_facts: {str(e)}")
        raise e
    except Exception as e:
        _raise_if_sensitive(e)
        logger.error(f"Error in get_edgar_company_facts: {str(e)}")
        raise


def get_edgar_company_concept(
    ticker: str, concept: str, taxonomy: str = "us-gaap"
) -> List[TextContent]:
    """
    EDGAR API経由で企業の特定の財務コンセプトデータを取得

    Args:
        ticker: 銘柄ティッカー
        concept: XBRLコンセプト (例: 'Assets', 'Revenues', 'NetIncomeLoss')
        taxonomy: タクソノミー ('us-gaap', 'dei', 'invest')
    """
    try:
        # Validate ticker
        if not validate_ticker(ticker):
            raise ValueError(f"Invalid ticker: {ticker}")

        logger.info(f"Fetching EDGAR concept {concept} for {ticker}")

        # Get company concept via EDGAR API
        concept_data = _get_edgar_client().get_company_concept(
            ticker=ticker, concept=concept, taxonomy=taxonomy
        )

        if "error" in concept_data:
            return [
                TextContent(
                    type="text",
                    text=f"Error: {sanitize_diagnostics(concept_data['error'], _known_finviz_secrets())}",
                )
            ]

        # Extract basic information
        cik = concept_data.get("cik", "N/A")
        entity_name = concept_data.get("entityName", "N/A")
        concept_label = concept_data.get("label", concept)
        description = concept_data.get("description", "N/A")

        # Format output
        output_lines = [
            f"📊 EDGAR Company Concept: {ticker} - {concept}",
            f"🏢 Entity: {entity_name} (CIK: {cik})",
            f"📋 Concept: {concept_label}",
            f"📝 Description: {description}",
            f"🏷️ Taxonomy: {taxonomy}",
            "=" * 80,
            "",
        ]

        # Show units and values
        units = concept_data.get("units", {})
        if units:
            output_lines.append("📊 Available Data Units:")
            output_lines.append("")

            for unit_type, unit_data in units.items():
                output_lines.extend(
                    [
                        f"💰 Unit: {unit_type}",
                        f"   📈 Data points: {len(unit_data)}",
                        "",
                    ]
                )

                # Show recent values
                if unit_data:
                    output_lines.append("   📅 Recent Values:")
                    # Sort by end date (most recent first)
                    sorted_data = sorted(
                        unit_data, key=lambda x: x.get("end", ""), reverse=True
                    )

                    for i, entry in enumerate(sorted_data[:10]):  # Show last 10 entries
                        end_date = entry.get("end", "N/A")
                        value = entry.get("val", "N/A")
                        form = entry.get("form", "N/A")
                        filed = entry.get("filed", "N/A")

                        # Format large numbers
                        if isinstance(value, (int, float)):
                            if value >= 1_000_000_000:
                                formatted_value = f"${value/1_000_000_000:.2f}B"
                            elif value >= 1_000_000:
                                formatted_value = f"${value/1_000_000:.2f}M"
                            elif value >= 1_000:
                                formatted_value = f"${value/1_000:.2f}K"
                            else:
                                formatted_value = f"${value:,.2f}"
                        else:
                            formatted_value = str(value)

                        output_lines.append(
                            f"   • {end_date}: {formatted_value} ({form} filed: {filed})"
                        )

                    if len(sorted_data) > 10:
                        output_lines.append(
                            f"   ... and {len(sorted_data) - 10} more entries"
                        )

                output_lines.append("")
        else:
            output_lines.append("⚠️ No unit data available for this concept.")

        return [TextContent(type="text", text="\n".join(output_lines))]

    except (ValueError, TypeError) as e:
        _raise_if_sensitive(e)
        logger.error(f"Validation error in get_edgar_company_concept: {str(e)}")
        raise e
    except Exception as e:
        _raise_if_sensitive(e)
        logger.error(f"Error in get_edgar_company_concept: {str(e)}")
        raise


SEC_EDGAR_TOOLS = (
    get_sec_filings,
    get_major_sec_filings,
    get_insider_sec_filings,
    get_sec_filing_summary,
    get_edgar_filing_content,
    get_multiple_edgar_filing_contents,
    get_edgar_company_filings,
    get_edgar_company_facts,
    get_edgar_company_concept,
)


def register_sec_edgar_tools(server: Any) -> None:
    """Register the SEC/EDGAR tools with the MCP server."""
    logger.info("Registering SEC/EDGAR tools...")
    for tool in SEC_EDGAR_TOOLS:
        server.tool(structured_output=True)(tool)
    logger.info("SEC/EDGAR tools registered successfully")
