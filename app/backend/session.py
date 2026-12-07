from fastapi import Request


def get_user(request: Request):
    """Who is signed in, as a dict with only fields safe to send to the browser. Call your login feature here."""
    return None
