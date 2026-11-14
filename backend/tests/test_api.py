import time

import pytest
from fastapi.testclient import TestClient

from reqtestai.db import session as db_session
from reqtestai.services import runtime

from .fake_llm import LIBRARY_TEXT, FakeLLM


@pytest.fixture()
def client(monkeypatch):
    db_session.init_db("sqlite:///:memory:")
    fake = FakeLLM()
    monkeypatch.setattr(runtime, "llm_factory", lambda model=None: fake)
    monkeypatch.setattr(runtime, "_SETTINGS_FILE", runtime.DATA_DIR / "_pytest_settings.json")
    from reqtestai.main import create_app
    with TestClient(create_app()) as c:
        c.fake = fake  # type: ignore[attr-defined]
        yield c
    (runtime.DATA_DIR / "_pytest_settings.json").unlink(missing_ok=True)
    runtime._current = None


def wait_job(client, job_id, timeout=10):
    deadline = time.time() + timeout
    while time.time() < deadline:
        job = client.get(f"/api/jobs/{job_id}").json()
        if job["status"] in ("succeeded", "failed"):
            assert job["status"] == "succeeded", job["error"] + "\n" + "\n".join(job["logs"])
            return job
        time.sleep(0.05)
    raise AssertionError("job timeout")


def create_project(client, text=LIBRARY_TEXT):
    r = client.post("/api/projects", json={"name": "图书借阅系统", "raw_text": text})
    assert r.status_code == 200
    return r.json()["id"]


def test_end_to_end_workflow(client):
    pid = create_project(client)

    job = client.post("/api/requirements/analyze", json={"project_id": pid}).json()
    result = wait_job(client, job["id"])["result"]
    assert result["requirements"] == 4

    reqs = client.get("/api/requirements", params={"project_id": pid}).json()
    assert [r["req_id"] for r in reqs] == ["REQ-001", "REQ-002", "REQ-003", "REQ-004"]
    issues = client.get("/api/requirements/issues", params={"project_id": pid}).json()
    assert issues and {i["type"] for i in issues} >= {"incompleteness"}

    # 同一项目同时只能运行一个任务
    j1 = client.post("/api/testcases/generate", json={"project_id": pid}).json()
    conflict = client.post("/api/testcases/generate", json={"project_id": pid})
    assert conflict.status_code in (200, 409)
    gen = wait_job(client, j1["id"])["result"]
    assert gen["cases"] > 0

    cases = client.get("/api/testcases", params={"project_id": pid}).json()
    assert cases and all(c["data"]["requirement_ids"] for c in cases)
    assert client.get("/api/scenarios", params={"project_id": pid}).json()

    cov = client.get(f"/api/coverage/{pid}").json()
    assert cov["total_requirements"] == 4 and cov["coverage_rate"] == 100.0

    for fmt in ("md", "csv", "xlsx", "json"):
        r = client.post("/api/reports/export", json={"project_id": pid, "format": fmt})
        assert r.status_code == 200 and len(r.content) > 100, fmt
        assert "attachment" in r.headers["content-disposition"]
    md = client.post("/api/reports/export", json={"project_id": pid, "format": "md"}).text
    assert "需求条目覆盖率" in md and "REQ-004" in md

    stats = client.get(f"/api/projects/{pid}/llm-stats").json()
    assert stats["total"]["calls"] >= 4 and "analysis" in stats["stages"]

    project = client.get(f"/api/projects/{pid}").json()
    assert project["status"] == "generated" and project["stats"]["test_cases"] == len(cases)


def test_clarification_loop(client):
    pid = create_project(client)
    wait_job(client, client.post("/api/requirements/analyze", json={"project_id": pid}).json()["id"])
    issue = client.get("/api/requirements/issues", params={"project_id": pid}).json()[0]
    r = client.put(f"/api/requirements/issues/{issue['id']}", json={"answer": "罚款按逾期天数计算，每天 0.5 元"})
    assert r.json()["status"] == "answered"

    wait_job(client, client.post("/api/requirements/analyze", json={"project_id": pid}).json()["id"])
    prompt = [m for s, m in client.fake.calls if s == "analysis"][-1][-1]["content"]
    assert "需求澄清记录" in prompt and "每天 0.5 元" in prompt
    assert client.get(f"/api/projects/{pid}").json()["clarifications"][0]["answer"].startswith("罚款")


def test_requirement_edit_marks_impacted_cases_and_case_crud(client):
    pid = create_project(client)
    wait_job(client, client.post("/api/requirements/analyze", json={"project_id": pid}).json()["id"])
    wait_job(client, client.post("/api/testcases/generate", json={"project_id": pid,
                                                                  "options": {"use_coverage_feedback": False}}).json()["id"])
    req = client.get("/api/requirements", params={"project_id": pid}).json()[1]
    data = req["data"] | {"description": "每个用户最多借阅 3 本图书"}
    r = client.put(f"/api/requirements/{req['id']}", json={"data": data})
    assert r.status_code == 200 and r.json()["confirm_status"] == "modified"
    impacted = client.get("/api/testcases", params={"project_id": pid, "requirement_id": "REQ-002"}).json()
    assert impacted and all(c["data"]["status"] == "needs_review" for c in impacted)

    # 编辑用例即视为已复核
    c = impacted[0]
    r = client.put(f"/api/testcases/{c['pk']}", json={"data": {"expected_result": "借阅失败，提示已达上限"}})
    assert r.json()["data"]["status"] == "active" and r.json()["data"]["expected_result"].startswith("借阅失败")

    # 手工新增用例
    r = client.post("/api/testcases", json={"project_id": pid, "data": {
        "title": "手工用例", "requirement_ids": ["REQ-003"], "type": "exception", "steps": ["库存为0时借阅"],
        "expected_result": "拒绝借阅"}})
    assert r.status_code == 200 and r.json()["data"]["source"] == "manual"
    bad = client.post("/api/testcases", json={"project_id": pid, "data": {
        "title": "x", "requirement_ids": ["REQ-999"], "type": "normal", "steps": ["s"], "expected_result": "e"}})
    assert bad.status_code == 422
    assert client.delete(f"/api/testcases/{r.json()['pk']}").json()["ok"]

    # 部分重新生成只替换目标需求的用例，并保留手工用例
    before = client.get("/api/testcases", params={"project_id": pid}).json()
    others = [x["data"]["id"] for x in before if x["data"]["requirement_ids"] != ["REQ-002"]]
    wait_job(client, client.post("/api/testcases/generate", json={
        "project_id": pid, "requirement_ids": ["REQ-002"], "options": {"use_coverage_feedback": False}}).json()["id"])
    after = client.get("/api/testcases", params={"project_id": pid}).json()
    assert set(others) <= {x["data"]["id"] for x in after}


def test_reject_requirement_excluded_from_coverage(client):
    pid = create_project(client)
    wait_job(client, client.post("/api/requirements/analyze", json={"project_id": pid}).json()["id"])
    req = client.get("/api/requirements", params={"project_id": pid}).json()[3]
    client.put(f"/api/requirements/{req['id']}", json={"confirm_status": "rejected"})
    assert client.get(f"/api/coverage/{pid}").json()["total_requirements"] == 3


def test_upload_samples_settings(client):
    files = {"file": ("借阅需求.md", LIBRARY_TEXT.encode("utf-8"), "text/markdown")}
    r = client.post("/api/projects/upload", files=files)
    assert r.status_code == 200 and r.json()["name"] == "借阅需求" and "最多借阅" in r.json()["raw_text"]
    bad = client.post("/api/projects/upload", files={"file": ("a.pdf", b"%PDF", "application/pdf")})
    assert bad.status_code == 400

    samples = client.get("/api/samples").json()
    if samples:
        p = client.post(f"/api/samples/{samples[0]['key']}/import").json()
        assert p["raw_text"]

    assert client.put("/api/settings", json={"model": "fake-pro"}).json()["model"] == "fake-pro"
    assert client.get("/api/models").json() == ["fake-flash", "fake-pro"]
    assert client.get("/api/health").json()["status"] == "ok"
    assert client.get("/api/projects/9999").status_code == 404
    assert client.delete(f"/api/projects/{r.json()['id']}").json()["ok"]
