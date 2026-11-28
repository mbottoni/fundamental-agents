from sqlalchemy import Column, DateTime, Integer, String

from ..db.base_class import Base, TableNameMixin


class ProviderUsage(Base, TableNameMixin):
    """
    Requests made to a data provider, by hour and endpoint.

    The daily quota is shared by the API and the worker, which are separate
    processes, so the count has to live somewhere both can add to. It is kept
    by the hour so the last 24 can be summed: when the provider's own day ends
    is not documented, and a rolling total under the quota is under it
    whichever hour that is.
    """

    hour = Column(DateTime(timezone=True), primary_key=True)
    provider = Column(String, primary_key=True)
    endpoint = Column(String, primary_key=True)

    # Every attempt sent, retries included. The next three say how some of
    # them ended and are part of this number, not in addition to it.
    requests = Column(Integer, nullable=False, default=0, server_default="0")
    throttled = Column(Integer, nullable=False, default=0, server_default="0")
    restricted = Column(Integer, nullable=False, default=0, server_default="0")
    errors = Column(Integer, nullable=False, default=0, server_default="0")
    # Answered from the cache: no request was made.
    cache_hits = Column(Integer, nullable=False, default=0, server_default="0")

    def __repr__(self) -> str:
        return (
            f"<ProviderUsage(hour={self.hour}, provider={self.provider}, "
            f"endpoint={self.endpoint}, requests={self.requests})>"
        )
