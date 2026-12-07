from dataclasses import dataclass

from fastapi import Request


@dataclass
class Context:
    """What a page loader receives. A loader returns the page's data; it is sent to the browser.
    To show an error page: raise fastapi.HTTPException(404) (or 401, 403)."""

    params: dict
    query: dict
    user: object
    request: Request
