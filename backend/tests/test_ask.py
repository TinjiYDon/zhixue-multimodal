from app.services import agent


def test_ask_empty_context(client):
    resp = client.post("/api/v1/courses/c1/ask", json={"question": "这节课讲什么"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["course_id"] == "c1"
    assert "暂无索引" in body["answer"]
    assert body.get("evidence") == []


def test_ask_cjk_match(client):
    agent.clear_for_tests()
    agent.set_course_context("c2", ["本节课介绍深度学习的反向传播算法"])
    resp = client.post("/api/v1/courses/c2/ask", json={"question": "反向传播"})
    assert resp.status_code == 200
    assert "反向传播" in resp.json()["answer"]


def test_ask_cmtei_with_fixture(client):
    agent.clear_for_tests()
    cid = "c-ask-fixture"
    assert client.post(f"/api/v1/courses/{cid}/timeline/from-fixture").status_code == 200
    resp = client.post(
        f"/api/v1/courses/{cid}/ask",
        json={"question": "数据验证", "method": "cmtei"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["retrieval"] == "cmtei"
    assert body["evidence"]
    assert body["fusion_weights"]
