"""Pruebas del importador/exportador ChordPro."""

from __future__ import annotations

from models.song import Song, Section, Line, Syllable, Chord
from utils.chordpro import parse_chordpro, song_to_chordpro


def _lyric_of(line: Line) -> str:
    """Texto plano de una línea (une sílabas)."""
    return "".join(s.text for s in line.syllables).strip()


def _chords_of(line: Line) -> list[str]:
    """Valores de acorde de una línea, en orden."""
    return [s.chord.value for s in line.syllables if s.chord]


def _all_chords(song: Song) -> list[str]:
    return [s.chord.value for s in song.all_syllables() if s.chord]


# ----------------------------------------------------------------------
# Metadatos
# ----------------------------------------------------------------------

def test_title_and_author_directives():
    song = parse_chordpro("{title: Amazing Grace}\n{artist: John Newton}\nAmazing grace")
    assert song.title == "Amazing Grace"
    assert song.author == "John Newton"


def test_short_title_directive():
    song = parse_chordpro("{t: Sublime Gracia}\nletra")
    assert song.title == "Sublime Gracia"


def test_key_sets_key_and_original_key():
    song = parse_chordpro("{key: G}\n[G]hola")
    assert song.key == "G"
    assert song.original_key == "G"


def test_capo_parsed_as_int():
    song = parse_chordpro("{capo: 3}\n[G]hola")
    assert song.capo == 3


def test_bad_capo_is_ignored():
    song = parse_chordpro("{capo: high}\n[G]hola")
    assert song.capo == 0


def test_unmapped_metadata_goes_to_notes():
    song = parse_chordpro("{tempo: 120}\n{ccli: 12345}\n[G]hola")
    assert song.notes is not None
    assert "tempo: 120" in song.notes
    assert "ccli: 12345" in song.notes


def test_default_title_when_missing():
    song = parse_chordpro("[G]hola mundo", default_title="Desde archivo")
    assert song.title == "Desde archivo"


# ----------------------------------------------------------------------
# Acordes en línea → sílabas
# ----------------------------------------------------------------------

def test_inline_chord_attaches_near_its_syllable():
    song = parse_chordpro("{title: T}\nA[G]mazing [D]grace")
    # G y D deben aparecer, en ese orden, en la única sección de letra.
    assert _all_chords(song) == ["G", "D"]


def test_chord_at_start_of_word():
    song = parse_chordpro("{title: T}\n[C]Hola [G]mundo")
    assert _all_chords(song) == ["C", "G"]


def test_line_without_chords_has_no_chords():
    song = parse_chordpro("{title: T}\nsolo letra sin acordes")
    assert _all_chords(song) == []
    assert _lyric_of(song.sections[0].lines[0]) == "solo letra sin acordes"


def test_chord_only_line_becomes_slots():
    song = parse_chordpro("{title: T}\n{sov}\n[G] [C] [D]\n{eov}")
    chords = _all_chords(song)
    assert chords == ["G", "C", "D"]


# ----------------------------------------------------------------------
# Secciones
# ----------------------------------------------------------------------

def test_start_of_chorus_creates_chorus():
    song = parse_chordpro("{title: T}\n{start_of_chorus}\n[G]coro\n{end_of_chorus}")
    chorus = [s for s in song.sections if s.type == "chorus"]
    assert len(chorus) == 1
    assert chorus[0].label == "Coro"


def test_short_section_directives():
    text = "{title: T}\n{sov}\n[G]verso\n{eov}\n{soc}\n[C]coro\n{eoc}"
    song = parse_chordpro(text)
    types = [s.type for s in song.sections]
    assert types == ["verse", "chorus"]


def test_start_of_verse_label_argument():
    song = parse_chordpro("{title: T}\n{start_of_verse: Estrofa 1}\n[G]hola\n{end_of_verse}")
    assert song.sections[0].label == "Estrofa 1"
    assert song.sections[0].type == "verse"


def test_comment_used_as_section_header():
    song = parse_chordpro("{title: T}\n{comment: Chorus}\n[G]coro")
    assert song.sections[0].type == "chorus"
    assert song.sections[0].label == "Chorus"


def test_blank_lines_split_auto_verses():
    text = "{title: T}\nprimera estrofa\n\nsegunda estrofa"
    song = parse_chordpro(text)
    assert len(song.sections) == 2
    assert song.sections[0].label == "Estrofa 1"
    assert song.sections[1].label == "Estrofa 2"


def test_blank_lines_do_not_split_explicit_section():
    text = "{title: T}\n{sov}\nlinea uno\n\nlinea dos\n{eov}"
    song = parse_chordpro(text)
    verses = [s for s in song.sections if s.type == "verse"]
    assert len(verses) == 1


def test_empty_input_yields_one_section():
    song = parse_chordpro("{title: Vacia}")
    assert len(song.sections) == 1


def test_file_comment_lines_are_ignored():
    song = parse_chordpro("# esto es un comentario\n{title: T}\n[G]hola")
    assert song.title == "T"
    assert _all_chords(song) == ["G"]


# ----------------------------------------------------------------------
# Exportación y round-trip
# ----------------------------------------------------------------------

def test_export_includes_metadata():
    song = Song(id=1, title="Cancion", author="Autor", key="G", capo=2)
    song.sections.append(Section(id=1, position=0, type="verse", label="Estrofa 1"))
    out = song_to_chordpro(song)
    assert "{title: Cancion}" in out
    assert "{artist: Autor}" in out
    assert "{key: G}" in out
    assert "{capo: 2}" in out


def test_export_inlines_chords():
    line = Line(id=1, position=0, syllables=[
        Syllable(id=1, position=0, text="Ho", chord=Chord(id=1, value="C")),
        Syllable(id=2, position=1, text="la"),
    ])
    song = Song(id=1, title="T")
    song.sections.append(Section(id=1, position=0, type="verse", label="E", lines=[line]))
    out = song_to_chordpro(song)
    assert "[C]Hola" in out


# ----------------------------------------------------------------------
# Dialecto OnSong (metadatos "Clave: valor", encabezados "Chorus:")
# ----------------------------------------------------------------------

def test_onsong_metadata_header():
    text = "Title: 10000 Reasons\nArtist: Matt Redman\nKey: G\nCapo: 2\n\n[G]Bless the Lord"
    song = parse_chordpro(text)
    assert song.title == "10000 Reasons"
    assert song.author == "Matt Redman"
    assert song.key == "G"
    assert song.capo == 2
    assert _all_chords(song) == ["G"]


def test_onsong_section_headers():
    text = "Title: T\n\nVerse 1:\n[G]primera\n\nChorus:\n[C]coro"
    song = parse_chordpro(text)
    types = [s.type for s in song.sections]
    assert "chorus" in types
    assert song.sections[0].type == "verse"


def test_onsong_lyric_with_colon_is_not_metadata():
    # Una línea de letra con dos puntos, ya fuera del bloque de cabecera, es letra.
    text = "Title: T\n\n[G]Verse 1\nSeñor te alabo: mi Rey"
    song = parse_chordpro(text)
    joined = " ".join(_lyric_of(l) for s in song.sections for l in s.lines)
    assert "alabo" in joined


def test_onsong_unmapped_meta_to_notes():
    text = "Title: T\nTempo: 72\nCCLI: 6016351\n\n[G]hola"
    song = parse_chordpro(text)
    assert song.notes and "Tempo: 72" in song.notes
    assert "CCLI: 6016351" in song.notes


def test_round_trip_preserves_chords_and_metadata():
    original = "{title: Prueba}\n{artist: Yo}\n{key: G}\n{start_of_verse: Estrofa 1}\n" \
               "A[G]mazing [D]grace\n{end_of_verse}"
    song = parse_chordpro(original)
    exported = song_to_chordpro(song)
    reparsed = parse_chordpro(exported)
    assert reparsed.title == "Prueba"
    assert reparsed.author == "Yo"
    assert reparsed.key == "G"
    assert _all_chords(song) == _all_chords(reparsed)
