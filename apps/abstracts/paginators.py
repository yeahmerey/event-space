from rest_framework.pagination import PageNumberPagination


class CustomPagination(PageNumberPagination):
    """Provide configurable pagination for API endpoints."""
    page_size = 10
    page_size_query_param = "page_size"
    max_page_size = 100
