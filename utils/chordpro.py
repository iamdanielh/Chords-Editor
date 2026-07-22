"""Importar y exportar canciones en formato ChordPro (.cho / .chordpro / .pro).

ChordPro es el estándar de facto para cifrados: la letra lleva los acordes EN
LÍNEA, entre corchetes, justo antes de la sílaba sobre la que suenan
(``A[G]mazing [D]grace``), y las directivas van entre llaves (``{title: ...}``,
``{start_of_chorus}``). Es el formato que usan OnSong, Ultimate Guitar, los
repos abiertos de GitHub, etc., así que soportarlo abre la puerta a todo ese
ecosistema.

Estrategia: **no reinventamos la alineación**. Convertimos cada línea de acordes
en línea al formato "acordes sobre la letra por columnas" (el mismo que pega la
gente desde Cifra Club) y lo pasamos por ``_attach_chords`` de ``lyrics_parser``.
Así una canción importada de ChordPro queda idéntica a una pegada a mano: mismas
sílabas, misma asignación de acordes, mismo comportamiento al editar/transponer.
"""

from __future__ import annotations
import re

from models.song import Song, Section, Line, Syllable, Chord
from utils.lyrics_parser import _attach_chords

# Una línea que es SOLO una directiva: ``{name}`` o ``{name: argumento}``.
_DIRECTIVE_RE = re.compile(r"^\{\s*([A-Za-z_][\w-]*)\s*(?::\s*(.*?))?\s*\}$")

# Acorde en línea dentro de la letra: ``[G]``, ``[Am7]``, ``[G/B]``.
_INLINE_CHORD_RE = re.compile(r"\[([^\]]*)\]")

# Directivas de metadatos → dónde van en el modelo Song.
_META_TITLE = {"title", "t"}
_META_AUTHOR = {"artist", "composer", "author", "subtitle", "st"}
_META_KEY = {"key"}
_META_CAPO = {"capo"}

# Directivas que ABREN una sección: nombre → (etiqueta por defecto, tipo).
_SECTION_START = {
    "start_of_chorus": ("Coro", "chorus"),
    "soc": ("Coro", "chorus"),
    "start_of_verse": ("Estrofa", "verse"),
    "sov": ("Estrofa", "verse"),
    "start_of_bridge": ("Puente", "bridge"),
    "sob": ("Puente", "bridge"),
    "start_of_part": ("Parte", "verse"),
    "sop": ("Parte", "verse"),
    "start_of_tab": ("Tab", "verse"),
    "sot": ("Tab", "verse"),
    "start_of_intro": ("Introducción", "intro"),
    "start_of_outro": ("Final", "outro"),
}
_SECTION_END = {
    "end_of_chorus", "eoc", "end_of_verse", "eov", "end_of_bridge", "eob",
    "end_of_part", "eop", "end_of_tab", "eot", "end_of_intro", "end_of_outro",
}

# Directivas de comentario, que muchos cifrados usan como encabezado de sección
# (``{comment: Verse 1}``) en vez de ``{start_of_verse}``.
_COMMENT = {"comment", "c", "comment_italic", "ci", "comment_box", "cb"}

# Palabras clave (ES/EN) para clasificar una etiqueta libre en un tipo de sección.
_TYPE_KEYWORDS = [
    ("chorus", ("chorus", "coro", "estribillo", "refrain", "tag")),
    ("bridge", ("bridge", "puente")),
    ("intro", ("intro", "introduction", "introduccion", "interlude",
               "instrumental", "interludio")),
    ("outro", ("outro", "final", "ending", "coda")),
    ("verse", ("verse", "estrofa", "verso", "pre-chorus", "prechorus",
               "vamp", "turnaround")),
]

# Metadatos estilo OnSong (líneas ``Clave: valor`` al inicio del archivo, sin
# llaves). El valor decide dónde va en el modelo; lo no mapeado va a ``notes``.
_ONSONG_TITLE = {"title"}
_ONSONG_AUTHOR = {"artist", "author", "composer", "subtitle"}
_ONSONG_KEY = {"key"}
_ONSONG_CAPO = {"capo"}
# Conjunto de todas las claves de metadato reconocidas (para no confundir una
# línea de letra con dos puntos —«Señor: escucha»— con un metadato).
_ONSONG_META_KEYS = (_ONSONG_TITLE | _ONSONG_AUTHOR | _ONSONG_KEY | _ONSONG_CAPO
                     | {"tempo", "time", "duration", "ccli", "copyright", "flow",
                        "book", "number", "presentation", "keywords", "topic"})

# ``Clave: valor`` — clave de una o dos palabras al inicio de línea.
_ONSONG_META_RE = re.compile(r"^([A-Za-z][A-Za-z ]{0,20}?):\s*(.*)$")

# Encabezado de sección estilo OnSong: ``Chorus:``, ``Verse 1:``, ``Bridge:``.
_ONSONG_SECTION_RE = re.compile(r"^([A-Za-z][A-Za-z .'\-]*?)\s*(\d+)?\s*:$")

# Directivas de exportación por tipo de sección: tipo → (abrir, cerrar).
_SECTION_ENV = {
    "chorus": ("start_of_chorus", "end_of_chorus"),
    "verse": ("start_of_verse", "end_of_verse"),
    "bridge": ("start_of_bridge", "end_of_bridge"),
    "intro": ("start_of_verse", "end_of_verse"),
    "outro": ("start_of_verse", "end_of_verse"),
}


def _strip_accents(text: str) -> str:
    return text.translate(str.maketrans("áéíóúü", "aeiouu"))


def _label_to_type(label: str) -> str | None:
    """Tipo de sección de una etiqueta, o None si no reconoce ninguna palabra clave."""
    normalized = _strip_accents(label.lower())
    for section_type, keywords in _TYPE_KEYWORDS:
        if any(k in normalized for k in keywords):
            return section_type
    return None


def _classify(label: str) -> str:
    """Como ``_label_to_type`` pero con 'verse' por defecto (para etiquetas libres)."""
    return _label_to_type(label) or "verse"


def _onsong_section(line: str) -> tuple[str, str] | None:
    """(etiqueta, tipo) si la línea es un encabezado OnSong (``Chorus:``); si no, None.

    Exige que la etiqueta contenga una palabra clave de sección conocida, para no
    tomar por encabezado una línea de letra que termine en dos puntos.
    """
    match = _ONSONG_SECTION_RE.match(line.strip())
    if not match:
        return None
    label = line.strip().rstrip(":").strip()
    section_type = _label_to_type(label)
    return (label, section_type) if section_type is not None else None


def _inline_to_columns(raw: str) -> tuple[str, str]:
    """Convierte una línea con acordes en línea a (fila_acordes, fila_letra).

    ``A[G]mazing [D]grace`` → (``" G      D"``, ``"Amazing grace"``). Cada acorde
    se coloca en la columna donde empieza su sílaba, dejando ≥1 hueco tras el
    acorde anterior (si dos quedan pegados, el segundo se corre a la derecha).
    Es la entrada exacta que espera ``_attach_chords``.
    """
    chord_str = ""
    lyric_str = ""
    last = 0
    for match in _INLINE_CHORD_RE.finditer(raw):
        lyric_str += raw[last:match.start()]
        last = match.end()
        chord = match.group(1).strip()
        if not chord:
            continue
        gap = 1 if (chord_str and not chord_str.endswith(" ")) else 0
        col = max(len(lyric_str), len(chord_str) + gap)
        chord_str += " " * (col - len(chord_str)) + chord
    lyric_str += raw[last:]
    return chord_str.rstrip(), lyric_str


def _build_line(raw: str, position: int) -> Line:
    """Construye un ``Line`` desde una línea ChordPro (acordes en línea)."""
    chord_raw, lyric_raw = _inline_to_columns(raw)
    return _attach_chords(chord_raw, lyric_raw, position)


def parse_chordpro(text: str, default_title: str = "Sin título") -> Song:
    """Convierte texto ChordPro en un ``Song`` (con ``id`` en None → copia nueva).

    Reconoce las directivas de metadatos y de sección más comunes (largas y
    abreviadas). Sin directivas de sección, los bloques separados por líneas en
    blanco entran como estrofas numeradas. Los metadatos no mapeados (tempo,
    ccli, copyright…) se conservan en ``notes``.
    """
    song = Song(id=None, title=default_title)
    notes: list[str] = []
    current: Section | None = None
    current_auto = False           # ¿sección creada por defecto (sin directiva)?
    header_zone = True             # bloque de metadatos OnSong al inicio del archivo
    verse_count = 0
    line_pos = 0

    def open_section(label: str | None, section_type: str, auto: bool) -> Section:
        nonlocal current, current_auto, line_pos
        section = Section(id=None, position=len(song.sections),
                          type=section_type, label=label)
        song.sections.append(section)
        current, current_auto, line_pos = section, auto, 0
        return section

    def apply_meta(key: str, value: str, display_key: str) -> None:
        """Guarda un metadato (de directiva ChordPro o de línea OnSong).

        ``key`` viene en minúsculas para clasificar; ``display_key`` conserva la
        capitalización original para lo que cae en ``notes``.
        """
        if key in _ONSONG_TITLE and value:
            song.title = value
        elif key in _ONSONG_AUTHOR and value and not song.author:
            song.author = value
        elif key in _ONSONG_KEY and value:
            # OnSong suele dar el tono como acorde entre corchetes: «[G]» → «G».
            song.key = song.original_key = value.strip("[]").strip()
        elif key in _ONSONG_CAPO and value:
            try:
                song.capo = int(value)
            except ValueError:
                pass
        elif value:
            notes.append(f"{display_key}: {value}")

    for raw in text.splitlines():
        stripped = raw.strip()

        # Comentario de archivo (línea que empieza con #): se ignora.
        if stripped.startswith("#"):
            continue

        # Metadatos OnSong (``Clave: valor``) en el bloque inicial del archivo.
        if header_zone and stripped and not stripped.startswith("{"):
            meta = _ONSONG_META_RE.match(stripped)
            if meta and meta.group(1).lower() in _ONSONG_META_KEYS \
                    and _onsong_section(stripped) is None:
                apply_meta(meta.group(1).lower(), meta.group(2).strip(),
                           meta.group(1).strip())
                continue
            header_zone = False

        directive = _DIRECTIVE_RE.match(stripped)
        if directive:
            name = directive.group(1).lower()
            arg = (directive.group(2) or "").strip()
            if name in _META_TITLE and arg:
                song.title = arg
            elif name in _META_AUTHOR and arg and not song.author:
                song.author = arg
            elif name in _META_KEY and arg:
                song.key = song.original_key = arg.strip("[]").strip()
            elif name in _META_CAPO and arg:
                try:
                    song.capo = int(arg)
                except ValueError:
                    pass
            elif name in _SECTION_START:
                default_label, section_type = _SECTION_START[name]
                open_section(arg or default_label, section_type, auto=False)
            elif name in _SECTION_END:
                current = None
            elif name in _COMMENT and arg:
                # Un comentario que nombra una sección la abre; si no, va a notas.
                open_section(arg, _classify(arg), auto=False)
            elif arg:
                notes.append(f"{name}: {arg}")
            continue

        if not stripped:
            # Línea en blanco: separa estrofas SOLO en secciones automáticas.
            if current is not None and current_auto:
                current = None
            continue

        # Encabezado de sección estilo OnSong (``Chorus:``, ``Verse 1:``).
        section_header = _onsong_section(stripped)
        if section_header is not None:
            open_section(section_header[0], section_header[1], auto=False)
            continue

        if current is None:
            verse_count += 1
            open_section(f"Estrofa {verse_count}", "verse", auto=True)

        current.lines.append(_build_line(raw, line_pos))
        line_pos += 1

    if not song.sections:
        open_section(None, "verse", auto=True)
    song.notes = "\n".join(notes) or None
    return song


def _line_to_inline(line: Line) -> str:
    """Serializa un ``Line`` a ChordPro: ``[acorde]`` justo antes de su sílaba."""
    out = ""
    for syllable in line.syllables:
        if syllable.chord:
            out += f"[{syllable.chord.value}]"
        out += syllable.text
    return out.rstrip()


def song_to_chordpro(song: Song) -> str:
    """Serializa un ``Song`` a texto ChordPro (metadatos + secciones + acordes)."""
    out: list[str] = [f"{{title: {song.title}}}"]
    if song.author:
        out.append(f"{{artist: {song.author}}}")
    if song.key:
        out.append(f"{{key: {song.key}}}")
    if song.capo:
        out.append(f"{{capo: {song.capo}}}")
    out.append("")

    for section in song.sections:
        env = _SECTION_ENV.get(section.type)
        label = section.label
        if env:
            head = f"{{{env[0]}: {label}}}" if label else f"{{{env[0]}}}"
            out.append(head)
        elif label:
            out.append(f"{{comment: {label}}}")
        for line in section.lines:
            out.append(_line_to_inline(line))
        if env:
            out.append(f"{{{env[1]}}}")
        out.append("")
    return "\n".join(out).strip() + "\n"
