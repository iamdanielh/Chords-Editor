"""Descarga de cifrados ChordPro/OnSong desde repositorios públicos de GitHub.

Permite buscar y traer canciones desde colecciones abiertas de cifrados (repos
comunitarios de alabanza). Usa solo la librería estándar (``urllib``): no agrega
dependencias ni complica el empaquetado.

``SongRepository`` es una fuente (un repo). ``MultiRepository`` agrega varias y
busca en todas a la vez (en paralelo, tolerando que alguna falle). Solo fuentes
legítimas de acceso público; no raspa sitios de cifrados con copyright.
"""

from __future__ import annotations
import json
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

# Extensiones que trata como cifrados. Incluye OnSong (.onsong) y texto plano
# (.txt), que es como guardan sus cifrados casi todos los repos comunitarios;
# el parser entiende ambos dialectos (ChordPro y OnSong).
_CHORDPRO_EXTS = (".cho", ".chopro", ".chordpro", ".pro", ".crd", ".cro",
                  ".onsong", ".txt")

# Cabeceras: GitHub exige un User-Agent y devuelve JSON en la API v3.
_HEADERS = {
    "User-Agent": "HymnChords",
    "Accept": "application/vnd.github+json",
}

_TIMEOUT = 15  # segundos


class SongSourceError(Exception):
    """Fallo al listar o descargar desde un repositorio online (red, formato…)."""


def _http_get(url: str) -> bytes:
    """GET crudo con cabeceras de GitHub, traduciendo errores a ``SongSourceError``."""
    request = urllib.request.Request(url, headers=_HEADERS)
    try:
        with urllib.request.urlopen(request, timeout=_TIMEOUT) as response:
            return response.read()
    except urllib.error.HTTPError as exc:
        raise SongSourceError(
            f"El servidor respondió {exc.code} al pedir {url}.") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise SongSourceError(
            "No se pudo conectar. Revisá tu conexión a internet.") from exc


@dataclass(frozen=True)
class RemoteSong:
    """Un cifrado disponible en un repositorio remoto."""

    name: str        # nombre legible (archivo sin extensión)
    path: str        # ruta dentro del repo
    raw_url: str     # URL de descarga del contenido crudo
    source: str      # repo de origen, «owner/repo» (para mostrar)


@dataclass
class SongRepository:
    """Un repo de GitHub con cifrados. ``branch`` vacío → se resuelve la rama por
    defecto (una llamada extra a la API)."""

    owner: str
    repo: str
    branch: str = ""
    _cache: list[RemoteSong] | None = field(default=None, repr=False, compare=False)

    @property
    def label(self) -> str:
        return f"{self.owner}/{self.repo}"

    def _resolve_branch(self) -> str:
        if self.branch:
            return self.branch
        data = json.loads(_http_get(
            f"https://api.github.com/repos/{self.owner}/{self.repo}"))
        self.branch = data.get("default_branch") or "main"
        return self.branch

    def list_songs(self, *, refresh: bool = False) -> list[RemoteSong]:
        """Lista todos los cifrados del repo (se cachea tras la 1ª vez)."""
        if self._cache is not None and not refresh:
            return self._cache
        branch = self._resolve_branch()
        tree = json.loads(_http_get(
            f"https://api.github.com/repos/{self.owner}/{self.repo}"
            f"/git/trees/{branch}?recursive=1"))
        if tree.get("truncated"):
            raise SongSourceError(
                "El repositorio es demasiado grande para listarlo completo.")
        songs: list[RemoteSong] = []
        for node in tree.get("tree", []):
            path = node.get("path", "")
            if node.get("type") == "blob" and path.lower().endswith(_CHORDPRO_EXTS):
                name = path.rsplit("/", 1)[-1].rsplit(".", 1)[0]
                quoted = urllib.parse.quote(path)
                songs.append(RemoteSong(
                    name=name, path=path, source=self.label,
                    raw_url=f"https://raw.githubusercontent.com/"
                            f"{self.owner}/{self.repo}/{branch}/{quoted}"))
        songs.sort(key=lambda s: s.name.lower())
        self._cache = songs
        return songs

    def search(self, query: str, *, refresh: bool = False) -> list[RemoteSong]:
        """Filtra los cifrados por subcadena (sin distinguir mayúsculas)."""
        return _filter(self.list_songs(refresh=refresh), query)

    def download(self, song: RemoteSong) -> str:
        """Descarga el texto de un cifrado (UTF-8)."""
        return _http_get(song.raw_url).decode("utf-8", errors="replace")


@dataclass
class MultiRepository:
    """Varias fuentes combinadas: busca en todas a la vez y junta los resultados."""

    repositories: list[SongRepository]
    label: str = "Todas las fuentes"

    def list_songs(self, *, refresh: bool = False) -> list[RemoteSong]:
        """Todos los cifrados de todas las fuentes. En paralelo; si alguna falla,
        se omite (mientras al menos una responda). Si fallan todas, lanza error."""
        results: list[list[RemoteSong]] = []
        errors: list[SongSourceError] = []

        def fetch(repo: SongRepository) -> None:
            try:
                results.append(repo.list_songs(refresh=refresh))
            except SongSourceError as exc:
                errors.append(exc)

        with ThreadPoolExecutor(max_workers=min(8, len(self.repositories))) as pool:
            list(pool.map(fetch, self.repositories))

        if not results and errors:
            raise errors[0]
        merged = [song for group in results for song in group]
        merged.sort(key=lambda s: s.name.lower())
        return merged

    def search(self, query: str, *, refresh: bool = False) -> list[RemoteSong]:
        return _filter(self.list_songs(refresh=refresh), query)

    def download(self, song: RemoteSong) -> str:
        return _http_get(song.raw_url).decode("utf-8", errors="replace")


def _filter(songs: list[RemoteSong], query: str) -> list[RemoteSong]:
    """Filtra por subcadena en nombre/ruta (sin distinguir mayúsculas)."""
    needle = query.strip().lower()
    if not needle:
        return songs
    return [s for s in songs
            if needle in s.name.lower() or needle in s.path.lower()]


# Fuentes abiertas por defecto (colecciones comunitarias de cifrados). La rama se
# fija (verificada) para ahorrar una llamada de API por repo.
DEFAULT_REPOSITORIES = [
    SongRepository("MarceloRemeseiro", "open-worship-songs", "main"),
    SongRepository("mattgraham", "worship", "master"),
    SongRepository("Wanrick", "chordpro-worship", "master"),
    SongRepository("bahaisongproject", "bahai-songs-chordpro", "main"),
    SongRepository("TheZachAttack01", "songbook", "main"),
    SongRepository("joeycortez42", "worship", "master"),
    SongRepository("cwm-coding-with-mike", "chordpro-songs", "master"),
]

# Fuente por defecto del buscador: todas combinadas.
DEFAULT_REPOSITORY = MultiRepository(DEFAULT_REPOSITORIES)
