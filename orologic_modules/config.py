# Orologic, configurazione: percorsi, costanti e localizzazione.
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5, modalita' auto).

import datetime
import json
import os
import re
import sys

from GBUtils import ComponenteNVDA, polipo

# I percorsi stanno in percorsi.py, nella radice del progetto: e' quella la
# cartella a cui si riferiscono, e le funzioni di GBUtils rispondono la
# cartella del modulo che le chiama. I due nomi restano esposti da qui,
# perche' sono quelli con cui trentatre' punti del programma li chiedono.
from percorsi import percorso_salvataggio, resource_path

from . import version


# I nomi di giorni e mesi passano da gettext: scritti a mano restavano
# italiani anche con l'interfaccia in inglese o portoghese.
def _giorni():
    return [
        _("lunedì"),
        _("martedì"),
        _("mercoledì"),
        _("giovedì"),
        _("venerdì"),
        _("sabato"),
        _("domenica"),
    ]


def _mesi():
    return [
        "",
        _("gennaio"),
        _("febbraio"),
        _("marzo"),
        _("aprile"),
        _("maggio"),
        _("giugno"),
        _("luglio"),
        _("agosto"),
        _("settembre"),
        _("ottobre"),
        _("novembre"),
        _("dicembre"),
    ]


def format_date_italian(dt=None, include_time=True, include_day_name=True):
    """
    Data per esteso con il giorno della settimana, nella lingua attiva.
    Esempio: 'sabato 25 luglio 2026 - 17:20' oppure 'sabato 25 luglio 2026'.
    """
    if dt is None:
        dt = datetime.datetime.now()
    elif isinstance(dt, str):
        try:
            dt = datetime.datetime.fromisoformat(dt)
        except (TypeError, ValueError):
            return dt
    day_name = _giorni()[dt.weekday()] if include_day_name else ""
    day = dt.day
    month = _mesi()[dt.month]
    year = dt.year
    date_str = f"{day_name} {day} {month} {year}".strip()
    if include_time:
        return f"{date_str} - {dt.strftime('%H:%M')}"
    return date_str


# Cartelle passate a polipo in forma assoluta: senza di questo, GBUtils le
# risolve rispetto alla directory di lavoro, quindi lanciando il programma da
# un'altra cartella le traduzioni non verrebbero trovate e la lingua scelta
# verrebbe salvata altrove.
CARTELLA_LOCALES = resource_path("locales")
CARTELLA_SETTINGS = percorso_salvataggio("settings")
# Il componente di NVDA per Orologic, nella cartella nvda_addon (dalla
# 9.1.0). Dalla 9.13.2, issue 85, il dialogo col componente e'
# ComponenteNVDA di GBUtils, comune con SoundClay: le aree restano segnate
# con Orologic.area, e il componente gia' installato non cambia.
AREA_SCACCHIERA = 1
AREA_CONSOLE = 2


def componente_nvda():
    """Il ComponenteNVDA di Orologic, con la cartella calcolata ora."""
    return ComponenteNVDA("Orologic", resource_path("nvda_addon"))


# Inizializzazione localizzazione base
# Solo nel terminale polipo chiede la lingua in console: nella finestra il
# primo avvio la chiede avvio.py, prima di qui, e nelle prove e negli
# strumenti nessuno deve fermarsi ad aspettare una risposta.
lingua_rilevata, _ = polipo(
    source_language="it",
    localedir=CARTELLA_LOCALES,
    config_path=CARTELLA_SETTINGS,
    interattivo="--cli" in sys.argv,
)

# Ripiego per quando l'API di GitHub non risponde. Dalla 19 il pacchetto
# AVX2 non esiste piu': al suo posto c'e' l'eseguibile universale.
STOCKFISH_DOWNLOAD_URL = "https://github.com/official-stockfish/Stockfish/releases/latest/download/stockfish-windows-x86-64-universal.zip"
VERSION = version.VERSION
PROGRAMMER = version.PROGRAMMER
RELEASE_DATE = version.RELEASE_DATE
DB_FILE = percorso_salvataggio(os.path.join("settings", "orologic_db.json"))

# Il volume si legge qui a mano, e non con storage.LoadDB, perche' storage
# importa config: chiamarlo da qui creerebbe un intreccio fra i due moduli
# per una lettura sola, di un file di pochi kilobyte, fatta una volta
# all'avvio. Misurato: e' l'unica lettura durante l'import.
try:
    with open(DB_FILE, encoding="utf-8") as f:
        _db_data = json.load(f)
        VOLUME = _db_data.get("volume", 1.0)
    # Il volume fra zero e uno, e un numero: prima si leggeva senza limiti
    # (R97).
    VOLUME = min(1.0, max(0.0, float(VOLUME)))
    VOLUME_LETTO = True
except (OSError, ValueError, AttributeError, TypeError):
    VOLUME = 1.0
    # Il volume vero arriva con la prima lettura riuscita del database
    # (R136).
    VOLUME_LETTO = False


def imposta_il_volume(volume):
    """Il volume scelto dall'utente: vale per la sessione anche se il
    database non lo salva, e la prima lettura riuscita non lo riporta a
    quello di prima (R163)."""
    global VOLUME, VOLUME_LETTO
    VOLUME = min(1.0, max(0.0, float(volume)))
    VOLUME_LETTO = True

PIECE_VALUES = {
    "R": 5,
    "r": 5,
    "N": 3,
    "n": 3,
    "B": 3,
    "b": 3,
    "Q": 9,
    "q": 9,
    "P": 1,
    "p": 1,
    "K": 0,
    "k": 0,
}

# Mappe per i NAG (Numeric Annotation Glyphs)
NAG_MAP = {
    "!": (1, _("mossa forte")),
    "?": (2, _("mossa debole")),
    "!!": (3, _("mossa molto forte")),
    "??": (4, _("mossa molto debole")),
    "!?": (5, _("mossa interessante")),
    "?!": (6, _("mossa dubbia")),
}
NAG_REVERSE_MAP = {v[0]: k for k, v in NAG_MAP.items()}

# Pattern Regex per estrarre il suffisso di annotazione (1 o 2 caratteri !?=) alla fine della stringa.
# Il lookbehind (?<!=.) evita di catturare l'uguale della promozione (es. non matcha '=Q').
ANNOTATION_SUFFIX_PATTERN = re.compile(r"([!?=]{1,2}$)(?<!=.)")
# Pattern Regex specifico per gestire i suffissi DOPO una promozione (es. "d8=Q!")
PROMOTION_PATTERN_WITH_SUFFIX = re.compile(r"(=[RNBQ])([!?=]{1,2})?$")


SMART_COMMANDS = {
    "s": _("Vai alla mossa precedente"),
    "d": _("Vai alla mossa successiva"),
    "r": _("Aggiorna valutazione CP"),
    "?": _("Visualizza questa lista di comandi"),
    ".": _("Esci dalla modalita' smart"),
}

ANALYSIS_COMMANDS = {
    "a": _("Vai all'inizio o nodo padre (se in variante)"),
    "s": _("Indietro di 1 mossa"),
    "d": _("Avanti di 1 mossa e visualizza eventuale commento"),
    "f": _("Vai alla fine o nodo del prossimo ramo variante"),
    "g": _("Seleziona nodo variante precedente"),
    "h": _("Seleziona nodo variante successivo"),
    "j": _("Legge gli headers della partita"),
    "k": _("Vai a mossa"),
    "l": _("Carica il PGN dagli appunti"),
    "z": _("Inserisce la bestline come variante nel PGN"),
    "x": _("Inserisce la bestmove nel PGN"),
    "c": _("Richiede un commento all'utente e lo aggiunge"),
    "v": _("Inserisce la valutazione in centipawn nel PGN"),
    "b": _("Attiva/disattiva la lettura automatica dei commenti"),
    "n": _("Elimina il commento (o consente di sceglierlo se ce ne sono più di uno)"),
    "q": _("Calcola e aggiungi la bestmove al prompt"),
    "w": _("Calcola e visualizza la bestline, aggiungendo anche la bestmove al prompt"),
    "e": _("Visualizza le linee di analisi e ne permette l'ispezione smart"),
    "r": _("Calcola e aggiungi la valutazione al prompt"),
    "t": _("Visualizza le percentuali Win Draw Lost nella posizione corrente"),
    "y": _("Aggiungi il bilancio materiale al prompt"),
    "u": _("Visualizza la scacchiera"),
    "i": _("Imposta i secondi di analisi per il motore"),
    "o": _("Imposta il numero di linee di analisi da visualizzare"),
    "?": _("Mostra questa lista di comandi"),
    ".": _("Esci dalla modalità analisi e salva il PGN se diverso dall'originale"),
}

DOT_COMMANDS = {
    ".1": _("Mostra il tempo rimanente del bianco"),
    ".2": _("Mostra il tempo rimanente del nero"),
    ".3": _("Mostra entrambi gli orologi"),
    ".4": _("Confronta i tempi rimanenti e indica il vantaggio"),
    ".5": _("Stato orologi/pausa"),
    ".6": _("Modifica timing aggiornamento orologio"),
    ".l": _("Visualizza la lista mosse giocate"),
    ".m": _("Mostra il valore del materiale ancora in gioco"),
    ".p": _("Pausa/Ripresa"),
    ".q": _("Annulla mossa (in pausa)"),
    ".b+": _("Aggiunge tempo al bianco (in pausa)"),
    ".b-": _("Sottrae tempo al bianco (in pausa)"),
    ".n+": _("Aggiunge tempo al nero (in pausa)"),
    ".n-": _("Sottrae tempo al nero (in pausa)"),
    ".s oppure .b": _("Scacchiera testuale"),
    ".c": _("Commento mossa"),
    "-": _("Riepilogo dei pezzi Bianchi"),
    "+": _("Riepilogo dei pezzi Neri"),
    "/[col]": _("Esplora diagonale alto-destra"),
    "\\[col]": _("Esplora diagonale alto-sinistra"),
    "-[col|trv|casa]": _("Esplora colonna, traversa o casa"),
    ",[P,N,B,R,Q,K]": _("Posizioni di un pezzo specifico"),
    ".1-0 .0-1 .1/2 .*": _(
        "Assegna il risultato e chiude la partita; valgono anche .10, .01 e .12"
    ),
    "oo / ooo": _("Arrocco corto o lungo; valgono anche O-O, 0-0 e le forme lunghe"),
    ".?": _("Aiuto"),
}

# Le descrizioni non ripetono la chiave, che menu stampa davanti: dicono
# soltanto che cosa fa la voce (Gabriele, 1 dicembre 2026).
MENU_CHOICES = {
    "analizza": _("Analisi col motore della partita copiata negli appunti"),
    "easyfish": _("La scacchiera accessibile, con il motore e l'analisi"),
    "gioca": _("Contro il motore, in carriera o libera"),
    "lichess": _("Orolichess, per giocare e guardare partite su Lichess"),
    "memoboard": _("Allenamento della scacchiera mentale"),
    "arbitra": _("Una partita sulla scacchiera vera, con orologio, mosse e PGN"),
    "tempo": _("L'orologio nudo e crudo, senza scacchiera"),
    "manuale": _("La guida di Orologic"),
    "novita": _("Le novità di ogni versione"),
    "orologi": _("Crea, vedi ed elimina i tuoi orologi"),
    "ricerca": _("Cerca partite nei file PGN"),
    # Motore, nomi e volume stavano qui, sparsi fra le modalita' di gioco:
    # ora stanno nel sottomenu delle impostazioni, insieme a cio' che
    # prima era un'unica sequenza di domande. Le voci del sottomenu le
    # costruisce orologic.py, perche' dicono lo stato attuale.
    "impostazioni": _("Motore, nomi, analisi, volume, annunci e il resto"),
    ".": _("Esci"),
}

# La voce della gestione degli archivi con pgn-extract, solo nella finestra,
# dove l'ordine alfabetico del menu la mette, dopo arbitra: il terminale
# riceve soltanto correzioni (decisione
# del 22 novembre 2026), e orologic.py la aggiunge quando c'e' la plancia.
VOCE_ARCHIVI = _("Lavora sui file PGN con pgn-extract")
# L'albero delle aperture di eco.pgn, anche lui solo nella finestra
# (Gabriele, 25 novembre 2026): in ordine alfabetico va dopo analizza.
VOCE_APERTURE = _("Esplora mossa per mossa l'albero di eco.pgn")

# Le tre voci degli orologi stavano nel menu principale, sparse fra le
# modalita' di gioco: raccolte qui si trovano subito e il menu
# principale si accorcia di due voci.
MENU_OROLOGI = {
    "crea": _("Nuovo orologio"),
    "vedi": _("I tuoi orologi"),
    "elimina": _("Togli uno dei tuoi orologi"),
    ".": _("Torna al menu principale"),
}

FILE_NAMES = {
    0: "ancona",
    1: "bologna",
    2: "como",
    3: "domodossola",
    4: "empoli",
    5: "firenze",
    6: "genova",
    7: "hotel",
}


def maiuscole_nomi(testo):
    """Sistema le maiuscole di un nome solo se serve davvero.

    Chi scrive tutto in minuscolo si vede correggere, chi ha gia' usato
    le maiuscole viene lasciato in pace: title() trasformava IZ4APU in
    Iz4Apu e McDonald in Mcdonald.
    """
    pulito = (testo or "").strip()
    return pulito.title() if pulito.islower() else pulito


def apri_col_programma(percorso):
    """Apre un file col programma che il sistema gli associa: il browser per
    le pagine HTML, come il manuale e il report del PGN. Restituisce None, o
    il motivo per cui non si e' aperto."""
    try:
        if sys.platform == "win32":
            os.startfile(percorso)
        else:
            import subprocess

            apri = "open" if sys.platform == "darwin" else "xdg-open"
            subprocess.run([apri, percorso], check=False)
    except OSError as e:
        return str(e)
    return None


def sanitize_filename(filename):
    """Ripulisce un nome di file da tutto cio' che Windows rifiuta.

    I caratteri di controllo si scrivono in esadecimale: la forma ottale
    usata prima copriva da 0 a 25, quindi ne lasciava passare sei, e il
    nome veniva poi rifiutato dal sistema.
    """
    s = re.sub(r'[\\/:*?"<>|]', "_", filename)
    s = re.sub(r"[\x00-\x1f]", "", s)
    return s.strip().strip(". ") or "default"


def e_un_numero(testo):
    """Vero se il testo e' fatto di sole cifre vere, da 0 a 9: il due in
    apice della tastiera francese passa isdigit, e int lo rifiuta facendo
    cadere il nucleo (R130). La funzione sola per tutto Orologic: prima la
    stessa forma, isdigit e poi int, era sparsa nei moduli (R160)."""
    return isinstance(testo, str) and testo.isascii() and testo.isdigit()


def con_gli_altri(nomi, altri):
    """I nomi detti e quanti altri ce ne sono, con la forma per uno: "a, b e
    un altro", "a, b e altri 3"; senza altri, i soli nomi. Prima la stessa
    frase era scritta in tre posti, e usciva "e altri 1" (R178, scelta di
    Gabriele del 30 novembre 2026)."""
    if altri <= 0:
        return nomi
    if altri == 1:
        return _("{nomi} e un altro").format(nomi=nomi)
    return _("{nomi} e altri {n}").format(nomi=nomi, n=altri)
