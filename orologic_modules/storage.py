# Orologic, modulo storage: accesso al database delle impostazioni.
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5, modalita' auto).

import contextlib
import copy
import datetime
import filecmp
import json
import os
import shutil
import tempfile
import threading
import time

from . import config
from .config import _

# Struttura minima garantita del database. Le chiavi non elencate qui vengono
# comunque conservate: la normalizzazione aggiunge, non cancella.
DEFAULT_DB = {
    "db_version": 1,
    "clocks": [],
    "menu_numerati": False,
    "volume": 1.0,
    "launch_count": 0,
    "autosave_enabled": False,
    # Nella finestra, fra le arene ufficiali di Lichess, anche bullet e
    # blitz, che Orologic non gioca (issue 57).
    "arene_tutte": False,
    "default_analysis_time": 1.0,
    "default_multipv": 3,
    "analysis_thresholds": {
        "inesattezza": 50,
        "errore": 100,
        "svarione": 250,
        "mossa_buona": 20,
        "mossa_geniale_gap": 180,
        # Il giudizio dell'OAA dal calo della probabilita' di vittoria, in
        # punti percentuali, come Lichess (Gabriele, 23 novembre 2026):
        # inesattezza, errore e svarione al 5, 10 e 15. Le tre soglie in
        # centesimi di prima restano solo per chi ha un database vecchio.
        "calo_inesattezza": 5,
        "calo_errore": 10,
        "calo_svarione": 15,
    },
    "localization": {},
    "image_settings": {},
    "default_pgn": {},
}

# Chiavi non piu' usate, rimosse a ogni caricamento. lichess_token e
# lichess_username vivono solo in settings/secrets.json, che resta locale e
# fuori dal repository: il database invece viene condiviso fra le macchine,
# quindi qui dentro un token non deve mai comparire. engine_path alla radice
# e' l'antenato di engine_config, che dalla 9.15.4 sta in motore.json, e
# nessuno la legge piu'.
CHIAVI_OBSOLETE = ("engine_path", "lichess_token", "lichess_username")

# Valori minimi garantiti per ogni fase di un orologio.
DEFAULT_PHASE = {
    "white_time": 0,
    "black_time": 0,
    "white_inc": 0,
    "black_inc": 0,
    "moves": 0,
}


def _numero(valore, ripiego):
    """Restituisce valore se e' un numero utilizzabile, altrimenti ripiego."""
    if isinstance(valore, bool):
        return ripiego
    if isinstance(valore, (int, float)):
        return valore
    return ripiego


def _normalizza_fase(fase):
    """Completa una fase di orologio con i valori mancanti.

    Dalla finestra degli orologi una fase ha anche la tipologia del
    controllo, un testo, e i valori della tipologia per ogni colore,
    numeri con white_ o black_ davanti: si conservano. Quale tipologia e
    quali valori siano validi lo dice controlli.py, quando la fase si usa.
    """
    if not isinstance(fase, dict):
        return dict(DEFAULT_PHASE)
    pulita = {}
    for chiave, ripiego in DEFAULT_PHASE.items():
        pulita[chiave] = _numero(fase.get(chiave), ripiego)
    if isinstance(fase.get("tipo"), str):
        pulita["tipo"] = fase["tipo"]
    for chiave, valore in fase.items():
        if chiave not in pulita and chiave.startswith(("white_", "black_")):
            numero = _numero(valore, None)
            if numero is not None:
                pulita[chiave] = numero
    return pulita


def data_di_adesso():
    """Il momento attuale come lo salva il database: data e ora ai minuti."""
    return datetime.datetime.now().isoformat(timespec="minutes")


def _data_di_creazione(valore):
    """Restituisce la data di creazione se leggibile, altrimenti quella di adesso.

    Gli orologi nati prima del tachimetro non la conoscono: prendono il
    momento in cui il database viene letto la prima volta, che LoadDB
    salva subito, cosi' da quel giorno in poi resta quella.
    """
    if isinstance(valore, str):
        try:
            if datetime.datetime.fromisoformat(valore).tzinfo is None:
                return valore
        except ValueError:
            pass
    return data_di_adesso()


def _normalizza_orologio(orologio):
    """Completa un orologio salvato. Restituisce None se non e' recuperabile.

    Data di creazione e secondi di corsa li scrive il programma, senza
    chiederli all'utente: qui si garantisce solo che ci siano e che siano
    leggibili.
    """
    if not isinstance(orologio, dict):
        return None
    nome = orologio.get("name")
    if not isinstance(nome, str) or not nome.strip():
        return None
    fasi = orologio.get("phases")
    if not isinstance(fasi, list) or not fasi:
        return None
    allarmi = orologio.get("alarms")
    if not isinstance(allarmi, list):
        allarmi = []
    nota = orologio.get("note")
    if not isinstance(nota, str):
        nota = ""
    return {
        "name": nome,
        "same_time": bool(orologio.get("same_time", True)),
        # I bip di fine tempo: accesi se l'orologio non ne dice niente.
        "beeps": bool(orologio.get("beeps", True)),
        "phases": [_normalizza_fase(f) for f in fasi],
        "alarms": [a for a in allarmi if isinstance(a, (int, float))],
        "note": nota,
        "created": _data_di_creazione(orologio.get("created")),
        "run_seconds": max(0, int(_numero(orologio.get("run_seconds"), 0))),
    }


def _normalizza(db):
    """Garantisce chiavi e tipi attesi, conservando tutto il resto.

    Restituisce la terna (db normalizzato, numero di orologi scartati,
    numero di orologi a cui sono stati completati data di creazione o
    secondi di corsa).
    """
    if not isinstance(db, dict):
        # Una copia profonda, come _predefiniti (R97).
        return copy.deepcopy(DEFAULT_DB), 0, 0
    for chiave in CHIAVI_OBSOLETE:
        db.pop(chiave, None)
    _porta_fuori_il_motore(db)
    for chiave, ripiego in DEFAULT_DB.items():
        if chiave not in db:
            db[chiave] = (
                ripiego.copy() if isinstance(ripiego, (dict, list)) else ripiego
            )
    for chiave in ("localization", "image_settings", "default_pgn"):
        if not isinstance(db[chiave], dict):
            db[chiave] = {}
    soglie = db.get("analysis_thresholds")
    if not isinstance(soglie, dict):
        soglie = {}
    for nome, ripiego in DEFAULT_DB["analysis_thresholds"].items():
        soglie[nome] = _numero(soglie.get(nome), ripiego)
    db["analysis_thresholds"] = soglie
    db["menu_numerati"] = bool(db.get("menu_numerati", False))
    db["autosave_enabled"] = bool(db.get("autosave_enabled", False))
    db["arene_tutte"] = bool(db.get("arene_tutte", False))
    db["volume"] = min(1.0, max(0.0, _numero(db.get("volume"), 1.0)))
    db["launch_count"] = int(_numero(db.get("launch_count"), 0))
    db["default_analysis_time"] = _numero(db.get("default_analysis_time"), 1.0)
    db["default_multipv"] = int(_numero(db.get("default_multipv"), 3))
    orologi = db.get("clocks")
    if not isinstance(orologi, list):
        orologi = []
    validi = []
    scartati = 0
    completati = 0
    for orologio in orologi:
        normalizzato = _normalizza_orologio(orologio)
        if normalizzato is None:
            scartati += 1
            continue
        completato = normalizzato["created"] != orologio.get("created") or (
            normalizzato["run_seconds"] != orologio.get("run_seconds")
        )
        if completato:
            completati += 1
        validi.append(normalizzato)
    db["clocks"] = validi
    return db, scartati, completati


# I secondi per cui si riprova uno spostamento che Windows rifiuta, e la
# prima pausa, che poi raddoppia fino all'ultima.
ATTESA_DELLO_SPOSTAMENTO = 1.0
PRIMA_PAUSA_DELLO_SPOSTAMENTO = 0.01
ULTIMA_PAUSA_DELLO_SPOSTAMENTO = 0.2
# I secondi per la cartella di un programma appena scaricato, Stockfish o
# pgn-extract: l'antivirus puo' tenerne un po' l'eseguibile, che pesa anche
# decine di megabyte, e l'installazione si fermava a scaricamento fatto.
ATTESA_DELLA_CARTELLA = 5.0


def sposta(sorgente, destinazione, attesa=None):
    """os.replace, che riprova se Windows rifiuta l'accesso: un file appena
    scritto puo' restare aperto un momento a un altro programma, di solito
    l'antivirus che lo controlla, e intanto non si spostano ne' lui ne' la
    cartella che lo contiene. Misurato il 22 dicembre 2026: una cartella su
    settanta, per 8 millesimi di secondo, al massimo 25. Passati attesa
    secondi, ATTESA_DELLO_SPOSTAMENTO se non si dice, l'errore sale."""
    scadenza = time.monotonic() + (ATTESA_DELLO_SPOSTAMENTO if attesa is None else attesa)
    pausa = PRIMA_PAUSA_DELLO_SPOSTAMENTO
    while True:
        try:
            os.replace(sorgente, destinazione)
            return
        except PermissionError:
            if time.monotonic() >= scadenza:
                raise
        time.sleep(pausa)
        pausa = min(pausa * 2, ULTIMA_PAUSA_DELLO_SPOSTAMENTO)


def metti_da_parte(percorso):
    """Sposta un file illeggibile invece di lasciarlo sovrascrivere.

    Il nome porta la data, cosi' i tentativi successivi non si pestano i
    piedi. Restituisce il percorso della copia, oppure nulla se non c'e'
    stato modo di spostarla.
    """
    marca = time.strftime("%Y%m%d-%H%M%S", time.localtime())
    destinazione = f"{percorso}.danneggiato-{marca}"
    try:
        os.replace(percorso, destinazione)
        return destinazione
    except OSError:
        return None


def riporta_i_file_dell_utente(vecchia, nuova, del_programma=None, diversi_restano=False):
    """Dopo che la cartella nuova di un programma scaricato ha preso il posto
    della vecchia, riporta nella nuova i file che stavano nella vecchia e
    nella nuova non ci sono, tranne quelli che del_programma(relativo)
    riconosce come parte del programma di prima. Prima l'installazione
    cancellava la cartella intera, e un altro motore, i suoi pesi o i libri
    messi li' dall'utente sparivano senza cestino (R36). Si guarda anche
    dentro le sottocartelle, file per file: un libro messo nella sottocartella
    del programma spariva con la cartella vecchia (R109). Restituisce
    (riportati, rimasti): i percorsi relativi spostati e quelli che non si
    sono potuti spostare. Con diversi_restano, per chi sa riconoscere i file
    del programma, un file dell'utente che nella nuova c'e' gia' con un
    contenuto diverso va fra i rimasti, e la cartella vecchia resta: prima
    si saltava, e si cancellava con lei (R211)."""
    riportati, rimasti = [], []
    for radice, _cartelle, nomi in os.walk(vecchia):
        for nome in nomi:
            sorgente = os.path.join(radice, nome)
            relativo = os.path.relpath(sorgente, vecchia)
            arrivo = os.path.join(nuova, relativo)
            if del_programma is not None and del_programma(relativo):
                continue
            if os.path.exists(arrivo):
                if diversi_restano and not _uguali(sorgente, arrivo):
                    rimasti.append(relativo)
                continue
            try:
                os.makedirs(os.path.dirname(arrivo), exist_ok=True)
                sposta(sorgente, arrivo)
                riportati.append(relativo)
            except OSError:
                rimasti.append(relativo)
    return riportati, rimasti


def _uguali(primo, secondo):
    try:
        return filecmp.cmp(primo, secondo, shallow=False)
    except OSError:
        return False


def copia_accanto(percorso, motivo):
    """Una copia del file accanto a lui, col motivo e la data nel nome,
    prima di una riscrittura che toglie qualcosa (R149). Il percorso della
    copia, o None se non si e' potuta fare."""
    marca = time.strftime("%Y%m%d-%H%M%S", time.localtime())
    destinazione = f"{percorso}.{motivo}-{marca}"
    try:
        shutil.copy2(percorso, destinazione)
        return destinazione
    except OSError:
        return None


def _salva_copia_danneggiata():
    """Mette da parte un database illeggibile invece di sovrascriverlo."""
    return metti_da_parte(config.DB_FILE)


# Il lucchetto del database: scrivono il nucleo, la finestra, con le
# impostazioni aperte in ogni momento, e il filo del motore (R29 della
# revisione 2, 26 novembre 2026).
_LUCCHETTO = threading.RLock()
# Un database che non si lascia leggere, tenuto un momento da un antivirus
# o da un programma di sincronizzazione, si riprova prima di arrendersi (R7).
TENTATIVI_DI_LETTURA = 10
PAUSA_FRA_I_TENTATIVI = 0.1
# Gli avvisi della lettura silenziosa, quella dell'importazione, che nella
# finestra andrebbero nel vuoto: Main li dice dopo il benvenuto (R31).
_SILENZIOSA = {"attiva": False}
_AVVISI_IN_SOSPESO = []


def _di(testo):
    """Un avviso della lettura: a schermo, o da parte se la lettura e'
    silenziosa."""
    if _SILENZIOSA["attiva"]:
        _AVVISI_IN_SOSPESO.append(testo)
    else:
        print(testo)


def avvisa(testo, silenziosa=False):
    """Un avviso di chi legge il database all'avvio, come quelli della
    lettura: subito, o dopo il benvenuto se la lettura e' silenziosa
    (R149)."""
    with _LUCCHETTO:
        if silenziosa or _SILENZIOSA["attiva"]:
            _AVVISI_IN_SOSPESO.append(testo)
            return
    print(testo)


def avvisi_in_sospeso():
    """Gli avvisi messi da parte dalle letture silenziose, una volta sola.
    Se intanto il database e' tornato leggibile, l'avviso che le modifiche
    non si salvano non vale piu', e si dice che ora si salvano: prima si
    diceva il falso, a salvataggio gia' riuscito (R135)."""
    with _LUCCHETTO:
        avvisi = list(_AVVISI_IN_SOSPESO)
        _AVVISI_IN_SOSPESO.clear()
        riuscita = _ULTIMA_LETTURA["riuscita"]
    non_si_salvano = _("Le modifiche non si salvano finche' il database non torna leggibile.")
    if riuscita and non_si_salvano in avvisi:
        avvisi = [avviso for avviso in avvisi if avviso != non_si_salvano]
        avvisi.append(_("Ora il database si legge di nuovo, e le modifiche si salvano."))
    return avvisi


# Com'e' andata l'ultima lettura del database (R135).
_ULTIMA_LETTURA = {"riuscita": True}


class DatabaseNonLetto(dict):
    """I predefiniti al posto di un database che c'e' ma non si e' potuto
    leggere, o che non si e' potuto mettere da parte: SaveDB non li scrive,
    per non coprire il database vero. Prima un solo errore di lettura
    metteva da parte il database buono come danneggiato, e i predefiniti
    lo sostituivano (R7)."""


class DatabasePredefinito(dict):
    """I predefiniti al posto di un database che manca, o che e' guasto,
    senza una copia buona da cui ripartire: SaveDB li scrive nel database ma
    non nella copia di riserva, che puo' tenere ancora i dati veri (R108)."""


def _predefiniti():
    # Una copia profonda: con dict(DEFAULT_DB) gli orologi aggiunti finivano
    # nella lista dei predefiniti stessi.
    return copy.deepcopy(DEFAULT_DB)


def copia_di_riserva():
    """L'ultimo database scritto per intero, che LoadDB riprende se il file
    vero si guasta (R30)."""
    return config.DB_FILE + ".bak"


# Le letture fallite di recente, per file: la lettura dopo non dorme, perche'
# i tentativi dormivano col lucchetto preso a ogni lettura, finche' il file
# restava illeggibile (R136).
_LETTURE_FALLITE = {}
FALLITA_DI_RECENTE = 10


def leggi_json(percorso, insisti=False):
    """Il contenuto JSON del file. Un errore di lettura si riprova, ma una
    volta sola se la lettura e' fallita da poco; con insisti sempre, per un
    file che si legge soltanto quando l'utente lo chiede. Un JSON non valido
    solleva ValueError subito, e un file che manca subito
    FileNotFoundError."""
    di_recente = not insisti and time.monotonic() - _LETTURE_FALLITE.get(percorso, float("-inf")) < FALLITA_DI_RECENTE
    tentativi = 1 if di_recente else TENTATIVI_DI_LETTURA
    for tentativo in range(tentativi):
        try:
            with open(percorso, encoding="utf-8") as f:
                dati = json.load(f)
            _LETTURE_FALLITE.pop(percorso, None)
            return dati
        except FileNotFoundError:
            raise
        except OSError:
            if tentativo == tentativi - 1:
                _LETTURE_FALLITE[percorso] = time.monotonic()
                raise
            time.sleep(PAUSA_FRA_I_TENTATIVI)
    return None


def _dalla_riserva():
    """Il database dell'ultima copia buona; None se non c'e' o e' guasta.
    Un errore di lettura risale: la copia c'e', e i predefiniti scritti al
    suo posto la coprivano (R108)."""
    try:
        dati = leggi_json(copia_di_riserva())
    except (FileNotFoundError, ValueError):
        return None
    return dati if isinstance(dati, dict) else None


def _riserva_illeggibile(errore):
    """La copia di riserva c'e' ma non si lascia leggere: niente si scrive,
    per non coprirla."""
    _di(_("Nemmeno l'ultima copia buona si lascia leggere: {errore}").format(errore=errore))
    _di(_("Le modifiche non si salvano finche' il database non torna leggibile."))
    return DatabaseNonLetto(_predefiniti())


def _riparto_dalla_riserva():
    """La riga che dice da quale copia si riparte, e di quando e': poteva
    essere vecchia, e non si diceva (R163)."""
    percorso = copia_di_riserva()
    try:
        quando = time.strftime("%Y-%m-%d %H:%M", time.localtime(os.path.getmtime(percorso)))
    except OSError:
        return _("Riparto dall'ultima copia buona: {percorso}").format(percorso=percorso)
    return _("Riparto dall'ultima copia buona, del {quando}: {percorso}").format(quando=quando, percorso=percorso)


def _dalla_riserva_se_manca():
    """Il database che manca: dall'ultima copia buona, se c'e', dicendolo, e
    rimesso al suo posto; altrimenti i predefiniti. Prima i predefiniti, e
    il primo salvataggio copriva anche la riserva (R108)."""
    try:
        riserva = _dalla_riserva()
    except OSError as e:
        return _riserva_illeggibile(e)
    if riserva is None:
        return DatabasePredefinito(_predefiniti())
    _di(_("Il database delle impostazioni manca."))
    _di(_riparto_dalla_riserva())
    db, _scartati, _completati = _normalizza(riserva)
    SaveDB(db)
    return db


def _da_danneggiato(errore):
    """Il database da usare al posto di uno danneggiato, che va da parte."""
    copia = _salva_copia_danneggiata()
    _di(_("Il database delle impostazioni non e' leggibile: {errore}").format(errore=errore))
    if not copia:
        _di(_("Attenzione: non sono riuscita a metterne da parte una copia."))
        _di(_("Le modifiche non si salvano finche' il database non torna leggibile."))
        return DatabaseNonLetto(_predefiniti())
    _di(_("Ne ho messo da parte una copia in {percorso}").format(percorso=copia))
    try:
        riserva = _dalla_riserva()
    except OSError as e:
        return _riserva_illeggibile(e)
    if riserva is not None:
        _di(_riparto_dalla_riserva())
        db, _scartati, _completati = _normalizza(riserva)
        SaveDB(db)
        return db
    _di(_("Riparto dalle impostazioni predefinite, gli orologi salvati non sono andati perduti nella copia."))
    return DatabasePredefinito(_predefiniti())


def LoadDB(silenziosa=False):
    """Carica il database, completando le chiavi mancanti.

    Un database illeggibile non viene mai perso in silenzio: viene messo da
    parte con la data nel nome e l'utente ne viene avvisato a schermo; se
    c'e', si riparte dall'ultima copia buona. Un file che c'e' ma non si
    lascia leggere non e' danneggiato: si riprova, e se non si legge si
    usano i predefiniti senza scriverli. silenziosa, per la lettura
    dell'importazione, mette gli avvisi da parte per avvisi_in_sospeso.
    """
    with _LUCCHETTO:
        prima = _SILENZIOSA["attiva"]
        _SILENZIOSA["attiva"] = silenziosa or prima
        try:
            db = _carica()
            riuscita = not isinstance(db, DatabaseNonLetto)
            tornato = riuscita and (not _ULTIMA_LETTURA["riuscita"] or not getattr(config, "VOLUME_LETTO", True))
            _ULTIMA_LETTURA["riuscita"] = riuscita
            if tornato:
                _quando_torna_leggibile(db)
            return db
        finally:
            _SILENZIOSA["attiva"] = prima


def _quando_torna_leggibile(db):
    """Il database prima illeggibile ora si legge: il volume e i nomi, presi
    coi predefiniti all'avvio, prendono i valori veri. Prima restavano
    quelli predefiniti per tutta la sessione (R136)."""
    import sys

    # Il volume solo se non e' gia' quello vero: quello scelto dall'utente
    # mentre il database non si scriveva tornava a quello vecchio (R163).
    if not getattr(config, "VOLUME_LETTO", True):
        with contextlib.suppress(TypeError, ValueError):
            config.VOLUME = min(1.0, max(0.0, float(db.get("volume", config.VOLUME))))
    config.VOLUME_LETTO = True
    localizzazione = sys.modules.get(__package__ + ".localizzazione")
    # Mentre localizzazione si importa, L10N non c'e' ancora, e nascera'
    # proprio da questa lettura: su un'installazione nuova la prima lettura
    # viene da li', e toccarla faceva cadere Orologic al primo avvio.
    nomi = getattr(localizzazione, "L10N", None)
    if nomi is not None and isinstance(db.get("localization"), dict):
        nuovo = localizzazione.unisci(localizzazione.predefinito(), localizzazione.sfoltisci(db["localization"], bool(db.get(localizzazione.CHIAVE_DELLE_SOLE_DIFFERENZE))))
        nomi.clear()
        nomi.update(nuovo)


def _carica():
    if not os.path.exists(config.DB_FILE):
        return _dalla_riserva_se_manca()
    try:
        dati = leggi_json(config.DB_FILE)
    except FileNotFoundError:
        return _dalla_riserva_se_manca()
    except OSError as e:
        _di(_("Il database delle impostazioni non si lascia leggere: {errore}").format(errore=e))
        _di(_("Le modifiche non si salvano finche' il database non torna leggibile."))
        return DatabaseNonLetto(_predefiniti())
    except ValueError as e:
        return _da_danneggiato(e)
    # Un JSON valido che non e' un oggetto e' un database guasto come gli
    # altri: prima i predefiniti lo sostituivano senza un avviso (R30).
    if not isinstance(dati, dict):
        return _da_danneggiato(_("non contiene le impostazioni"))
    db, scartati, completati = _normalizza(dati)
    if scartati:
        _di(_("Ho ignorato {numero} orologi salvati perche' incompleti.").format(numero=scartati))
    if completati:
        # Gli orologi nati prima del tachimetro hanno appena ricevuto data
        # di creazione e secondi di corsa: si salvano subito, una volta
        # sola, altrimenti la data cambierebbe a ogni lettura.
        SaveDB(db)
    return db


def scrivi_json(percorso, dati, indent=4):
    """Scrive un file JSON in modo atomico.

    Il contenuto va prima su un file temporaneo, che prende il posto di
    quello buono solo a scrittura conclusa: un'interruzione non lascia
    mai un file troncato. In caso di guai il temporaneo viene rimosso e
    l'errore risale al chiamante, che sa cosa dire all'utente.
    """
    cartella = os.path.dirname(percorso)
    if cartella:
        os.makedirs(cartella, exist_ok=True)
    _togli_i_provvisori_vecchi(percorso)
    # Un temporaneo col suo nome a ogni scrittura: con un nome fisso due
    # fili che salvavano insieme si scambiavano il file (R29).
    descrittore, temporaneo = tempfile.mkstemp(prefix=os.path.basename(percorso) + ".", suffix=".tmp", dir=cartella or None)
    try:
        with os.fdopen(descrittore, "w", encoding="utf-8") as f:
            json.dump(dati, f, indent=indent, ensure_ascii=False)
            # Su disco prima della sostituzione: dopo uno spegnimento brusco
            # il file non resta vuoto (R30).
            f.flush()
            os.fsync(f.fileno())
        os.replace(temporaneo, percorso)
    except (OSError, TypeError, ValueError):
        with contextlib.suppress(OSError):
            os.remove(temporaneo)
        raise


# I file provvisori della scrittura piu' vecchi di tanto sono di una
# scrittura interrotta, e se ne vanno (R136).
PROVVISORIO_VECCHIO = 600
# I tentativi di scrittura, come quelli di lettura: un file tenuto un
# momento da un antivirus non fa perdere il salvataggio (R136).
TENTATIVI_DI_SCRITTURA = 3
# Com'e' andato l'ultimo SaveDB di ogni filo: chi dice salvato lo chiede
# (R136).
_ULTIMO_SALVATAGGIO = threading.local()


def _togli_i_provvisori_vecchi(percorso):
    """I provvisori di una scrittura interrotta dello stesso file, rimasti
    nella cartella: un'interruzione li lasciava, e nessuno li toglieva."""
    cartella = os.path.dirname(percorso) or "."
    prefisso = os.path.basename(percorso) + "."
    try:
        nomi = os.listdir(cartella)
    except OSError:
        return
    adesso = time.time()
    for nome in nomi:
        if not (nome.startswith(prefisso) and nome.endswith(".tmp")):
            continue
        provvisorio = os.path.join(cartella, nome)
        with contextlib.suppress(OSError):
            if adesso - os.path.getmtime(provvisorio) > PROVVISORIO_VECCHIO:
                os.remove(provvisorio)


def salvataggio_riuscito():
    """Vero se l'ultimo salvataggio del database, in questo filo, e'
    riuscito: prima UpdateDB e SetValue ne buttavano l'esito, e chi li
    chiamava diceva salvato quando non lo era (R136)."""
    return getattr(_ULTIMO_SALVATAGGIO, "riuscito", False)


def _scrivi_riprovando(percorso, dati, tentativi=TENTATIVI_DI_SCRITTURA):
    """scrivi_json, che riprova se la scrittura fallisce (R136). Restituisce
    l'errore, o None se il file e' scritto."""
    for tentativo in range(tentativi):
        try:
            scrivi_json(percorso, dati)
            return None
        except OSError as e:
            if tentativo == tentativi - 1:
                return e
            time.sleep(PAUSA_FRA_I_TENTATIVI)
        except (TypeError, ValueError) as e:
            return e
    return None


def SaveDB(db):
    """Salva il database in modo atomico.

    Restituisce vero se il salvataggio e' andato a buon fine, e lo ricorda
    per salvataggio_riuscito. Il database salvato va anche nella copia di
    riserva (R30). I predefiniti dati al posto di un database che non si e'
    letto non si scrivono (R7). Un errore di scrittura si riprova (R136).
    """
    _ULTIMO_SALVATAGGIO.riuscito = False
    if isinstance(db, DatabaseNonLetto):
        print(_("Modifica non salvata: il database delle impostazioni non si e' potuto leggere."))
        return False
    with _LUCCHETTO:
        errore = _scrivi_riprovando(config.DB_FILE, db)
        if errore is not None:
            print(_("Errore nel salvataggio del database: {errore}").format(errore=errore))
            return False
        # Un database nato dai predefiniti non copre la riserva (R108), e
        # nessuno la copre finche' ha dentro le sole impostazioni del motore
        # di questo computer e non si lascia leggere (issue 95).
        if not isinstance(db, DatabasePredefinito) and not _MOTORE["riserva_illeggibile"]:
            with contextlib.suppress(OSError, TypeError, ValueError):
                scrivi_json(copia_di_riserva(), db)
        _ULTIMO_SALVATAGGIO.riuscito = True
        return True


def UpdateDB(modifica):
    """Ricarica il database dal disco, applica la modifica e salva.

    E' il modo corretto di scrivere nel database: ricaricando subito prima
    della scrittura, le modifiche fatte nel frattempo da altre parti del
    programma non vengono sovrascritte.
    La funzione ricevuta modifica il dizionario sul posto; se restituisce un
    dizionario, viene usato quello. Restituisce il database aggiornato.
    """
    with _LUCCHETTO:
        db = LoadDB()
        # LoadDB ha gia' detto che il database non si e' letto.
        non_letto = isinstance(db, DatabaseNonLetto)
        risultato = modifica(db)
        if isinstance(risultato, dict):
            db = risultato
        if non_letto:
            _ULTIMO_SALVATAGGIO.riuscito = False
        else:
            SaveDB(db)
        return db


def SetValue(chiave, valore):
    """Scorciatoia per aggiornare una sola voce del database senza perdere il resto."""

    def modifica(db):
        db[chiave] = valore

    return UpdateDB(modifica)


# ---------------------------------------------------------------------------
# Le impostazioni del motore, in settings/motore.json: dove sta, la memoria, i
# core, il livello e il ritardo della mossa. Valgono per un computer solo, e
# il file resta fuori dal repository. Fino alla 9.15.3 stavano nel database,
# che i computer di Gabriele si scambiano: il 23 dicembre 2026 il percorso
# arrivato da un altro non c'era, e Orologic ha preso uno Stockfish piu'
# vecchio (issue 95).
# ---------------------------------------------------------------------------


def file_del_motore():
    """Accanto al database: si calcola a ogni chiamata, cosi' segue la
    cartella delle impostazioni in uso."""
    return os.path.join(os.path.dirname(config.DB_FILE), "motore.json")


# Finche' motore.json non e' nato: se la copia di riserva c'e' ma non si
# lascia leggere, e quando la scrittura di motore.json e' fallita. Dopo un
# fallimento recente si prova una volta sola, come nelle letture (R136): i
# tentativi dormivano a ogni lettura del database, col lucchetto preso.
_MOTORE = {"riserva_illeggibile": False, "scrittura_fallita": float("-inf")}


def _porta_fuori_il_motore(db):
    """La voce engine_config di un database della 9.15.3 o di prima: se il
    computer non ha ancora il suo motore.json, nasce da li'; poi la voce se
    ne va. Se il file non si lascia scrivere resta, per la prossima volta.

    Prima si guarda la copia di riserva, che non viaggia e tiene le
    impostazioni di questo computer: il database puo' essere arrivato col
    pull con quelle di un altro, o gia' senza. Si prende prima che il primo
    salvataggio la copra; se non si lascia leggere si aspetta."""
    _MOTORE["riserva_illeggibile"] = False
    if not os.path.exists(file_del_motore()):
        try:
            vecchie = (_dalla_riserva() or {}).get("engine_config")
        except OSError:
            _MOTORE["riserva_illeggibile"] = True
            return
        if not (isinstance(vecchie, dict) and vecchie):
            vecchie = db.get("engine_config")
        if isinstance(vecchie, dict) and vecchie:
            core = vecchie.get("num_cores")
            if isinstance(core, int):
                # Anche i core arrivavano da un altro computer.
                vecchie = {**vecchie, "num_cores": min(core, os.cpu_count() or 1)}
            di_recente = time.monotonic() - _MOTORE["scrittura_fallita"] < FALLITA_DI_RECENTE
            if _scrivi_riprovando(file_del_motore(), vecchie, 1 if di_recente else TENTATIVI_DI_SCRITTURA) is not None:
                _MOTORE["scrittura_fallita"] = time.monotonic()
                db["engine_config"] = vecchie
                return
    db.pop("engine_config", None)


def _leggi_il_motore():
    """Le impostazioni del motore dal file; vuote se manca, o se e' guasto e
    si e' messo da parte; None se c'e' ma non si lascia leggere, e allora non
    va coperto. None anche se il file manca e il database, o la sua copia di
    riserva, da cui deve nascere, non si lasciano leggere: un file nato coi
    valori di partenza faceva perdere quelli veri."""
    nel_database = None
    if not os.path.exists(file_del_motore()):
        # Da un database di prima nasce alla prima lettura; se non si e'
        # lasciato scrivere, la voce e' ancora li'.
        db = LoadDB()
        if isinstance(db, DatabaseNonLetto) or _MOTORE["riserva_illeggibile"]:
            return None
        nel_database = db.get("engine_config")
    try:
        dati = leggi_json(file_del_motore())
    except FileNotFoundError:
        return nel_database or {}
    except OSError:
        return None
    except ValueError:
        dati = None
    if isinstance(dati, dict):
        return dati
    copia = metti_da_parte(file_del_motore())
    if copia is None:
        return None
    _di(_("Le impostazioni del motore non sono leggibili. Ne ho messo da parte una copia in {percorso}").format(percorso=copia))
    return {}


def LoadEngine():
    """Le impostazioni del motore di questo computer, vuote se non ce ne
    sono o se non si leggono."""
    with _LUCCHETTO:
        return _leggi_il_motore() or {}


def UpdateEngine(valori, solo_i_mancanti=False):
    """Scrive i valori dati nelle impostazioni del motore; gli altri restano.
    Con solo_i_mancanti, per i valori di partenza, vincono quelli che ci
    sono gia': LoadEngine puo' averne dati di vuoti perche' il file era
    tenuto da un altro programma, che intanto lo ha lasciato.
    Restituisce vero se sono salvate, e lo ricorda per salvataggio_riuscito."""
    _ULTIMO_SALVATAGGIO.riuscito = False
    with _LUCCHETTO:
        attuali = _leggi_il_motore()
        nuovi = {**valori, **(attuali or {})} if solo_i_mancanti else {**(attuali or {}), **valori}
        errore = _("il file non si lascia leggere") if attuali is None else _scrivi_riprovando(file_del_motore(), nuovi)
        if errore is not None:
            print(_("Impostazioni del motore non salvate: {errore}").format(errore=errore))
            return False
        _ULTIMO_SALVATAGGIO.riuscito = True
        return True
