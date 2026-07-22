"""Descarga de cifrados ChordPro desde un repositorio público de GitHub.

Permite buscar y traer canciones desde colecciones abiertas de cifrados en
formato ChordPro (p. ej. repos comunitarios de alabanza). Usa solo la librería
estándar (``urllib``): no agrega dependencias ni complica el empaquetado.

Solo fuentes legítimas: repositorios de acceso público. No raspa sitios de
cifrados con contenido con copyright (Ultimate Guitar, LaCuerda, etc.).
"""

from __future__ import annotations
import json
import urllib.error
import urllib.parse
import urllib.request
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


@dataclass(frozen=True)
class RemoteSong:
    """Un cifrado disponible en el repositorio remoto."""

    name: str        # nombre legible (archivo sin extensión)
    path: str        # ruta dentro del repo
    raw_url: str     # URL de descarga del contenido crudo


@dataclass
class SongRepository:
    """Un repo de GitHub con cifrados ChordPro. ``branch`` vacío → rama por defecto."""

    owner: str
    repo: str
    branch: str = ""
    _cache: list[RemoteSong] | None = field(default=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        # ``field(default=False)`` es centinela para "aún sin cargar" (None = vacío).
        object.__setattr__(self, "_cache", None)

    # -- red -----------------------------------------------------------

    def _get(self, url: str) -> bytes:
        request = urllib.request.Request(url, headers=_HEADERS)
        try:
            with urllib.request.urlopen(request, timeout=_TIMEOUT) as response:
                return response.read()
        except urllib.error.HTTPError as exc:
            raise SongSourceError(
                f"El servidor respondió {exc.code} al pedir {url}."
            ) from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise SongSourceError(
                "No se pudo conectar. Revisá tu conexión a internet."
            ) from exc

    def _resolve_branch(self) -> str:
        if self.branch:
            return self.branch
        data = json.loads(self._get(
            f"https://api.github.com/repos/{self.owner}/{self.repo}"))
        branch = data.get("default_branch") or "main"
        self.branch = branch
        return branch

    # -- listado / búsqueda -------------------------------------------

    def list_songs(self, *, refresh: bool = False) -> list[RemoteSong]:
        """Lista todos los cifrados ChordPro del repo (se cachea tras la 1ª vez)."""
        if self._cache is not None and not refresh:
            return self._cache
        branch = self._resolve_branch()
        tree = json.loads(self._get(
            f"https://api.github.com/repos/{self.owner}/{self.repo}"
            f"/git/trees/{branch}?recursive=1"))
        if tree.get("truncated"):
            # Árbol enorme truncado por la API: avisamos en vez de mentir con datos a medias.
            raise SongSourceError(
                "El repositorio es demasiado grande para listarlo completo.")
        songs: list[RemoteSong] = []
        for node in tree.get("tree", []):
            path = node.get("path", "")
            if node.get("type") == "blob" and path.lower().endswith(_CHORDPRO_EXTS):
                name = path.rsplit("/", 1)[-1]
                name = name.rsplit(".", 1)[0]
                # El path puede traer espacios y acentos: se codifica para la URL.
                quoted = urllib.parse.quote(path)
                songs.append(RemoteSong(
                    name=name, path=path,
                    raw_url=f"https://raw.githubusercontent.com/"
                            f"{self.owner}/{self.repo}/{branch}/{quoted}"))
        songs.sort(key=lambda s: s.name.lower())
        self._cache = songs
        return songs

    def search(self, query: str, *, refresh: bool = False) -> list[RemoteSong]:
        """Filtra los cifrados por subcadena (sin distinguir mayúsculas) en nombre/ruta."""
        songs = self.list_songs(refresh=refresh)
        needle = query.strip().lower()
        if not needle:
            return songs
        return [s for s in songs
                if needle in s.name.lower() or needle in s.path.lower()]

    def download(self, song: RemoteSong) -> str:
        """Descarga y devuelve el texto ChordPro de un cifrado remoto (UTF-8)."""
        return self._get(song.raw_url).decode("utf-8", errors="replace")


# Repositorio abierto por defecto (colección comunitaria de cifrados de alabanza).
DEFAULT_REPOSITORY = SongRepository("Wanrick", "chordpro-worship")
