"""
API routes. Kept thin -- all real logic lives in app.core.pipeline and
the auth module; routes just validate input, call into that logic, and
shape HTTP responses/errors.
"""
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form
from pydantic import BaseModel

from app.api.auth import authenticate, create_access_token, get_current_user
from app.core.models import QueryRequest, QueryResponse, User, DocumentMetadata
from app.core.pipeline import answer_query, ingest_file
from app.guardrails.audit_log import read_events

router = APIRouter()


class LoginRequest(BaseModel):
    user_id: str


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


@router.post("/auth/login", response_model=LoginResponse)
def login(req: LoginRequest):
    user = authenticate(req.user_id)
    if not user:
        raise HTTPException(status_code=401, detail="Unknown user")
    token = create_access_token(user.user_id)
    return LoginResponse(access_token=token)


@router.get("/auth/me", response_model=User)
def me(current_user: User = Depends(get_current_user)):
    return current_user


@router.post("/query", response_model=QueryResponse)
def query(req: QueryRequest, current_user: User = Depends(get_current_user)):
    try:
        return answer_query(req.query, user=current_user, matter_id=req.matter_id)
    except PermissionError as e:
        raise HTTPException(status_code=403, detail=str(e))


@router.post("/ingest")
def ingest(
    file: UploadFile = File(...),
    document_id: str = Form(...),
    title: str = Form(...),
    document_type: str = Form(...),
    matter_id: str = Form(...),
    client_name: str = Form(...),
    confidentiality: str = Form(...),
    current_user: User = Depends(get_current_user),
):
    # Only partners/admins can ingest new documents in this scaffold --
    # adjust to the firm's actual document-management workflow as needed.
    if current_user.role.value not in ("partner", "admin"):
        raise HTTPException(status_code=403, detail="Only partners/admins can ingest documents")

    import tempfile
    from pathlib import Path

    suffix = Path(file.filename).suffix
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        tmp.write(file.file.read())
        tmp_path = tmp.name

    metadata = DocumentMetadata(
        document_id=document_id,
        title=title,
        document_type=document_type,
        matter_id=matter_id,
        client_name=client_name,
        confidentiality=confidentiality,
        source_filename=file.filename,
    )

    chunks = ingest_file(tmp_path, metadata)
    Path(tmp_path).unlink(missing_ok=True)

    return {"document_id": document_id, "chunks_created": len(chunks)}


@router.get("/audit")
def audit(matter_id: str | None = None, current_user: User = Depends(get_current_user)):
    if current_user.role.value != "partner" and current_user.role.value != "admin":
        raise HTTPException(status_code=403, detail="Only partners/admins can view the audit log")
    events = read_events(matter_id=matter_id)
    return {"count": len(events), "events": [e.model_dump(mode="json") for e in events]}
