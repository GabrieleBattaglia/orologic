# Orologic, Easyfish: immagini e PDF della scacchiera.
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5, modalita' auto).

import datetime
import io
import os
import re
from xml.sax.saxutils import escape

import chess
import chess.pgn
import chess.svg
from GBUtils import Acusticator, dgt

from .. import config, storage
from ..config import _
from .drawing import get_drawings_from_node


def _drawing_flowable():
    """La classe del disegno nel PDF. reportlab e svglib si caricano solo
    per il PDF: prima si caricavano a ogni avvio di Orologic, e un loro
    guasto nel pacchetto ne avrebbe impedito l'avvio (R93)."""
    from reportlab.graphics import renderPDF
    from reportlab.platypus import Flowable

    class DrawingFlowable(Flowable):
        def __init__(self, drawing, width, height, scale=1.0):
            Flowable.__init__(self)
            self.drawing = drawing
            self.orig_width = width
            self.orig_height = height
            self.scale = scale
            self.width = width * scale
            self.height = height * scale

        def draw(self):
            available_width = self._frame.width if hasattr(self, "_frame") else self.width
            offset = (
                (available_width - self.width) / 2 if available_width > self.width else 0
            )

            self.canv.saveState()
            self.canv.translate(offset, 0)
            self.canv.scale(self.scale, self.scale)
            renderPDF.draw(self.drawing, self.canv, 0, 0)
            self.canv.restoreState()

    return DrawingFlowable


def rgb_from_percent(r_perc, g_perc, b_perc):
    """Converte percentuali RGB (0-100) in stringa hex #RRGGBB."""
    r = int(max(0, min(100, r_perc)) * 2.55)
    g = int(max(0, min(100, g_perc)) * 2.55)
    b = int(max(0, min(100, b_perc)) * 2.55)
    return f"#{r:02x}{g:02x}{b:02x}"


# Le impostazioni grafiche di partenza. Il database ha sempre la chiave
# image_settings, vuota su un'installazione nuova: si uniscono le due, e
# quello che manca viene da qui (rilievo R2 della revisione 2, 26 novembre
# 2026: prima un database nuovo dava KeyError, e .i, .ii e .cs cadevano).
IMPOSTAZIONI_PREDEFINITE = {
    "square_light": [94, 85, 71],  # Case chiare (crema/beige)
    "square_dark": [41, 30, 25],  # Case scure (marrone scuro)
    "pieces_white": [96, 96, 94],  # Pezzi bianchi (bianco sporco)
    "pieces_white_stroke": [0, 21, 14],  # Bordo pezzi bianchi (verde scuro)
    "pieces_black": [3, 3, 3],  # Pezzi neri (grigio scurissimo/nero)
    "pieces_black_stroke": [100, 85, 6],  # Bordo pezzi neri (giallino/avorio)
    "margin": [12, 12, 20],  # Sfondo coordinate (blu notte)
    "coord": [98, 98, 34],  # Testo coordinate (giallo)
    "inner_border": [100, 100, 0],  # Bordo interno scacchiera (giallo acceso)
    "outer_border": [0, 0, 6],  # Bordo esterno (blu molto scuro)
    "last_move_light": [
        50,
        90,
        15,
    ],  # Ultima mossa su casa chiara (verde chiaro)
    "last_move_dark": [
        70,
        40,
        40,
    ],  # Ultima mossa su casa scura (rosso/mattone)
    "piece_stroke_width": 1.4,  # Spessore bordo bilanciato (float)
    "size": 600,  # Dimensione standard in pixel
}
# Il colore dello scacco e l'ombreggiatura dei pezzi non ci sono piu':
# python-chess non riceve il primo, e nessuno disegnava la seconda. Per
# scelta di Gabriele del 26 novembre 2026 .ii non li chiede, lo scacco resta
# rosso, e le loro chiavi salvate si lasciano cadere (R56, R134).


# I limiti delle domande di .ii: un valore salvato fuori dai limiti torna al
# predefinito. Prima una dimensione zero dava "division by zero", e il PDF
# non nasceva (R166).
LIMITI_DELLE_IMPOSTAZIONI = {"piece_stroke_width": (0.0, 5.0), "size": (100, 1200)}
LIMITI_DEI_COLORI = (0, 100)


def _valore_buono(chiave, valore):
    """Vero se il valore salvato ha la forma del predefinito, entro i limiti
    delle domande di .ii: una terna di percentuali per i colori, un numero
    per spessore e dimensione."""
    predefinito = IMPOSTAZIONI_PREDEFINITE[chiave]

    def numero(parte, limiti):
        return isinstance(parte, (int, float)) and not isinstance(parte, bool) and limiti[0] <= parte <= limiti[1]

    if isinstance(predefinito, list):
        return isinstance(valore, list) and len(valore) == len(predefinito) and all(numero(parte, LIMITI_DEI_COLORI) for parte in valore)
    return numero(valore, LIMITI_DELLE_IMPOSTAZIONI.get(chiave, (float("-inf"), float("inf"))))


def get_image_settings():
    """Le impostazioni grafiche: quelle predefinite, coi valori del
    database sopra, ma solo quelli che ne hanno la forma: prima un colore
    guasto nel database faceva cadere .i e .ii (R134)."""
    salvate = storage.LoadDB().get("image_settings")
    settings = {chiave: list(valore) if isinstance(valore, list) else valore for chiave, valore in IMPOSTAZIONI_PREDEFINITE.items()}
    if isinstance(salvate, dict):
        for chiave, valore in salvate.items():
            if chiave in settings and _valore_buono(chiave, valore):
                settings[chiave] = list(valore) if isinstance(valore, list) else valore
    return settings


def save_image_settings(settings):
    storage.SetValue("image_settings", settings)


def ask_rgb(label, defaults):
    print(_("\nImpostazione colore per: {l}").format(l=label))
    r = dgt(
        prompt=_("  Rosso % [{d}]: ").format(d=defaults[0]),
        kind="i",
        imin=0,
        imax=100,
        default=defaults[0],
    )
    Acusticator(["c4", 0.05, 0, config.VOLUME])
    g = dgt(
        prompt=_("  Verde % [{d}]: ").format(d=defaults[1]),
        kind="i",
        imin=0,
        imax=100,
        default=defaults[1],
    )
    Acusticator(["e4", 0.05, 0, config.VOLUME])
    b = dgt(
        prompt=_("  Blu % [{d}]: ").format(d=defaults[2]),
        kind="i",
        imin=0,
        imax=100,
        default=defaults[2],
    )
    Acusticator(["g4", 0.05, 0, config.VOLUME])
    return [r, g, b]


def image_settings_menu():
    settings = get_image_settings()
    Acusticator(["c5", 0.1, 0, config.VOLUME])

    settings["square_light"] = ask_rgb(_("Case Chiare"), settings["square_light"])
    settings["square_dark"] = ask_rgb(_("Case Scure"), settings["square_dark"])

    settings["pieces_white"] = ask_rgb(
        _("Pezzi Bianchi (Riempimento)"), settings["pieces_white"]
    )
    settings["pieces_white_stroke"] = ask_rgb(
        _("Pezzi Bianchi (Bordi/Rifiniture)"),
        settings.get("pieces_white_stroke", [0, 0, 0]),
    )

    settings["pieces_black"] = ask_rgb(
        _("Pezzi Neri (Riempimento)"), settings["pieces_black"]
    )
    settings["pieces_black_stroke"] = ask_rgb(
        _("Pezzi Neri (Bordi/Rifiniture)"),
        settings.get("pieces_black_stroke", [100, 100, 100]),
    )

    settings["margin"] = ask_rgb(
        _("Sfondo Margine (Coordinate)"), settings.get("margin", [20, 20, 20])
    )
    settings["coord"] = ask_rgb(
        _("Testo Coordinate"), settings.get("coord", [90, 90, 90])
    )
    settings["inner_border"] = ask_rgb(
        _("Bordo Interno"), settings.get("inner_border", [100, 100, 100])
    )
    settings["outer_border"] = ask_rgb(
        _("Bordo Esterno"), settings.get("outer_border", [0, 0, 0])
    )

    settings["last_move_light"] = ask_rgb(
        _("Evidenzia Ultima Mossa (Casa Chiara)"),
        settings.get("last_move_light", [100, 100, 0]),
    )
    settings["last_move_dark"] = ask_rgb(
        _("Evidenzia Ultima Mossa (Casa Scura)"),
        settings.get("last_move_dark", [80, 80, 0]),
    )
    settings["piece_stroke_width"] = dgt(
        prompt=_("\nSpessore bordo pezzi (pixel) [{d}]: ").format(
            d=settings.get("piece_stroke_width", 1)
        ),
        kind="f",
        fmin=0.0,
        fmax=5.0,
        default=settings.get("piece_stroke_width", 1.3),
    )

    settings["size"] = dgt(
        prompt=_("\nDimensione immagine in pixel [{d}]: ").format(d=settings["size"]),
        kind="i",
        imin=100,
        imax=1200,
        default=settings["size"],
    )
    Acusticator(["c6", 0.1, 0, config.VOLUME])

    save_image_settings(settings)
    print(_("\nImpostazioni immagine salvate correttamente."))
    Acusticator(
        [
            "c5",
            0.1,
            0,
            config.VOLUME,
            "e5",
            0.1,
            0,
            config.VOLUME,
            "g5",
            0.2,
            0,
            config.VOLUME,
        ],
        kind=1,
    )


def generate_custom_svg(board, node=None, orientation=None, override_size=None, settings=None):
    # La finestra di condivisione passa le sue impostazioni, per non
    # leggere il database dal suo filo (R57).
    if settings is None:
        settings = get_image_settings()
    # Preleviamo tutti i colori
    sl = rgb_from_percent(*settings["square_light"])
    sd = rgb_from_percent(*settings["square_dark"])

    pw = rgb_from_percent(*settings["pieces_white"])
    pws = rgb_from_percent(
        *settings.get("pieces_white_stroke", [0, 0, 0])
    )  # Bordo bianco

    pb = rgb_from_percent(*settings["pieces_black"])
    pbs = rgb_from_percent(
        *settings.get("pieces_black_stroke", [100, 100, 100])
    )  # Bordo nero

    mrg = rgb_from_percent(*settings["margin"])
    crd = rgb_from_percent(*settings["coord"])
    ib = rgb_from_percent(*settings["inner_border"])
    ob = rgb_from_percent(*settings["outer_border"])
    lml = rgb_from_percent(*settings["last_move_light"])
    lmd = rgb_from_percent(*settings["last_move_dark"])
    psw = settings.get("piece_stroke_width", 1)

    # I colori delle case vanno nei colori della scacchiera, non nel
    # riempimento: il riempimento copre ogni casa, e avrebbe coperto anche
    # l'ultima mossa. All'ultima mossa e allo scacco ora si passano i dati:
    # prima non li riceveva nessuno (R56). Lo scacco ha il rosso di
    # python-chess.
    if board.move_stack:
        ultima = board.peek()
    elif node is not None and getattr(node, "move", None) is not None:
        ultima = node.move
    else:
        ultima = None
    scacco = board.king(board.turn) if board.is_check() else None

    svg_size = override_size if override_size is not None else settings["size"]

    svg_arrows = []
    if node:
        arrows_pgn, circles_pgn = get_drawings_from_node(node)
        for d in arrows_pgn + circles_pgn:
            try:
                # In python-chess 2 la classe delle frecce sta in chess.pgn.
                # Cercarla in chess.svg, dov'era, qui sarebbe un errore
                # perso in silenzio, con le immagini senza frecce e senza
                # cerchi (issue 87).
                svg_arrows.append(chess.pgn.Arrow.from_pgn(d))
            # La generazione di immagini e PDF passa per piu' librerie: se
            # non riesce si avvisa, ma la partita resta.
            except Exception:  # noqa: BLE001, S110
                pass

    svg_data = chess.svg.board(
        board=board,
        size=svg_size,
        lastmove=ultima,
        check=scacco,
        arrows=svg_arrows,
        colors={
            "square light": sl,
            "square dark": sd,
            "margin": mrg,
            "coord": crd,
            "inner border": ib,
            "outer border": ob,
            "square light lastmove": lml,
            "square dark lastmove": lmd,
            "arrow green": "#15781B80",
            "arrow red": "#88202080",
            "arrow blue": "#00308880",
            "arrow yellow": "#e6e60080",
        },
        borders=True,
        orientation=orientation if orientation is not None else board.turn,
    )

    # --- NUOVA MANOVRA CHIRURGICA ---
    # 1. Coordinate
    svg_data = re.sub(
        r'(<text [^>]*?class="coord"[^>]*?)>',
        f'\\1 fill="{crd}" style="fill:{crd};">',
        svg_data,
    )

    # 2. Funzioni mirate per colorare i pezzi senza distruggere i dettagli interni
    def colorize_white(match):
        """Sostituisce i colori standard del pezzo bianco con quelli scelti dall'utente."""
        text = match.group(0)
        # Sostituisce il corpo (che di default è bianco)
        text = text.replace('fill="#fff"', f'fill="{pw}"').replace(
            'fill="#ffffff"', f'fill="{pw}"'
        )
        text = text.replace("fill:#ffffff", f"fill:{pw}").replace(
            "fill:#fff", f"fill:{pw}"
        )
        # Sostituisce i bordi e dettagli (che di default sono neri)
        text = text.replace('stroke="#000"', f'stroke="{pws}"').replace(
            'stroke="#000000"', f'stroke="{pws}"'
        )
        text = text.replace("stroke:#000000", f"stroke:{pws}").replace(
            "stroke:#000", f"stroke:{pws}"
        )
        return text

    def colorize_black(match):
        """Sostituisce i colori standard del pezzo nero con quelli scelti dall'utente."""
        text = match.group(0)
        # Sostituisce il corpo (che di default è nero)
        text = text.replace('fill="#000"', f'fill="{pb}"').replace(
            'fill="#000000"', f'fill="{pb}"'
        )
        text = text.replace("fill:#000000", f"fill:{pb}").replace(
            "fill:#000", f"fill:{pb}"
        )

        # IL FIX È QUI: Sostituisce i bordi ESTERNI (che di default sono neri)
        text = text.replace('stroke="#000"', f'stroke="{pbs}"').replace(
            'stroke="#000000"', f'stroke="{pbs}"'
        )
        text = text.replace("stroke:#000000", f"stroke:{pbs}").replace(
            "stroke:#000", f"stroke:{pbs}"
        )

        # Sostituisce le rifiniture INTERNE (che di default sono bianche)
        text = text.replace('stroke="#fff"', f'stroke="{pbs}"').replace(
            'stroke="#ffffff"', f'stroke="{pbs}"'
        )
        text = text.replace("stroke:#ffffff", f"stroke:{pbs}").replace(
            "stroke:#fff", f"stroke:{pbs}"
        )
        text = text.replace('fill="#fff"', f'fill="{pbs}"').replace(
            'fill="#ffffff"', f'fill="{pbs}"'
        )
        text = text.replace("fill:#ffffff", f"fill:{pbs}").replace(
            "fill:#fff", f"fill:{pbs}"
        )

        # Gestione speciale per i cavalli neri (hanno dettagli grigio #ececec di default)
        text = text.replace('stroke="#ececec"', f'stroke="{pbs}"').replace(
            "stroke:#ececec", f"stroke:{pbs}"
        )
        text = text.replace('fill="#ececec"', f'fill="{pbs}"').replace(
            "fill:#ececec", f"fill:{pbs}"
        )

        text = text.replace("currentColor", pb)
        return text

    # Applichiamo le funzioni SOLO all'interno della definizione dei singoli pezzi (<g id="...">)
    # re.DOTALL permette al "." di matchare anche i ritorni a capo all'interno del blocco del pezzo.
    svg_data = re.sub(
        r'<g id="white-[^"]+".*?</g>', colorize_white, svg_data, flags=re.DOTALL
    )
    svg_data = re.sub(
        r'<g id="black-[^"]+".*?</g>', colorize_black, svg_data, flags=re.DOTALL
    )

    # 3. Impostazione Spessore Bordo (Stroke Width) sui pezzi
    svg_data = svg_data.replace('stroke-width="1.5"', f'stroke-width="{psw}"')

    # 4. Fix Frecce: le spostiamo "SOTTO" i pezzi per evitare che li coprano,
    # visto che la libreria svglib spesso ignora o gestisce male la trasparenza (opacity).
    arrow_pattern = re.compile(
        r'(<line[^>]*class="arrow"[^>]*>|<polygon[^>]*class="arrow"[^>]*>|<circle[^>]*class="arrow"[^>]*>)'
    )
    arrows_str = "".join(arrow_pattern.findall(svg_data))
    if arrows_str:
        svg_data = arrow_pattern.sub("", svg_data)  # Rimuove le frecce dal fondo
        insert_pos = svg_data.find("<use href=")  # Trova il primo pezzo
        if insert_pos == -1:
            insert_pos = svg_data.find("</svg>")
        svg_data = svg_data[:insert_pos] + arrows_str + svg_data[insert_pos:]

    # 5. Bordi e Margini
    svg_data = re.sub(
        r'class="square light"', f'class="square light" fill="{sl}"', svg_data
    )
    svg_data = re.sub(
        r'class="square dark"', f'class="square dark" fill="{sd}"', svg_data
    )
    svg_data = svg_data.replace('class="margin"', f'class="margin" fill="{mrg}"')
    svg_data = svg_data.replace(
        'class="inner-border"', f'class="inner-border" stroke="{ib}"'
    )
    svg_data = svg_data.replace(
        'class="outer-border"', f'class="outer-border" stroke="{ob}"'
    )

    return svg_data


def export_board_pdf(board, node=None):
    settings = get_image_settings()
    now = datetime.datetime.now()

    Acusticator(["g5", 0.05, 0, config.VOLUME])
    user_filename = dgt(
        prompt=_("\nInserisci un nome per il file (max 50 car.): "),
        kind="s",
        smax=50,
        default="",
    ).strip()

    timestamp_str = now.strftime("%Y%m%d_%H%M%S")
    if not user_filename:
        base_name = board.fen().replace("/", "-")
        filename_pdf = f"board_{base_name}_{timestamp_str}.pdf"
    else:
        clean_user_name = config.sanitize_filename(user_filename)
        filename_pdf = f"{clean_user_name}_{timestamp_str}.pdf"

    Acusticator(["a5", 0.05, 0, config.VOLUME])
    user_comment = dgt(
        prompt=_("\nInserisci un commento per il PDF: "),
        kind="s",
        smax=100000,
        default="",
    ).strip()

    footer_text = _("Generata con Orologic v.{v}, {a}, {d}").format(
        v=config.VERSION,
        a=config.version.PROGRAMMER,
        d=config.format_date_italian(now),
    )

    img_dir = config.percorso_salvataggio("images")
    if not os.path.exists(img_dir):
        os.makedirs(img_dir, exist_ok=True)
    full_path = os.path.join(img_dir, filename_pdf)

    svg_data = generate_custom_svg(board, node)
    svg_size = settings["size"]

    try:
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import getSampleStyleSheet
        from reportlab.lib.units import cm
        from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer
        from svglib.svglib import svg2rlg

        DrawingFlowable = _drawing_flowable()
        drawing = svg2rlg(io.BytesIO(svg_data.encode("utf-8")))
        doc = SimpleDocTemplate(
            full_path,
            pagesize=A4,
            rightMargin=2 * cm,
            leftMargin=2 * cm,
            topMargin=2 * cm,
            bottomMargin=2 * cm,
        )
        available_width = A4[0] - 4 * cm
        scale_factor = available_width / svg_size if svg_size > available_width else 1.0

        styles = getSampleStyleSheet()
        comment_style = styles["Normal"]
        comment_style.fontSize = 11
        comment_style.leading = 14
        footer_style = styles["Italic"]
        footer_style.fontSize = 9
        footer_style.alignment = 2

        moves_text = ""
        if node is not None:
            line = []
            curr = node
            while curr.parent is not None:
                # Le mosse, non i nodi: variation_san cadeva dopo la prima
                # mossa, e il PDF nasceva solo dalla posizione iniziale (R13).
                line.insert(0, curr.move)
                curr = curr.parent
            if line:
                moves_text = curr.board().variation_san(line)
        if not moves_text:
            moves_text = "FEN: " + board.fen()

        story = [
            DrawingFlowable(drawing, svg_size, svg_size, scale=scale_factor),
            Spacer(1, 1 * cm),
        ]
        if user_comment:
            # Sostituisce eventuali literal '\n' o reali ritorni a capo con i tag <br/> richiesti da ReportLab
            # I caratteri speciali dell'XML vanno protetti prima di
            # comporre il paragrafo: un commento contenente una
            # parentesi angolare o una e commerciale faceva fallire
            # la generazione dell'intero PDF.
            testo_protetto = escape(user_comment)
            formatted_comment = testo_protetto.replace("\\n", "<br/>").replace(
                "\n", "<br/>"
            )
            story.extend(
                [Paragraph(formatted_comment, comment_style), Spacer(1, 0.5 * cm)]
            )
        story.extend([Paragraph(moves_text, comment_style), Spacer(1, 1 * cm)])
        story.append(Paragraph(footer_text, footer_style))
        doc.build(story)

        print(_("\nDocumento PDF salvato in: {p}").format(p=full_path))
        Acusticator(
            [
                "g5",
                0.1,
                0,
                config.VOLUME,
                "b5",
                0.1,
                0,
                config.VOLUME,
                "d6",
                0.2,
                0,
                config.VOLUME,
            ],
            kind=1,
        )
    # La generazione di immagini e PDF passa per piu' librerie: se
    # non riesce si avvisa, ma la partita resta.
    except Exception as e:  # noqa: BLE001
        print(_("\nErrore durante la creazione del PDF: {e}").format(e=e))
        Acusticator(["c3", 0.3, 0, config.VOLUME], kind=2)
