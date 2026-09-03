"""Mocked rotation verification for GoogleEmbedder.

No real network calls — google.genai.Client is mocked entirely.
Proves linear rotation, no wrap, no reset, and clear exhaustion error.

Run via:  backend/.venv/bin/python -m unittest backend.tests.test_embedder_rotation -v
or:       backend/.venv/bin/python -m unittest discover -s backend/tests -v
"""
from __future__ import annotations

import unittest
from unittest import mock

import numpy as np


# Helper to build a fake EmbedContentResponse
def _fake_response(n: int):
    """Create a mock response with n embeddings, each 768-dim dummy vector."""
    fake = mock.MagicMock()
    # each embedding has .values = list[float] length 768
    embeddings = []
    for _ in range(n):
        item = mock.MagicMock()
        # Use deterministic small vector for normalization checks
        item.values = [0.1] * 768
        embeddings.append(item)
    fake.embeddings = embeddings
    return fake


class ResourceExhausted(Exception):
    """Fake quota exception whose type name matches _is_quota_error check."""

    pass


class InternalServerError(Exception):
    pass


def _quota_exc(msg: str = "RESOURCE_EXHAUSTED quota exceeded"):
    """Create an exception that _is_quota_error will recognize."""
    return ResourceExhausted(msg)


def _make_embedder_with_fake_keys(n_keys: int = 2):
    """Instantiate GoogleEmbedder with fake keys, mocking genai.Client to avoid network."""
    # Patch genai.Client at import-time creation inside GoogleEmbedder.__init__
    with mock.patch("google.genai.Client") as MockClient:
        mock_instance = mock.MagicMock()
        mock_models = mock.MagicMock()
        mock_instance.models = mock_models
        MockClient.return_value = mock_instance
        from app.ingest.embedder import GoogleEmbedder

        fake_keys = [f"fake-key-{i+1}" for i in range(n_keys)]
        embedder = GoogleEmbedder(api_key=fake_keys)
        # Ensure embedder has mocked client (already via MockClient, but re-affirm)
        # Replace with a controllable mock for each test
        embedder._client = mock.MagicMock()
        embedder._client.models = mock.MagicMock()

        # Patch _update_client_for_key to preserve the mocked _client across rotations.
        # Original impl does `self._client = genai.Client(api_key=...)` which would replace
        # the mock and lose side_effect. For tests we just update index and keep mock.
        def _fake_update(idx: int):
            embedder._current_key_index = idx
            # Keep the same mocked _client; do not recreate via genai.Client
            # (genai.Client is mocked anyway, but replacing would lose side_effect)
            return None

        embedder._update_client_for_key = _fake_update  # type: ignore[method-assign]
        return embedder


class TestIsQuotaError(unittest.TestCase):
    def test_recognizes_resource_exhausted_name(self):
        from app.ingest.embedder import _is_quota_error

        exc = _quota_exc("RESOURCE_EXHAUSTED")
        assert _is_quota_error(exc) is True

    def test_recognizes_429_code(self):
        from app.ingest.embedder import _is_quota_error

        exc = Exception("quota")
        exc.code = 429  # type: ignore[attr-defined]
        assert _is_quota_error(exc) is True

    def test_non_quota_not_recognized(self):
        from app.ingest.embedder import _is_quota_error

        exc = InternalServerError("InternalServerError transient")
        # InternalServerError is retryable but not quota -> _is_quota_error should be False
        # (but _is_retryable would be True)
        assert _is_quota_error(exc) is False


class TestRotationAdvances(unittest.TestCase):
    def test_advances_to_second_key_on_first_quota(self):
        embedder = _make_embedder_with_fake_keys(2)
        assert embedder._current_key_index == 0
        assert len(embedder._api_keys) == 2

        call_count = 0

        def side_effect(*args, **kwargs):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                raise _quota_exc("RESOURCE_EXHAUSTED first key exhausted")
            return _fake_response(1)

        embedder._client.models.embed_content.side_effect = side_effect
        result = embedder._embed_batch_with_retry(["hello"], task_type="RETRIEVAL_DOCUMENT")

        # Should have advanced to key 1 (second key, index 1)
        assert embedder._current_key_index == 1, f"expected index 1, got {embedder._current_key_index}"
        assert call_count == 2
        assert len(result) == 1
        assert len(result[0]) == 768

    def test_all_keys_exhausted_raises_clearly(self):
        embedder = _make_embedder_with_fake_keys(2)

        def always_quota(*args, **kwargs):
            raise _quota_exc("429 RESOURCE_EXHAUSTED all keys")

        embedder._client.models.embed_content.side_effect = always_quota
        with self.assertRaises(Exception) as cm:
            embedder._embed_batch_with_retry(["hello"])
        # Should be the quota exception, not an infinite loop or wrap
        exc = cm.exception
        assert "ResourceExhausted" in type(exc).__name__ or "429" in str(exc) or "RESOURCE_EXHAUSTED" in str(exc)

        # After both keys tried, index should be at last key (1), not wrapped to 0
        assert embedder._current_key_index == 1

    def test_no_wrap_back_to_first_key(self):
        """Linear/no-wrap: after exhausting both, next call should not wrap to key 0."""
        embedder = _make_embedder_with_fake_keys(2)

        def always_quota(*args, **kwargs):
            raise _quota_exc("RESOURCE_EXHAUSTED")

        embedder._client.models.embed_content.side_effect = always_quota
        # First call exhausts both keys, lands on index 1
        try:
            embedder._embed_batch_with_retry(["hello"])
        except Exception:
            pass
        assert embedder._current_key_index == 1

        # Second call should start from index 1, not 0 — should only try key 1 once more
        # then raise. If it wrapped, it would try key 0 again (which would be a second try of known-bad key)
        call_count = 0

        def counting_quota(*args, **kwargs):
            nonlocal call_count
            call_count += 1
            raise _quota_exc("RESOURCE_EXHAUSTED")

        embedder._client.models.embed_content.side_effect = counting_quota
        try:
            embedder._embed_batch_with_retry(["hello second call"])
        except Exception:
            pass

        # Should have tried only 1 key (current index 1 to end), not 2 (wrapped)
        assert call_count == 1, f"expected 1 attempt from index 1, got {call_count} (wrap would be 2)"
        assert embedder._current_key_index == 1, "should stay stuck at last index, not wrap"


class TestRotationSuccessThenStays(unittest.TestCase):
    def test_success_on_first_key_does_not_advance(self):
        embedder = _make_embedder_with_fake_keys(2)
        embedder._client.models.embed_content.return_value = _fake_response(2)
        result = embedder._embed_batch_with_retry(["a", "b"])
        assert embedder._current_key_index == 0
        assert len(result) == 2

    def test_after_rotation_subsequent_calls_stay_on_second_key(self):
        """Never resetting: once rotated to key 2, next successful call stays on key 2."""
        embedder = _make_embedder_with_fake_keys(2)

        # First call: fail on key 0, succeed on key 1
        call_count = 0

        def fail_then_succeed(*args, **kwargs):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                raise _quota_exc("RESOURCE_EXHAUSTED")
            return _fake_response(1)

        embedder._client.models.embed_content.side_effect = fail_then_succeed
        embedder._embed_batch_with_retry(["hello"])
        assert embedder._current_key_index == 1

        # Second call: should start directly on key 1, no rotation log for key 0
        embedder._client.models.embed_content.reset_mock()
        embedder._client.models.embed_content.return_value = _fake_response(1)
        embedder._client.models.embed_content.side_effect = None
        result = embedder._embed_batch_with_retry(["next query"])
        assert embedder._current_key_index == 1
        assert len(result) == 1
        # Verify it was called only once (on key 1), not twice (key 0 then 1)
        assert embedder._client.models.embed_content.call_count == 1


class TestEmbedAndEmbedQueryWrap(unittest.TestCase):
    def test_embed_uses_rotation_across_batches(self):
        """embed() batches texts (BATCH_SIZE=100) — each batch should respect rotation."""
        embedder = _make_embedder_with_fake_keys(2)
        # Simulate 2 batches via small mock? Patch _BATCH_SIZE to 1 for test
        embedder._BATCH_SIZE = 1
        call_count = 0

        def side_effect(*args, **kwargs):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                raise _quota_exc("RESOURCE_EXHAUSTED")
            return _fake_response(1)

        embedder._client.models.embed_content.side_effect = side_effect
        vectors = embedder.embed(["text1", "text2"])
        # Should have rotated after first batch's quota, then stayed on key 1 for second batch
        assert embedder._current_key_index == 1
        assert vectors.shape == (2, 768)
        assert vectors.dtype == np.float32
        # Check normalized (L2 ~=1)
        import math

        norms = np.linalg.norm(vectors, axis=1)
        assert all(abs(n - 1.0) < 1e-5 for n in norms)

    def test_embed_query_rotation(self):
        embedder = _make_embedder_with_fake_keys(2)
        call_count = 0

        def side_effect(*args, **kwargs):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                raise _quota_exc("RESOURCE_EXHAUSTED")
            return _fake_response(1)

        embedder._client.models.embed_content.side_effect = side_effect
        vec = embedder.embed_query("hello query")
        assert embedder._current_key_index == 1
        assert vec.shape == (768,)
        assert vec.dtype == np.float32


class TestFactoryUsesEffectiveKeys(unittest.TestCase):
    def test_factory_uses_effective_keys_not_direct(self):
        """Verify get_embedder factory reads effective_google_api_keys (not singular direct)."""
        from app.config import get_settings

        get_settings.cache_clear()
        # Mock Settings to return 2 fake keys via effective property
        with mock.patch("app.ingest.embedder.get_settings") as mock_get_settings:
            mock_settings = mock.MagicMock()
            mock_settings.effective_google_api_keys = ["fake1", "fake2"]
            mock_get_settings.return_value = mock_settings
            # Also need to mock EMBEDDING_PROVIDER to google
            with mock.patch("app.ingest.embedder.EMBEDDING_PROVIDER", "google"):
                with mock.patch("google.genai.Client"):
                    from app.ingest.embedder import get_embedder

                    get_embedder.cache_clear()
                    embedder = get_embedder()
                    assert len(embedder._api_keys) == 2
                    assert embedder._api_keys == ["fake1", "fake2"]
                    get_embedder.cache_clear()
            get_settings.cache_clear()


# Allow direct run without pytest
if __name__ == "__main__":
    unittest.main(verbosity=2)
