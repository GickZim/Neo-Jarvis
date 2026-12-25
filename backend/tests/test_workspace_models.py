import pytest
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import BusinessSetting, BusinessWorkspace
from app.models.base import Base


@pytest.fixture
def session():
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session
    engine.dispose()


def test_workspace_settings_round_trip(session):
    workspace = BusinessWorkspace(name="NeoTech", slug="neotech", business_type="technology")
    session.add(workspace)
    session.flush()
    setting = BusinessSetting(
        workspace_id=workspace.id, setting_key="display", setting_value={"compact": True}
    )
    session.add(setting)
    session.commit()
    session.refresh(setting)
    assert setting.setting_value == {"compact": True}
    assert workspace.timezone == "UTC"


def test_slug_is_unique(session):
    session.add_all([
        BusinessWorkspace(name="One", slug="same", business_type="other"),
        BusinessWorkspace(name="Two", slug="same", business_type="other"),
    ])
    with pytest.raises(IntegrityError):
        session.commit()


def test_setting_keys_are_unique_per_workspace(session):
    first = BusinessWorkspace(name="One", slug="one", business_type="other")
    second = BusinessWorkspace(name="Two", slug="two", business_type="other")
    session.add_all([first, second])
    session.flush()
    session.add_all([
        BusinessSetting(workspace_id=first.id, setting_key="display", setting_value={}),
        BusinessSetting(workspace_id=second.id, setting_key="display", setting_value={}),
    ])
    session.commit()
    session.add(BusinessSetting(workspace_id=first.id, setting_key="display", setting_value={}))
    with pytest.raises(IntegrityError):
        session.commit()

