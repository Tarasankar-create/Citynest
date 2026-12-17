from django.db.models import Q
from ContentManagement.models import LocalityPriceTrend, CityMarketOverview, NewsArticle
try:
    from Analytics.models import CityMarketInsight, GovtRegistrationBenchmark
except ImportError:
    CityMarketInsight = None
    GovtRegistrationBenchmark = None


def get_locality_rates_and_trends(locality_or_city=None):
    """
    Retrieves real estate rate trends, market statistics, and official government
    registration benchmarks (IGRS/SRO registered transactions and circle rates).
    """
    trend_qs = LocalityPriceTrend.objects.filter(is_active=True)
    if locality_or_city:
        matched = trend_qs.filter(
            Q(locality_name__icontains=locality_or_city) |
            Q(city_name__icontains=locality_or_city)
        ).first()
        if matched:
            arrow = "📈 Upward" if matched.trend_direction == "up" else ("📉 Downward" if matched.trend_direction == "down" else "➡️ Stable")
            growth = f"+{matched.price_change_yoy_percentage}%" if matched.price_change_yoy_percentage > 0 else f"{matched.price_change_yoy_percentage}%"

            # Check for government registration benchmark in this city
            benchmark = None
            if GovtRegistrationBenchmark:
                benchmark = GovtRegistrationBenchmark.objects.filter(city_name__iexact=matched.city_name).first()

            benchmark_lines = ""
            benchmark_data = {}
            if benchmark:
                benchmark_lines = (
                    f"• **Govt Guideline Rate**: ₹{int(benchmark.avg_registered_rate_per_sqft):,}/sq.ft (Circle rate)\n"
                    f"• **Registered Deeds**: {benchmark.sales_transactions_count:,} sales registered ({benchmark.period_label})\n"
                )
                benchmark_data = {
                    "govt_registered_rate": float(benchmark.avg_registered_rate_per_sqft),
                    "registered_transactions": benchmark.sales_transactions_count,
                    "period_label": benchmark.period_label,
                }

            reply = (
                f"📊 **Market Trends for {matched.locality_name}, {matched.city_name}**:\n\n"
                f"• **Avg Asking Price**: ₹{matched.avg_price_per_sqft:,}/sq.ft ({arrow})\n"
                f"{benchmark_lines}"
                f"• **1-Year Price Growth**: {growth} YoY\n"
                f"• **Rental Yield**: ~{matched.rental_yield_percentage}%\n"
                f"• **Top Ranking**: #{matched.rank} in {matched.city_name}\n"
                f"• **Key Insight**: {matched.insight_text or 'High demand driven by IT corridor and modern infrastructure development.'}"
            )
            return {
                "locality": matched.locality_name,
                "city": matched.city_name,
                "avg_price_per_sqft": float(matched.avg_price_per_sqft),
                "growth_yoy": float(matched.price_change_yoy_percentage),
                "rental_yield": float(matched.rental_yield_percentage),
                "trend_direction": matched.trend_direction,
                "govt_benchmark": benchmark_data,
                "reply": reply,
                "quick_replies": [
                    {"label": f"Find Properties in {matched.locality_name}", "action": "search_properties", "payload": {"locality": matched.locality_name}},
                    {"label": "Calculate Home Loan EMI", "action": "calc_emi", "payload": {}},
                    {"label": "View City Overview", "action": "city_overview", "payload": {}},
                ]
            }

    # If locality not specified or not found, return city-wide overview
    city_filter = locality_or_city or "Bhubaneswar"
    insight = None
    benchmark = None
    if CityMarketInsight:
        insight = (
            CityMarketInsight.objects.filter(city_name__icontains=city_filter).first()
            or CityMarketInsight.objects.first()
        )
    if GovtRegistrationBenchmark:
        benchmark = (
            GovtRegistrationBenchmark.objects.filter(city_name__icontains=city_filter).first()
            or GovtRegistrationBenchmark.objects.first()
        )

    overview = CityMarketOverview.objects.first()
    top_localities = list(LocalityPriceTrend.objects.filter(is_active=True).order_by("rank")[:3])
    top_summary = "\n".join([f"• **{t.locality_name}**: ₹{t.avg_price_per_sqft:,}/sq.ft (+{t.price_change_yoy_percentage}%)" for t in top_localities])

    if insight:
        city_display = insight.city_name
        micromarkets_summary = ""
        if insight.micromarkets and isinstance(insight.micromarkets, list):
            mm_lines = [f"• **{m.get('name')}**: ₹{m.get('price_per_sqft', 0):,}/sq.ft" for m in insight.micromarkets[:3] if m.get('name')]
            if mm_lines:
                micromarkets_summary = "\n" + "\n".join(mm_lines)

        govt_bullet = ""
        if benchmark:
            govt_bullet = (
                f"• **Govt Registered Benchmark**: ₹{int(benchmark.avg_registered_rate_per_sqft):,}/sq.ft "
                f"({benchmark.sales_transactions_count:,} deeds, {benchmark.period_label})\n"
                f"• **Circle-to-Market Ratio**: ~{int(float(benchmark.circle_to_market_ratio) * 100)}%\n"
            )

        reply = (
            f"🏙️ **{city_display} Real Estate Market Overview & Analytics**:\n\n"
            f"• **Median Asking Price**: ₹{int(insight.median_asking_price_per_sqft):,}/sq.ft\n"
            f"• **Active Listings Inventory**: {insight.active_listings_count:,} properties\n"
            f"{govt_bullet}"
            f"• **Trend Insight**: {insight.trend_summary_text or 'Healthy growth across prime residential hubs'}\n\n"
            f"🔥 **Top High-Demand Localities**:\n{micromarkets_summary or top_summary or 'Patia, Chandrasekharpur, Nayapalli'}"
        )
    elif overview:
        reply = (
            f"🏙️ **{overview.city_name} Real Estate Market Overview**:\n\n"
            f"• **Avg Residential Price**: ₹{overview.avg_residential_price:,}/sq.ft (+{overview.residential_change_yoy}% YoY)\n"
            f"• **Commercial Rates**: ₹{overview.avg_commercial_price:,}/sq.ft (+{overview.commercial_change_yoy}% YoY)\n"
            f"• **Overall City Growth**: +{overview.market_growth_percentage}%\n"
            f"• **Active Listings**: {overview.active_listings_count}\n\n"
            f"🔥 **Top High-Demand Localities**:\n{top_summary or 'Patia, Chandrasekharpur, Nayapalli'}"
        )
    else:
        reply = (
            f"🏙️ **Bhubaneswar Real Estate Market Snapshot**:\n\n"
            f"Average property rates range from **₹3,800 to ₹7,200 per sq.ft** depending on locality.\n\n"
            f"🔥 **Top Trending Localities**:\n{top_summary or 'Patia, Nayapalli, Jaydev Vihar'}"
        )

    quick_replies = [
        {"label": "Check Patia Rates", "action": "check_trends", "payload": {"locality": "Patia"}},
        {"label": "Check Nayapalli Rates", "action": "check_trends", "payload": {"locality": "Nayapalli"}},
        {"label": "Search Properties", "action": "search_properties", "payload": {}},
        {"label": "Latest Real Estate News", "action": "latest_news", "payload": {}},
    ]

    return {
        "reply": reply,
        "quick_replies": quick_replies,
    }


def get_latest_real_estate_news(limit=3):
    """
    Returns recent news articles curated for CityNest users.
    """
    articles = NewsArticle.objects.filter(status="published").order_by("-published_at", "-created_at")[:limit]
    if not articles.exists():
        return {
            "reply": "No news articles are available right now. Stay tuned for upcoming updates on real estate trends and policies!",
            "news": [],
            "quick_replies": [
                {"label": "Check Price Trends", "action": "check_trends", "payload": {}},
                {"label": "Search Properties", "action": "search_properties", "payload": {}},
            ],
        }

    news_cards = []
    lines = ["📰 **Latest Real Estate News & Market Updates**:\n"]
    for art in articles:
        lines.append(f"• **{art.title}**")
        if art.description:
            lines.append(f"  {art.description[:120]}...")
        if art.news_link:
            lines.append(f"  [Read More]({art.news_link})")
        lines.append("")

        news_cards.append({
            "id": art.id,
            "title": art.title,
            "description": art.description,
            "news_link": art.news_link,
            "source_name": getattr(art, "source_name", "Real Estate News") or "Real Estate News",
            "published_at": art.published_at.strftime("%d %b %Y") if art.published_at else "",
        })

    return {
        "reply": "\n".join(lines).strip(),
        "news": news_cards,
        "quick_replies": [
            {"label": "Check Price Trends", "action": "check_trends", "payload": {}},
            {"label": "Search Properties", "action": "search_properties", "payload": {}},
            {"label": "Calculate Home Loan EMI", "action": "calc_emi", "payload": {}},
        ],
    }
