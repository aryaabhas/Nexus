"""
Router for Client Pipeline & Living Incident Intelligence.
Endpoints for logging natural language incidents, fetching Kanban board data,
generating analytical sales stage reports, viewing client discussion history,
and generating post-closure deal dossiers.
"""

from fastapi import APIRouter, Depends, HTTPException
from middleware.firebase_auth import get_current_user
from pydantic import BaseModel
from services import log_service, pipeline_service

router = APIRouter(prefix="/api/pipeline", tags=["pipeline"])


class IncidentRequest(BaseModel):
    text: str


class ConfirmIncidentRequest(BaseModel):
    company_name: str
    client_name: str
    client_email: str | None = None
    client_phone: str | None = None
    deal_stage: str
    deal_value: float | int | None = None
    availability: dict = {}
    blockers: list = []
    next_action: dict = {}
    incident_summary: str | None = ""
    summary: str | None = ""
    raw_text: str | None = ""
    sync_to_directory: bool = True
    associated_contacts: list = []


class QueryRequest(BaseModel):
    query: str


@router.post("/preview")
async def preview_incident_route(body: IncidentRequest, user: dict = Depends(get_current_user)):
    """
    Analyzes raw natural language, cross-references existing pipeline accounts and Client Directory,
    and returns a structured preview card for user verification before database writes.
    """
    uid = user.get("uid", "")
    if not body.text or not body.text.strip():
        raise HTTPException(status_code=400, detail="Incident update text cannot be empty.")

    try:
        preview = await pipeline_service.preview_pipeline_incident(uid=uid, text=body.text.strip())
        return {"status": "success", "preview": preview}
    except Exception as e:
        print(f"[PipelineRouter] Error generating incident preview: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to generate incident preview: {e}")


@router.post("/confirm")
async def confirm_incident_route(body: ConfirmIncidentRequest, user: dict = Depends(get_current_user)):
    """
    Commits verified client delta into pipeline, logs audit incident, and synchronizes
    with Client Directory.
    """
    uid = user.get("uid", "")
    email_addr = user.get("email") or ""
    try:
        result = await pipeline_service.confirm_and_commit_incident(uid=uid, data=body.model_dump())
        log_service.add_log(
            uid,
            email_addr,
            "PIPELINE_UPDATE",
            f"Updated deal '{body.company_name}' ({body.client_name}) — Stage: {body.deal_stage}, Value: ${body.deal_value or 0}.",
            "SUCCESS",
        )
        return {"status": "success", "data": result}
    except Exception as e:
        print(f"[PipelineRouter] Error confirming incident: {e}")
        log_service.add_log(uid, email_addr, "PIPELINE_UPDATE", f"Failed to commit deal update for '{body.company_name}': {e}", "ERROR")
        raise HTTPException(status_code=500, detail=f"Failed to commit verified incident: {e}")


@router.get("/directory")
async def get_pipeline_directory_route(user: dict = Depends(get_current_user)):
    """
    Retrieve all client contacts stored in the Client Directory with their active pipeline stages.
    """
    uid = user.get("uid", "")
    try:
        profiles = pipeline_service.get_client_directory_profiles(uid=uid)
        return {"status": "success", "profiles": profiles}
    except Exception as e:
        print(f"[PipelineRouter] Error fetching directory: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to fetch directory profiles: {e}")


@router.delete("/directory/client")
async def delete_directory_client_route(
    client_id: str | None = None,
    email: str | None = None,
    name: str | None = None,
    company: str | None = None,
    user: dict = Depends(get_current_user),
):
    """
    Delete a manually created or synced client profile from the Client Directory.
    """
    uid = user.get("uid", "")
    email_addr = user.get("email") or ""
    target_label = name or email or client_id or "unknown"
    deleted = pipeline_service.delete_directory_client(
        uid=uid,
        client_id=client_id,
        email=email,
        name=name,
        company=company,
    )
    if not deleted:
        log_service.add_log(uid, email_addr, "DELETE_DIRECTORY_CLIENT", f"Failed to delete directory client '{target_label}': Not found.", "ERROR")
        raise HTTPException(status_code=404, detail="Client not found in directory.")
    log_service.add_log(uid, email_addr, "DELETE_DIRECTORY_CLIENT", f"Deleted client '{target_label}' from Client Directory.", "SUCCESS")
    return {"status": "deleted"}


@router.post("/incident")
async def log_incident_route(body: IncidentRequest, user: dict = Depends(get_current_user)):
    """
    Log an unstructured natural language incident or update about a client.
    Applies stateful delta updates, preserves existing deal stages/values,
    and indexes into Pinecone vector memory.
    """
    uid = user.get("uid", "")
    email_addr = user.get("email") or ""
    if not body.text or not body.text.strip():
        raise HTTPException(status_code=400, detail="Incident update text cannot be empty.")
    
    try:
        result = await pipeline_service.extract_and_merge_incident(uid=uid, text=body.text.strip())
        log_service.add_log(
            uid,
            email_addr,
            "PIPELINE_UPDATE",
            f"Logged pipeline update for '{result.get('company_name')}' — Stage: {result.get('deal_stage')}.",
            "SUCCESS",
        )
        return {"status": "success", "data": result}
    except Exception as e:
        print(f"[PipelineRouter] Error logging incident: {e}")
        log_service.add_log(uid, email_addr, "PIPELINE_UPDATE", f"Failed to process pipeline update: {e}", "ERROR")
        raise HTTPException(status_code=500, detail=f"Failed to process client incident: {e}")


@router.get("/board")
async def get_pipeline_board_route(user: dict = Depends(get_current_user)):
    """
    Retrieve all tracked clients grouped by stage (Discovery, Proposal, Negotiation, Final Closure, etc.)
    with aggregated counts and values.
    """
    uid = user.get("uid", "")
    try:
        data = pipeline_service.get_pipeline_board(uid=uid)
        return data
    except Exception as e:
        print(f"[PipelineRouter] Error fetching board: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to fetch pipeline board: {e}")


@router.post("/query")
async def query_pipeline_route(body: QueryRequest, user: dict = Depends(get_current_user)):
    """
    Execute analytical sales queries (e.g. 'What are open sales and how many on final closure?').
    Combines verified MongoDB aggregation counts with Pinecone vector memory and LLM synthesis.
    """
    uid = user.get("uid", "")
    email_addr = user.get("email") or ""
    if not body.query or not body.query.strip():
        raise HTTPException(status_code=400, detail="Query cannot be empty.")

    try:
        report = await pipeline_service.query_pipeline_and_generate_report(uid=uid, query=body.query.strip())
        log_service.add_log(uid, email_addr, "PIPELINE_QUERY", f"Executed Pipeline AI query: '{body.query.strip()}'.", "SUCCESS")
        return report
    except Exception as e:
        print(f"[PipelineRouter] Error running pipeline query: {e}")
        log_service.add_log(uid, email_addr, "PIPELINE_QUERY", f"Pipeline AI query failed: {e}", "ERROR")
        raise HTTPException(status_code=500, detail=f"Failed to generate sales report: {e}")


@router.get("/client/{client_id}/history")
async def get_client_history_route(client_id: str, user: dict = Depends(get_current_user)):
    """
    Fetch the complete chronological history of discussions and incident updates
    for a specific client or company.
    """
    uid = user.get("uid", "")
    try:
        data = pipeline_service.get_client_history(uid=uid, client_id_or_company=client_id)
        if not data.get("client"):
            raise HTTPException(status_code=404, detail="Client not found in pipeline.")
        return data
    except HTTPException:
        raise
    except Exception as e:
        print(f"[PipelineRouter] Error fetching client history: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to fetch client history: {e}")


@router.post("/client/{client_id}/dossier")
async def generate_client_dossier_route(client_id: str, user: dict = Depends(get_current_user)):
    """
    Generate an executive, board-ready Client Deal Dossier & Post-Closure Sales Report
    synthesizing all discussions, timeline of events, agreements, and final terms.
    """
    uid = user.get("uid", "")
    email_addr = user.get("email") or ""
    try:
        dossier = await pipeline_service.generate_client_closure_dossier(uid=uid, client_id_or_company=client_id)
        log_service.add_log(uid, email_addr, "GENERATE_DOSSIER", f"Generated deal dossier for client '{client_id}'.", "SUCCESS")
        return dossier
    except ValueError as ve:
        raise HTTPException(status_code=404, detail=str(ve))
    except Exception as e:
        print(f"[PipelineRouter] Error generating deal dossier: {e}")
        log_service.add_log(uid, email_addr, "GENERATE_DOSSIER", f"Failed to generate deal dossier for '{client_id}': {e}", "ERROR")
        raise HTTPException(status_code=500, detail=f"Failed to generate deal dossier: {e}")


@router.delete("/client/{client_id}")
async def delete_client_route(client_id: str, user: dict = Depends(get_current_user)):
    """
    Permanently delete a client from the pipeline.
    """
    uid = user.get("uid", "")
    email_addr = user.get("email") or ""
    success = pipeline_service.delete_pipeline_client(uid=uid, client_id=client_id)
    if not success:
        log_service.add_log(uid, email_addr, "DELETE_PIPELINE_DEAL", f"Failed to delete pipeline deal {client_id}: Not found.", "ERROR")
        raise HTTPException(status_code=404, detail="Client not found or could not be deleted.")
    log_service.add_log(uid, email_addr, "DELETE_PIPELINE_DEAL", f"Removed deal (ID: {client_id}) from pipeline and cleared directory stage.", "SUCCESS")
    return {"status": "deleted", "client_id": client_id}
