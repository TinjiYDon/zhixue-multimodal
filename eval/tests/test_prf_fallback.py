# -*- coding: utf-8 -*-
"""PRF fallback test: no cached vectors must degrade to the original search."""
from eval.ceqa import prf


class _FakeIndex:
    clip = "fake"
    nodes = []

    def search(self, question, top_k=8):
        return [{"node_id": "asr-0", "t_start": 0.0, "t_end": 1.0, "text": question, "score": 1.0}]


def test_prf_falls_back_without_cache(monkeypatch, tmp_path):
    monkeypatch.setattr(prf, "load_cached_vectors", lambda *a, **k: {})
    out = prf.prf_search(_FakeIndex(), "测试问题", cache_dir=tmp_path)
    assert len(out) == 1
    assert out[0]["text"] == "测试问题"
