"""Diálogo para buscar y descargar cifrados desde un repositorio online.

Busca en un repo público de GitHub con cifrados ChordPro/OnSong (ver
``utils.song_source``), previsualiza los resultados y descarga el elegido,
convirtiéndolo a una canción nueva con ``utils.chordpro.parse_chordpro``.

Toda la red corre en hilos aparte: la UI de tkinter nunca se congela. Los
resultados vuelven al hilo de la interfaz con ``self.after``. Un contador de
petición (``_req``) descarta respuestas viejas si el usuario busca de nuevo.
"""

from __future__ import annotations
from typing import Callable
import threading
import tkinter as tk

import customtkinter as ctk

from models.song import Song
from utils import chordpro
from utils.song_source import (DEFAULT_REPOSITORIES, DEFAULT_REPOSITORY,
                               RemoteSong, SongSourceError)
from ui.app import THEME, ctk_button_style

# Tope de filas dibujadas a la vez. Cada fila es un widget con imagen (esquinas
# redondeadas); demasiadas agotan los pixmaps del servidor X (BadAlloc) en
# pantallas HiDPI. Con 40 va sobrado y se pide afinar la búsqueda si hay más.
_MAX_ROWS = 40


class OnlineSearchDialog(ctk.CTkToplevel):
    """Ventana para buscar cifrados online y descargarlos como canciones nuevas."""

    def __init__(
        self,
        parent: tk.Misc,
        on_import: Callable[[Song], None],
        repository=None,
    ) -> None:
        super().__init__(parent)
        self._on_import = on_import
        # Fuentes seleccionables: «Todas» (todas combinadas) + cada repo suelto.
        if repository is not None:
            self._sources = {repository.label: repository}
            self._repo = repository
        else:
            self._sources = {DEFAULT_REPOSITORY.label: DEFAULT_REPOSITORY}
            for repo in DEFAULT_REPOSITORIES:
                self._sources[repo.label] = repo
            self._repo = DEFAULT_REPOSITORY
        self._req = 0  # id de la petición en curso (descarta respuestas viejas)

        self.title("Buscar canciones online")
        self.configure(fg_color=THEME["bg"])
        self.geometry("560x520")
        self.transient(parent.winfo_toplevel())
        self.bind("<Escape>", lambda _e: self.destroy())

        self._build()
        self._load(query="")  # listado inicial completo

    # -- construcción de la UI ----------------------------------------

    def _build(self) -> None:
        source_row = ctk.CTkFrame(self, fg_color="transparent")
        source_row.pack(padx=16, pady=(14, 6), fill="x")
        ctk.CTkLabel(source_row, text="Fuente:", text_color=THEME["text_muted"],
                     font=THEME["font_ui"]).pack(side="left", padx=(0, 8))
        self._source_var = tk.StringVar(value=self._repo.label)
        ctk.CTkOptionMenu(
            source_row, variable=self._source_var, values=list(self._sources),
            command=self._on_source_change, font=THEME["font_ui"],
            dropdown_font=THEME["font_ui"],
        ).pack(side="left", fill="x", expand=True)

        bar = ctk.CTkFrame(self, fg_color="transparent")
        bar.pack(padx=16, fill="x")
        self._entry = ctk.CTkEntry(
            bar, placeholder_text="Buscar por título…", font=THEME["font_list"])
        self._entry.pack(side="left", fill="x", expand=True)
        self._entry.bind("<Return>", lambda _e: self._on_search())
        ctk.CTkButton(bar, text="Buscar", command=self._on_search, width=90,
                      **ctk_button_style("accent", THEME["font_list"])).pack(
            side="left", padx=(8, 0))

        self._results = ctk.CTkScrollableFrame(self, fg_color=THEME["surface"])
        self._results.pack(padx=16, pady=12, fill="both", expand=True)

        self._status = ctk.CTkLabel(
            self, text="", text_color=THEME["text_muted"], font=THEME["font_ui"])
        self._status.pack(padx=16, pady=(0, 12), anchor="w")

    def _set_status(self, text: str) -> None:
        if self.winfo_exists():
            self._status.configure(text=text)

    def _clear_rows(self) -> None:
        for child in self._results.winfo_children():
            child.destroy()

    # -- búsqueda / listado (en hilo) ---------------------------------

    def _on_search(self) -> None:
        self._load(query=self._entry.get())

    def _on_source_change(self, label: str) -> None:
        self._repo = self._sources[label]
        self._load(query=self._entry.get())

    def _load(self, query: str) -> None:
        self._req += 1
        req = self._req
        self._set_status("Cargando…")

        def work() -> None:
            try:
                songs = self._repo.search(query)
                self.after(0, lambda: self._show(req, query, songs))
            except SongSourceError as exc:
                message = str(exc)
                self.after(0, lambda: self._fail(req, message))

        threading.Thread(target=work, daemon=True).start()

    def _show(self, req: int, query: str, songs: list[RemoteSong]) -> None:
        if req != self._req or not self.winfo_exists():
            return  # respuesta de una búsqueda ya superada
        self._clear_rows()
        if not songs:
            self._set_status(f"Sin resultados para «{query}».")
            return
        for remote in songs[:_MAX_ROWS]:
            self._add_row(remote)
        shown = min(len(songs), _MAX_ROWS)
        if len(songs) > _MAX_ROWS:
            self._set_status(
                f"{len(songs)} resultados; mostrando {shown}. "
                "Afiná la búsqueda · clic en una canción para descargarla.")
        else:
            self._set_status(
                f"{len(songs)} resultado(s) · clic en una canción para descargarla.")

    def _fail(self, req: int, message: str) -> None:
        if req != self._req or not self.winfo_exists():
            return
        self._clear_rows()
        self._set_status(message)

    def _add_row(self, remote: RemoteSong) -> None:
        # Toda la fila es un solo botón (clic = descargar): 1 widget por fila en
        # vez de 3, para no agotar los pixmaps del X server en HiDPI.
        ctk.CTkButton(
            self._results, text=remote.name, anchor="w", height=34,
            command=lambda r=remote: self._download(r),
            **ctk_button_style("normal", THEME["font_list"])).pack(
            fill="x", pady=2, padx=2)

    # -- descarga de un cifrado (en hilo) -----------------------------

    def _download(self, remote: RemoteSong) -> None:
        self._req += 1
        req = self._req
        self._set_status(f"Descargando «{remote.name}»…")

        def work() -> None:
            try:
                text = self._repo.download(remote)
                song = chordpro.parse_chordpro(text, default_title=remote.name)
                self.after(0, lambda: self._imported(req, song))
            except SongSourceError as exc:
                message = str(exc)
                self.after(0, lambda: self._fail(req, message))

        threading.Thread(target=work, daemon=True).start()

    def _imported(self, req: int, song: Song) -> None:
        if not self.winfo_exists():
            return
        self._set_status(f"Importada: {song.title}")
        self._on_import(song)
