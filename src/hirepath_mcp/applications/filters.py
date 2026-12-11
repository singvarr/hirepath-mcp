from sqlalchemy_filterset import BaseFilterSet, Filter, InFilter, RangeFilter
from sqlalchemy.sql import operators as sa_op

from hirepath_mcp.applications.models import Application


class ApplicationFilterSet(BaseFilterSet[Application]):
    """Filters for `ApplicationFilters`: each attribute name matches a field of that DTO.

    Filters are combined with AND. Only the query is built here; the cursor paginator runs it.
    """

    company = Filter(Application.company, lookup_expr=sa_op.ilike_op)
    applied_between = RangeFilter(Application.applied_on)
    statuses = InFilter(Application.status)
