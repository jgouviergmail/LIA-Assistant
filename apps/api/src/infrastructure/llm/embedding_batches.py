"""Keep the installed SDK's partition at the accounting and retry boundary."""

from langchain_google_genai.embeddings import _DEFAULT_BATCH_SIZE, GoogleGenerativeAIEmbeddings


def embedding_document_batches(texts: list[str]) -> list[list[str]]:
    """Use the SDK's exact count/token policy, with no second batching algorithm.

    This private SDK seam is deliberate: one tracked attempt must emit one
    HTTP request. The real-transport contract tests must pass after any SDK
    upgrade; changing this policy can change latency, cost and retry scope.
    """
    return GoogleGenerativeAIEmbeddings._prepare_batches(texts, _DEFAULT_BATCH_SIZE)
