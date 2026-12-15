# Orologic: l'ordine d'uso dei menu nella finestra.
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5.5, modalita' auto).

"""L'ordine d'uso dei menu (issue 89, GBUtils#76).

menu di GBUtils, dalla V5.4.0, accetta in ordered un dizionario di
contatori: mostra prima le voci scelte piu' spesso, e a parita' segue
l'ordine alfabetico. I contatori li aggiorna menu da se', sul posto, a ogni
scelta vera; qui si tengono, uno per menu, e si salvano.

Decisioni di Gabriele del 15 dicembre 2026:
- solo nella finestra: nel terminale i menu restano in ordine alfabetico,
  perche' la riga di comando riceve soltanto correzioni;
- nei menu di comandi e nelle scelte con voci stabili, come il colore, i
  temi dei puzzle, le varianti, i canali TV e gli amici; non negli elenchi
  di partite, non negli aiuti e non dove l'ordine e' gia' voluto;
- con i menu numerati l'ordine resta alfabetico, cosi' i numeri non si
  spostano; dalla 9.14.1 la plancia mostra i numeri, che prima nella
  finestra non si vedevano, e l'ordine resta alfabetico in ogni menu;
- nelle impostazioni una voce lo spegne e lo riaccende, acceso di serie, e
  una azzera i contatori.

I contatori stanno in settings/frequenze_dei_menu.json, accanto al
database e non dentro: Orologic rilegge e riscrive il database in molti
punti, e una copia letta prima di una scelta lo riscriverebbe con i
contatori vecchi. Il file ha la forma {"attivo": true, "menu": {nome:
{chiave: punteggio}}}.

Il salvataggio: ordine() salva le scelte del giro prima, quando sono
cambiate, e salva() si chiama anche all'uscita. Il file si scrive solo se
il contenuto e' diverso da quello salvato.
"""

import json
import os
import threading

from . import config, strato

NOME_DEL_FILE = "frequenze_dei_menu.json"

_stato = {"dati": None, "salvato": None}
_serratura = threading.Lock()


def percorso():
    """Il file dei contatori, accanto al database: si calcola a ogni
    chiamata, cosi' segue la cartella delle impostazioni in uso."""
    return os.path.join(os.path.dirname(config.DB_FILE), NOME_DEL_FILE)


def _vuoti():
    return {"attivo": True, "menu": {}}


def _carica():
    """I contatori dal file, letti una volta sola. Un file che manca o che
    non si legge vale come vuoto: l'ordine d'uso riparte da capo, e il
    resto di Orologic non se ne accorge."""
    if _stato["dati"] is not None:
        return _stato["dati"]
    dati = _vuoti()
    try:
        with open(percorso(), encoding="utf-8") as f:
            letti = json.load(f)
        if isinstance(letti, dict):
            dati["attivo"] = bool(letti.get("attivo", True))
            menu_letti = letti.get("menu", {})
            if isinstance(menu_letti, dict):
                dati["menu"] = {
                    str(nome): {str(chiave): float(valore) for chiave, valore in contatori.items() if isinstance(valore, (int, float))}
                    for nome, contatori in menu_letti.items()
                    if isinstance(contatori, dict)
                }
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    _stato["dati"] = dati
    _stato["salvato"] = _testo(dati)
    return dati


def _testo(dati):
    return json.dumps(dati, ensure_ascii=False, sort_keys=True)


def _senza_il_punto(dati):
    """Il punto, torna indietro o esci, non si conta: senza punteggio scende
    sotto le voci che si usano, e resta sopra quelle mai usate, perche' a
    parita' vale l'ordine alfabetico (Gabriele, 16 dicembre 2026). menu lo
    conta come ogni scelta, e qui si toglie."""
    for contatori in dati["menu"].values():
        contatori.pop(".", None)


def salva():
    """Scrive i contatori se sono cambiati dall'ultimo salvataggio. Un
    errore di scrittura non ferma Orologic: i contatori restano in memoria e
    si riprova alla scelta dopo."""
    from .storage import scrivi_json

    with _serratura:
        if _stato["dati"] is None:
            return False
        _senza_il_punto(_stato["dati"])
        testo = _testo(_stato["dati"])
        if testo == _stato["salvato"]:
            return False
        try:
            scrivi_json(percorso(), _stato["dati"])
        except OSError:
            return False
        _stato["salvato"] = testo
        return True


def attivo():
    """Vero se l'ordine d'uso e' acceso nelle impostazioni."""
    return _carica()["attivo"]


def imposta(acceso):
    """Accende o spegne l'ordine d'uso, e lo salva subito."""
    _carica()["attivo"] = bool(acceso)
    salva()


def azzera():
    """Toglie tutti i contatori: i menu tornano in ordine alfabetico e
    l'ordine d'uso riparte da capo."""
    _carica()["menu"] = {}
    salva()


def menu_numerati():
    """Vero se nelle impostazioni i menu sono a numeri. Nella finestra vale
    per tutti i menu della plancia, anche per quelli che nel terminale
    restano a parole: lì i numeri si vedono tutti o nessuno."""
    from .storage import LoadDB

    return bool(LoadDB().get("menu_numerati", False))


def ordine(nome, numerato=False):
    """Il valore da passare a ordered di menu per il menu nome: i suoi
    contatori, che menu aggiorna sul posto, oppure True, l'ordine
    alfabetico di sempre, nel terminale, con i menu numerati e quando
    l'ordine d'uso e' spento. Prima salva le scelte del giro precedente."""
    salva()
    if not strato.con_la_plancia():
        return True
    # La plancia numera ogni menu quando i menu sono a numeri: anche quelli
    # che passano numerato falso devono restare fermi.
    if numerato or menu_numerati():
        return True
    dati = _carica()
    if not dati["attivo"]:
        return True
    contatori = dati["menu"].setdefault(nome, {})
    # Anche qui, per i conti letti da un file di prima della 9.14.3.
    contatori.pop(".", None)
    return contatori


def dimentica():
    """Per le prove: i contatori si rileggono dal file alla prossima
    richiesta."""
    _stato["dati"] = None
    _stato["salvato"] = None
