"""The installed embedding SDK, with only its HTTP transport replaced."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from google.genai.types import ContentEmbedding, EmbedContentConfig, EmbedContentResponse
from langchain_google_genai import GoogleGenerativeAIEmbeddings

from src.infrastructure.llm.gemini_embeddings import GeminiRetrievalEmbeddings


@dataclass
class EmbeddingTransport:
    """Record real SDK request partitions and script their provider outcomes."""

    requests: list[list[str]] = field(default_factory=list)
    succeeded: list[list[str]] = field(default_factory=list)
    failures: dict[int, BaseException] = field(default_factory=dict)
    before_response: Callable[[list[str]], Awaitable[None]] | None = None

    async def embed_content(
        self,
        *,
        model: str,
        contents: str | list[dict[str, list[dict[str, str]]]],
        config: EmbedContentConfig,
    ) -> EmbedContentResponse:
        """Answer at the wire boundary; the SDK above still partitions and translates."""
        texts = (
            [contents]
            if isinstance(contents, str)
            else [part["text"] for content in contents for part in content["parts"]]
        )
        self.requests.append(texts)
        if error := self.failures.get(len(self.requests)):
            raise error
        if self.before_response is not None:
            await self.before_response(texts)
        self.succeeded.append(texts)
        dimensions = config.output_dimensionality
        assert dimensions is not None and dimensions > 0
        return EmbedContentResponse(
            embeddings=[
                ContentEmbedding(values=[float(len(text))] + [0.0] * (dimensions - 1))
                for text in texts
            ]
        )


@dataclass
class _AsyncClient:
    models: EmbeddingTransport


@dataclass
class _Client:
    aio: _AsyncClient


def embedding_client(
    transport: EmbeddingTransport, model: str = "synthetic-embedding-model", dimensions: int = 2
) -> GeminiRetrievalEmbeddings:
    """Construct no network client: run LIA and the real SDK against the transport."""
    sdk = GoogleGenerativeAIEmbeddings.model_construct(
        model=f"models/{model.removeprefix('models/')}",
        client=_Client(_AsyncClient(transport)),
    )
    client = GeminiRetrievalEmbeddings(
        model=model, output_dimensionality=dimensions, key_resolver=lambda: "synthetic-key"
    )
    client._client = sdk
    client._client_key = "synthetic-key"
    return client
