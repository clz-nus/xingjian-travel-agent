import pytest
from fastapi.testclient import TestClient
from backend.app import main,workspace
from backend.app.storage import Store

@pytest.fixture
def client(tmp_path,monkeypatch):
    monkeypatch.setattr(main,"store",Store(tmp_path/"test.db"))
    monkeypatch.setattr(workspace,"store",main.store)
    monkeypatch.setattr(main,"locks",{})
    monkeypatch.setattr(main,"turns",{})
    with TestClient(main.app) as c:
        yield c

@pytest.fixture(autouse=True)
def isolate_rail_network(monkeypatch):
    from backend.app import ticket_services
    monkeypatch.setattr(ticket_services,'rail_enabled',lambda:False)

@pytest.fixture(autouse=True)
def isolate_flyai_network(monkeypatch):
    from backend.app import flyai
    monkeypatch.setattr(flyai,'selected',lambda:False)

@pytest.fixture(autouse=True)
def isolate_transport_model(monkeypatch):
    from backend.app import transport_planner
    monkeypatch.setattr(transport_planner,'model_key',lambda:'')


@pytest.fixture(autouse=True)
def isolate_chat_network(monkeypatch):
    from backend.app import agent
    monkeypatch.setattr(agent,'model_key',lambda:'')


@pytest.fixture(autouse=True)
def isolate_intent_reasoning(monkeypatch):
    from backend.app import agent_plan
    monkeypatch.setattr(agent_plan,'reasoning_enabled',lambda:False)
