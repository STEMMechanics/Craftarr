from fastapi.staticfiles import StaticFiles
from starlette.datastructures import QueryParams


class VersionedStaticFiles(StaticFiles):
    """Cache public bundled assets, never templates or API responses."""

    _BUNDLED = frozenset({"style.css", "server-manager.css", "app.js", "editor.js"})

    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        if path in self._BUNDLED and response.status_code in {200, 304}:
            query = QueryParams(scope.get("query_string", b""))
            if query.get("v"):
                # Releases change v, but local or in-place builds do not always
                # do that. Keep freshness bounded rather than immutable.
                response.headers["Cache-Control"] = "public, max-age=300"
        return response
