# Orologic, Orolichess: gli avvisi di Lichess in tempo reale.
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5.5, UltraCode).

"""L'ascolto del flusso degli eventi di Lichess, in sottofondo.

Finche' si e' in Orolichess con il token, un thread tiene aperto
/api/stream/event: Lichess vi manda in tempo reale le sfide che arrivano e
quelle ritirate, e appena ci si collega anche quelle gia' in attesa, con una
riga vuota ogni sette secondi per tenere viva la connessione. Ogni sfida in
arrivo si annuncia con un suono e una riga, ovunque si sia in Orolichess;
durante una partita propria solo con il suono, per non coprire le mosse.
Lichess tiene un solo flusso degli eventi per token: aprirne un secondo
chiude il primo, quindi ne esiste sempre uno solo.

Dallo stesso flusso arrivano le partite che cominciano. Quelle di un torneo,
arena o svizzero, vanno all'attesa del torneo, se l'utente vi si trova, che le
apre da sola; altrimenti si annunciano, perche' l'utente le riprenda dal menu.
"""

import contextlib
import json
import queue
import sys
import threading
import time

from GBUtils import Acusticator

from . import config, rete
from .config import _

URL = "https://lichess.org/api/stream/event"
# Dopo una caduta della rete si riprova, ma senza martellare Lichess.
ATTESA_DOPO_ERRORE = 15
# Dopo che Lichess ha chiuso il flusso senza errori, solo un respiro (R80),
# ma per un flusso rimasto aperto almeno mezzo minuto: chiuso prima, si
# aspetta come dopo un errore. Due Orologic sullo stesso token si chiudevano
# a vicenda una volta al secondo, e il 429 che ne veniva fermava per un
# minuto anche le mosse (R122).
ATTESA_DOPO_LA_CHIUSURA = 1
FLUSSO_DURATO = 30

# respinto: il token che Lichess ha rifiutato, che non si riprova finche'
# non cambia (R122).
# da_dire: l'avviso arrivato durante una partita, che si dice alla fine
# (R162).
_stato = {"thread": None, "ferma": None, "risposta": None, "token": None, "respinto": None, "da_dire": None}
_solo_suono = threading.Event()
_annunciate = {}
_lucchetto = threading.Lock()
# Accesa a ogni sfida nuova annunciata: il menu di Orolichess, se e' in
# attesa del primo tasto, la vede e chiede se andare subito alle sfide.
sfida_arrivata = threading.Event()
# L'attesa del torneo in cui si trova l'utente, e le partite che Lichess vi
# ha abbinato, pronte da aprire.
_attesa = {"torneo": None}
_partite_di_torneo = queue.Queue()
# Le partite di torneo gia' viste: Lichess rimanda gameStart per tutte le
# partite in corso a ogni riapertura del flusso.
_partite_viste = set()
# Le partite di torneo cominciate mentre se ne gioca un'altra, come coppie
# (identificativo, frase): si dicono alla fine (issue 57).
_partite_da_dire = []


def _scrivi(testo):
    sys.stdout.write("\n" + testo + "\n")
    sys.stdout.flush()


def _arrivata(sfida, mio_nome):
    """Una sfida nuova: si annuncia una volta sola, e mai quelle lanciate da
    chi usa Orologic, che il flusso manda anche loro."""
    sfidante = sfida.get("challenger") or {}
    if (sfidante.get("id") or "").lower() == (mio_nome or "").lower():
        return
    id_sfida = sfida.get("id")
    nome = sfidante.get("name", _("Anonimo"))
    with _lucchetto:
        if not id_sfida or id_sfida in _annunciate:
            return
        _annunciate[id_sfida] = nome
    Acusticator.play("orologic_sfida_in_arrivo", volume=config.VOLUME)
    if _solo_suono.is_set():
        return
    _scrivi(
        _("\nSfida da {u} ({v}, {s}, {r})")
        .format(
            u=nome,
            v=(sfida.get("variant") or {}).get("name", ""),
            s=sfida.get("speed", ""),
            r=_("Classificata") if sfida.get("rated") else _("Amichevole"),
        )
        .strip()
        + ". "
        + _("La trovi in Sfide, nel menu di Orolichess.")
    )
    sfida_arrivata.set()


def _ritirata(sfida):
    """Una sfida annunciata e poi ritirata o rifiutata: lo si dice, perche'
    non la si cerchi invano nel menu."""
    with _lucchetto:
        nome = _annunciate.pop(sfida.get("id"), None)
    if nome and not _solo_suono.is_set():
        _scrivi(_("La sfida di {u} non c'e' piu'.").format(u=nome))


def _partita_iniziata(partita):
    """Una partita cominciata: conta solo se e' di un torneo. All'attesa di
    quel torneo arriva in coda; fuori dall'attesa si annuncia una volta. Gli
    svizzeri stanno in swissId: prima si guardava solo tournamentId, e la
    partita cominciava in silenzio (issue 57)."""
    torneo = partita.get("tournamentId") or partita.get("swissId")
    if not torneo:
        return
    with _lucchetto:
        if partita.get("gameId") in _partite_viste:
            return
        _partite_viste.add(partita.get("gameId"))
    # Il richiamo suona subito, anche nell'attesa: l'utente puo' essere
    # dentro la classifica, e la partita aspetta che ne esca.
    Acusticator.play("orologic_torneo_abbinamento", volume=config.VOLUME)
    if _attesa["torneo"] == torneo:
        _partite_di_torneo.put(dict(partita, suonata=True))
        return
    avversario = (partita.get("opponent") or {}).get("username", _("Anonimo"))
    avviso = _(
        "Una tua partita di torneo e' cominciata, contro {u}: la trovi nel "
        "menu gioca di Orolichess, alla voce riprendi."
    ).format(u=avversario)
    if _solo_suono.is_set():
        # Uno svizzero abbina anche chi sta giocando altrove: senza la frase,
        # dopo, il suono in mezzo alle mosse non basta (issue 57).
        _partite_da_dire.append((partita.get("gameId"), avviso))
        return
    _scrivi(avviso)


def gia_vista(id_partita):
    """Vero se la partita di torneo era gia' stata annunciata; se no, da
    adesso lo e'. L'attesa di uno svizzero la trova anche fra le partite in
    corso, prima del flusso: l'annuncio non deve suonare di nuovo a partita
    cominciata (issue 57)."""
    with _lucchetto:
        vista = id_partita in _partite_viste
        _partite_viste.add(id_partita)
    return vista


def entra_in_attesa(id_torneo):
    """L'utente e' nell'attesa di quel torneo: le sue partite vanno li'."""
    while not _partite_di_torneo.empty():
        _partite_di_torneo.get_nowait()
    _attesa["torneo"] = id_torneo


def esci_dall_attesa():
    _attesa["torneo"] = None


def partita_di_torneo():
    """La prossima partita abbinata nell'attesa, o None."""
    try:
        return _partite_di_torneo.get_nowait()
    except queue.Empty:
        return None


def _ascolta(token, mio_nome, ferma):
    while not ferma.is_set():
        risposta, errore = rete.apri(
            URL, token=token, timeout=rete.TIMEOUT_STREAM, accetta="application/x-ndjson"
        )
        if errore:
            # Un token revocato, 401, o senza il permesso, 403, non torna
            # buono riprovando: lo si dice una volta, e l'ascolto si ferma.
            # Prima si ritentava ogni quindici secondi per sempre, senza
            # dirlo (R80, R122).
            if getattr(errore, "codice", None) in (401, 403):
                _stato["respinto"] = token
                avviso = _("Le sfide e gli abbinamenti di Lichess non arrivano piu': {motivo}").format(motivo=errore)
                # Durante una partita si dice alla fine: prima non si diceva
                # mai (R162).
                if _solo_suono.is_set():
                    _stato["da_dire"] = avviso
                else:
                    _scrivi(avviso)
                return
            ferma.wait(ATTESA_DOPO_ERRORE)
            continue
        _stato["risposta"] = risposta
        chiuso_bene = False
        inizio = time.monotonic()
        try:
            with risposta as flusso:
                for riga in flusso:
                    if ferma.is_set():
                        break
                    if not riga.strip():
                        continue
                    try:
                        evento = json.loads(riga.decode("utf-8"))
                    except ValueError:
                        continue
                    tipo = evento.get("type")
                    if tipo == "challenge":
                        _arrivata(evento.get("challenge") or {}, mio_nome)
                    elif tipo in ("challengeCanceled", "challengeDeclined"):
                        _ritirata(evento.get("challenge") or {})
                    elif tipo == "gameStart":
                        _partita_iniziata(evento.get("game") or {})
            chiuso_bene = True
        # Una connessione caduta, o chiusa da ferma, non deve far cadere
        # Orologic: l'ascolto riparte dopo una pausa, se non e' finito.
        except Exception:  # noqa: BLE001, S110
            pass
        _stato["risposta"] = None
        # Dopo una chiusura pulita di un flusso rimasto aperto si riparte
        # subito: nei quindici secondi di prima un abbinamento di torneo non
        # arrivava (R80). Un flusso chiuso subito aspetta (R122).
        durato = time.monotonic() - inizio >= FLUSSO_DURATO
        ferma.wait(ATTESA_DOPO_LA_CHIUSURA if chiuso_bene and durato else ATTESA_DOPO_ERRORE)


def avvia(token, mio_nome):
    """Comincia ad ascoltare, se non lo si sta gia' facendo con quel token.
    Un token che Lichess ha respinto non si riprova finche' non cambia:
    l'avviso tornava a ogni giro del menu (R122)."""
    thread = _stato["thread"]
    if thread and thread.is_alive() and _stato["token"] == token:
        return
    if _stato["respinto"] == token:
        return
    ferma()
    evento_ferma = threading.Event()
    thread = threading.Thread(
        target=_ascolta, args=(token, mio_nome, evento_ferma), daemon=True
    )
    _stato.update(thread=thread, ferma=evento_ferma, token=token)
    thread.start()


def ferma():
    """Smette di ascoltare: all'uscita da Orolichess e al logout."""
    if _stato["ferma"]:
        _stato["ferma"].set()
    risposta = _stato["risposta"]
    if risposta is not None:
        with contextlib.suppress(Exception):
            risposta.close()
    _stato.update(thread=None, ferma=None, risposta=None, token=None)
    with _lucchetto:
        _annunciate.clear()
        _partite_viste.clear()
        _partite_da_dire.clear()


def dimentica(id_sfida):
    """Una sfida accettata o rifiutata da qui: Lichess ne mandera' il ritiro,
    e non c'e' bisogno di annunciarlo a chi l'ha appena chiusa."""
    with _lucchetto:
        _annunciate.pop(id_sfida, None)


@contextlib.contextmanager
def solo_suono(id_partita=None):
    """Durante una partita propria le sfide si annunciano solo col suono, e
    l'avviso dell'ascolto fermato si dice alla fine (R162), come le partite
    di torneo cominciate intanto, tranne id_partita, che e' questa."""
    _solo_suono.set()
    try:
        yield
    finally:
        _solo_suono.clear()
        avviso, _stato["da_dire"] = _stato.get("da_dire"), None
        if avviso:
            _scrivi(avviso)
        while _partite_da_dire:
            identificativo, avviso = _partite_da_dire.pop(0)
            if identificativo != id_partita:
                _scrivi(avviso)
