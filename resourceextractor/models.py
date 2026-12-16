"""SQLAlchemy metadata for Phase 1 operational state.

The state-table schema is intentionally deferred until its processing,
publication, quarantine, and replay contract has been approved.
"""

from sqlalchemy.ext.declarative import declarative_base


Base = declarative_base()

