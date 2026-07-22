"""Pruebas de la capa de fuentes online (sin red: repos simulados)."""

from __future__ import annotations
import pytest

from utils.song_source import (MultiRepository, RemoteSong, SongSourceError,
                               _filter)


def _song(name: str, source: str = "o/r") -> RemoteSong:
    return RemoteSong(name=name, path=f"{name}.cho",
                      raw_url=f"https://x/{name}", source=source)


class _FakeRepo:
    """Repo simulado con la interfaz que usa ``MultiRepository`` (sin red)."""

    def __init__(self, label: str, songs: list[RemoteSong], fail: bool = False):
        self.label = label
        self._songs = songs
        self._fail = fail

    def list_songs(self, *, refresh: bool = False) -> list[RemoteSong]:
        if self._fail:
            raise SongSourceError("boom")
        return self._songs


# ----------------------------------------------------------------------
# Filtro
# ----------------------------------------------------------------------

def test_filter_is_case_insensitive_substring():
    songs = [_song("Amazing Grace"), _song("Grace Like Rain"), _song("Oceans")]
    hits = _filter(songs, "grace")
    assert {s.name for s in hits} == {"Amazing Grace", "Grace Like Rain"}


def test_filter_empty_query_returns_all():
    songs = [_song("A"), _song("B")]
    assert _filter(songs, "  ") == songs


# ----------------------------------------------------------------------
# Agregación de varias fuentes
# ----------------------------------------------------------------------

def test_multi_merges_and_sorts():
    a = _FakeRepo("repo/a", [_song("Zion", "repo/a"), _song("Alpha", "repo/a")])
    b = _FakeRepo("repo/b", [_song("Beta", "repo/b")])
    multi = MultiRepository([a, b])
    names = [s.name for s in multi.list_songs()]
    assert names == ["Alpha", "Beta", "Zion"]  # ordenado alfabéticamente


def test_multi_tolerates_one_failing_source():
    good = _FakeRepo("repo/good", [_song("Hope", "repo/good")])
    bad = _FakeRepo("repo/bad", [], fail=True)
    multi = MultiRepository([good, bad])
    names = [s.name for s in multi.list_songs()]
    assert names == ["Hope"]  # se ignora la fuente caída


def test_multi_raises_when_all_sources_fail():
    multi = MultiRepository([
        _FakeRepo("a", [], fail=True), _FakeRepo("b", [], fail=True)])
    with pytest.raises(SongSourceError):
        multi.list_songs()


def test_multi_search_filters_across_sources():
    a = _FakeRepo("repo/a", [_song("Amazing Grace", "repo/a")])
    b = _FakeRepo("repo/b", [_song("Grace Alone", "repo/b"), _song("Oceans", "repo/b")])
    multi = MultiRepository([a, b])
    hits = multi.search("grace")
    assert {s.name for s in hits} == {"Amazing Grace", "Grace Alone"}
