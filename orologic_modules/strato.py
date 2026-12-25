# Orologic: lo strato unico fra il nucleo e chi gli fa da tastiera e schermo.
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5.5, modalita' auto).

"""Lo strato unico, tappa T1 della GUI di Orologic (Piano della GUI.txt).

Orologic legge i tasti e scrive il testo come un programma da terminale, e
cosi' resta: dalla 9.0.0 pero' gira anche dentro una finestra, dove la
console non c'e'. Quello che il nucleo chiedeva direttamente alla console,
fuori dalle funzioni di GBUtils, passa da qui: i tasti letti uno per uno nei
cicli d'attesa, lo svuotamento della tastiera prima di una domanda e la
larghezza della riga da ripulire.

Lo strato ha una faccia alla volta. La faccia del terminale, la sola fino
alla T2, fa esattamente quello che Orologic faceva prima, con msvcrt e con
la console di Windows; quella della finestra la registra la finestra con
imposta_faccia. Per il resto la finestra non ha bisogno dello strato: key,
menu ed enter_escape di GBUtils la seguono con sorgente_dei_tasti, print e
dgt con sys.stdout e sys.stdin.

Dalla T2 lo strato sa anche quando c'e' una partita in corso, per il
cruscotto della finestra (decisione C1 del Piano della GUI.txt): le funzioni di gioco
dichiarano la zona della partita con in_partita o partita, e i cicli d'attesa
consegnano con fornisci chi da' i dati del cruscotto, e dalla T4 anche i
comandi della modalita', per la plancia. Nel terminale tutto questo non fa
niente.

Dalla T4 una scelta della plancia si puo' interrompere con un evento, come
fa il menu di Orolichess quando arriva una sfida: scelta_interrompibile, e
menu restituisce SCELTA_INTERROTTA. con_la_plancia dice se c'e' la plancia.

Fuori da questo modulo nessuno importa msvcrt: lo controlla
tests/test_strato.py.
"""

import contextlib
import functools
import io
import os
import shutil
import threading
import weakref

try:
    import msvcrt
except ImportError:  # fuori da Windows non c'e', e nemmeno i tasti singoli
    msvcrt = None


class FacciaTerminale:
    """La console, come Orologic l'ha sempre usata. getwch restituisce i
    tasti come msvcrt: i tasti speciali in due chiamate, la prima con
    \\x00 o \\xe0."""

    def kbhit(self):
        return bool(msvcrt and msvcrt.kbhit())

    def getwch(self):
        return msvcrt.getwch()

    def svuota_tastiera(self):
        """Butta i tasti rimasti nella console. Senza console non fa niente."""
        if os.name != "nt" or msvcrt is None:
            return
        try:
            import ctypes

            while msvcrt.kbhit():
                msvcrt.getwch()
            kernel32 = ctypes.windll.kernel32
            kernel32.FlushConsoleInputBuffer(kernel32.GetStdHandle(-10))
        except (OSError, AttributeError):
            pass

    def larghezza(self):
        """Le colonne della riga, chieste al terminale."""
        return shutil.get_terminal_size(fallback=(80, 24)).columns

    def cruscotto(self, fornitore, comandi=None, esc=None):
        """Il terminale non ha cruscotto."""

    def con_la_plancia(self):
        return False

    def impostazioni(self):
        """Il terminale ha il suo sottomenu delle impostazioni."""

    def orologi(self):
        """Il terminale ha il suo sottomenu degli orologi."""

    def orologio_del_torneo(self, nome, secondi, incremento, controlla):
        """Le partite di Tornello si arbitrano solo nella finestra."""
        return None

    def titolo(self, testo):
        """Il titolo del terminale non e' di Orologic."""

    def maniglia(self):
        """Il terminale non ha una finestra sua."""
        return None

    def pulizia(self):
        """Il terminale ha il suo avviso dei file vecchi."""

    def ricerca_pgn(self, ricerca):
        """Il terminale ha la sua ricerca, coi tasti."""
        return None

    def archivi_pgn(self):
        """La gestione degli archivi con pgn-extract c'e' solo nella
        finestra: il terminale riceve soltanto correzioni."""

    def albero_aperture(self, stato):
        """L'albero delle aperture c'e' solo nella finestra."""
        return None

    def consulta_database(self, stato):
        """Consulta database c'e' solo nella finestra."""
        return None

    def broadcast(self, stato):
        """Il Broadcast in locale c'e' solo nella finestra."""
        return None

    def interrompi_la_scelta_con(self, evento):
        """Il terminale non ha la plancia: menu legge i tasti da se'."""
        return None

    def di_gioco(self, valore):
        """Il terminale non ha la scacchiera interattiva."""
        return False

    def rinfresco(self, acceso):
        """Nel terminale il rinfresco si scrive come il resto."""

    def raccogli(self, raccolte):
        """Nel terminale c'e' un filo solo che scrive: basta redirect_stdout."""
        return contextlib.redirect_stdout(raccolte)

    def da_leggere(self, titolo, righe, verbosa=None, inizio=None):
        """Il terminale le ha gia' stampate."""

    def navigatore(self, game, nodo):
        """Il terminale non ha il navigatore: c'e' l'esploratore."""
        return None, False

    def editor_della_scacchiera(self, fen):
        """Il terminale ha il suo editor, a comandi."""
        return None

    def disegni(self, game, nodo):
        """Il terminale ha il menu .d."""
        return None

    def tag_pgn(self, game):
        """Il terminale ha le domande di .pt."""
        return None

    def modulo_dello_svizzero(self, torneo, campo, scheda):
        """Creare e cambiare uno svizzero si puo' solo nella finestra."""
        return None

    def messaggio_alla_squadra(self, nome, testo, partenza):
        """Scrivere a una squadra si puo' solo nella finestra."""
        return None

    def voci_cambiate(self, nuove):
        """Il terminale riscrive l'elenco ogni volta che lo mostra."""

    def solo_i_tasti_nuovi(self):
        """Nel terminale basta buttare i tasti rimasti."""
        self.svuota_tastiera()


_faccia = FacciaTerminale()
# Cio' che menu restituisce quando la scelta della plancia e' interrotta.
SCELTA_INTERROTTA = object()
# Quante zone di partita sono aperte una dentro l'altra: una ripresa da
# salvataggio automatico apre la partita dentro il menu che l'ha chiesta.
_partite = 0
# Dentro da_leggere, nella finestra: la forma verbosa e la riga del cursore.
_lettura = None
# I salvataggi d'emergenza delle partite aperte, dall'ultima aperta in fondo
# (R107).
_emergenze = []


def imposta_faccia(faccia):
    """Registra la faccia dello strato e restituisce quella di prima. Una
    faccia ha kbhit, getwch, svuota_tastiera e larghezza, con il contratto di
    FacciaTerminale."""
    global _faccia
    precedente = _faccia
    _faccia = faccia
    return precedente


def faccia():
    """La faccia registrata adesso."""
    return _faccia


def kbhit():
    """Vero se c'e' un tasto da leggere, senza aspettare."""
    return _faccia.kbhit()


def getwch():
    """Il prossimo tasto, aspettandolo se non c'e'."""
    return _faccia.getwch()


def svuota_tastiera():
    """Butta i tasti premuti e non ancora letti."""
    _faccia.svuota_tastiera()


def larghezza():
    """Quante colonne ha la riga che si ripulisce."""
    return _faccia.larghezza()


@contextlib.contextmanager
def partita():
    """La zona di una partita: finche' e' aperta, i cicli d'attesa possono
    dare alla faccia i dati del cruscotto con fornisci. Alla chiusura
    dell'ultima zona il cruscotto se ne va."""
    global _partite
    _partite += 1
    try:
        yield
    finally:
        _partite -= 1
        if not _partite:
            _faccia.cruscotto(None)


def dentro_una_partita():
    """Vero dentro la zona di una partita."""
    return _partite > 0


@contextlib.contextmanager
def salvataggio_d_emergenza(salva):
    """La zona in cui salva() scrive la partita aperta se Orologic si chiude
    o il nucleo cade: la chiama questa zona, su un'interruzione come Alt+F4
    o su un errore qualunque, prima di rilanciarlo; e la chiama la finestra
    prima di uscire, se il nucleo resta fermo dove non legge tasti, come in
    un'analisi lunga o in rete. Prima il salvataggio scattava solo
    all'interruzione, e un errore o un nucleo fermo perdevano la partita
    (R107). salva() puo' arrivare piu' volte, anche dal filo della finestra:
    scrive una volta sola."""
    _emergenze.append(salva)
    try:
        yield
    # Anche SystemExit e le altre uscite che non sono Exception (R157).
    except BaseException:
        salva_senza_cadere(salva)
        raise
    finally:
        with contextlib.suppress(ValueError):
            _emergenze.remove(salva)


def salva_le_partite_aperte():
    """I salvataggi d'emergenza di tutte le partite aperte, dall'ultima: la
    chiusura della sessione di Windows (R107, R157)."""
    for salva in salvataggi_aperti():
        salva_senza_cadere(salva)


def salvataggi_aperti():
    """I salvataggi d'emergenza delle partite aperte, dall'ultima: la
    finestra, uscendo col nucleo fermo, li lancia ognuno nel suo filo
    (R174)."""
    return list(reversed(_emergenze))


# Il lucchetto dei salvataggi di Lichess, fra il nucleo e la finestra (R157).
LUCCHETTO_DEI_SALVATAGGI = threading.RLock()
# Un lucchetto per ogni salvataggio d'emergenza: lo stesso salvataggio, dal
# nucleo e dal filo della finestra, uno alla volta, perche' due fili
# potevano scrivere la stessa partita insieme (R157); salvataggi diversi
# insieme, e uno fermo non ferma gli altri. Prima il lucchetto era uno solo
# (R174). Rientranti: un salvataggio puo' chiamarne un altro.
_LUCCHETTI_DEI_SALVATAGGI = weakref.WeakKeyDictionary()
_LUCCHETTO_DEI_LUCCHETTI = threading.Lock()


def _lucchetto_di(salva):
    with _LUCCHETTO_DEI_LUCCHETTI:
        try:
            return _LUCCHETTI_DEI_SALVATAGGI.setdefault(salva, threading.RLock())
        # Un salvataggio che non prende riferimenti deboli usa quello di
        # Lichess, comune.
        except TypeError:
            return LUCCHETTO_DEI_SALVATAGGI


def salva_senza_cadere(salva):
    """Un salvataggio d'emergenza che non fa cadere chi lo chiama: si e' gia'
    dentro un errore, o all'uscita."""
    try:
        with _lucchetto_di(salva):
            salva()
    # Qualunque cosa vada storta qui non deve coprire l'errore di prima ne'
    # fermare l'uscita, nemmeno una seconda interruzione, che prima fermava
    # anche gli altri salvataggi (R157): il motivo va nel registro degli
    # errori.
    except BaseException:  # noqa: BLE001
        import traceback

        from . import registro

        registro.scrivi("Salvataggio d'emergenza:\n" + traceback.format_exc())


def in_partita(funzione):
    """Il decoratore delle funzioni di gioco: tutta la funzione e' la zona
    di una partita."""

    @functools.wraps(funzione)
    def avvolta(*argomenti, **opzioni):
        with partita():
            return funzione(*argomenti, **opzioni)

    return avvolta


def fornisci(fornitore, comandi=None, esc=None):
    """Dentro una partita, chi da' i dati del cruscotto: una funzione senza
    argomenti che restituisce i dati di cruscotto.dati_di; e i comandi della
    modalita', come il dizionario dell'aiuto, chiave e descrizione, per la
    plancia. esc e' il comando che Esc nella plancia scrive nel prompt,
    come Easyfish col punto; None, e Esc li' non fa niente, come nelle
    partite, dove il punto abbandona. Fuori da una partita non fa niente."""
    if _partite:
        _faccia.cruscotto(fornitore, comandi, esc)


def impostazioni():
    """Nella finestra, la finestra delle impostazioni; il nucleo aspetta che
    si chiuda."""
    _faccia.impostazioni()


def orologi():
    """Nella finestra, la finestra degli orologi; il nucleo aspetta che si
    chiuda."""
    _faccia.orologi()


def orologio_del_torneo(nome, secondi, incremento, controlla):
    """Nella finestra, la creazione di un orologio per un torneo di Tornello,
    col nome e il tempo gia' scritti. controlla riceve l'orologio che si sta
    per salvare e dice, come frasi, che cosa non va per il torneo: finche' ce
    n'e' una non si salva, e i dati restano scritti. Il nucleo aspetta, e
    riceve l'orologio salvato, o None se si rinuncia."""
    return _faccia.orologio_del_torneo(nome, secondi, incremento, controlla)


def titolo(testo):
    """Il titolo della finestra, o quello di sempre con None."""
    _faccia.titolo(testo)


def maniglia():
    """La maniglia della finestra, con cui un altro programma la porta
    davanti; None nel terminale."""
    return _faccia.maniglia()


def pulizia():
    """Nella finestra, la finestra della pulizia; il nucleo aspetta che si
    chiuda."""
    _faccia.pulizia()


def ricerca_pgn(ricerca):
    """Nella finestra, la finestra della ricerca PGN, con lo stato di
    ricerca; il nucleo aspetta che si chiuda, e riceve la partita da
    passare a Easyfish o all'analisi, come (azione, indice), o None."""
    return _faccia.ricerca_pgn(ricerca)


def archivi_pgn():
    """Nella finestra, PGN gestione archivi con pgn-extract; il nucleo
    aspetta che si chiuda. Nel terminale non c'e'."""
    _faccia.archivi_pgn()


def albero_aperture(stato):
    """Nella finestra, l'albero delle aperture di eco.pgn, con lo stato di
    aperture.py; il nucleo aspetta che si chiuda, e riceve la linea da
    passare all'analisi o a Easyfish, come (azione, partita), o None. Nel
    terminale non c'e'."""
    return _faccia.albero_aperture(stato)


def consulta_database(stato):
    """Nella finestra, Consulta database del menu Lichess, l'explorer di
    Lichess, con lo stato di explorer.py; il nucleo aspetta che si chiuda, e
    riceve (azione, valore): la partita per l'analisi o per Easyfish, o il
    file raccolto per la ricerca PGN; o None. Nel terminale non c'e'."""
    return _faccia.consulta_database(stato)


def broadcast(stato):
    """Nella finestra, Broadcast in locale del menu Lichess, con lo stato di
    broadcast.py; il nucleo aspetta che si chiuda, e riceve il percorso del
    file estratto per la ricerca PGN, o None. Nel terminale non c'e'."""
    return _faccia.broadcast(stato)


def con_la_plancia():
    """Vero se le scelte di menu vanno alla plancia della finestra."""
    return _faccia.con_la_plancia()


@contextlib.contextmanager
def scelta_interrompibile(evento):
    """Finche' e' aperta, una scelta della plancia finisce quando l'evento
    si accende, e menu restituisce SCELTA_INTERROTTA."""
    precedente = _faccia.interrompi_la_scelta_con(evento)
    try:
        yield
    finally:
        _faccia.interrompi_la_scelta_con(precedente)


def fine_del_gioco():
    """Il gioco e' finito, anche se la funzione di gioco continua, per
    esempio col riepilogo: il cruscotto lascia il posto alla console."""
    _faccia.cruscotto(None)


@contextlib.contextmanager
def rinfresco():
    """Il rinfresco periodico del prompt, come gli orologi che corrono:
    nella finestra il testo cambia e va alla barra braille, ma non si
    annuncia, perche' non e' niente di nuovo da dire (Gabriele, collaudo del
    23 novembre 2026: in partita il prompt si sentiva a ogni secondo). Nel
    terminale non cambia niente."""
    _faccia.rinfresco(True)
    try:
        yield
    finally:
        _faccia.rinfresco(False)


@contextlib.contextmanager
def prompt_di_gioco():
    """Finche' e' aperta, le domande di dgt e di key valgono come il prompt
    delle mosse, che legge i tasti con kbhit e getwch: nella finestra lo
    spazio a riga vuota apre la scacchiera interattiva, e la scacchiera resta
    aperta. Serve a Easyfish, il cui menu legge una riga e l'esploratore un
    tasto."""
    precedente = _faccia.di_gioco(True)
    try:
        yield
    finally:
        _faccia.di_gioco(precedente)


def raccogli(raccolte):
    """Quello che il filo di chi chiama stampa va in raccolte, e solo il
    suo (R84)."""
    return _faccia.raccogli(raccolte)


@contextlib.contextmanager
def da_leggere(titolo):
    """Nella finestra, quello che si stampa qui dentro va in una finestra da
    leggere, col titolo, quando la zona si chiude: le analisi e gli aiuti,
    che nel cruscotto non ci stanno. Nel terminale si stampa come sempre."""
    global _lettura
    if not con_la_plancia():
        yield
        return
    raccolte = io.StringIO()
    precedente, _lettura = _lettura, {"verbosa": None, "inizio": None}
    try:
        # Raccolto per il solo filo del nucleo: redirect_stdout scambiava
        # sys.stdout, che e' di tutti i fili, e le righe degli altri si
        # perdevano, o la finestra restava muta (R84).
        with raccogli(raccolte):
            yield
        dettagli = _lettura
    finally:
        _lettura = precedente
    righe = [riga.rstrip() for riga in raccolte.getvalue().replace("\r", "\n").split("\n") if riga.strip()]
    if righe:
        _faccia.da_leggere(titolo, righe, **dettagli)


def lettura_verbosa(righe):
    """Dentro da_leggere, la forma verbosa di quello che si legge: la
    finestra ha il pulsante Rendi verbosa, che la mette al posto del testo.
    Fuori, e nel terminale, niente."""
    if _lettura is not None:
        _lettura["verbosa"] = list(righe)


def lettura_dalla_riga(testo):
    """Dentro da_leggere, la riga dove la finestra apre il cursore, come la
    prima linea di un'analisi; fuori, e nel terminale, niente."""
    if _lettura is not None and _lettura["inizio"] is None:
        _lettura["inizio"] = testo


def leggi_in_una_finestra(titolo, righe):
    """Un testo lungo da studiare, come il riepilogo dell'analisi
    automatica, in una finestra da leggere tutta sua: intero, righe vuote
    comprese, col cursore sulla prima riga, Chiudi ed Esc; il nucleo
    aspetta che si chiuda. Prima andava nell'area, dove l'inizio si perdeva
    (Gabriele, collaudo del 23 novembre 2026, sera). Nel terminale si
    stampa."""
    if con_la_plancia():
        _faccia.da_leggere(titolo, list(righe))
    else:
        print("\n".join(righe))


def navigatore(game, nodo):
    """Nella finestra, il navigatore della partita, l'albero delle mosse e
    delle varianti, aperto su nodo; il nucleo aspetta che si chiuda, e
    riceve (nodo scelto o None, vero se la partita e' cambiata). Nel
    terminale (None, False)."""
    return _faccia.navigatore(game, nodo)


def disegni(game, nodo):
    """Nella finestra, la finestra dei disegni della partita, coi nuovi
    sulla mossa nodo; il nucleo aspetta, e riceve vero se la partita e'
    cambiata. Nel terminale None, e il nucleo usa il menu .d."""
    return _faccia.disegni(game, nodo)


def tag_pgn(game):
    """Nella finestra, la finestra dei tag PGN della partita di Easyfish; il
    nucleo aspetta, e riceve (partita cambiata, risultato confermato). Nel
    terminale None, e il nucleo usa le domande di .pt."""
    return _faccia.tag_pgn(game)


def modulo_dello_svizzero(torneo, campo=None, scheda=None):
    """Nella finestra, il modulo di uno svizzero di Lichess da creare, o con
    la sua scheda da cambiare, coi dati di torneo, e il fuoco su campo se
    qualcosa e' da correggere; il nucleo aspetta che si chiuda, e riceve i
    dati scritti, o None se si rinuncia. Nel terminale non c'e'."""
    return _faccia.modulo_dello_svizzero(torneo, campo, scheda)


def messaggio_alla_squadra(nome, testo="", partenza=None):
    """Nella finestra, il testo da mandare ai membri di una squadra di
    Lichess, che si chiama nome; il nucleo aspetta che si chiuda, e riceve il
    testo, o None se si rinuncia. partenza e' il testo della prima apertura,
    quando si riapre: quello che c'e' in piu' non si butta senza chiedere. Nel
    terminale non c'e'."""
    return _faccia.messaggio_alla_squadra(nome, testo, partenza)


def voci_cambiate(nuove):
    """Nella finestra, le voci di un menu gia' aperto che hanno preso un nome
    nuovo, per esempio la riga di un torneo appena cambiato: nuove va dalla
    chiave di prima a quella di adesso. La plancia le cambia senza aspettare
    che si torni a quel menu; chi lo chiama gli da' poi le stesse."""
    _faccia.voci_cambiate(nuove)


def solo_i_tasti_nuovi():
    """Prima di una conferma che non si puo' annullare: i tasti rimasti si
    buttano, e nella finestra un Invio tenuto giu' da prima non risponde
    finche' non lo si rilascia (issue 57)."""
    _faccia.solo_i_tasti_nuovi()


def editor_della_scacchiera(fen):
    """Nella finestra, l'editor della scacchiera aperto sulla posizione fen;
    il nucleo aspetta, e riceve il FEN nuovo, o None se si e' annullato.
    Nel terminale None, e il nucleo usa il suo editor."""
    return _faccia.editor_della_scacchiera(fen)
