"""RESTful 接口（选题报告表 6-2）。"""

from __future__ import annotations

import json
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import DATASET_DIR, get_settings
from ..db.orm import IssueRow, LLMCallRow, Project, TestCaseRow
from ..db.session import get_db
from ..engine.pipeline import summarize_calls
from ..metamodel import CaseStatus, Requirement, TestCaseRecord
from ..services import exporter, workflow
from ..services import repository as repo
from ..services.jobs import JobConflict, jobs
from ..services.runtime import current_settings, make_llm, update_settings
from . import schemas as s

router = APIRouter(prefix="/api")

ALLOWED_UPLOAD = (".txt", ".md", ".markdown")
MAX_UPLOAD = 1024 * 1024


def _project(db: Session, pid: int) -> Project:
    try:
        return repo.get_project(db, pid)
    except repo.NotFound as exc:
        raise HTTPException(404, str(exc)) from exc


def _submit(project_id: int, kind: str, work):
    try:
        return jobs.submit(project_id, kind, work)
    except JobConflict as exc:
        raise HTTPException(409, str(exc)) from exc


def _validation(exc: ValidationError) -> HTTPException:
    return HTTPException(422, "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors()[:8]))


# =========================================================================== 系统
@router.get("/health")
def health():
    st = get_settings()
    return {"status": "ok", "llm_configured": bool(st.model_base_url and st.model_api_key),
            "model": current_settings().model}


@router.get("/settings")
def get_runtime_settings():
    return current_settings()


@router.put("/settings")
def put_runtime_settings(body: s.SettingsUpdate):
    return update_settings(**body.model_dump())


@router.get("/models")
async def list_models():
    llm = make_llm()
    try:
        names = await llm.list_models()  # type: ignore[attr-defined]
    except Exception as exc:
        raise HTTPException(502, f"获取模型列表失败：{exc}") from exc
    # 过滤掉图像/语音/向量类模型，仅保留可用于对话的文本模型
    skip = ("ocr", "seedance", "seedream", "wanx", "cogview", "asr", "embedding", "rerank", "hailuo", "i2v", "t2v",
            "t2i", "vl-")
    return [n for n in names if not any(k in n.lower() for k in skip)]


@router.get("/jobs/{job_id}")
def get_job(job_id: str):
    job = jobs.get(job_id)
    if job is None:
        raise HTTPException(404, "任务不存在")
    return job


@router.get("/jobs")
def list_jobs(project_id: int | None = None):
    return jobs.list(project_id)[:20]


# =========================================================================== 示例需求
def _samples() -> list[dict]:
    out = []
    if DATASET_DIR.exists():
        for d in sorted(DATASET_DIR.iterdir()):
            meta = d / "reference.json"
            text = d / "requirements.md"
            if meta.exists() and text.exists():
                m = json.loads(meta.read_text("utf-8"))
                out.append({"key": d.name, "name": m.get("name", d.name), "description": m.get("description", ""),
                            "focus": m.get("focus", ""), "text": text.read_text("utf-8")})
    return out


@router.get("/samples")
def list_samples():
    return _samples()


@router.post("/samples/{key}/import", response_model=s.ProjectOut)
def import_sample(key: str, db: Session = Depends(get_db)):
    sample = next((x for x in _samples() if x["key"] == key), None)
    if sample is None:
        raise HTTPException(404, "示例不存在")
    p = Project(name=sample["name"], description=sample["description"], raw_text=sample["text"])
    db.add(p)
    db.commit()
    return s.ProjectOut.of(p)


# =========================================================================== 项目
@router.post("/projects", response_model=s.ProjectOut)
def create_project(body: s.ProjectCreate, db: Session = Depends(get_db)):
    p = Project(name=body.name, description=body.description, raw_text=body.raw_text)
    db.add(p)
    db.commit()
    return s.ProjectOut.of(p)


@router.post("/projects/upload", response_model=s.ProjectOut)
async def upload_project(file: UploadFile = File(...), name: str = Form(""), description: str = Form(""),
                         db: Session = Depends(get_db)):
    """上传 TXT / Markdown 需求文档并创建项目。"""
    text = await _read_upload(file)
    p = Project(name=name or (file.filename or "未命名项目").rsplit(".", 1)[0], description=description, raw_text=text)
    db.add(p)
    db.commit()
    return s.ProjectOut.of(p)


async def _read_upload(file: UploadFile) -> str:
    fname = (file.filename or "").lower()
    if not fname.endswith(ALLOWED_UPLOAD):
        raise HTTPException(400, "仅支持 TXT / Markdown 格式的需求文档")
    data = await file.read()
    if len(data) > MAX_UPLOAD:
        raise HTTPException(400, "文件过大（上限 1MB）")
    for enc in ("utf-8-sig", "gb18030"):
        try:
            text = data.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise HTTPException(400, "无法识别文件编码，请使用 UTF-8")
    if not text.strip():
        raise HTTPException(400, "需求文档内容为空")
    return text


@router.get("/projects", response_model=list[s.ProjectOut])
def list_projects(db: Session = Depends(get_db)):
    return [s.ProjectOut.of(p) for p in db.scalars(select(Project).order_by(Project.id.desc()))]


@router.get("/projects/{pid}", response_model=s.ProjectOut)
def get_project(pid: int, db: Session = Depends(get_db)):
    return s.ProjectOut.of(_project(db, pid))


@router.put("/projects/{pid}", response_model=s.ProjectOut)
def update_project(pid: int, body: s.ProjectUpdate, db: Session = Depends(get_db)):
    p = _project(db, pid)
    for k, v in body.model_dump(exclude_none=True).items():
        setattr(p, k, v)
    db.commit()
    return s.ProjectOut.of(p)


@router.post("/projects/{pid}/document", response_model=s.ProjectOut)
async def replace_document(pid: int, file: UploadFile = File(...), db: Session = Depends(get_db)):
    p = _project(db, pid)
    p.raw_text = await _read_upload(file)
    db.commit()
    return s.ProjectOut.of(p)


@router.delete("/projects/{pid}")
def delete_project(pid: int, db: Session = Depends(get_db)):
    db.delete(_project(db, pid))
    db.commit()
    return {"ok": True}


@router.get("/projects/{pid}/llm-stats")
def llm_stats(pid: int, db: Session = Depends(get_db)):
    _project(db, pid)
    rows = list(db.scalars(select(LLMCallRow).where(LLMCallRow.project_id == pid)))
    by_stage: dict[str, list] = {}
    for r in rows:
        by_stage.setdefault(r.stage, []).append(r.__dict__)
    return {"total": summarize_calls([r.__dict__ for r in rows]),
            "stages": {k: summarize_calls(v) for k, v in by_stage.items()}}


# =========================================================================== 需求
@router.post("/requirements/analyze")
async def analyze(body: s.AnalyzeRequest, db: Session = Depends(get_db)):
    _project(db, body.project_id)

    async def work(progress):
        return await workflow.analyze_project(body.project_id, progress, use_clarifications=body.use_clarifications,
                                              options=body.options)
    return _submit(body.project_id, "analyze", work)


@router.get("/requirements/issues", response_model=list[s.IssueOut])
def list_issues(project_id: int, db: Session = Depends(get_db)):
    return [s.IssueOut.of(i) for i in _project(db, project_id).issues]


@router.put("/requirements/issues/{iid}", response_model=s.IssueOut)
def update_issue(iid: int, body: s.IssueUpdate, db: Session = Depends(get_db)):
    issue = db.get(IssueRow, iid)
    if issue is None:
        raise HTTPException(404, "问题不存在")
    if body.answer is not None:
        issue.answer = body.answer
        if body.status is None:
            issue.status = "answered" if body.answer.strip() else "open"
    if body.status is not None:
        issue.status = body.status
    db.commit()
    return s.IssueOut.of(issue)


@router.get("/requirements", response_model=list[s.RequirementOut])
def list_requirements(project_id: int, db: Session = Depends(get_db)):
    return [s.RequirementOut.of(r) for r in _project(db, project_id).requirements]


@router.post("/requirements", response_model=s.RequirementOut)
def create_requirement(body: s.RequirementCreate, db: Session = Depends(get_db)):
    p = _project(db, body.project_id)
    try:
        req = Requirement.model_validate({**body.data, "id": f"REQ-{repo.next_requirement_no(p):03d}"})
    except ValidationError as exc:
        raise _validation(exc) from exc
    row = repo.requirement_row_from_model(p.id, req)
    row.confirm_status = "confirmed"
    db.add(row)
    db.commit()
    return s.RequirementOut.of(row)


@router.get("/requirements/{rid}", response_model=s.RequirementOut)
def get_requirement(rid: int, db: Session = Depends(get_db)):
    try:
        return s.RequirementOut.of(repo.find_requirement(db, rid))
    except repo.NotFound as exc:
        raise HTTPException(404, str(exc)) from exc


@router.put("/requirements/{rid}", response_model=s.RequirementOut)
def update_requirement(rid: int, body: s.RequirementUpdate, db: Session = Depends(get_db)):
    try:
        row = repo.find_requirement(db, rid)
    except repo.NotFound as exc:
        raise HTTPException(404, str(exc)) from exc
    if body.data is not None:
        try:
            req = Requirement.model_validate({**body.data, "id": row.req_id})
        except ValidationError as exc:
            raise _validation(exc) from exc
        if req.model_dump(mode="json") != repo.requirement_from_row(row).model_dump(mode="json"):
            repo.apply_requirement(row, req)
            row.confirm_status = "modified"
            workflow.mark_impacted_cases(db, row)
    if body.confirm_status is not None:
        row.confirm_status = body.confirm_status
    db.commit()
    return s.RequirementOut.of(row)


@router.delete("/requirements/{rid}")
def delete_requirement(rid: int, db: Session = Depends(get_db)):
    try:
        row = repo.find_requirement(db, rid)
    except repo.NotFound as exc:
        raise HTTPException(404, str(exc)) from exc
    db.delete(row)
    db.commit()
    return {"ok": True}


# =========================================================================== 场景与用例
@router.get("/scenarios", response_model=list[s.ScenarioOut])
def list_scenarios(project_id: int, db: Session = Depends(get_db)):
    return [s.ScenarioOut.of(x) for x in _project(db, project_id).scenarios]


@router.post("/testcases/generate")
async def generate(body: s.GenerateRequest, db: Session = Depends(get_db)):
    _project(db, body.project_id)

    async def work(progress):
        return await workflow.generate_project(body.project_id, progress, requirement_ids=body.requirement_ids,
                                               options=body.options)
    return _submit(body.project_id, "generate", work)


@router.get("/testcases", response_model=list[s.CaseOut])
def list_cases(project_id: int, requirement_id: str | None = None, type: str | None = Query(None),
               status: str | None = None, db: Session = Depends(get_db)):
    rows = repo.project_cases(db, _project(db, project_id).id)
    out = []
    for r in rows:
        if requirement_id and requirement_id not in [q.req_id for q in r.requirements]:
            continue
        if type and r.type != type:
            continue
        if status and r.status != status:
            continue
        out.append(s.CaseOut.of(r))
    return out


@router.post("/testcases", response_model=s.CaseOut)
def create_case(body: s.CaseCreate, db: Session = Depends(get_db)):
    p = _project(db, body.project_id)
    try:
        rec = TestCaseRecord.model_validate({**body.data, "id": f"TC-{repo.next_case_no(p):03d}", "source": "manual"})
    except ValidationError as exc:
        raise _validation(exc) from exc
    known = {r.req_id for r in p.requirements}
    if unknown := [x for x in rec.requirement_ids if x not in known]:
        raise HTTPException(422, f"关联需求不存在：{', '.join(unknown)}")
    row = repo.add_cases(db, p, [rec])[0]
    db.commit()
    return s.CaseOut.of(row)


@router.put("/testcases/{cid}", response_model=s.CaseOut)
def update_case(cid: int, body: s.CaseUpdate, db: Session = Depends(get_db)):
    try:
        row = repo.find_case(db, cid)
    except repo.NotFound as exc:
        raise HTTPException(404, str(exc)) from exc
    current = repo.case_from_row(row).model_dump(mode="json")
    try:
        rec = TestCaseRecord.model_validate({**current, **body.data, "id": row.case_id})
    except ValidationError as exc:
        raise _validation(exc) from exc
    known = {r.req_id for r in row.project.requirements}
    if unknown := [x for x in rec.requirement_ids if x not in known]:
        raise HTTPException(422, f"关联需求不存在：{', '.join(unknown)}")
    if "status" not in body.data and rec.status == CaseStatus.needs_review:
        rec.status = CaseStatus.active  # 人工编辑即视为已复核
    repo.apply_case(db, row.project, row, rec)
    db.commit()
    return s.CaseOut.of(row)


@router.delete("/testcases/{cid}")
def delete_case(cid: int, db: Session = Depends(get_db)):
    row = db.get(TestCaseRow, cid)
    if row is None:
        raise HTTPException(404, "测试用例不存在")
    db.delete(row)
    db.commit()
    return {"ok": True}


# =========================================================================== 覆盖分析与报告
@router.get("/coverage/{project_id}")
def coverage(project_id: int, db: Session = Depends(get_db)):
    _project(db, project_id)
    return workflow.project_coverage(db, project_id)


@router.post("/coverage/{project_id}/supplement")
async def supplement(project_id: int, body: s.SupplementRequest | None = None, db: Session = Depends(get_db)):
    _project(db, project_id)

    async def work(progress):
        return await workflow.supplement_project(project_id, progress, options=body.options if body else None)
    return _submit(project_id, "supplement", work)


_MEDIA = {
    "md": ("text/markdown; charset=utf-8", "md"),
    "csv": ("text/csv; charset=utf-8", "csv"),
    "xlsx": ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "xlsx"),
    "json": ("application/json", "json"),
}


@router.post("/reports/export")
def export_report(body: s.ExportRequest, db: Session = Depends(get_db)):
    p = _project(db, body.project_id)
    cov = workflow.project_coverage(db, p.id)
    if body.format == "md":
        content = exporter.to_markdown(p, cov).encode("utf-8")
    elif body.format == "csv":
        content = exporter.to_csv(p)
    elif body.format == "xlsx":
        content = exporter.to_xlsx(p, cov)
    else:
        content = exporter.to_json(p, cov)
    media, ext = _MEDIA[body.format]
    fname = quote(f"{p.name}-测试报告.{ext}")
    return Response(content, media_type=media,
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{fname}"})
