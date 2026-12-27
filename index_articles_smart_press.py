
#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
SMART PRESS MEDIA - INDEX DES ARTICLES

Fichiers :
    data/data_fusionnee.json
    data/data_rejetes.json

Installation :
    py -m pip install pillow

Lancement :
    py index_articles_smart_press.py
"""

import json
import re
import io
import threading
import tkinter as tk

from pathlib import Path
from datetime import datetime
from functools import cmp_to_key
from tkinter import ttk, messagebox
from urllib.request import Request, urlopen

try:
    from PIL import Image, ImageTk
    PIL_AVAILABLE = True
except ImportError:
    PIL_AVAILABLE = False


# =====================================================
# CONFIGURATION
# =====================================================

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"

FILES = {
    "fusion": DATA_DIR / "data_fusionnee.json",
    "rejetes": DATA_DIR / "data_rejetes.json"
}

ID_FIELDS = ("ID", "id")
TITLE_FIELDS = ("Titre", "titre", "TITLE", "title")

DATE_FIELDS = (
    "Date/Heure", "date/heure",
    "Date", "date", "datetime", "date_heure"
)

IMAGE_FIELDS = (
    "img_url", "IMG_URL",
    "image_url", "Image_URL"
)


# =====================================================
# FONCTIONS GENERALES
# =====================================================

def get_field(item, fields):

    for field in fields:

        value = item.get(field)

        if value is not None and str(value).strip():
            return str(value).strip()

    return ""


def parse_date(item, article_id):

    raw = get_field(item, DATE_FIELDS)

    if raw:

        formats = [
            "%d/%m/%Y %H:%M:%S",
            "%d/%m/%Y %H:%M",
            "%d/%m/%Y",
            "%Y-%m-%d %H:%M:%S",
            "%Y-%m-%d %H:%M",
            "%Y-%m-%d"
        ]

        for fmt in formats:

            try:
                return datetime.strptime(
                    raw, fmt
                ).timestamp()

            except ValueError:
                pass

        try:

            return datetime.fromisoformat(
                raw.replace("Z", "+00:00")
            ).timestamp()

        except ValueError:
            pass

    # ID comme date de secours

    digits = re.sub(r"\D", "", str(article_id))

    if len(digits) >= 8:

        try:

            y = int(digits[:4])
            m = int(digits[4:6])
            d = int(digits[6:8])

            h = int(digits[8:10]) if len(digits) >= 10 else 0
            minute = int(digits[10:12]) if len(digits) >= 12 else 0
            sec = int(digits[12:14]) if len(digits) >= 14 else 0

            return datetime(
                y, m, d, h, minute, sec
            ).timestamp()

        except ValueError:
            pass

    return 0


def compare_ids(a, b):

    x = a["id"]
    y = b["id"]

    if x.isdigit() and y.isdigit():

        return (int(x) > int(y)) - (int(x) < int(y))

    return (x.casefold() > y.casefold()) - (
        x.casefold() < y.casefold()
    )


def read_json(path):

    with path.open(
        "r",
        encoding="utf-8-sig"
    ) as f:

        data = json.load(f)

    if not isinstance(data, list):
        raise ValueError("Le JSON doit contenir une liste.")

    return data


def write_json_atomic(path, data):

    temp = path.with_suffix(
        path.suffix + ".tmp"
    )

    with temp.open("w", encoding="utf-8") as f:

        json.dump(
            data,
            f,
            ensure_ascii=False,
            indent=2
        )

        f.write("\n")

    temp.replace(path)


# =====================================================
# CONSTRUCTION AUTOMATIQUE DE L'INDEX
# =====================================================

def construire_index():

    print("====================================")
    print("SMART PRESS MEDIA - CONSTRUCTION INDEX")
    print("====================================")

    INDEX_FILE = DATA_DIR / "index_articles.json"

    by_id = {}

    total_lus = 0

    for key in ("fusion", "rejetes"):

        path = FILES[key]

        if not path.exists():
            raise FileNotFoundError(
                f"Fichier introuvable : {path}"
            )

        records = read_json(path)

        print(f"{path.name} : {len(records)} articles")

        for item in records:

            if not isinstance(item, dict):
                continue

            article_id = get_field(item, ID_FIELDS)
            titre = get_field(item, TITLE_FIELDS)

            if not article_id or not titre:
                continue

            total_lus += 1

            timestamp = parse_date(item, article_id)

            image = get_field(item, IMAGE_FIELDS)

            if article_id not in by_id:

                by_id[article_id] = {
                    "id": article_id,
                    "titre": titre,
                    "date_sort": timestamp,
                    "img_url": image
                }

            else:

                existing = by_id[article_id]

                # Conserver la date la plus récente
                if timestamp > existing["date_sort"]:

                    existing["date_sort"] = timestamp
                    existing["titre"] = titre

                # Compléter l'image si elle manque
                if not existing["img_url"] and image:

                    existing["img_url"] = image

    # Tri : date décroissante, puis ID croissant
    articles = sorted(
        by_id.values(),
        key=cmp_to_key(compare_ids)
    )

    articles.sort(
        key=lambda article: article["date_sort"],
        reverse=True
    )

    # Génération JSON
    write_json_atomic(
        INDEX_FILE,
        articles
    )

    print("------------------------------------")
    print("CONSTRUCTION TERMINEE")
    print("------------------------------------")
    print("Articles lus :", total_lus)
    print("Articles uniques :", len(articles))
    print("Doublons :", total_lus - len(articles))
    print("Fichier :", INDEX_FILE)
    print("Taille :", INDEX_FILE.stat().st_size, "octets")
    print("====================================")

    return articles

# =====================================================
# APPLICATION PRINCIPALE
# =====================================================

class ArticleIndexApp:

    def __init__(self, root):

        self.root = root

        self.root.title(
            "Smart Press Media - Index des articles"
        )

        self.root.geometry("1350x850")
        self.root.minsize(900, 600)

        self.articles = []
        self.visible_items = {}

        self.image_reference = None
        self.image_token = 0

        self.configure_style()
        self.build_interface()
        self.load_data()

    # =================================================
    # STYLE
    # =================================================

    def configure_style(self):

        style = ttk.Style()

        style.theme_use("clam")

        style.configure(
            "Treeview",
            rowheight=35,
            font=("Arial", 10)
        )

        style.configure(
            "Treeview.Heading",
            font=("Arial", 10, "bold")
        )

    # =================================================
    # INTERFACE
    # =================================================

    def build_interface(self):

        header = tk.Frame(
            self.root,
            bg="#123B67",
            padx=22,
            pady=18
        )

        header.pack(fill="x")

        tk.Label(
            header,
            text="INDEX DES ARTICLES",
            bg="#123B67",
            fg="white",
            font=("Arial", 20, "bold")
        ).pack(anchor="w")

        tk.Label(
            header,
            text="SMART PRESS MEDIA",
            bg="#123B67",
            fg="#D9E7F5",
            font=("Arial", 11)
        ).pack(anchor="w")

        main = ttk.Frame(
            self.root,
            padding=15
        )

        main.pack(fill="both", expand=True)

        # Barre de commandes

        toolbar = ttk.Frame(main)
        toolbar.pack(fill="x", pady=8)

        self.source_var = tk.StringVar(
            value="fusion"
        )

        self.source_combo = ttk.Combobox(
            toolbar,
            textvariable=self.source_var,
            state="readonly",
            width=20,
            values=("fusion", "rejetes", "both")
        )

        self.source_combo.pack(
            side="left",
            padx=5
        )

        self.source_combo.bind(
            "<<ComboboxSelected>>",
            lambda event: self.load_data()
        )

        self.search_var = tk.StringVar()

        self.search_entry = ttk.Entry(
            toolbar,
            textvariable=self.search_var
        )

        self.search_entry.pack(
            side="left",
            fill="x",
            expand=True,
            padx=8
        )

        self.search_entry.insert(
            0,
            "Rechercher par ID ou titre..."
        )

        self.search_entry.bind(
            "<FocusIn>",
            self.clear_placeholder
        )

        self.search_var.trace_add(
            "write",
            lambda *_: self.render()
        )

        ttk.Button(
            toolbar,
            text="Actualiser",
            command=self.load_data
        ).pack(side="left", padx=5)

        ttk.Button(
            toolbar,
            text="Supprimer la ligne",
            command=self.delete_selected
        ).pack(side="left", padx=5)

        ttk.Label(
            main,
            text=(
                "Tri : date la plus récente en premier, "
                "puis ID croissant. Double-cliquez pour consulter les détails."
            )
        ).pack(anchor="w", pady=5)

        # Tableau

        table_frame = ttk.Frame(main)

        table_frame.pack(
            fill="both",
            expand=True
        )

        self.tree = ttk.Treeview(
            table_frame,
            columns=("id", "titre", "image"),
            show="headings",
            selectmode="browse"
        )

        self.tree.heading("id", text="ID")
        self.tree.heading("titre", text="Titre")
        self.tree.heading("image", text="Image")

        self.tree.column(
            "id",
            width=180,
            anchor="w"
        )

        self.tree.column(
            "titre",
            width=850,
            anchor="w"
        )

        self.tree.column(
            "image",
            width=100,
            anchor="center"
        )

        scrollbar_y = ttk.Scrollbar(
            table_frame,
            orient="vertical",
            command=self.tree.yview
        )

        scrollbar_x = ttk.Scrollbar(
            table_frame,
            orient="horizontal",
            command=self.tree.xview
        )

        self.tree.configure(
            yscrollcommand=scrollbar_y.set,
            xscrollcommand=scrollbar_x.set
        )

        self.tree.grid(
            row=0,
            column=0,
            sticky="nsew"
        )

        scrollbar_y.grid(
            row=0,
            column=1,
            sticky="ns"
        )

        scrollbar_x.grid(
            row=1,
            column=0,
            sticky="ew"
        )

        table_frame.rowconfigure(0, weight=1)
        table_frame.columnconfigure(0, weight=1)

        # Couleurs

        self.tree.tag_configure(
            "recent",
            background="#DDF4F2",
            foreground="#123B67",
            font=("Arial", 13, "bold")
        )

        self.tree.tag_configure(
            "even",
            background="#F2F7FC",
            foreground="#202020"
        )

        self.tree.tag_configure(
            "odd",
            background="#FFFFFF",
            foreground="#202020"
        )

        self.tree.bind(
            "<<TreeviewSelect>>",
            self.on_select
        )

        # Double-clic : détails complets

        self.tree.bind(
            "<Double-1>",
            self.show_article_details
        )

        # Zone aperçu image

        preview = ttk.LabelFrame(
            main,
            text="Aperçu de l'image - img_url",
            padding=10
        )

        preview.pack(
            fill="x",
            pady=10
        )

        self.image_label = ttk.Label(
            preview,
            text="Sélectionnez un article pour afficher son image.",
            anchor="center"
        )

        self.image_label.pack(
            fill="x",
            pady=5
        )

        self.image_info = tk.StringVar()

        ttk.Label(
            preview,
            textvariable=self.image_info,
            wraplength=1100
        ).pack(anchor="w")

        self.status_var = tk.StringVar()

        ttk.Label(
            main,
            textvariable=self.status_var
        ).pack(anchor="w")

    # =================================================
    # RECHERCHE
    # =================================================

    def clear_placeholder(self, event):

        if self.search_var.get() == "Rechercher par ID ou titre...":

            self.search_var.set("")

    # =================================================
    # CHARGEMENT JSON
    # =================================================

    def load_data(self):

        choice = self.source_var.get()

        keys = (
            ("fusion", "rejetes")
            if choice == "both"
            else (choice,)
        )

        try:

            by_id = {}

            for key in keys:

                records = read_json(FILES[key])

                for item in records:

                    if not isinstance(item, dict):
                        continue

                    article_id = get_field(
                        item,
                        ID_FIELDS
                    )

                    title = get_field(
                        item,
                        TITLE_FIELDS
                    )

                    if not article_id or not title:
                        continue

                    timestamp = parse_date(
                        item,
                        article_id
                    )

                    if article_id not in by_id:

                        by_id[article_id] = {
                            "id": article_id,
                            "titre": title,
                            "date_sort": timestamp,
                            "img_url": get_field(
                                item,
                                IMAGE_FIELDS
                            )
                        }

                    else:

                        existing = by_id[article_id]

                        if not existing["img_url"]:

                            existing["img_url"] = get_field(
                                item,
                                IMAGE_FIELDS
                            )

                        if timestamp > existing["date_sort"]:

                            existing["date_sort"] = timestamp

            self.articles = list(
                by_id.values()
            )

            self.render()

        except Exception as error:

            messagebox.showerror(
                "Erreur de chargement",
                str(error)
            )

    # =================================================
    # AFFICHAGE ET TRI
    # =================================================

    def render(self):

        if not hasattr(self, "tree"):
            return

        for row in self.tree.get_children():
            self.tree.delete(row)

        term = self.search_var.get().strip().casefold()

        if term == "rechercher par id ou titre...":
            term = ""

        ordered = sorted(
            self.articles,
            key=cmp_to_key(compare_ids)
        )

        ordered.sort(
            key=lambda a: a["date_sort"],
            reverse=True
        )

        latest_date = max(
            (a["date_sort"] for a in ordered),
            default=0
        )

        self.visible_items = {}

        filtered = [
            a for a in ordered
            if term in a["id"].casefold()
            or term in a["titre"].casefold()
        ]

        for index, article in enumerate(filtered):

            is_recent = (
                latest_date > 0
                and article["date_sort"] > 0
                and datetime.fromtimestamp(
                    article["date_sort"]
                ).date()
                == datetime.fromtimestamp(
                    latest_date
                ).date()
            )

            if is_recent:
                tag = "recent"
            elif index % 2 == 0:
                tag = "even"
            else:
                tag = "odd"

            image_status = (
                "Disponible"
                if article["img_url"]
                else "Absente"
            )

            iid = self.tree.insert(
                "",
                "end",
                values=(
                    article["id"],
                    article["titre"],
                    image_status
                ),
                tags=(tag,)
            )

            self.visible_items[iid] = article

        self.status_var.set(
            f"{len(filtered)} article(s) affiché(s) "
            f"sur {len(self.articles)}."
        )

    # =================================================
    # APERCU IMAGE
    # =================================================

    def on_select(self, event=None):

        selected = self.tree.selection()

        if not selected:
            return

        article = self.visible_items.get(
            selected[0]
        )

        if article:

            self.show_image(
                article.get("img_url", "")
            )

    def show_image(self, url):

        self.image_token += 1

        token = self.image_token

        self.image_reference = None

        self.image_label.configure(
            image="",
            text=""
        )

        if not url:

            self.image_label.configure(
                text="Aucune image disponible."
            )

            self.image_info.set("")

            return

        if not PIL_AVAILABLE:

            self.image_label.configure(
                text="Installez Pillow : py -m pip install pillow"
            )

            self.image_info.set(url)

            return

        self.image_label.configure(
            text="Chargement de l'image..."
        )

        self.image_info.set(url)

        threading.Thread(
            target=self.download_image,
            args=(url, token),
            daemon=True
        ).start()

    def download_image(self, url, token):

        try:

            request = Request(
                url,
                headers={
                    "User-Agent": "Mozilla/5.0"
                }
            )

            with urlopen(
                request,
                timeout=15
            ) as response:

                content = response.read(
                    8 * 1024 * 1024 + 1
                )

            if len(content) > 8 * 1024 * 1024:
                raise ValueError("Image trop volumineuse.")

            image = Image.open(
                io.BytesIO(content)
            )

            image.thumbnail(
                (650, 250)
            )

            photo = ImageTk.PhotoImage(
                image
            )

            self.root.after(
                0,
                lambda: self.set_image(photo, token)
            )

        except Exception as error:

            self.root.after(
                0,
                lambda: self.image_error(str(error), token)
            )

    def set_image(self, photo, token):

        if token != self.image_token:
            return

        self.image_reference = photo

        self.image_label.configure(
            image=photo,
            text=""
        )

    def image_error(self, error, token):

        if token != self.image_token:
            return

        self.image_label.configure(
            image="",
            text="Impossible d'afficher l'image."
        )

        self.image_info.set(
            self.image_info.get() + "\n" + error
        )

    # =================================================
    # DETAILS COMPLETS D'UN ARTICLE
    # =================================================

    def show_article_details(self, event=None):

        # Identifier la ligne cliquée

        iid = self.tree.identify_row(event.y) if event else ""

        if iid:
            self.tree.selection_set(iid)
        else:
            selected = self.tree.selection()
            if not selected:
                return
            iid = selected[0]

        article = self.visible_items.get(iid)

        if not article:
            return

        article_id = article["id"]

        choice = self.source_var.get()

        keys = (
            ("fusion", "rejetes")
            if choice == "both"
            else (choice,)
        )

        records_found = []

        try:

            for key in keys:

                records = read_json(FILES[key])

                for record in records:

                    if not isinstance(record, dict):
                        continue

                    current_id = get_field(
                        record,
                        ID_FIELDS
                    )

                    if current_id == article_id:

                        records_found.append(
                            (key, record)
                        )

        except Exception as error:

            messagebox.showerror(
                "Erreur",
                str(error)
            )

            return

        if not records_found:

            messagebox.showwarning(
                "Article introuvable",
                "Les données originales sont introuvables."
            )

            return

        # Fenêtre

        window = tk.Toplevel(self.root)

        window.title(
            f"Détails de l'article {article_id}"
        )

        window.geometry("1100x800")

        window.transient(self.root)

        # En-tête

        header = tk.Frame(
            window,
            bg="#123B67",
            padx=20,
            pady=15
        )

        header.pack(fill="x")

        tk.Label(
            header,
            text="DÉTAILS COMPLETS DE L'ARTICLE",
            bg="#123B67",
            fg="white",
            font=("Arial", 17, "bold")
        ).pack(anchor="w")

        tk.Label(
            header,
            text=f"ID : {article_id}",
            bg="#123B67",
            fg="#D9E7F5",
            font=("Arial", 11)
        ).pack(anchor="w")

        # Zone défilante

        container = ttk.Frame(window)

        container.pack(
            fill="both",
            expand=True,
            padx=15,
            pady=15
        )

        canvas = tk.Canvas(
            container,
            highlightthickness=0
        )

        scrollbar = ttk.Scrollbar(
            container,
            orient="vertical",
            command=canvas.yview
        )

        content = ttk.Frame(canvas)

        content.bind(
            "<Configure>",
            lambda e: canvas.configure(
                scrollregion=canvas.bbox("all")
            )
        )

        canvas_window = canvas.create_window(
            (0, 0),
            window=content,
            anchor="nw"
        )

        canvas.bind(
            "<Configure>",
            lambda e: canvas.itemconfigure(
                canvas_window,
                width=e.width
            )
        )

        canvas.configure(
            yscrollcommand=scrollbar.set
        )

        canvas.pack(
            side="left",
            fill="both",
            expand=True
        )

        scrollbar.pack(
            side="right",
            fill="y"
        )

        # Affichage des données originales

        for source_key, record in records_found:

            ttk.Label(
                content,
                text="Fichier : " + FILES[source_key].name,
                font=("Arial", 12, "bold")
            ).pack(
                anchor="w",
                pady=(12, 8)
            )

            for field, value in record.items():

                row = ttk.Frame(content)

                row.pack(
                    fill="x",
                    pady=5
                )

                ttk.Label(
                    row,
                    text=str(field),
                    width=23,
                    font=("Arial", 10, "bold")
                ).pack(
                    side="left",
                    anchor="n"
                )

                text_value = tk.Text(
                    row,
                    height=3,
                    wrap="word",
                    font=("Arial", 10)
                )

                text_value.pack(
                    side="left",
                    fill="x",
                    expand=True
                )

                if isinstance(value, (dict, list)):

                    displayed = json.dumps(
                        value,
                        ensure_ascii=False,
                        indent=2
                    )

                else:

                    displayed = (
                        "" if value is None else str(value)
                    )

                text_value.insert(
                    "1.0",
                    displayed
                )

                text_value.configure(
                    state="disabled"
                )

            # Aperçu de img_url

            image_url = get_field(
                record,
                IMAGE_FIELDS
            )

            if image_url:

                ttk.Label(
                    content,
                    text="APERÇU DE L'IMAGE",
                    font=("Arial", 12, "bold")
                ).pack(
                    anchor="w",
                    pady=10
                )

                image_preview = ttk.Label(
                    content,
                    text="Chargement de l'image..."
                )

                image_preview.pack(
                    anchor="w"
                )

                if PIL_AVAILABLE:

                    def load_detail_image(
                        url=image_url,
                        label=image_preview
                    ):

                        try:

                            request = Request(
                                url,
                                headers={
                                    "User-Agent": "Mozilla/5.0"
                                }
                            )

                            with urlopen(
                                request,
                                timeout=15
                            ) as response:

                                data = response.read(
                                    8 * 1024 * 1024 + 1
                                )

                            if len(data) > 8 * 1024 * 1024:
                                raise ValueError("Image trop volumineuse")

                            img = Image.open(
                                io.BytesIO(data)
                            )

                            img.thumbnail(
                                (750, 350)
                            )

                            photo = ImageTk.PhotoImage(img)

                            def update():

                                if not label.winfo_exists():
                                    return

                                label.configure(
                                    image=photo,
                                    text=""
                                )

                                label.image = photo

                            window.after(
                                0,
                                update
                            )

                        except Exception as error:

                            def show_error():

                                if label.winfo_exists():

                                    label.configure(
                                        text=(
                                            "Image indisponible : "
                                            + str(error)
                                        )
                                    )

                            window.after(
                                0,
                                show_error
                            )

                    threading.Thread(
                        target=load_detail_image,
                        daemon=True
                    ).start()

                else:

                    image_preview.configure(
                        text=(
                            "Installez Pillow pour afficher "
                            "les images."
                        )
                    )

        # Fermeture

        ttk.Button(
            window,
            text="Fermer",
            command=window.destroy
        ).pack(pady=12)

    # =================================================
    # SUPPRESSION
    # =================================================

    def delete_selected(self):

        selected = self.tree.selection()

        if not selected:

            messagebox.showwarning(
                "Attention",
                "Sélectionnez une ligne."
            )

            return

        article = self.visible_items.get(
            selected[0]
        )

        if not article:
            return

        article_id = article["id"]

        choice = self.source_var.get()

        keys = (
            ("fusion", "rejetes")
            if choice == "both"
            else (choice,)
        )

        if not messagebox.askyesno(
            "Confirmation",
            f"Supprimer définitivement l'article {article_id} ?"
        ):

            return

        try:

            deleted = []

            for key in keys:

                path = FILES[key]

                records = read_json(path)

                new_records = [
                    row for row in records
                    if not (
                        isinstance(row, dict)
                        and get_field(row, ID_FIELDS) == article_id
                    )
                ]

                if len(new_records) != len(records):

                    write_json_atomic(
                        path,
                        new_records
                    )

                    deleted.append(
                        path.name
                    )

            if deleted:

                messagebox.showinfo(
                    "Suppression réussie",
                    f"Article {article_id} supprimé de :\n"
                    + "\n".join(deleted)
                )

            else:

                messagebox.showwarning(
                    "Introuvable",
                    "Aucun article correspondant trouvé."
                )

            self.image_label.configure(
                image="",
                text="Sélectionnez un article."
            )

            self.image_info.set("")

            self.load_data()

        except Exception as error:

            messagebox.showerror(
                "Erreur de suppression",
                str(error)
            )


# =====================================================
# DEMARRAGE
# =====================================================


# =====================================================
# DEMARRAGE
# =====================================================

if __name__ == "__main__":

    import sys

    # MODE GITHUB ACTIONS
    if "--build-index" in sys.argv:

        try:

            construire_index()

            print("INDEX GENERE AVEC SUCCES.")

        except Exception as error:

            print("ERREUR DE CONSTRUCTION :", error)

            sys.exit(1)

    # MODE WINDOWS : INTERFACE GRAPHIQUE
    else:

        root = tk.Tk()

        app = ArticleIndexApp(root)

        root.mainloop()
    import sys

    # MODE AUTOMATIQUE : GITHUB ACTIONS
    if "--build-index" in sys.argv:
        print("====================================")
        print("SMART PRESS MEDIA")
        print("MODE AUTOMATIQUE : CONSTRUCTION INDEX")
        print("====================================")

        construire_index()

        print("INDEX CONSTRUIT AVEC SUCCES.")

    # MODE GRAPHIQUE : WINDOWS
    else:
        root = tk.Tk()
        root.title("Smart Press Media - Index des articles")

        # Conserver ici votre code graphique existant.
        root.mainloop()
