from datetime import date

from polyfactory import Ignore
from polyfactory.factories.sqlalchemy_factory import SQLAlchemyFactory

from hirepath_mcp.applications.models import Application


class ApplicationFactory(SQLAlchemyFactory[Application]):
    """
    Builds `Application` rows; bound to a session by the `db_session` fixture for `create_async`.
    """

    # Status history is written by the service, not generated: tests add the rows they need.
    __set_relationships__ = False

    # Timestamps come from the server defaults, like in production.
    # Pass them explicitly when a test needs a known order (e.g. cursor pagination).
    created_at = Ignore()
    updated_at = Ignore()

    @classmethod
    def company(cls) -> str:
        return cls.__faker__.company()

    @classmethod
    def role(cls) -> str:
        return cls.__faker__.job()[:200]

    @classmethod
    def url(cls) -> str:
        return cls.__faker__.url()

    @classmethod
    def notes(cls) -> str:
        return cls.__faker__.sentence()

    @classmethod
    def applied_on(cls) -> date:
        # Always set: a non-WISHLIST row without it violates the applied_on CHECK constraint.
        # Pass `applied_on=None` together with `status=WISHLIST` when a test needs no date.
        return cls.__faker__.date_object()
