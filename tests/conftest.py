# Orologic, preparazione delle prove automatiche.
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5.5, modalita' auto).

"""Le prove non toccano mai i dati veri e non disturbano chi lavora.

I dati: prima di importare qualunque modulo di Orologic, la cartella dei
salvataggi, quella che percorsi.py chiede a cartella_applicazione di
GBUtils, diventa una cartella temporanea, con la sola lingua scelta copiata
dalla cartella vera, cosi' polipo non la chiede, e un database col volume a
zero, cosi' i suoni non si sentono. Le risorse in sola lettura, come i
cataloghi delle traduzioni, restano quelle vere.

Le finestre: il filo principale passa a un desktop di Windows nascosto prima
che wx nasca, come in Tornello tests/conftest.py, perche' una finestra mai
mostrata che riceve il fuoco prenderebbe il primo piano sullo schermo di
Gabriele, e NVDA ne leggerebbe il titolo. Un sorvegliante guarda il primo
piano ogni decimo di secondo, e la suite fallisce se una finestra di questo
processo ci e' arrivata.

Nate con la tappa T1 della GUI, il 20 novembre 2026; il desktop nascosto con
la T2.
"""

import json
import os
import shutil
import sys
import tempfile
import threading
import time

import pytest

RADICE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if RADICE not in sys.path:
    sys.path.insert(0, RADICE)

import percorsi  # noqa: E402

CARTELLA_DELLE_PROVE = tempfile.mkdtemp(prefix="orologic_prove_")
os.makedirs(os.path.join(CARTELLA_DELLE_PROVE, "settings"))
_LINGUA = os.path.join(RADICE, "settings", "selected_language.json")
if os.path.exists(_LINGUA):
    shutil.copy2(_LINGUA, os.path.join(CARTELLA_DELLE_PROVE, "settings"))
with open(os.path.join(CARTELLA_DELLE_PROVE, "settings", "orologic_db.json"), "w", encoding="utf-8") as _file:
    json.dump({"volume": 0.0}, _file)
percorsi.cartella_applicazione = lambda: CARTELLA_DELLE_PROVE

# La pipe con cui Orologic ascolta Tornello, con un nome di queste prove: senza,
# una prova che ascolta la prenderebbe all'Orologic di Gabriele, e le partite di
# Tornello arriverebbero qui (issue 115 di Tornello).
os.environ["OROLOGIC_ISTANZA"] = f"orologic_prove_{os.getpid()}"

# Gli appunti di Windows sono di chi lavora: una partita finita nelle prove
# ci copiava il suo PGN. Per tutta la corsa pyperclip copia e incolla in un
# posto suo; le prove che vogliono un testo da incollare lo mettono con
# monkeypatch, come prima.
import pyperclip  # noqa: E402

APPUNTI = {"testo": ""}


def _copia_negli_appunti_finti(testo):
    APPUNTI["testo"] = testo


def _incolla_dagli_appunti_finti():
    return APPUNTI["testo"]


pyperclip.copy = _copia_negli_appunti_finti
pyperclip.paste = _incolla_dagli_appunti_finti

NOME_DEL_DESKTOP = f"orologic_prove_{os.getpid()}"
GENERIC_ALL = 0x10000000
DESKTOP_DELLE_PROVE = {}
PRIMO_PIANO = {"rubato": [], "ferma": threading.Event()}


def _user32():
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.CreateDesktopW.restype = wintypes.HANDLE
    user32.CreateDesktopW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR, ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p]
    user32.SetThreadDesktop.restype = wintypes.BOOL
    user32.SetThreadDesktop.argtypes = [wintypes.HANDLE]
    user32.CloseDesktop.restype = wintypes.BOOL
    user32.CloseDesktop.argtypes = [wintypes.HANDLE]
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    return user32


def _sorveglia(user32):
    """Il primo piano ogni decimo di secondo: se e' una finestra di questo
    processo, se lo segna."""
    import ctypes
    from ctypes import wintypes

    while not PRIMO_PIANO["ferma"].wait(0.1):
        finestra = user32.GetForegroundWindow()
        if not finestra:
            continue
        processo = wintypes.DWORD()
        user32.GetWindowThreadProcessId(finestra, ctypes.byref(processo))
        if processo.value == os.getpid():
            PRIMO_PIANO["rubato"].append(finestra)


def pytest_configure(config):
    if sys.platform != "win32" or DESKTOP_DELLE_PROVE:
        return
    import ctypes

    user32 = _user32()
    desktop = user32.CreateDesktopW(NOME_DEL_DESKTOP, None, None, 0, GENERIC_ALL, None)
    if not desktop:
        raise pytest.UsageError(f"Il desktop nascosto delle prove non si crea: errore di Windows {ctypes.get_last_error()}.")
    if not user32.SetThreadDesktop(desktop):
        codice = ctypes.get_last_error()
        user32.CloseDesktop(desktop)
        raise pytest.UsageError(f"Le prove non passano al desktop nascosto: errore di Windows {codice}. Il filo ha gia' delle finestre?")
    DESKTOP_DELLE_PROVE["nascosto"] = desktop
    threading.Thread(target=_sorveglia, args=(user32,), name="sorvegliante del primo piano", daemon=True).start()


def pytest_sessionfinish(session, exitstatus):
    PRIMO_PIANO["ferma"].set()
    if PRIMO_PIANO["rubato"]:
        print(f"\nATTENZIONE: {len(PRIMO_PIANO['rubato'])} volte una finestra delle prove era in primo piano sullo schermo vero.")
        session.exitstatus = 1


def pytest_unconfigure(config):
    shutil.rmtree(CARTELLA_DELLE_PROVE, ignore_errors=True)


# Le prove della finestra: la voce finta, la wx.App, la pompa degli eventi.


class Registro:
    """La sintesi finta: si segna cosa avrebbe detto."""

    def __init__(self):
        self.detti = []
        # Con l'uscita e la destinazione, per le prove degli annunci.
        self.chiamate = []

    def dici(self, testo, chiave=None, dove="entrambi", interrompi=False):
        self.detti.append((testo, interrompi))
        self.chiamate.append((testo, chiave, dove, interrompi))
        return True

    def testi(self):
        return [testo for testo, _interrompi in self.detti]


@pytest.fixture(scope="session")
def app():
    import wx

    applicazione = wx.App()
    yield applicazione


def pompa(finche, secondi=10.0):
    """Fa girare un ciclo di eventi vero di wx, come le prove di Tornello,
    finche' la condizione e' vera, al piu' per tanti secondi; restituisce la
    condizione. Senza un ciclo attivo CallAfter e i timer non scattano."""
    import wx

    ciclo = wx.GUIEventLoop()
    limite = time.monotonic() + secondi
    errori = []

    def guarda():
        try:
            fatto = finche()
        except Exception as errore:  # noqa: BLE001 - si rilancia fuori dal ciclo
            errori.append(errore)
            fatto = True
        if fatto or time.monotonic() >= limite:
            ciclo.Exit()
        else:
            wx.CallLater(20, guarda)

    wx.CallLater(20, guarda)
    ciclo.Run()
    if errori:
        raise errori[0]
    return finche()


@pytest.fixture
def finestra(app, request):
    from orologic_modules import finestra as modulo_finestra

    """La finestra vera, collegata al nucleo. pytest.ini spegne la cattura
    dell'uscita, che rimetterebbe il suo stdout al posto di quello della
    finestra."""
    vera = modulo_finestra.prepara()
    vera.sintesi = Registro()
    # I suoni del fuoco si segnano, non si suonano.
    vera.suonati = []
    vera.suona = vera.suonati.append
    # I beep dei livelli a parte, e nessun suono da aspettare.
    vera.livelli_suonati = []
    vera.suona_il_livello = vera.livelli_suonati.append
    vera.si_sta_suonando = lambda: False
    # I messaggi braille della riga che cambia, a parte dagli annunci.
    vera.al_braille_mandati = []
    vera.al_braille = vera.al_braille_mandati.append
    # L'errore che ferma il nucleo si segna, invece della finestra da
    # leggere, che fermerebbe la prova (R15).
    vera.errori_mostrati = []
    vera.mostra_l_errore = lambda testo, file: vera.errori_mostrati.append((testo, file))
    # Col nucleo finto la finestra resta aperta, per leggerla; con Orologic
    # intero si chiude da sola, come nella vita vera.
    vera.chiudi_alla_fine = "orologic_parte" in request.node.name
    vera.Show()
    try:
        yield vera
    finally:
        vera.faccia.chiudi()
        if vera.nucleo is not None:
            vera.nucleo.join(timeout=5)
        pompa(lambda: False, 0.1)
        if vera:
            vera.Destroy()
        modulo_finestra.ripristina()
        pompa(lambda: False, 0.1)


@pytest.fixture
def impostazioni_rimesse():
    """Le impostazioni della cartella delle prove come erano prima della
    prova: chi cambia i nomi dei pezzi, il prompt o il volume li ritrova al
    loro posto per le prove dopo. Senza, il Pedone rinominato dalle prove
    dei suoni arrivava alla scacchiera interattiva, 22 novembre 2026."""
    from orologic_modules import config, localizzazione, modello_prompt

    cartella = os.path.dirname(config.DB_FILE)
    copia = cartella + ".copia"
    shutil.rmtree(copia, ignore_errors=True)
    shutil.copytree(cartella, copia)
    volume = config.VOLUME
    try:
        yield
    finally:
        config.VOLUME = volume
        shutil.rmtree(cartella, ignore_errors=True)
        shutil.copytree(copia, cartella)
        shutil.rmtree(copia, ignore_errors=True)
        localizzazione.ricarica()
        modello_prompt._cache["modello"] = None


@pytest.fixture(autouse=True)
def _suoni_muti(monkeypatch):
    """Il volume a zero in ogni prova: quando il database torna leggibile,
    Orologic rilegge il volume dal database della prova, che puo' non
    averlo, e i suoni dopo si sarebbero sentiti (R136).

    E i bip di fine tempo, che non suonano proprio: il lungo della
    bandierina aspetta la sua fine, un secondo, e il filo dell'orologio di
    una prova scriveva la bandierina dentro la prova dopo (9.10.0). Le
    prove dei bip li registrano col fixture loro, che viene dopo."""
    from orologic_modules import config, orologio

    monkeypatch.setattr(config, "VOLUME", 0.0)
    monkeypatch.setattr(orologio, "suona_bip", lambda **_o: None)
    monkeypatch.setattr(orologio, "suona_dieci", lambda **_o: None)


@pytest.fixture(scope="session", autouse=True)
def _niente_rete_fuori():
    """Le prove non escono dalla macchina: per tutta la sessione
    rete.apri_richiesta rifiuta ogni indirizzo che non e' locale, col
    messaggio chiaro, e sotto la rete si chiude alla radice: socket.connect,
    create_connection e getaddrinfo rifiutano tutto tranne questa macchina.
    Dalla 9.8.0 le aperture di Lichess si scaricano con scarica di GBUtils,
    che non passa da rete.py, e la difesa di R179 non le copriva (R226). La
    radice non si rimette a fine sessione: un filo rimasto vivo da una prova
    caduta a meta' non deve arrivare a lichess.org. Le prove che
    sostituiscono apri_richiesta la sostituiscono sopra questa."""
    import socket
    import urllib.error
    import urllib.parse

    from orologic_modules import rete

    vera = rete.apri_richiesta
    locali = ("127.0.0.1", "localhost", "::1")

    def solo_locale(richiesta, *argomenti, **opzioni):
        indirizzo = getattr(richiesta, "full_url", richiesta)
        host = (urllib.parse.urlsplit(str(indirizzo)).hostname or "").lower()
        if host not in locali:
            raise urllib.error.URLError(f"prova: la rete fuori dalla macchina non si tocca, {host}")
        return vera(richiesta, *argomenti, **opzioni)

    def ospite(indirizzo):
        return indirizzo[0] if isinstance(indirizzo, tuple) and indirizzo else indirizzo

    def vietata(indirizzo):
        return OSError(f"prova: la rete fuori dalla macchina non si tocca, {indirizzo!r}")

    vera_connect, vera_connect_ex = socket.socket.connect, socket.socket.connect_ex
    vera_create_connection, vera_getaddrinfo = socket.create_connection, socket.getaddrinfo

    def connect(self, indirizzo):
        if ospite(indirizzo) not in locali:
            raise vietata(indirizzo)
        return vera_connect(self, indirizzo)

    def connect_ex(self, indirizzo):
        if ospite(indirizzo) not in locali:
            raise vietata(indirizzo)
        return vera_connect_ex(self, indirizzo)

    def create_connection(indirizzo, *argomenti, **opzioni):
        if ospite(indirizzo) not in locali:
            raise vietata(indirizzo)
        return vera_create_connection(indirizzo, *argomenti, **opzioni)

    def getaddrinfo(host, *argomenti, **opzioni):
        if host is not None and host not in locali:
            raise vietata(host)
        return vera_getaddrinfo(host, *argomenti, **opzioni)

    socket.socket.connect, socket.socket.connect_ex = connect, connect_ex
    socket.create_connection, socket.getaddrinfo = create_connection, getaddrinfo
    rete.apri_richiesta = solo_locale
    try:
        yield
    finally:
        rete.apri_richiesta = vera


@pytest.fixture(autouse=True)
def _motore_non_in_uscita():
    """chiudi_per_uscire accende l'uscita per sempre, e da li' il motore non
    si riavvia piu' (R158): ogni prova parte con l'uscita spenta, anche
    dopo il filo di una prova di prima."""
    from orologic_modules import engine

    engine._IN_USCITA.clear()
    yield
    engine._IN_USCITA.clear()


@pytest.fixture
def windows_rifiuta_una_volta(monkeypatch):
    """Ogni file o cartella che si sposta lo tiene aperto un altro programma
    al primo tentativo, come fa l'antivirus con un file appena scritto: e'
    Windows, davvero, a rifiutare con l'accesso negato, e al secondo
    tentativo il file e' libero. Restituisce gli spostamenti rifiutati."""
    vero = os.replace
    visti, rifiutati = set(), []

    def un_file(percorso):
        if os.path.isfile(percorso):
            return percorso
        return next(os.path.join(radice, nome) for radice, _cartelle, nomi in os.walk(percorso) for nome in nomi)

    def replace(sorgente, destinazione):
        if str(sorgente) in visti:
            return vero(sorgente, destinazione)
        visti.add(str(sorgente))
        with open(un_file(sorgente), "rb"):
            try:
                return vero(sorgente, destinazione)
            except PermissionError:
                rifiutati.append(str(sorgente))
                raise

    monkeypatch.setattr(os, "replace", replace)
    return rifiutati


def righe_dell_area(vera):
    return vera.area.GetValue().split("\n")


def rami_della_plancia(vera):
    """La plancia come coppie (profondita', etichetta), dall'alto."""
    albero = vera.plancia
    rami = []

    def visita(voce, profondita):
        figlio, biscotto = albero.GetFirstChild(voce)
        while figlio.IsOk():
            rami.append((profondita, albero.GetItemText(figlio)))
            visita(figlio, profondita + 1)
            figlio, biscotto = albero.GetNextChild(voce, biscotto)

    if albero.GetRootItem().IsOk():
        visita(albero.GetRootItem(), 0)
    return rami


def voce_della_plancia(vera, etichetta):
    """L'elemento della plancia con questa etichetta."""
    for voce in vera.voci_della_plancia:
        if voce.IsOk() and vera.plancia.GetItemText(voce) == etichetta:
            return voce
    raise AssertionError(f"nella plancia non c'e' {etichetta}")


def attiva(vera, etichetta):
    """Invio sulla voce della plancia con questa etichetta."""
    import wx

    voce = voce_della_plancia(vera, etichetta)
    vera.plancia.SelectItem(voce)
    evento = wx.TreeEvent(wx.wxEVT_TREE_ITEM_ACTIVATED, vera.plancia, voce)
    vera._voce_attivata(evento)
