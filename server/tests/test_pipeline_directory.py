import json
import os
import re
import sys
import types
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from bson import ObjectId

# Ensure server/ is on sys.path
SERVER_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if SERVER_DIR not in sys.path:
    sys.path.insert(0, SERVER_DIR)


class FakeCursor:
    def __init__(self, docs):
        self._docs = list(docs)

    def limit(self, n):
        return FakeCursor(self._docs[:n])

    def sort(self, field, direction=-1):
        reverse = direction == -1
        return FakeCursor(sorted(self._docs, key=lambda d: d.get(field) or "", reverse=reverse))

    def __iter__(self):
        return iter(self._docs)


class FakeCollection:
    def __init__(self, initial=None):
        self.docs = [dict(d) for d in (initial or [])]

    @staticmethod
    def _matches(doc, query):
        for k, v in query.items():
            if k == "$or":
                if not any(FakeCollection._matches(doc, sub) for sub in v):
                    return False
                continue
            val = doc.get(k)
            if isinstance(v, dict):
                if "$regex" in v:
                    flags = re.IGNORECASE if "i" in v.get("$options", "") else 0
                    if not isinstance(val, str) or not re.search(v["$regex"], val, flags):
                        return False
                elif "$in" in v:
                    if val not in v["$in"]:
                        return False
                else:
                    if val != v:
                        return False
            else:
                if val != v:
                    return False
        return True

    @staticmethod
    def _project(doc, projection):
        if not projection:
            return dict(doc)
        if any(v == 1 for k, v in projection.items() if k != "_id"):
            out = {k: doc[k] for k, v in projection.items() if v == 1 and k in doc}
            if projection.get("_id", 1) != 0 and "_id" in doc:
                out["_id"] = doc["_id"]
            return out
        out = dict(doc)
        for k, v in projection.items():
            if v == 0:
                out.pop(k, None)
        return out

    def find(self, query=None, projection=None):
        query = query or {}
        matched = [self._project(d, projection) for d in self.docs if self._matches(d, query)]
        return FakeCursor(matched)

    def find_one(self, query=None, projection=None):
        for d in self.docs:
            if self._matches(d, query or {}):
                return self._project(d, projection)
        return None

    def insert_one(self, doc):
        new_doc = dict(doc)
        if "_id" not in new_doc:
            new_doc["_id"] = ObjectId()
        self.docs.append(new_doc)
        return SimpleNamespace(inserted_id=new_doc["_id"])

    def update_one(self, query, update, upsert=False):
        for d in self.docs:
            if self._matches(d, query):
                if "$set" in update:
                    d.update(update["$set"])
                return SimpleNamespace(matched_count=1, modified_count=1)
        if upsert:
            new_doc = {}
            if "$setOnInsert" in update:
                new_doc.update(update["$setOnInsert"])
            if "$set" in update:
                new_doc.update(update["$set"])
            new_doc["_id"] = ObjectId()
            self.docs.append(new_doc)
            return SimpleNamespace(matched_count=0, modified_count=0, upserted_id=new_doc["_id"])
        return SimpleNamespace(matched_count=0, modified_count=0)

    def delete_one(self, query):
        for i, d in enumerate(self.docs):
            if self._matches(d, query):
                self.docs.pop(i)
                return SimpleNamespace(deleted_count=1)
        return SimpleNamespace(deleted_count=0)


# Stub db, openai_service, vector_store before importing pipeline_service
fake_db = types.ModuleType("db")
fake_db.pipeline_collection = FakeCollection()
fake_db.incidents_collection = FakeCollection()
fake_db.profiles_collection = FakeCollection()
fake_db.client_directory_collection = FakeCollection()
sys.modules["db"] = fake_db

fake_openai = types.ModuleType("services.openai_service")
fake_openai.get_llm_client_and_model = lambda: (MagicMock(), "gpt-4o-mini")
sys.modules["services.openai_service"] = fake_openai

fake_vector = types.ModuleType("services.vector_store")
fake_vector.add_document = lambda doc: None
fake_vector.search = lambda *a, **kw: []
sys.modules["services.vector_store"] = fake_vector

from services import pipeline_service  # noqa: E402


@pytest.fixture(autouse=True)
def reset_collections():
    pipeline_service.pipeline_collection = FakeCollection()
    pipeline_service.incidents_collection = FakeCollection()
    pipeline_service.profiles_collection = FakeCollection()
    pipeline_service.client_directory_collection = FakeCollection()
    yield


def _mock_llm_response(payload: dict):
    mock_client = MagicMock()
    mock_msg = SimpleNamespace(content=json.dumps(payload))
    mock_resp = SimpleNamespace(choices=[SimpleNamespace(message=mock_msg)])
    mock_client.chat.completions.create = AsyncMock(return_value=mock_resp)
    pipeline_service.get_llm_client_and_model = lambda: (mock_client, "gpt-4o-mini")
    return mock_client


@pytest.mark.asyncio
async def test_preview_checks_client_directory_and_fills_company_email_phone():
    # Pre-populate Client Directory with contact info
    pipeline_service.client_directory_collection.insert_one({
        "uid": "u1",
        "name": "Anya Sharma",
        "email": "anya@vertex.io",
        "phone": "+1-555-0199",
        "company": "Vertex Labs",
        "company_name": "Vertex Labs",
        "role": "VP Engineering"
    })

    # LLM only extracted the client's name and deal stage from the update
    mock_client = _mock_llm_response({
        "company_name": "General Client",
        "client_name": "Anya Sharma",
        "client_email": None,
        "client_phone": None,
        "deal_stage": "PROPOSAL",
        "deal_value": 45000,
        "availability": {"status": "AVAILABLE", "details": None, "resume_date": None},
        "blockers": [],
        "next_action": {"task": "Send proposal", "due_date": None},
        "incident_summary": "Moved Anya Sharma to Proposal."
    })

    preview = await pipeline_service.preview_pipeline_incident("u1", "Moved Anya Sharma to proposal for $45k")

    # Verify Client Directory was included in LLM prompt
    system_prompt = mock_client.chat.completions.create.call_args.kwargs["messages"][0]["content"]
    assert "Vertex Labs" in system_prompt
    assert "anya@vertex.io" in system_prompt
    assert "+1-555-0199" in system_prompt

    # Verify preview resolved company_name, client_email, and client_phone from Client Directory
    assert preview["company_name"] == "Vertex Labs"
    assert preview["client_name"] == "Anya Sharma"
    assert preview["client_email"] == "anya@vertex.io"
    assert preview["client_phone"] == "+1-555-0199"
    assert preview["deal_stage"] == "PROPOSAL"


@pytest.mark.asyncio
async def test_confirm_stores_company_email_phone_and_reflects_in_client_directory():
    data = {
        "company_name": "Acme Corp",
        "client_name": "John Doe",
        "client_email": "john@acme.com",
        "client_phone": "+91-9876543210",
        "deal_stage": "NEGOTIATION",
        "deal_value": 75000,
        "availability": {"status": "AVAILABLE"},
        "summary": "Negotiating contract terms with John.",
        "raw_text": "Spoke with John Doe from Acme Corp (john@acme.com, +91-9876543210), moving to negotiation $75k",
        "sync_to_directory": True
    }

    result = await pipeline_service.confirm_and_commit_incident("u1", data)

    assert result["company_name"] == "Acme Corp"
    assert result["client_email"] == "john@acme.com"
    assert result["client_phone"] == "+91-9876543210"

    # Stored in pipeline_collection
    pipe_doc = pipeline_service.pipeline_collection.find_one({"uid": "u1"})
    assert pipe_doc is not None
    assert pipe_doc["company_name"] == "Acme Corp"
    assert pipe_doc["client_email"] == "john@acme.com"
    assert pipe_doc["client_phone"] == "+91-9876543210"
    assert pipe_doc["deal_stage"] == "NEGOTIATION"

    # Reflected in client_directory_collection
    dir_profiles = pipeline_service.get_client_directory_profiles("u1")
    assert len(dir_profiles) == 1
    prof = dir_profiles[0]
    assert prof["company"] == "Acme Corp"
    assert prof["company_name"] == "Acme Corp"
    assert prof["email"] == "john@acme.com"
    assert prof["phone"] == "+91-9876543210"
    assert prof["pipeline_stage"] == "NEGOTIATION"
    assert prof["pipeline_deal_value"] == 75000


@pytest.mark.asyncio
async def test_confirm_preserves_existing_directory_email_and_phone_on_partial_update():
    pipeline_service.client_directory_collection.insert_one({
        "uid": "u1",
        "name": "John Doe",
        "email": "john@acme.com",
        "phone": "+91-9876543210",
        "company": "Acme Corp",
        "company_name": "Acme Corp",
    })

    # Partial update without re-entering email/phone
    await pipeline_service.confirm_and_commit_incident("u1", {
        "company_name": "Acme Corp",
        "client_name": "John Doe",
        "client_email": "",
        "client_phone": "",
        "deal_stage": "FINAL_CLOSURE",
        "deal_value": 75000,
        "summary": "Ready for final closure.",
        "sync_to_directory": True
    })

    dir_profiles = pipeline_service.get_client_directory_profiles("u1")
    assert len(dir_profiles) == 1
    assert dir_profiles[0]["email"] == "john@acme.com"
    assert dir_profiles[0]["phone"] == "+91-9876543210"
    assert dir_profiles[0]["pipeline_stage"] == "FINAL_CLOSURE"


def test_delete_directory_client_by_id_and_by_email():
    res1 = pipeline_service.client_directory_collection.insert_one({
        "uid": "u1",
        "name": "Manual Client One",
        "email": "one@manual.com",
        "company": "ManualCo",
    })
    res2 = pipeline_service.client_directory_collection.insert_one({
        "uid": "u1",
        "name": "Manual Client Two",
        "email": "two@manual.com",
        "company": "ManualCo2",
    })

    # Delete by ObjectId string
    assert pipeline_service.delete_directory_client("u1", client_id=str(res1.inserted_id)) is True
    # Delete by email (case-insensitive)
    assert pipeline_service.delete_directory_client("u1", email="TWO@MANUAL.COM") is True
    # Non-existent returns False
    assert pipeline_service.delete_directory_client("u1", client_id=str(res2.inserted_id), email="missing@manual.com") is False
    assert pipeline_service.get_client_directory_profiles("u1") == []


def test_delete_pipeline_client_clears_directory_pipeline_stage():
    pipe_res = pipeline_service.pipeline_collection.insert_one({
        "uid": "u1",
        "company_name": "Stripe",
        "client_name": "Hugo",
        "client_email": "",
        "deal_stage": "DISCOVERY",
        "associated_contacts": [{"name": "Hugo", "email": ""}]
    })
    pipeline_service.client_directory_collection.insert_one({
        "uid": "u1",
        "name": "Hugo",
        "email": "",
        "company": "Stripe",
        "company_name": "Stripe",
        "pipeline_stage": "DISCOVERY",
        "pipeline_deal_value": 10000,
        "status": "DISCOVERY",
    })

    assert pipeline_service.delete_pipeline_client("u1", str(pipe_res.inserted_id)) is True
    assert pipeline_service.pipeline_collection.find_one({"uid": "u1"}) is None

    dir_profiles = pipeline_service.get_client_directory_profiles("u1")
    assert len(dir_profiles) == 1
    assert dir_profiles[0]["pipeline_stage"] is None
    assert dir_profiles[0]["pipeline_deal_value"] is None
    assert dir_profiles[0]["status"] == "Active"
