"""
ipt_vocabularies_dialog.py
==========================
Qué hace:
    Proporciona una ventana gráfica para consultar los campos Darwin Core que
    emplean vocabularios controlados, ver sus enlaces de referencia y descarga,
    descargar/actualizar los vocabularios a la carpeta local y explorar los
    valores permitidos con definición y URI.

Quién lo llama:
    - ipt_dictionary_dialog.py, ipt_transformer.py y los asistentes de mapeo y
      validación de IPT-Transformer.
"""

import threading
import tkinter as tk
from tkinter import messagebox, ttk
import webbrowser

from dwc_vocabularies import (
    download_and_index_vocabularies,
    get_controlled_vocabulary_fields,
    get_vocabularies_dir,
    load_vocabularies_index,
)
from ui_copy import enable_label_copy, enable_tree_copy


class ControlledVocabulariesDialog(tk.Toplevel):
    """Visor y gestor de descarga de vocabularios controlados Darwin Core."""

    def __init__(self, parent, base_dir=None):
        super().__init__(parent)
        self.title("📚 Vocabularios Controlados Darwin Core")
        self.geometry("1000x640")
        try:
            self.grab_set()
        except Exception:
            pass

        self.base_dir = base_dir
        self._downloading = False
        self.index_data = load_vocabularies_index(self.base_dir)

        self._build_ui()
        self._populate_fields()

    def _build_ui(self):
        top = tk.Frame(self, padx=12, pady=10)
        top.pack(fill="x")

        tk.Label(top, text="Campo DwC:", font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 6))
        self.var_field = tk.StringVar()
        self.combo_field = ttk.Combobox(
            top,
            textvariable=self.var_field,
            state="readonly",
            values=get_controlled_vocabulary_fields(),
            width=26,
        )
        self.combo_field.pack(side="left", padx=(0, 12))
        self.combo_field.bind("<<ComboboxSelected>>", lambda _e: self._refresh_detail())

        tk.Label(top, text="Filtrar valores:", font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 6))
        self.var_filter = tk.StringVar()
        ttk.Entry(top, textvariable=self.var_filter, width=22).pack(side="left", padx=(0, 12))
        self.var_filter.trace_add("write", lambda *_: self._refresh_terms_tree())

        ttk.Button(
            top,
            text="🌐 Descargar / Actualizar todos",
            command=self._download_all,
        ).pack(side="right", padx=(6, 0))

        ttk.Button(
            top,
            text="⬇ Descargar este campo",
            command=self._download_current,
        ).pack(side="right", padx=(6, 0))

        ttk.Button(
            top,
            text="🔗 Abrir referencia web",
            command=self._open_reference_url,
        ).pack(side="right")

        # Panel de metadatos, enlaces y estado local
        meta_box = tk.LabelFrame(
            self,
            text=" Información del vocabulario y enlaces ",
            font=("Segoe UI", 9, "bold"),
            padx=12,
            pady=8,
        )
        meta_box.pack(fill="x", padx=12, pady=(0, 8))

        self.lbl_title = tk.Label(meta_box, text="", font=("Segoe UI", 10, "bold"), fg="#1f6fb2", anchor="w")
        self.lbl_title.pack(fill="x")
        enable_label_copy(self.lbl_title)

        self.lbl_desc = tk.Label(meta_box, text="", font=("Segoe UI", 9), fg="#333333", anchor="w", wraplength=920, justify="left")
        self.lbl_desc.pack(fill="x", pady=(2, 4))
        enable_label_copy(self.lbl_desc)

        self.lbl_links = tk.Label(meta_box, text="", font=("Segoe UI", 8), fg="#0b5394", anchor="w", wraplength=920, justify="left")
        self.lbl_links.pack(fill="x")
        enable_label_copy(self.lbl_links)

        self.lbl_status = tk.Label(meta_box, text="", font=("Segoe UI", 8, "italic"), fg="#555555", anchor="w", wraplength=920, justify="left")
        self.lbl_status.pack(fill="x", pady=(4, 0))
        enable_label_copy(self.lbl_status)

        # Tabla de términos / valores del vocabulario
        terms_box = tk.LabelFrame(
            self,
            text=" Valores / términos del vocabulario controlado ",
            font=("Segoe UI", 9, "bold"),
            padx=10,
            pady=8,
        )
        terms_box.pack(fill="both", expand=True, padx=12, pady=(0, 10))

        cols = ("value", "definition", "uri")
        self.tree = ttk.Treeview(terms_box, columns=cols, show="headings")
        self.tree.heading("value", text="Valor / Término")
        self.tree.heading("definition", text="Definición")
        self.tree.heading("uri", text="URI / Identificador")
        self.tree.column("value", width=220, minwidth=140, stretch=False, anchor="w")
        self.tree.column("definition", width=460, anchor="w")
        self.tree.column("uri", width=260, anchor="w")

        sc_y = ttk.Scrollbar(terms_box, orient="vertical", command=self.tree.yview)
        sc_x = ttk.Scrollbar(terms_box, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=sc_y.set, xscrollcommand=sc_x.set)
        sc_y.pack(side="right", fill="y")
        sc_x.pack(side="bottom", fill="x")
        self.tree.pack(fill="both", expand=True)

        enable_tree_copy(self.tree)

        bottom = tk.Frame(self, padx=12, pady=8)
        bottom.pack(fill="x")
        ttk.Button(bottom, text="Cerrar", command=self.destroy).pack(side="right")

    def _populate_fields(self):
        fields = get_controlled_vocabulary_fields()
        self.combo_field["values"] = fields
        if fields:
            self.var_field.set(fields[0])
            self._refresh_detail()

    def _current_entry(self):
        field = self.var_field.get().strip()
        return field, self.index_data.get("vocabularies", {}).get(field, {})

    def _refresh_detail(self):
        field, entry = self._current_entry()
        if not field:
            return
        ref_url = entry.get("reference_url") or "N/A"
        dl_urls = entry.get("download_urls") or []
        files = entry.get("downloaded_files") or []
        updated = entry.get("last_updated") or "No descargado aún (mostrando catálogo base)"
        mode = entry.get("source_mode", "catalogo_base")
        vocab_dir = str(get_vocabularies_dir(self.base_dir))

        self.lbl_title.config(text=f"{field} — {entry.get('title', '')} [{entry.get('standard', '')}]")
        self.lbl_desc.config(text=entry.get("description", ""))

        dl_text = ", ".join(dl_urls) if dl_urls else "Sin descarga directa automatizada (consultar referencia oficial)"
        self.lbl_links.config(text=f"Referencia: {ref_url}  |  Descarga: {dl_text}")

        files_text = ", ".join(files) if files else "ninguno"
        self.lbl_status.config(
            text=f"Estado: {mode}  |  Última actualización: {updated}  |  "
                 f"Archivos locales ({vocab_dir}): {files_text}"
        )
        self._refresh_terms_tree()

    def _refresh_terms_tree(self):
        self.tree.delete(*self.tree.get_children())
        _, entry = self._current_entry()
        terms = entry.get("terms", [])
        flt = self.var_filter.get().strip().casefold()

        for item in terms:
            val = str(item.get("value", ""))
            defn = str(item.get("definition", ""))
            uri = str(item.get("uri", ""))
            if flt and flt not in val.casefold() and flt not in defn.casefold() and flt not in uri.casefold():
                continue
            self.tree.insert("", "end", values=(val, defn, uri))

    def _open_reference_url(self):
        _, entry = self._current_entry()
        url = entry.get("reference_url", "").strip()
        if not url:
            messagebox.showinfo("Referencia", "Este campo no tiene URL de referencia registrada.", parent=self)
            return
        try:
            webbrowser.open_new_tab(url)
        except Exception as exc:
            messagebox.showwarning("Navegador", f"No se pudo abrir '{url}':\n{exc}", parent=self)

    def _download_current(self):
        field = self.var_field.get().strip()
        if field:
            self._start_download([field])

    def _download_all(self):
        self._start_download(get_controlled_vocabulary_fields())

    def _start_download(self, field_names):
        if self._downloading:
            return
        self._downloading = True
        self.lbl_status.config(text="🌐 Descargando vocabularios controlados...")

        def worker():
            try:
                idx_data, summary = download_and_index_vocabularies(
                    field_names=field_names,
                    base_dir=self.base_dir,
                    progress_callback=lambda name, cur, tot: self.after(
                        0,
                        lambda n=name, c=cur, t=tot: self.lbl_status.config(
                            text=f"🌐 Descargando {n} ({c}/{t})..."
                        ),
                    ),
                )
            except Exception as exc:
                self.after(0, lambda e=exc: self._on_download_error(e))
                return
            self.after(0, lambda d=idx_data, s=summary: self._on_download_done(d, s))

        threading.Thread(target=worker, daemon=True).start()

    def _on_download_error(self, exc):
        self._downloading = False
        self._refresh_detail()
        messagebox.showerror("Error de descarga", f"No se pudieron descargar los vocabularios:\n{exc}", parent=self)

    def _on_download_done(self, idx_data, summary):
        self._downloading = False
        self.index_data = idx_data
        self._refresh_detail()

        msg = (
            f"Vocabularios actualizados desde fuente remota: {len(summary.get('downloaded', []))}\n"
            f"Con catálogo base / sin descarga directa: {len(summary.get('fallback_only', []))}\n"
            f"Avisos/errores de red o parseo: {len(summary.get('errors', []))}"
        )
        messagebox.showinfo("Vocabularios controlados", msg, parent=self)