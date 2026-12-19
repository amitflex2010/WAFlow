import uuid

from fastapi import APIRouter, Depends, UploadFile

from app.api.deps import require
from app.core.context import TenantContext
from app.schemas.documents import DocumentOut
from app.services import documents

router = APIRouter(prefix="/api/v1/documents", tags=["knowledge"])


@router.get("", response_model=list[DocumentOut])
def list_documents(context: TenantContext = Depends(require("knowledge.read"))):
    return documents.listing(context)


@router.post("", status_code=201, response_model=DocumentOut)
def upload_document(file: UploadFile, context: TenantContext = Depends(require("knowledge.manage"))):
    data = file.file.read(documents.MAX_BYTES + 1)
    return documents.add(context, file.filename or "", data)


@router.delete("/{document_id}", status_code=204)
def delete_document(document_id: uuid.UUID, context: TenantContext = Depends(require("knowledge.manage"))):
    documents.remove(context, document_id)


@router.post("/{document_id}/reindex", response_model=DocumentOut)
def reindex_document(document_id: uuid.UUID, context: TenantContext = Depends(require("knowledge.manage"))):
    return documents.reindex(context, document_id)
