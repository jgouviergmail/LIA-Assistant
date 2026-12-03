"""One News read surface per authorship; cached UI projections record no consultation."""

from uuid import UUID

from src.domains.news.job_state import NewsWorkClass

NEWS_MANUAL_SURFACE = "news_manual"
NEWS_SCHEDULED_SURFACE = "news_scheduled"
NEWS_ARTICLE_SECTION = "article"
#: A public page a fact-check's research read through the public fetcher (web fetch).
NEWS_PAGE_SECTION = "page"
#: What every run id of a durable News job starts with: its model call, its consultations,
#: its decision and its native usage receipt are joined on it, in Python and in SQL.
NEWS_RUN_PREFIX = "news:"


def news_read_surface(work_class: NewsWorkClass) -> str:
    """Scheduled work retains its original authority on a later interactive join."""
    return (
        NEWS_MANUAL_SURFACE if work_class == NewsWorkClass.INTERACTIVE else NEWS_SCHEDULED_SURFACE
    )


def news_run_id(job_id: UUID) -> str:
    """The run every record of one durable News job is filed under.

    Args:
        job_id: The job's identity.

    Returns:
        The run id its model call, its consultations and its decision share.
    """
    return f"{NEWS_RUN_PREFIX}{job_id}"


def news_labels_run_id(pass_id: UUID) -> str:
    """The run one account's labelling pass is filed under: its requests and its decision.

    Args:
        pass_id: The pass's identity for that account.

    Returns:
        A run id no durable job shares.
    """
    return f"news_labels:{pass_id}"


def news_search_run_id(command_id: UUID) -> str:
    """The run a public search is filed under when its act was refused before any job.

    The search was made for the person whatever the admission answered: it is said in the
    register, under the command that asked for it.

    Args:
        command_id: The command's replay identity.

    Returns:
        A run id no durable job shares.
    """
    return f"news_search:{command_id}"
