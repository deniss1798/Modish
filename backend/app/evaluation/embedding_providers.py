"""Isolated provider evaluation. This index cannot overwrite ProductEmbedding."""
from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
from typing import Literal, Protocol

from ..services.embedding_service import (EMBEDDING_DIM, EMBEDDING_MODEL, cosine_similarity,
    embed_text, product_embedding_text, valid_vector)


@dataclass(frozen=True)
class Space:
    model: str
    version: str
    preprocessing: str
    dim: int
    modality: Literal['text', 'image', 'multimodal']

    def __post_init__(self):
        if not (self.model and self.version and self.preprocessing and self.dim > 0
                and self.modality in ('text', 'image', 'multimodal')):
            raise ValueError('Incomplete embedding metadata')


@dataclass(frozen=True)
class Document:
    product_id: str
    text: str
    image: bytes | None = None

    @classmethod
    def from_product(cls, product, image=None):
        return cls(product.id, product_embedding_text(product), image)

    def fingerprint(self, modality):
        media = self.image if modality != 'text' else None
        text = self.text if modality != 'image' else ''
        return sha256(text.encode() + b'\x00' + sha256(media or b'').digest()).hexdigest()


class Provider(Protocol):
    space: Space
    def encode(self, batch: list[Document]) -> list[list[float]]: ...


class HashFallback:
    space = Space(EMBEDDING_MODEL, '1', 'product_embedding_text_v1', EMBEDDING_DIM, 'text')

    def encode(self, batch):
        return [embed_text(doc.text) for doc in batch]


@dataclass(frozen=True)
class Vector:
    space: Space
    digest: str
    generated: datetime
    values: tuple[float, ...]

    def similarity(self, other):
        if self.space != other.space:
            raise ValueError('Incompatible embedding spaces')
        return cosine_similarity(self.values, other.values)


class OfflineIndex:
    """Atomic replacement per snapshot. Media bytes are provided locally, never fetched."""
    def __init__(self):
        self.rows = {}

    def rebuild(self, documents, provider: Provider, batch_size=32):
        if batch_size < 1:
            raise ValueError('Positive batch size required')
        incoming, pending = {}, []
        space = provider.space
        for doc in documents:
            if doc.product_id in incoming:
                raise ValueError('Duplicate product')
            digest = doc.fingerprint(space.modality)
            cached = self.rows.get(doc.product_id)
            incoming[doc.product_id] = None
            if cached and cached.space == space and cached.digest == digest:
                incoming[doc.product_id] = cached
            elif space.modality == 'text' or doc.image:
                pending.append(doc)
        for start in range(0, len(pending), batch_size):
            batch = pending[start:start + batch_size]
            try:
                encoded = provider.encode(batch)
                if len(encoded) != len(batch):
                    raise ValueError('Provider returned an incomplete batch')
                for doc, values in zip(batch, encoded):
                    if not valid_vector(values, space.dim):
                        continue
                    norm = sum(v*v for v in values) ** .5
                    if norm:
                        incoming[doc.product_id] = Vector(space, doc.fingerprint(space.modality),
                            datetime.now(timezone.utc), tuple(v/norm for v in values))
            except Exception:
                # A bad photo must not prevent a separate hash control run.
                return False
        if any(value is None for value in incoming.values()):
            return False
        self.rows = incoming
        return True

    def rebuild_or_fallback(self, documents, provider):
        docs = list(documents)
        if self.rebuild(docs, provider):
            return provider.space
        baseline = HashFallback()
        if self.rebuild(docs, baseline):
            return baseline.space
        return None
