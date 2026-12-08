"""Wiring: reads the manifests, registers API routes and serves pages."""
import html
import inspect
import json
import logging
import os
import re
from dataclasses import dataclass
from importlib import import_module
from pathlib import Path
from urllib.parse import quote, urlsplit

from fastapi import FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.encoders import jsonable_encoder
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles

from app.backend import env  # noqa: F401  (loads .env first)
from app.backend.session import get_user
from app.backend.sitemap import extra
from core.backend.http import Context

ROOT = Path(__file__).resolve().parents[2]
DEV = os.environ.get("APP_DEV") == "1"
VITE = "http://localhost:5173"
site = json.loads((ROOT / "core/site.json").read_text())
SITE_URL = os.environ.get("SITE_URL", site["url"]).rstrip("/")
log = logging.getLogger("app")


@dataclass
class Page:
    path: str
    info: dict
    load: object = None


def modules():
    """(folder, manifest) for core and every feature that is on and has everything it requires."""
    found = {p.parent.name: (p.parent, json.loads(p.read_text())) for p in sorted((ROOT / "features").glob("*/manifest.json"))}
    found["core"] = (ROOT / "core", json.loads((ROOT / "core/manifest.json").read_text()))
    on, grew = [], True
    while grew:
        grew = False
        for name, (_, manifest) in found.items():
            if name not in on and manifest.get("enabled", True) and all(n in on for n in manifest["requires"]):
                on.append(name)
                grew = True
    return [found[name] for name in sorted(on)]


def python_module(folder, kind, name):
    return import_module(".".join([*folder.relative_to(ROOT).parts, "backend", kind, name]))


app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
pages = []


def origin_of(address):
    """scheme://host[:port], without a default port."""
    parts = urlsplit(address)
    default = {"http": ":80", "https": ":443"}.get(parts.scheme, "")
    return f"{parts.scheme}://{parts.netloc.lower().removesuffix(default)}"


@app.middleware("http")
async def same_origin(request: Request, call_next):
    """Refuse changes sent from another website.

    The sender must match this request's scheme, host and port, or the public SITE_URL (for HTTPS proxies).
    """
    origin = request.headers.get("origin")
    if (request.url.path.startswith("/api/") and request.method not in ("GET", "HEAD", "OPTIONS")
            and origin and origin_of(origin) not in (
                origin_of(f"{request.url.scheme}://{request.headers.get('host')}"), origin_of(SITE_URL))):
        return JSONResponse({"error": "Forbidden"}, 403)
    return await call_next(request)


for folder, manifest in modules():
    for page in manifest.get("pages", []):
        load = python_module(folder, "loaders", page["loader"]).load if page.get("loader") else None
        pages.append(Page(page["path"], page, load))
    for route in manifest.get("api", []):
        handlers = python_module(folder, "api", route["handler"])
        for method in ("GET", "POST", "PUT", "PATCH", "DELETE"):
            if handler := getattr(handlers, method, None):
                app.add_api_route(route["path"].replace("[", "{").replace("]", "}"), handler, methods=[method])


def head_for(page, status, path, meta):
    info = page.info if page else {}
    ok = status == 200
    title = f"Error {status}" if not ok else meta.get("title") or info.get("title") or info.get("label")
    indexable = info.get("indexable", info.get("area") == "public")
    hidden = not ok or site["mode"] == "private" or not meta.get("indexable", indexable)
    return {
        "title": f"{title} · {site['name']}" if ok and title else title or site["name"],
        "description": meta.get("description") or info.get("description") or site["description"],
        "canonical": None if hidden else SITE_URL + quote(path),
    }


def template():
    if not DEV:
        return (ROOT / "dist/client/index.html").read_text()
    text = (ROOT / "index.html").read_text().replace('src="/', f'src="{VITE}/')
    return text.replace("<!--head-->", f'<!--head-->\n  <script type="module" src="{VITE}/@vite/client"></script>')


def send(request, state, page=None, meta=None):
    status = state["status"]
    head = head_for(page, status, request.url.path, meta or {})
    headers = {"vary": "x-page"}
    # In-place navigation asks for the page's data instead of HTML.
    if request.headers.get("x-page"):
        return JSONResponse({"state": state, "head": head}, status, {**headers, "x-page": "1", "cache-control": "no-store"})
    tags = [f"<title>{html.escape(head['title'])}</title>",
            f'<meta name="description" content="{html.escape(head["description"])}">',
            f'<link rel="canonical" href="{html.escape(head["canonical"])}">' if head["canonical"]
            else '<meta name="robots" content="noindex, nofollow">']
    prebuilt = ROOT / "dist/pages" / f"{quote(state['route'], safe='')}.html"
    body = prebuilt.read_text() if status == 200 and not DEV and not state["user"] and prebuilt.is_file() else ""
    built_head = ROOT / "dist/head.html"
    if not DEV and built_head.is_file():
        tags.append(built_head.read_text())
    data = json.dumps(state).replace("<", "\\u003c")
    text = (template().replace("<!--head-->", "\n  ".join(tags))
            .replace("<!--app-->", body)
            .replace("<!--state-->", f'<script type="application/json" id="state">{data}</script>'))
    return HTMLResponse(text, status, headers)


def blank(status):
    return {"status": status, "route": "", "data": None, "params": {}, "user": None}


async def call(function, *args):
    """Runs a loader or get_user. Plain `def` ones run in a thread, so they don't hold up other requests."""
    if inspect.iscoroutinefunction(function):
        return await function(*args)
    return await run_in_threadpool(function, *args)


def page_route(page):
    async def show(request: Request):
        try:
            params = dict(request.path_params)
            user = await call(get_user, request)
            data = await call(page.load, Context(params, dict(request.query_params), user, request)) if page.load else None
            data = jsonable_encoder(data)
            meta = data.pop("_meta", None) if isinstance(data, dict) else None
            state = {"status": 200, "route": page.path, "data": data, "params": params, "user": jsonable_encoder(user)}
            return send(request, state, page, meta)
        except HTTPException as error:
            return send(request, blank(error.status_code if error.status_code in (401, 403, 404) else 500))
        except Exception:
            log.exception("Page failed: %s", page.path)
            return send(request, blank(500))
    return show


@app.get("/robots.txt")
def robots():
    if site["mode"] == "private":
        return PlainTextResponse("User-agent: *\nDisallow: /\n")
    return PlainTextResponse(f"User-agent: *\nDisallow: /api/\nSitemap: {SITE_URL}/sitemap.xml\n")


@app.get("/sitemap.xml")
def sitemap():
    listed = [p.path for p in pages if p.info.get("indexable", p.info["area"] == "public") and "[" not in p.path]
    paths = [] if site["mode"] == "private" else [*listed, *extra]
    urls = "".join(f"<url><loc>{html.escape(SITE_URL + path)}</loc></url>" for path in paths)
    return Response(f'<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>',
                    media_type="application/xml")


# The bare-project manual. Delete welcome.html when you build the home page.
if (ROOT / "welcome.html").is_file():
    app.add_api_route("/", lambda: HTMLResponse((ROOT / "welcome.html").read_text()), methods=["GET"])

# Fixed URLs first, then ones with [params].
for page in sorted(pages, key=lambda p: "[" in p.path):
    app.add_api_route(re.sub(r"\[(\w+)\]", r"{\1}", page.path), page_route(page), methods=["GET"])


@app.exception_handler(404)
async def not_found(request: Request, _error):
    if request.url.path.startswith("/api/"):
        return JSONResponse({"error": "Not found"}, 404)
    return send(request, blank(404))


@app.exception_handler(Exception)
async def failed(_request: Request, _error):
    return JSONResponse({"error": "Request failed"}, 500)


# Built files (or, in dev, files in public/).
static = ROOT / ("public" if DEV else "dist/client")
if static.is_dir():
    app.mount("/", StaticFiles(directory=static))


if __name__ == "__main__":  # npm start
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", "3000")))
