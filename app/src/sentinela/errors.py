"""Errors shared by the query layers and the MCP servers."""


class QueryError(ValueError):
    """Bad input or a missing record; the message is meant for the caller."""
