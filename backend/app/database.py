from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings


def create_database_engine(settings: Settings) -> Engine:
    """Create the shared SQLAlchemy engine; connections are opened when first needed."""
    return create_engine(settings.database_url, pool_pre_ping=True)


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    """Create the SQLAlchemy session factory used by request handlers."""
    return sessionmaker(bind=engine, class_=Session, expire_on_commit=False)
