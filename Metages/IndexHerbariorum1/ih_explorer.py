import json
import threading
import tkinter as tk

from tkinter import ttk
from tkinter import messagebox

from ih_client import IHClient
from ih_repository import IHRepository
from ih_search import IHSearch
from ih_downloader import IHDownloader
from ih_database_manager import (
     IHDatabaseManager
)
from ih_extractor import IHExtractor

from ih_view import IHView
from staff_view import StaffView

from ih_database_manager import (
    APP_DIR,
    DB_FILE
)


class IHExplorer:

    def __init__(
        self,
        root
    ):

        self.root = root

        self.root.title(
            "Index Herbariorum Explorer"
        )

        self.root.geometry(
            "1900x1050"
        )

        self.client = IHClient()

        self.repository = IHRepository(
            str(DB_FILE)
        )

        self.searcher = IHSearch(
            str(DB_FILE)
        )

        self.downloader = (
            IHDownloader()
        )

        self.manager = (
           IHDatabaseManager()
        )

        self.build_ui()

        self.check_database()

    # ------------------------------------------------

    def build_ui(self):

        top = ttk.Frame(
            self.root
        )

        top.pack(
            fill="x",
            padx=10,
            pady=10
        )

        # ------------------------------------
        # Carga por código
        # ------------------------------------

        ttk.Label(
            top,
            text="IH Code:"
        ).pack(
            side="left"
        )

        self.code_entry = ttk.Entry(
            top,
            width=15
        )

        self.code_entry.pack(
            side="left",
            padx=5
        )

        self.code_entry.insert(
            0,
            "MA"
        )

        ttk.Button(
            top,
            text="Load",
            command=self.load_code
        ).pack(
            side="left",
            padx=5
        )

        ttk.Separator(
            top,
            orient="vertical"
        ).pack(
            side="left",
            fill="y",
            padx=10
        )

        ttk.Button(
            top,
            text="Download Catalog",
            command=self.download_catalog
        ).pack(
            side="left",
            padx=5
        )

        ttk.Button(
            top,
            text="Build Database",
            command=self.build_database
        ).pack(
            side="left",
            padx=5
        )

        ttk.Button(
            top,
            text="Database Status",
            command=self.database_status
        ).pack(
            side="left",
            padx=5
        )

        # ------------------------------------
        # Búsqueda local
        # ------------------------------------

        ttk.Separator(
            top,
            orient="vertical"
        ).pack(
            side="left",
            fill="y",
            padx=10
        )

        ttk.Label(
            top,
            text="Search:"
        ).pack(
            side="left"
        )

        self.search_entry = ttk.Entry(
            top,
            width=40
        )

        self.search_entry.pack(
            side="left",
            padx=5
        )

        self.search_entry.bind(
            "<Return>",
            lambda e:
            self.search_local()
        )

        ttk.Button(
            top,
            text="Search",
            command=self.search_local
        ).pack(
            side="left"
        )

        # ------------------------------------
        # Layout principal
        # ------------------------------------

        paned = ttk.PanedWindow(
            self.root,
            orient=tk.HORIZONTAL
        )

        paned.pack(
            fill="both",
            expand=True
        )

        left = ttk.Frame(
            paned
        )

        right = ttk.Frame(
            paned
        )

        paned.add(
            left,
            weight=1
        )

        paned.add(
            right,
            weight=3
        )

        # ------------------------------------
        # Resultados
        # ------------------------------------

        self.results = ttk.Treeview(
            left,
            columns=(
                "irn",
                "code",
                "organization",
                "country",
                "city"
            ),
            show="headings"
        )

        self.results.heading(
            "irn",
            text="IRN"
        )

        self.results.column(
            "irn",
            width=70,
            stretch=False
        )

        self.results.heading(
            "code",
            text="Code"
        )

        self.results.heading(
            "organization",
            text="Organization"
        )

        self.results.heading(
            "country",
            text="Country"
        )

        self.results.heading(
            "city",
            text="City"
        )

        self.results.pack(
            fill="both",
            expand=True
        )

        self.results.bind(
            "<Double-1>",
            self.open_selected
        )

        # ------------------------------------
        # Notebook
        # ------------------------------------

        self.notebook = ttk.Notebook(
            right
        )

        self.notebook.pack(
            fill="both",
            expand=True
        )

        self.tab_institution = (
            ttk.Frame(
                self.notebook
            )
        )

        self.tab_address = (
            ttk.Frame(
                self.notebook
            )
        )

        self.tab_contact = (
            ttk.Frame(
                self.notebook
            )
        )

        self.tab_location = (
            ttk.Frame(
                self.notebook
            )
        )

        self.tab_collections = (
            ttk.Frame(
                self.notebook
            )
        )

        self.tab_collectors = (
            ttk.Frame(
                self.notebook
            )
        )

        self.tab_herbaria = (
            ttk.Frame(
                self.notebook
            )
        )

        self.tab_raw = (
            ttk.Frame(
                self.notebook
            )
        )

        self.notebook.add(
            self.tab_institution,
            text="Institution"
        )

        self.notebook.add(
            self.tab_address,
            text="Address"
        )

        self.notebook.add(
            self.tab_contact,
            text="Contact"
        )

        self.notebook.add(
            self.tab_location,
            text="Location"
        )

        self.notebook.add(
            self.tab_collections,
            text="Collections"
        )

        self.notebook.add(
            self.tab_collectors,
            text="Collectors"
        )

        self.notebook.add(
            self.tab_herbaria,
            text="Herbaria"
        )

        self.notebook.add(
            self.tab_raw,
            text="Raw JSON"
        )

        self.institution_view = (
            IHView(
                self.tab_institution
            )
        )

        self.address_view = (
            IHView(
                self.tab_address
            )
        )

        self.contact_view = (
            IHView(
                self.tab_contact
            )
        )

        self.location_view = (
            IHView(
                self.tab_location
            )
        )

        self.collections_view = (
            IHView(
                self.tab_collections
            )
        )

        self.collectors_view = (
            StaffView(
                self.tab_collectors
            )
        )

        self.herbaria_view = (
            StaffView(
                self.tab_herbaria
            )
        )

        self.raw_text = tk.Text(
            self.tab_raw,
            wrap="none"
        )

        self.raw_text.pack(
            fill="both",
            expand=True
        )

        raw_y = ttk.Scrollbar(
            self.tab_raw,
            orient="vertical",
            command=self.raw_text.yview
        )

        raw_x = ttk.Scrollbar(
            self.tab_raw,
            orient="horizontal",
            command=self.raw_text.xview
        )

        self.raw_text.configure(
            yscrollcommand=raw_y.set,
            xscrollcommand=raw_x.set
        )

    # ------------------------------------------------

    def run_in_background(
        self,
        work,
        on_done
    ):

        def worker():

            try:

                result = work()

                error = None

            except Exception as exc:

                result = None

                error = exc

            self.root.after(
                0,
                lambda:
                on_done(result, error)
            )

        threading.Thread(
            target=worker,
            daemon=True
        ).start()

    # ------------------------------------------------

    def load_code(self):

        code = (
            self.code_entry
            .get()
            .strip()
            .upper()
        )

        try:

            data = (
                self.client
                .get_institution(
                    code
                )
            )

            self.repository.save(
                data
            )

            self.display_data(
                data
            )

        except Exception as exc:

            messagebox.showerror(
                "Error",
                str(exc)
            )

    # ------------------------------------------------

    def search_local(self):

        text = (
            self.search_entry
            .get()
            .strip()
        )

        rows = (
            self.searcher
            .search(text)
        )

        self.results.delete(
            *self.results.get_children()
        )

        for row in rows:

            self.results.insert(
                "",
                "end",
                values=row
            )

    # ------------------------------------------------

    def open_selected(
        self,
        event
    ):

        selected = (
            self.results.selection()
        )

        if not selected:

            return

        values = (
            self.results.item(
                selected[0]
            )["values"]
        )

        irn = values[0]

        data = (
            self.repository
            .get(irn)
        )

        if data:

            self.display_data(
                data
            )

    # ------------------------------------------------

    def display_data(
        self,
        data
    ):

        extractor = (
            IHExtractor(
                data
            )
        )

        self.institution_view.load(
            extractor.institution()
        )

        self.address_view.load(
            extractor.address()
        )

        self.contact_view.load(
            extractor.contact()
        )

        self.location_view.load(
            extractor.location()
        )

        self.collections_view.load(
            extractor.collections()
        )

        self.collectors_view.load(
            extractor.collectors()
        )

        self.herbaria_view.load(
            extractor.incorporated_herbaria()
        )

        self.raw_text.delete(
            "1.0",
            tk.END
        )

        self.raw_text.insert(
            "1.0",
            json.dumps(
                data,
                indent=4,
                ensure_ascii=False
            )
        )



    # ------------------------------------------------

    def check_database(self):

        if not (
            self.manager
            .database_exists()
        ):

            create = (
                messagebox.askyesno(

                    "Index Herbariorum",

                    (
                        "No existe ih.db.\n\n"
                        "¿Desea descargar "
                        "el catálogo completo "
                        "y crearlo?"
                    )
                )
            )

            if create:

                self.build_database()

    # ------------------------------------------------

    def download_catalog(self):

        self.run_in_background(
            lambda:
            self.downloader
            .download_catalog(),

            self.download_catalog_done
        )

    def download_catalog_done(
        self,
        total,
        error
    ):

        if error is not None:

            messagebox.showerror(
                "Error",
                str(error)
            )

            return

        messagebox.showinfo(
            "Catalog",

            (
                f"{total} institutions "
                f"downloaded."
            )
        )

    # ------------------------------------------------

    def build_database(self):

        self.run_in_background(
            self.manager.rebuild,
            self.build_database_done
        )

    def build_database_done(
        self,
        result,
        error
    ):

        if error is not None:

            messagebox.showerror(
                "Error",
                str(error)
            )

            return

        messagebox.showinfo(

            "Database",

            (
                f"Downloaded: "
                f"{result['downloaded']}\n\n"

                f"Loaded: "
                f"{result['loaded']}"
            )
        )

    # ------------------------------------------------

    def database_status(self):

        try:

            status = (
                self.manager.status()
            )

            messagebox.showinfo(

                "Database Status",

                (
                    f"Database exists: "
                    f"{status['database_exists']}\n\n"

                    f"Catalog exists: "
                    f"{status['catalog_exists']}\n\n"

                    f"Catalog records: "
                    f"{status['catalog_records']}\n\n"

                    f"Database records: "
                    f"{status['database_records']}"
                )
            )

        except Exception as exc:

            messagebox.showerror(
                "Error",
                str(exc)
            )


def main():

    root = tk.Tk()

    IHExplorer(root)

    root.mainloop()


if __name__ == "__main__":

    main()