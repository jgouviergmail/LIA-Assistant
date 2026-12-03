"""News selection/copies are personal; raw source caches are reproducible external evidence."""

from src.domains.users.user_data_types import PURGED_FULL, ExportPolicy, TableDataClass, TableRule

NEWS_TABLE_RULES: dict[str, TableRule] = {
    "news_translations": PURGED_FULL,
    "news_labels": TableRule(
        TableDataClass.USER_PURGED,
        ExportPolicy.EXCLUDED,
        "Judgements derived from public articles (categories, advertising); erased with the owner and judged again from the articles. The person's own choices are in news_preferences.",
    ),
    "news_jobs": TableRule(
        TableDataClass.USER_PURGED,
        ExportPolicy.EXCLUDED,
        "Private prepared work and replay receipts; erase with the owner, export resulting articles separately.",
    ),
    "news_job_calls": TableRule(
        TableDataClass.OPERATIONAL_RETAINED,
        ExportPolicy.EXCLUDED,
        "Content-free reservations retain immutable account/class after content erasure; unknown calls never expire, applied receipts expire after the operational horizon and control day. Native billing remains separate.",
    ),
    "news_preferences": PURGED_FULL,
    "news_subscriptions": PURGED_FULL,
    "news_topics": PURGED_FULL,
    "news_article_states": PURGED_FULL,
    "news_saved_articles": PURGED_FULL,
    "news_sources": TableRule(
        TableDataClass.USER_PURGED,
        ExportPolicy.FULL,
        "Private addresses belong to user_id; curated sources have NULL user_id and survive that person's purge.",
    ),
    "news_source_commands": TableRule(
        TableDataClass.USER_PURGED,
        ExportPolicy.EXCLUDED,
        "Content-free manual creation replay receipts; expire after the published horizon and purge with the account.",
    ),
    "news_articles": TableRule(
        TableDataClass.USER_CASCADE,
        ExportPolicy.EXCLUDED,
        "Rebuildable publisher identities/tombstones cascade from a removed private source; kept copies export independently.",
    ),
    "news_article_revisions": TableRule(
        TableDataClass.USER_CASCADE,
        ExportPolicy.EXCLUDED,
        "External publisher cache cascades from its article; the person's retained copy is separately exported.",
    ),
}
