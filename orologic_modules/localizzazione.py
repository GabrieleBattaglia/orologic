# Orologic, modulo localizzazione: i nomi con cui il programma parla di scacchi.
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5, modalita' auto).
#
# Qui sta l'unico dizionario dei termini scacchistici. Prima ne esistevano due,
# uno in config e uno in ui, con contenuti divergenti: la stessa figura era
# donna o regina, la stessa colonna Ancona oppure a, e la stessa annotazione
# mossa dubbia oppure mossa interessante, a seconda di quale parte del
# programma stesse parlando. Un terzo elenco, in alfabeto NATO, viveva dentro
# Easyfish.

import contextlib
import os
import stat

from . import storage
from .config import _

# La traduzione della lingua scelta, per predefinito, che ha un _ suo.
_della_lingua = _


def predefinito(traduci=None):
    """Dizionario di partenza, con i termini italiani di casa.

    Le colonne usano l'alfabeto telefonico italiano: alla sintesi vocale una
    parola intera arriva senza ambiguita', mentre le singole lettere si
    confondono facilmente fra loro. traduci, se c'e', e' la funzione di
    traduzione di un'altra lingua: serve allo sfoltimento dei nomi salvati
    interi (R110).
    """
    # Un _ locale, e pybabel estrae ancora i nomi.
    _ = traduci or _della_lingua
    return {
        "pieces": {
            "pawn": {"name": _("pedone"), "pname": _("pedoni"), "gender": "m"},
            "knight": {"name": _("cavallo"), "pname": _("cavalli"), "gender": "m"},
            "bishop": {"name": _("alfiere"), "pname": _("alfieri"), "gender": "m"},
            "rook": {"name": _("torre"), "pname": _("torri"), "gender": "f"},
            "queen": {"name": _("donna"), "pname": _("donne"), "gender": "f"},
            "king": {"name": _("re"), "pname": _("re"), "gender": "m"},
        },
        "columns": {
            "a": _("Ancona"),
            "b": _("Bologna"),
            "c": _("Como"),
            "d": _("Domodossola"),
            "e": _("Empoli"),
            "f": _("Firenze"),
            "g": _("Genova"),
            "h": _("Hotel"),
        },
        "adjectives": {
            "white": {
                "m": _("bianco"),
                "f": _("bianca"),
                "mp": _("bianchi"),
                "fp": _("bianche"),
            },
            "black": {
                "m": _("nero"),
                "f": _("nera"),
                "mp": _("neri"),
                "fp": _("nere"),
            },
        },
        "moves": {
            "capture": _("prende"),
            "capture_on": _("in"),
            "move": _("va in"),
            "move_to": _("in"),
            "en_passant": _("en passant"),
            "short_castle": _("arrocco corto"),
            "long_castle": _("arrocco lungo"),
            "promotion": _("promuove a"),
            "promotes_to": _("e promuove a"),
            "check": _("scacco"),
            "mate": _("scacco matto"),
            "checkmate": _("scacco matto!"),
        },
        "annotations": {
            "!": _("mossa forte"),
            "?": _("mossa debole"),
            "!!": _("mossa molto forte"),
            "??": _("mossa molto debole"),
            "!?": _("mossa interessante"),
            "?!": _("mossa dubbia"),
            "=": _("proposta di patta"),
        },
        "analysis": {
            "blunder": _("Svarione"),
            "mistake": _("Errore"),
            "inaccuracy": _("Inesattezza"),
            "good": _("Buona"),
            "brilliant": _("Geniale"),
            "normal": _("Ok"),
            "book": _("Teoria"),
        },
    }


def differenze(dizionario, base=None):
    """Le sole voci di dizionario diverse da quelle di partenza nella lingua
    del momento. Prima si salvavano tutti i termini, e passando a un'altra
    lingua pezzi, colonne e giudizi restavano nella vecchia per sempre
    (R33)."""
    if base is None:
        base = predefinito()
    diverse = {}
    for chiave, valore in dizionario.items():
        if isinstance(valore, dict) and isinstance(base.get(chiave), dict):
            sotto = differenze(valore, base[chiave])
            if sotto:
                diverse[chiave] = sotto
        elif base.get(chiave) != valore:
            diverse[chiave] = valore
    return diverse


def unisci(base, personalizzazioni):
    """Sovrappone al dizionario di partenza le scelte dell'utente."""
    for chiave, valore in personalizzazioni.items():
        if (
            chiave in base
            and isinstance(base[chiave], dict)
            and isinstance(valore, dict)
        ):
            unisci(base[chiave], valore)
        else:
            base[chiave] = valore
    return base


def _foglie(dizionario, prima=()):
    """I percorsi delle voci finali del dizionario."""
    foglie = set()
    for chiave, valore in dizionario.items():
        if isinstance(valore, dict):
            foglie |= _foglie(valore, (*prima, chiave))
        else:
            foglie.add((*prima, chiave))
    return foglie


def _predefiniti_di_ogni_lingua():
    """I nomi di partenza in italiano e in ogni lingua dei cataloghi."""
    import gettext
    import os

    from . import config

    basi = [predefinito(lambda testo: testo)]
    try:
        lingue = sorted(os.listdir(config.CARTELLA_LOCALES))
    except OSError:
        return basi
    for lingua in lingue:
        if os.path.isdir(os.path.join(config.CARTELLA_LOCALES, lingua, "LC_MESSAGES")):
            traduzione = gettext.translation("messages", localedir=config.CARTELLA_LOCALES, languages=[lingua], fallback=True)
            basi.append(predefinito(traduzione.gettext))
    return basi


# Un dizionario salvato e' intero, come quelli di prima della 9.5.26, se ha
# almeno due terzi delle voci di oggi: le sole differenze, salvate dopo, ne
# hanno poche, e il dizionario di una versione vecchia non ha le voci nate
# dopo. Prima doveva averle tutte, e a uno a cui ne mancava una sola non si
# toglieva niente (R149).
QUOTA_DEL_DIZIONARIO_INTERO = 2 / 3
# Il segno, nel database, che le scelte salvate sono le sole differenze, come
# le salva Orologic: da li' non si sfoltiscono piu'. Prima un insieme di tante
# differenze sembrava un dizionario intero, e si sfoltiva a ogni avvio (R170).
CHIAVE_DELLE_SOLE_DIFFERENZE = "localization_differenze"


def _uguali(scelte, base):
    """Quante voci delle scelte sono uguali a quelle della base."""
    conto = 0
    for chiave, valore in scelte.items():
        sotto = base.get(chiave)
        if isinstance(valore, dict):
            if isinstance(sotto, dict):
                conto += _uguali(valore, sotto)
        elif valore == sotto:
            conto += 1
    return conto


def _sfoltite(scelte, base):
    """Le scelte senza le voci uguali a quelle della base."""
    restano = {}
    for chiave, valore in scelte.items():
        sotto = base.get(chiave)
        if isinstance(valore, dict):
            diverse = _sfoltite(valore, sotto if isinstance(sotto, dict) else {})
            if diverse:
                restano[chiave] = diverse
        elif valore != sotto:
            restano[chiave] = valore
    return restano


def sfoltisci(scelte, sole_differenze=False):
    """Le scelte salvate, sfoltite se sono un dizionario intero, come quelli
    di prima della 9.5.26. La lingua in cui fu salvato e' quella dei
    cataloghi con piu' voci uguali ai suoi nomi di partenza, e se ne vanno
    solo quelle: restano le scelte vere, anche quando somigliano ai nomi di
    un'altra lingua. Prima se ne andava ogni voce uguale ai nomi di una
    lingua qualunque, e chi aveva scelto apposta le colonne dell'inglese per
    un dizionario italiano le perdeva (R110, R149). Le sole differenze,
    salvate dopo, restano come sono: quelle segnate, sole_differenze (R170).
    Un dizionario intero si riconosce dalle voci che ha, e non piu' da
    quante sono uguali ai nomi di oggi: quelli salvati fino alla 9.0.0 hanno
    i nomi di partenza di versioni vecchie, ne avevano solo 35 uguali su 60,
    e dalla 9.5.164 non se ne sfoltiva piu' nessuna, cosi' chi passava a
    un'altra lingua si teneva i nomi dei pezzi in italiano (R220, Gabriele,
    1 dicembre 2026). Il segno protegge le differenze salvate da Orologic."""
    oggi = _foglie(predefinito())
    soglia = QUOTA_DEL_DIZIONARIO_INTERO * len(oggi)
    if sole_differenze or not scelte or len(_foglie(scelte) & oggi) < soglia:
        return scelte
    lingua = max(_predefiniti_di_ogni_lingua(), key=lambda base: _uguali(scelte, base))
    return _sfoltite(scelte, lingua)


def salva_le_scelte(dizionario):
    """Le scelte dei nomi nel database, come sole differenze dai nomi di
    partenza, col segno che lo sono (R170). Vero se il salvataggio e'
    riuscito."""
    return _salva_le_differenze(differenze(dizionario))


def _salva_le_differenze(scelte):
    def modifica(db):
        db["localization"] = scelte
        db[CHIAVE_DELLE_SOLE_DIFFERENZE] = True

    storage.UpdateDB(modifica)
    return storage.salvataggio_riuscito()


def carica(silenziosa=False):
    """Dizionario completo: termini di partenza piu' personalizzazioni salvate.
    silenziosa all'importazione: gli avvisi della lettura del database li
    dice Main dopo il benvenuto, perche' nella finestra andrebbero nel
    vuoto (R31). Il dizionario intero di prima della 9.5.26 si sfoltisce,
    una volta (R110): prima il database va in una copia accanto a lui, poi
    si riscrive, e un avviso dice quante voci sono uscite e dov'e' la
    copia; se la copia non riesce il database resta com'e', e lo sfoltito
    vale solo per questa volta (R149)."""
    from . import config

    dizionario = predefinito()
    db = storage.LoadDB(silenziosa=silenziosa)
    scelte_utente = db.get("localization", {})
    sfoltite = sfoltisci(scelte_utente, bool(db.get(CHIAVE_DELLE_SOLE_DIFFERENZE)))
    if sfoltite != scelte_utente:
        copia = storage.copia_accanto(config.DB_FILE, "prima-dello-sfoltimento")
        if copia:
            salvate = _salva_le_differenze(sfoltite)
            tolte = len(_foglie(scelte_utente)) - len(_foglie(sfoltite))
            # L'avviso solo a scrittura riuscita, e senza scrittura la copia
            # se ne va: prima l'avviso diceva di aver tolto le voci, e a ogni
            # avvio nasceva una copia nuova (R170). Con la forma per uno
            # (R178).
            if not salvate:
                # La copia prende la sola lettura del database.
                with contextlib.suppress(OSError):
                    os.chmod(copia, stat.S_IREAD | stat.S_IWRITE)
                    os.remove(copia)
            elif tolte == 1:
                storage.avvisa(_("Nomi personalizzati: ho tolto una voce uguale ai nomi di partenza, e restano le tue scelte. Il database di prima e' in {copia}").format(copia=copia), silenziosa)
            else:
                storage.avvisa(_("Nomi personalizzati: ho tolto {n} voci uguali ai nomi di partenza, e restano le tue scelte. Il database di prima e' in {copia}").format(n=tolte, copia=copia), silenziosa)
        scelte_utente = sfoltite
    if scelte_utente:
        unisci(dizionario, scelte_utente)
    return dizionario


# Dizionario vivo, condiviso da tutti i moduli. Viene aggiornato sul posto e
# mai sostituito, cosi' chi lo ha gia' in mano continua a vedere i valori
# aggiornati: prima la personalizzazione dei nomi ricaricava una copia sola e
# le descrizioni delle mosse restavano indietro fino al riavvio.
L10N = carica(silenziosa=True)


def ricarica():
    """Rilegge le personalizzazioni e aggiorna il dizionario per tutti."""
    nuovo = carica()
    L10N.clear()
    L10N.update(nuovo)
    return L10N


def colonna(lettera):
    """Nome parlato di una colonna, per esempio Ancona per la a."""
    return L10N.get("columns", {}).get(str(lettera).lower(), lettera)


def nome_pezzo(tipo_o_chiave, plurale=False):
    """Nome del pezzo a partire dal tipo di python-chess o dalla sua chiave."""
    chiave = tipo_o_chiave
    if isinstance(tipo_o_chiave, int):
        import chess

        chiave = chess.PIECE_NAMES[tipo_o_chiave]
    voce = L10N.get("pieces", {}).get(str(chiave).lower(), {})
    return voce.get("pname" if plurale else "name", str(chiave))


def genere_pezzo(tipo_o_chiave):
    """Genere grammaticale del pezzo, per accordare gli aggettivi."""
    chiave = tipo_o_chiave
    if isinstance(tipo_o_chiave, int):
        import chess

        chiave = chess.PIECE_NAMES[tipo_o_chiave]
    return L10N.get("pieces", {}).get(str(chiave).lower(), {}).get("gender", "m")


def aggettivo_colore(e_bianco, genere="m", plurale=False):
    """Aggettivo di colore accordato: bianca, neri, bianche e cosi' via."""
    voce = L10N.get("adjectives", {}).get("white" if e_bianco else "black", {})
    chiave = ("f" if genere == "f" else "m") + ("p" if plurale else "")
    ripiego = {
        "m": _("bianco") if e_bianco else _("nero"),
        "f": _("bianca") if e_bianco else _("nera"),
        "mp": _("bianchi") if e_bianco else _("neri"),
        "fp": _("bianche") if e_bianco else _("nere"),
    }[chiave]
    return voce.get(chiave, ripiego)
