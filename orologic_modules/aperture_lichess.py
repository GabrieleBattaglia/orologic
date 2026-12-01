# Orologic: le aperture di Lichess, la conversione in eco.pgn e il controllo mensile.
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5.5, modalita' auto).

"""Le aperture di Orologic vengono da Lichess, dal progetto
lichess-org/chess-openings (issue 78, Gabriele, 30 novembre 2026): cinque
file TSV, da a.tsv a e.tsv, con le colonne eco, name e pgn, e i nomi nella
forma Famiglia: Variante, Sottovariante, di pubblico dominio (CC0). Prima
c'era l'eco.pgn di pgn-extract, del sito di David Barnes, che non si usa
piu'.

Qui i cinque file diventano eco.pgn, coi tag ECO, Opening, Variation e
SubVariation e un'intestazione che dice da dove vengono, quando sono stati
convertiti e le impronte git dei file. L'eco.pgn del pacchetto lo rigenera
a ogni release strumenti/rigenera_eco.py; quello scaricato lo scrive il
controllo mensile in settings, accanto al programma, e board_utils usa il
piu' recente dei due.

Il controllo: all'avvio, solo nella finestra, perche' il terminale riceve
solo correzioni (Gabriele, 22 novembre 2026), quando sono passati 30 giorni
dall'ultimo controllo riuscito e dalla conversione del file in uso.
L'elenco della cartella su GitHub dice se i file sono cambiati; se si', si
scaricano, si convertono e si controllano, e un riepilogo dei cambiamenti
si apre in una finestra da leggere, a solo scopo informativo. Senza rete si
tace e si riprova all'avvio dopo; coi dati guasti una riga lo dice, resta
il database di prima e si riprova fra 30 giorni.
"""

import contextlib
import dataclasses
import datetime
import hashlib
import io
import os
import re
import threading

import chess

from . import board_utils, config, rete, storage, strato
from .config import _

FILE_DI_LICHESS = ("a.tsv", "b.tsv", "c.tsv", "d.tsv", "e.tsv")
INDIRIZZO_DELL_ELENCO = "https://api.github.com/repos/lichess-org/chess-openings/contents/"
INDIRIZZO_DEI_FILE = "https://raw.githubusercontent.com/lichess-org/chess-openings/master/{nome}"
OGNI_QUANTI_GIORNI = 30
# Nel database delle impostazioni: il momento dell'ultimo controllo
# riuscito, anche quando non ha trovato niente di nuovo.
CHIAVE_DEL_CONTROLLO = "aperture_lichess_controllo"
# Le linee nuove devono essere almeno il 90% di quelle di prima: un calo
# piu' forte sa di file rotto, non di aperture tolte.
QUANTO_POSSONO_CALARE = 0.9
# I secondi di attesa di ogni richiesta, come per il controllo di Stockfish
# all'avvio, un po' di piu' per i file.
ATTESA = 10
COLONNE = ["eco", "name", "pgn"]
# Solo cifre ASCII: \d accettava anche quelle arabo-indiche (R201).
CODICE_ECO = re.compile(r"^[A-E][0-9][0-9]$")
NUMERO_DI_MOSSA = re.compile(r"^\d+\.+")
RISULTATI = frozenset({"*", "1-0", "0-1", "1/2-1/2"})
CONVERTITO = re.compile(r"^Converted: (\S+)$")
# Il numero delle linee, per accorgersi alla lettura di un file guasto o
# troncato (R185).
LINEE = re.compile(r"^Lines: (\d+)$")
IMPRONTA = re.compile(r"^([a-e]\.tsv): ([0-9a-f]{40})$")
# Le righe dell'intestazione si leggono fino alla graffa che la chiude, e
# comunque non oltre queste.
RIGHE_DELL_INTESTAZIONE = 40


class DatiGuasti(Exception):
    """I file di Lichess non passano i controlli; il testo dice perche'."""


def dividi_il_nome(nome):
    """Il nome di Lichess nelle tre parti dei tag: Sicilian Defense: Najdorf
    Variation, English Attack da' Sicilian Defense, Najdorf Variation e
    English Attack. Dalla terza parte in poi tutto va nella sottovariante,
    con le sue virgole; un nome senza i due punti, come King's Indian
    Attack, with Bf5, si divide alla prima virgola."""
    testo = " ".join(nome.split())
    if ":" in testo:
        apertura, resto = (parte.strip() for parte in testo.split(":", 1))
        resto = re.sub(r"\s*:\s*", ", ", resto)
    elif "," in testo:
        apertura, resto = (parte.strip() for parte in testo.split(",", 1))
    else:
        return testo, "", ""
    variante, _virgola, sottovariante = resto.partition(",")
    return apertura, variante.strip(), sottovariante.strip()


def _gioca(mosse):
    """Le mosse SAN di una linea, come le scrive python-chess, e la
    posizione finale in EPD; ValueError per una mossa che non si gioca."""
    board = chess.Board()
    giocate = []
    for parola in mosse.split():
        parola = NUMERO_DI_MOSSA.sub("", parola)
        if not parola or parola in RISULTATI:
            continue
        mossa = board.parse_san(parola)
        giocate.append(board.san(mossa))
        board.push(mossa)
    return giocate, board.epd()


def converti(testi):
    """Le voci delle aperture dai cinque file, {nome del file: testo}, con
    le stesse chiavi di board_utils.leggi_eco. Solleva DatiGuasti per un
    file che manca, che non ha le colonne giuste o che non ha linee, e per
    una linea col codice ECO sbagliato, senza nome o con una mossa che non
    si gioca."""
    voci = []
    for nome_del_file in FILE_DI_LICHESS:
        testo = testi.get(nome_del_file)
        if testo is None:
            raise DatiGuasti(_("manca {file}").format(file=nome_del_file))
        righe = testo.splitlines()
        if not righe or [colonna.strip() for colonna in righe[0].split("\t")] != COLONNE:
            raise DatiGuasti(_("{file} non ha le colonne eco, name e pgn").format(file=nome_del_file))
        prima = len(voci)
        for numero, riga in enumerate(righe[1:], start=2):
            if not riga.strip():
                continue
            campi = [campo.strip() for campo in riga.split("\t")]
            dove = _("{file}, riga {riga}").format(file=nome_del_file, riga=numero)
            if len(campi) != len(COLONNE):
                raise DatiGuasti(_("{dove}: le colonne non sono tre").format(dove=dove))
            eco, nome, mosse = campi
            if not CODICE_ECO.match(eco):
                raise DatiGuasti(_("{dove}: il codice ECO {codice} non e' valido").format(dove=dove, codice=eco))
            if not nome:
                raise DatiGuasti(_("{dove}: manca il nome dell'apertura").format(dove=dove))
            # Le graffe nel PGN aprono un commento: in un nome facevano
            # sparire le linee alla rilettura (R201).
            if "{" in nome or "}" in nome:
                raise DatiGuasti(_("{dove}: il nome dell'apertura ha una parentesi graffa").format(dove=dove))
            try:
                giocate, posizione = _gioca(mosse)
            except ValueError:
                raise DatiGuasti(_("{dove}: le mosse non si giocano").format(dove=dove)) from None
            if not giocate:
                raise DatiGuasti(_("{dove}: mancano le mosse").format(dove=dove))
            apertura, variante, sottovariante = dividi_il_nome(nome)
            if not apertura:
                raise DatiGuasti(_("{dove}: manca il nome dell'apertura").format(dove=dove))
            voci.append({
                "eco": eco, "opening": apertura, "variation": variante, "subvariation": sottovariante,
                "moves": giocate, "fen": posizione, "ply": len(giocate),
            })
        if len(voci) == prima:
            raise DatiGuasti(_("{file} non ha linee").format(file=nome_del_file))
    return voci


def per_posizione(voci):
    """Le voci come le da' board_utils.leggi_eco: {posizione: [voci]}."""
    tabella = {}
    for voce in voci:
        tabella.setdefault(voce["fen"], []).append(voce)
    return tabella


def impronta_git(dati):
    """L'impronta che git, e quindi GitHub, da' al contenuto di un file."""
    return hashlib.sha1(b"blob %d\0" % len(dati) + dati, usedforsecurity=False).hexdigest()


def _tag(valore):
    return valore.replace("\\", "\\\\").replace('"', '\\"')


def _numerate(mosse):
    """1. e4 c5 2. Nf3: le mosse coi numeri, dalla posizione iniziale."""
    return " ".join(f"{indice // 2 + 1}. {san}" if indice % 2 == 0 else san for indice, san in enumerate(mosse))


def testo_di_eco_pgn(voci, impronte, quando):
    """eco.pgn dalle voci: in testa un commento, in inglese come il file,
    con la fonte, la licenza, il momento della conversione e le impronte
    dei cinque file; poi una partita per linea, coi tag che la voce ha."""
    righe = [
        "{",
        "Chess opening names from lichess-org/chess-openings, CC0 1.0 Universal:",
        "https://github.com/lichess-org/chess-openings",
        "Converted by Orologic with the tags ECO, Opening, Variation and SubVariation.",
        f"Converted: {quando.isoformat(timespec='seconds')}",
        f"Lines: {len(voci)}",
        *(f"{nome}: {impronte[nome]}" for nome in FILE_DI_LICHESS),
        "}",
    ]
    for voce in voci:
        righe.append("")
        righe.append(f'[ECO "{_tag(voce["eco"])}"]')
        for tag, chiave in (("Opening", "opening"), ("Variation", "variation"), ("SubVariation", "subvariation")):
            if voce.get(chiave):
                righe.append(f'[{tag} "{_tag(voce[chiave])}"]')
        righe.append("")
        righe.append(f"{_numerate(voce['moves'])} *")
    return "\n".join(righe) + "\n"


def _leggi_l_intestazione(percorso):
    """Le impronte, il momento della conversione e il numero delle linee
    dall'intestazione di un eco.pgn; ({}, None, None) per un file che non
    ce l'ha, come quello di pgn-extract, o che non si legge."""
    impronte, quando, linee = {}, None, None
    try:
        with open(percorso, encoding="utf-8") as file:
            if file.readline().strip() != "{":
                return {}, None, None
            for _numero, riga in zip(range(RIGHE_DELL_INTESTAZIONE), file, strict=False):
                riga = riga.strip()
                if riga.startswith("}"):
                    break
                trovata = IMPRONTA.match(riga)
                if trovata:
                    impronte[trovata.group(1)] = trovata.group(2)
                trovato = CONVERTITO.match(riga)
                if trovato:
                    quando = _data(trovato.group(1))
                contate = LINEE.match(riga)
                if contate:
                    linee = int(contate.group(1))
    except (OSError, UnicodeDecodeError):
        return {}, None, None
    return impronte, quando, linee


def intestazione(percorso):
    """Le impronte dei file di Lichess e il momento della conversione,
    dall'intestazione di un eco.pgn: ({}, None) per un file che non ce
    l'ha, come quello di pgn-extract, o che non si legge."""
    impronte, quando, _linee = _leggi_l_intestazione(percorso)
    return impronte, quando


def linee_dichiarate(percorso):
    """Il numero delle linee scritto nell'intestazione, o None per i file
    convertiti prima della 9.9.7, che non lo hanno (R185)."""
    return _leggi_l_intestazione(percorso)[2]


def _data(testo):
    """La data di testo, nell'ora locale e senza fuso, o None se non c'e' o
    non si legge. Una data col fuso, +01:00 o Z, scritta a mano, faceva
    sollevare TypeError a ogni confronto, fino a far cadere tutte le
    funzioni delle aperture (R204)."""
    try:
        data = datetime.datetime.fromisoformat(testo) if testo else None
    except (TypeError, ValueError):
        return None
    if data is not None and data.tzinfo is not None:
        data = data.astimezone().replace(tzinfo=None)
    return data


@dataclasses.dataclass
class Cambiamenti:
    """Cosa cambia da un eco.pgn all'altro: le linee prima e dopo, le
    posizioni nuove e tolte, e per le posizioni rimaste i nomi e i codici
    ECO cambiati, come coppie di voci (vecchia, nuova)."""

    prima: int
    dopo: int
    nuove: list
    tolte: list
    rinominate: list
    codici: list

    def __bool__(self):
        return bool(self.nuove or self.tolte or self.rinominate or self.codici)


def _una_per_posizione(tabella):
    return {posizione: max(voci, key=lambda voce: voce.get("ply", 0)) for posizione, voci in tabella.items() if voci}


def confronta(vecchio, nuovo):
    """I Cambiamenti fra due tabelle di voci, {posizione: [voci]}. Una
    posizione con piu' voci conta con la piu' lunga, come in
    DetectOpeningByFEN."""
    prima, dopo = _una_per_posizione(vecchio), _una_per_posizione(nuovo)
    comuni = [posizione for posizione in dopo if posizione in prima]
    return Cambiamenti(
        prima=sum(len(voci) for voci in vecchio.values()),
        dopo=sum(len(voci) for voci in nuovo.values()),
        nuove=sorted((dopo[p] for p in dopo if p not in prima), key=board_utils.nome_dell_apertura),
        tolte=sorted((prima[p] for p in prima if p not in dopo), key=board_utils.nome_dell_apertura),
        rinominate=sorted(
            ((prima[p], dopo[p]) for p in comuni if board_utils.nome_senza_codice(prima[p]) != board_utils.nome_senza_codice(dopo[p])),
            key=lambda coppia: board_utils.nome_dell_apertura(coppia[1]),
        ),
        codici=sorted(
            ((prima[p], dopo[p]) for p in comuni if prima[p].get("eco") != dopo[p].get("eco")),
            key=lambda coppia: board_utils.nome_dell_apertura(coppia[1]),
        ),
    )


def righe_del_riepilogo(cambi, quando):
    """Il riepilogo per la finestra: prima i conteggi, poi i nomi."""
    righe = [
        _("Aggiornamento delle aperture da Lichess, {data}.").format(data=config.format_date_italian(quando, include_time=False)),
        _("Linee: {dopo}, erano {prima}.").format(dopo=cambi.dopo, prima=cambi.prima),
        _("Posizioni nuove: {nuove}. Tolte: {tolte}.").format(nuove=len(cambi.nuove), tolte=len(cambi.tolte)),
        _("Nomi cambiati: {nomi}. Codici ECO cambiati: {codici}.").format(nomi=len(cambi.rinominate), codici=len(cambi.codici)),
    ]
    if cambi.nuove:
        righe.append(_("Posizioni nuove:"))
        righe.extend(board_utils.nome_dell_apertura(voce) for voce in cambi.nuove)
    if cambi.tolte:
        righe.append(_("Posizioni tolte:"))
        righe.extend(board_utils.nome_dell_apertura(voce) for voce in cambi.tolte)
    if cambi.rinominate:
        righe.append(_("Nomi cambiati:"))
        righe.extend(
            _("{prima} diventa {dopo}").format(prima=board_utils.nome_dell_apertura(vecchia), dopo=board_utils.nome_dell_apertura(nuova))
            for vecchia, nuova in cambi.rinominate
        )
    if cambi.codici:
        righe.append(_("Codici ECO cambiati:"))
        righe.extend(
            _("{nome}: da {prima} a {dopo}").format(nome=board_utils.nome_senza_codice(nuova), prima=vecchia.get("eco"), dopo=nuova.get("eco"))
            for vecchia, nuova in cambi.codici
        )
    return righe


def elenco_di_lichess():
    """{file: impronta} dei cinque file su GitHub; None senza rete o con
    una risposta che non e' un elenco. Solleva DatiGuasti se nell'elenco
    manca uno dei cinque."""
    dati, errore = rete.leggi_json(INDIRIZZO_DELL_ELENCO, timeout=ATTESA)
    if errore or not isinstance(dati, list):
        return None
    impronte = {elemento.get("name"): elemento.get("sha") for elemento in dati if isinstance(elemento, dict)}
    for nome in FILE_DI_LICHESS:
        if not impronte.get(nome):
            raise DatiGuasti(_("su Lichess manca {file}").format(file=nome))
    return {nome: impronte[nome] for nome in FILE_DI_LICHESS}


def scarica_da_lichess():
    """I cinque file, ({file: testo}, {file: impronta}); None se la rete
    non li da' tutti e interi. Solleva DatiGuasti per un file che non e' in
    UTF-8."""
    from GBUtils import scarica

    testi, impronte = {}, {}
    for nome in FILE_DI_LICHESS:
        esito = scarica(INDIRIZZO_DEI_FILE.format(nome=nome), None, timeout=ATTESA, intestazioni={"User-Agent": rete.INTESTAZIONE_AGENTE})
        if not esito:
            return None
        try:
            testi[nome] = esito.dati.decode("utf-8")
        except UnicodeDecodeError:
            raise DatiGuasti(_("{file} non e' in UTF-8").format(file=nome)) from None
        impronte[nome] = impronta_git(esito.dati)
    return testi, impronte


def e_ora_di_controllare(adesso):
    """Vero quando sono passati 30 giorni dall'ultimo controllo riuscito e
    dalla conversione del file in uso: un pacchetto nuovo porta aperture
    fresche, e il primo controllo arriva un mese dopo."""
    ultimo = _data(storage.LoadDB().get(CHIAVE_DEL_CONTROLLO))
    _impronte, convertito = intestazione(board_utils.percorso_eco())
    # Una data oltre domani viene da un orologio sbagliato, e bloccava il
    # controllo fino a quel giorno: non conta. Il controllo che segue scrive
    # le date giuste (R204).
    domani = adesso + datetime.timedelta(days=1)
    riferimenti = [data for data in (ultimo, convertito) if data is not None and data <= domani]
    return not riferimenti or adesso - max(riferimenti) >= datetime.timedelta(days=OGNI_QUANTI_GIORNI)


def _segna(adesso):
    storage.SetValue(CHIAVE_DEL_CONTROLLO, adesso.isoformat(timespec="seconds"))


def _riga_dei_dati_guasti(motivo):
    return _("Le aperture di Lichess non si sono aggiornate: {motivo}. Resta in uso il database di prima.").format(motivo=motivo)


def controlla(adesso=None):
    """Il controllo delle aperture di Lichess, se e' ora: le righe del
    riepilogo quando le aperture sono cambiate, altrimenti None. Le
    aperture nuove vanno nell'eco.pgn scaricato, in settings."""
    from . import archivio_pgn

    adesso = (adesso or datetime.datetime.now()).replace(microsecond=0)
    if not e_ora_di_controllare(adesso):
        return None
    attivo = board_utils.percorso_eco()
    impronte_attive, _convertito = intestazione(attivo)
    try:
        impronte_remote = elenco_di_lichess()
        if impronte_remote is None:
            return None
        if impronte_remote == impronte_attive:
            _segna(adesso)
            return None
        scaricati = scarica_da_lichess()
        if scaricati is None:
            return None
        testi, impronte = scaricati
        # Un file arrivato troncato senza la lunghezza dichiarata passava:
        # le impronte devono essere quelle dell'elenco. Se non lo sono si
        # riprova all'avvio dopo, perche' la copia di GitHub dei file puo'
        # essere un attimo indietro rispetto all'elenco (R203).
        if impronte != impronte_remote:
            return None
        voci = converti(testi)
        # Un file in uso che non si legge conta come vuoto, e il nuovo lo
        # sostituisce: prima il suo errore fermava tutto, a ogni avvio
        # (R185).
        try:
            vecchio = board_utils.leggi_eco(attivo) if os.path.isfile(attivo) else {}
        except (OSError, UnicodeDecodeError):
            vecchio = {}
        linee_di_prima = sum(len(voci_della_posizione) for voci_della_posizione in vecchio.values())
        if len(voci) < linee_di_prima * QUANTO_POSSONO_CALARE:
            raise DatiGuasti(_("le linee scenderebbero da {prima} a {dopo}").format(prima=linee_di_prima, dopo=len(voci)))
    except DatiGuasti as guasto:
        print(_riga_dei_dati_guasti(guasto))
        _segna(adesso)
        return None
    destinazione = board_utils.percorso_scaricato()
    try:
        os.makedirs(os.path.dirname(destinazione), exist_ok=True)
        archivio_pgn.scrivi_il_file(destinazione, testo_di_eco_pgn(voci, impronte, adesso))
    except OSError as errore:
        print(_("Le aperture di Lichess non si sono salvate: {motivo}").format(motivo=errore))
        return None
    # Il file scritto si rilegge: le linee devono essere quelle convertite,
    # o il file se ne va e resta il database di prima (R201).
    try:
        rilette = sum(len(voci_della_posizione) for voci_della_posizione in board_utils.leggi_eco(destinazione).values())
    except (OSError, UnicodeDecodeError):
        rilette = -1
    if rilette != len(voci):
        with contextlib.suppress(OSError):
            os.remove(destinazione)
        print(_riga_dei_dati_guasti(_("il file scritto ha {rilette} linee invece di {linee}").format(rilette=rilette, linee=len(voci))))
        _segna(adesso)
        return None
    _segna(adesso)
    cambi = confronta(vecchio, per_posizione(voci))
    return righe_del_riepilogo(cambi, adesso) if cambi else None


# I secondi che l'avvio aspetta il controllo: oltre, il menu arriva e il
# riepilogo si apre al ritorno al menu principale (R184).
ATTESA_ALL_AVVIO = 3
# L'esito del controllo fatto nel filo: (righe del riepilogo o None, righe
# da dire), finche' il nucleo non lo prende.
_ESITO = {}
_LUCCHETTO = threading.Lock()


def _controlla_nel_filo():
    """Il controllo, in un filo suo: quello che stampa resta da parte, per
    il nucleo, che lo dice quando e' il suo momento."""
    raccolte = io.StringIO()
    righe = None
    try:
        with strato.raccogli(raccolte):
            righe = controlla()
    # Il controllo e' una cortesia dell'avvio: un suo difetto non deve
    # fermare Orologic, ma va detto.
    except Exception as errore:  # noqa: BLE001
        print(_riga_dei_dati_guasti(errore), file=raccolte)
    with _LUCCHETTO:
        _ESITO["esito"] = (righe, [riga for riga in raccolte.getvalue().splitlines() if riga.strip()])


def controlla_ogni_trenta_giorni(attesa=None):
    """All'avvio, solo nella finestra: il controllo, e se le aperture sono
    cambiate il riepilogo in una finestra da leggere, con Chiudi ed Esc.
    Il controllo gira in un filo suo, e l'avvio lo aspetta al piu'
    ATTESA_ALL_AVVIO secondi: prima girava nel nucleo, e con una rete lenta
    l'avvio restava fermo e muto per piu' di un minuto, e a ogni avvio se
    l'elenco di GitHub non arrivava (R184). Se non finisce in tempo, quello
    che ha da dire arriva al ritorno al menu principale."""
    if not strato.con_la_plancia():
        return
    filo = threading.Thread(target=_controlla_nel_filo, name="aperture di Lichess", daemon=True)
    filo.start()
    filo.join(ATTESA_ALL_AVVIO if attesa is None else attesa)
    mostra_l_esito()


def mostra_l_esito():
    """Nel nucleo: le righe del controllo e il riepilogo, se il controllo
    e' finito e non sono ancora stati detti; altrimenti niente."""
    with _LUCCHETTO:
        esito = _ESITO.pop("esito", None)
    if esito is None:
        return
    righe, dette = esito
    for riga in dette:
        print(riga)
    if righe:
        strato.leggi_in_una_finestra(_("Aperture aggiornate"), righe)
