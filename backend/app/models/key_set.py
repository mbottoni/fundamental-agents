from sqlalchemy import Column, Integer, String

from ..db.base_class import Base, TableNameMixin, TimestampMixin


class KeySet(Base, TableNameMixin, TimestampMixin):
    """
    A random id for the accounts' keys as a whole. There is one row.

    A backup from before this has none, so restoring it makes a new one. It may
    be from before the keys too, and then they are new as well, and match
    nothing that was recorded. A different id is how that is noticed.
    """

    id = Column(Integer, primary_key=True)
    key_set = Column(String(32), unique=True, nullable=False)
