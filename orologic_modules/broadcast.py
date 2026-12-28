# Orologic: il Broadcast di Lichess in locale.
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5.5, modalita' auto).

"""Broadcast in locale, issue 84, parte B (Gabriele, 3 dicembre 2026): le
dirette ufficiali di Lichess, tornei veri a tavolino da gennaio 2020, dal
database pubblico, https://database.lichess.org/broadcast/, licenza CC
BY-SA 4.0. Voce del menu Lichess, solo nella finestra.

Il catalogo locale sta nella cartella broadcast dei dati di Orologic: i
file mensili, tenuti compressi come arrivano, e stato.json col mese,
l'impronta SHA256, i byte e i conteggi fatti allo scaricamento. I file non
sono cumulativi: list.txt dice i mesi, sha256sums.txt le impronte, e si
scaricano solo i mesi che mancano o che sono cambiati. Ogni mese va in un
file provvisorio, e prende il suo nome solo con l'impronta giusta. Qui il
token non va mai: database.lichess.org e' anonimo.

L'estrazione legge i mesi del periodo in flusso, senza python-chess, e
tiene le partite standard coi due giocatori almeno alla soglia Elo, delle
cadenze scelte: classiche, rapide e lampo, con la regola FIDE, e quelle che
la cadenza non la dichiarano (issue 97). Toglie i commenti, se si vuole. Il
file va nella cartella pgn, uno per ricetta, e si apre nella ricerca PGN.

Qui c'e' tutto quello che non e' finestra; la finestra e'
finestra_broadcast.py.
"""

import codecs
import dataclasses
import hashlib
import json
import os
import re

from compression import zstd
from GBUtils import scarica

from . import rete, storage, strato
from .config import _, e_un_numero, percorso_salvataggio

BASE = "https://database.lichess.org/broadcast/"
ELENCO = BASE + "list.txt"
IMPRONTE = BASE + "sha256sums.txt"
NOME_DEL_MESE = re.compile(r"lichess_db_broadcast_(\d{4}-\d{2})\.pgn\.zst$")
FILE_DELLO_STATO = "stato.json"
PRIMO_ANNO = 2020
SOGLIA_PREIMPOSTATA = 2300
SOGLIE = tuple(range(2000, 2800, 100))
# Le soglie dei contatori, come la tabella della issue 84.
SOGLIE_DEI_CONTATORI = (2200, 2300, 2400, 2500, 2600)
# Le cadenze della ricetta, nell'ordine della finestra (issue 97). L'ultima
# e' delle partite che non la dichiarano, o la scrivono in un modo che non si
# legge: alla misura del 3 dicembre 2026 erano piu' della meta'.
SENZA_CADENZA = "senza"
CADENZE = ("classica", "rapida", "lampo", SENZA_CADENZA)
CADENZE_PREIMPOSTATE = ("classica", "rapida", SENZA_CADENZA)
# La forma dei conteggi di un mese in stato.json: la 2 ha partite e byte per
# ogni cadenza. I mesi contati prima, senza il campo forma, avevano a parte
# solo le lampo, e si ricontano dai file che ci sono. Se dopo una release
# cambia il modo di leggere le cadenze il numero sale: i mesi si ricontano, e
# i file gia' estratti si rifanno, perche' sta anche nella loro firma.
FORMA_DEI_CONTEGGI = 2
BLOCCO = 1 << 20
SEPARATORE = "\n\n[Event "
_INTESTAZIONE = re.compile(r'^\[(\w+) "(.*)"\]\s*$', re.MULTILINE)
_COMMENTO = re.compile(r"\s*\{[^}]*\}")
# Dopo un commento tolto il Nero resta col suo numero: 1. d4 1... Nf6.
_NUMERO_RIPETUTO = re.compile(r"\b(\d+)\. (\S+) \1\.\.\. ")
# Il tag TimeControl lo scrive a mano chi organizza la diretta: queste forme
# vengono dai file veri (issue 97). Gli apostrofi tipografici, le virgolette
# col \ del PGN e i due apostrofi dei secondi si riportano a ' e ".
_APOSTROFI = str.maketrans({"\u2032": "'", "\u2019": "'", "\u2018": "'", "\u00b4": "'", "`": "'",
                            "\u2033": '"', "\u201d": '"', "\u201c": '"'})
# Le unita', in piu' lingue e coi loro errori: minutes, minutos, minut, mns,
# minuites; seconds, sek, seg.
_IN_MINUTI = r"(?:m(?:i?n[a-z]*)?(?![a-z])|')"
_IN_SECONDI = r"(?:s(?:e[ckg][a-z]*)?(?![a-z])|\")"
_IN_ORE = r"(?:h(?:rs?|ours?|oras?|eures?)?|ora|ore|std|stunden?|uur|uren|tim(?:er?|mar)|godz[a-z]*|hodin[a-z]*|sat[ai]?)(?![a-z])"
_MINUTI = re.compile(r"(\d+(?:[.,]\d+)?)\s*" + _IN_MINUTI, re.IGNORECASE)
_SECONDI = re.compile(r"(\d+(?:[.,]\d+)?)\s*" + _IN_SECONDI, re.IGNORECASE)
# L'incremento senza unita': 10 min + 5, G/60, inc/5, SD/30;d30, dove il
# ritardo americano, d30 o delay 30, vale come un incremento. In 90 min +
# 30 min e in 30/3600+30/3600 quel 30 e' di un'altra fase; ma in 15' + 10',
# dove il tag finisce li', e' l'incremento.
_SENZA_UNITA = re.compile(
    r"(?:\+|\binc[a-z]*\.?\s*/?|\bd(?:elay)?\s*/?)\s*(\d+(?:[.,]\d+)?)(?![\d.,/]*\d)(?!\s*(?:(?!'\s*$)" + _IN_MINUTI + "|" + _IN_ORE + "))", re.IGNORECASE)
# Il tempo base come numero solo, da intendere in minuti o in secondi.
# Dopo ci possono stare l'incremento o la fase seguente: 90+30, 40/90, SD/30,
# G/25 d5, 100 f.b. 50 mins; ma non 5 days, ne' la virgola di 1,5 h.
_NUMERICO = re.compile(
    r"^(\d+(?:\.\d+)?)\s*(?=$|[+;]|,(?!\d+(?![\d/]))|for\b|f\.?b\b|inc|sd\b|d(?:elay)?\s*/?\s*\d)", re.IGNORECASE)
# Il nome della fase, Blitz: 3+2 o Rapid 15+10.
_NOME = re.compile(r"^[^\d:/]*(?::\s*|\s(?=\d+\s*\+))")
# 40 in 90 e 40 moves in 90 sono 40/90.
_MOSSE_IN = re.compile(r"^(\d+)\s+(?:moves?\s+)?in\s+(?=\d)", re.IGNORECASE)
# In 40m/90 la m sono le mosse, in 90m/40 i minuti: il tempo e' il maggiore.
_MOSSE_CON_LA_M = re.compile(r"^(\d+)\s*m/\s*(\d+)", re.IGNORECASE)
# Minuti e zero secondi, 10:00+5; 1:00 e 2:00 sono ore.
_ZERO_SECONDI = re.compile(r"^(?!0?[12]:)(\d{1,3}):00(?=\s*(?:\+|$))")
# L'incremento come un orologio, 10:00 + 0:05.
_INCREMENTO_A_OROLOGIO = re.compile(r"\+\s*0?0:(?=[0-5]\d(?![\d:]))")
# Le ore scritte come un orologio, 1:30:00+30 o 1:30+30, anche dopo le mosse
# della fase, 40/1:30:00. Con due soli numeri si leggono ore e minuti se il
# primo e' 1 o 2: 90:30 sono due fasi, e 3:00 sono tre minuti. L'incremento
# e' in secondi, 30, o anche lui un orologio, 0:30; i due punti dopo di lui
# aprono la fase seguente.
_OROLOGIO = re.compile(
    r"^(?:[^/:]*/\s*)?0?(?:(\d):([0-5]\d):([0-5]\d)(?!\d)|([12]):([0-5]\d)(?![\d:]))"
    r"(?:\s*\+\s*((?:0?0:)?0?\d:[0-5]\d(?![\d:])|\d{1,4}(?!\d)))?")
# In 40/2h la barra viene dopo le mosse; 1/2 hour e 3/4 h sono frazioni, e
# non si leggono.
_ORE = re.compile(r"(?<![\d.])(?<!\d,)(?<!\b[13]/)(\d+(?:[.,]\d+)?)\s*" + _IN_ORE, re.IGNORECASE)
# I minuti che completano le ore: 1 hour 30 minutes, 1 ora e 30 minuti, 1h30.
# In 2 hours for 40 moves, then 15 minutes i minuti sono di un'altra fase.
_MINUTI_DELLE_ORE = re.compile(r"\s*(?:(?:,|and\b|e\b)\s*)?(\d{1,2})\s*" + _IN_MINUTI + r"|(\d{1,2})(?!\d)", re.IGNORECASE)


def cartella():
    """Il catalogo locale; le prove la sostituiscono."""
    return percorso_salvataggio("broadcast")


def cartella_dei_pgn():
    """Dove va il file estratto; le prove la sostituiscono."""
    return percorso_salvataggio("pgn")


# Le cadenze.


def _numero(trovato):
    return float(trovato.group(1).replace(",", ".")) if trovato else 0.0


def _incremento(dopo):
    """I secondi di incremento, da quello che segue il tempo base: prima con
    la loro unita', poi senza."""
    return _numero(_SECONDI.search(dopo) or _SENZA_UNITA.search(dopo))


def _in_ordine(tempo):
    """Il tag nella forma piu' semplice fra quelle che dicono lo stesso."""
    testo = tempo.translate(_APOSTROFI).replace('\\"', '"').replace("''", '"').strip()
    testo = _MOSSE_IN.sub(r"\1/", _NOME.sub("", testo))
    mosse = _MOSSE_CON_LA_M.match(testo)
    if mosse and float(mosse.group(2)) > float(mosse.group(1)):
        testo = mosse.group(1) + testo[testo.index("/"):]
    return _INCREMENTO_A_OROLOGIO.sub("+", _ZERO_SECONDI.sub(r"\1", testo))


def minuti_della_cadenza(tempo):
    """I minuti della regola FIDE, tempo base piu' 60 volte l'incremento,
    dal tag TimeControl; None se non si legge. Il tag si scrive in molti
    modi: 5400+30 in secondi, 90+30 in minuti, a fasi come
    40/5400+30:1800+30, di cui conta la prima, come un orologio, 1:30:00+30,
    e a parole, come 3 mins +2 secs increment, 90'+30'' o 1 hour 30 minutes.
    Un numero sotto 150 si legge come minuti."""
    testo = _in_ordine(tempo or "")
    if not testo or testo in ("-", "?"):
        return None
    orologio = _OROLOGIO.match(testo)
    if orologio:
        ore, minuti, secondi, solo_ore, solo_minuti, incremento = orologio.groups()
        base = int(ore or solo_ore) * 60 + int(minuti or solo_minuti) + int(secondi or 0) / 60
        aggiunti = 0
        for parte in (incremento or "0").split(":"):
            aggiunti = aggiunti * 60 + int(parte)
        return base + aggiunti
    prima = testo.split(":")[0].strip()
    # Prima della barra ci sono le mosse, 40/90, o il nome della fase, G/90;
    # ma in 90 min/40 e in 90+30/move c'e' gia' il tempo.
    capo, _barra, coda = prima.partition("/")
    capo = capo.strip()
    if coda and not ("+" in capo or _MINUTI.search(capo) or _ORE.search(capo)):
        prima = coda.strip()
    else:
        capo = ""
    numerico = _NUMERICO.match(prima)
    if numerico:
        base = _numero(numerico)
        # 40/2, SD/1: dopo le mosse un numero cosi' piccolo sono ore.
        if base <= 2.5 and len(capo) > 1 and e_un_numero(capo):
            base *= 60
        return (base if base < 150 else base / 60) + _incremento(prima[numerico.end():])
    ore = _ORE.search(testo)
    minuti = _MINUTI.search(testo)
    completano = _MINUTI_DELLE_ORE.match(testo, ore.end()) if ore else None
    base = _numero(ore) * 60
    # Zero ore staccate dai minuti, 0h:25m: contano i minuti soltanto.
    if ore and (base or completano) and (not minuti or ore.start() < minuti.start()):
        dopo = testo[ore.end():]
        if completano:
            base += int(completano.group(1) or completano.group(2))
            dopo = testo[completano.end():]
    elif minuti:
        base = _numero(minuti)
        dopo = testo[minuti.end():]
    else:
        return None
    return base + _incremento(dopo)


def cadenza(tempo):
    """lampo fino a 10 minuti, rapida sotto i 60, classica da 60; None se il
    tag manca o non si legge."""
    minuti = minuti_della_cadenza(tempo)
    if minuti is None or minuti <= 0:
        return None
    if minuti <= 10:
        return "lampo"
    if minuti < 60:
        return "rapida"
    return "classica"


def cadenza_della_partita(campi):
    """Una delle CADENZE, dalle intestazioni."""
    return cadenza(campi.get("TimeControl")) or SENZA_CADENZA


def nome_della_cadenza(scelta):
    """L'etichetta della casella."""
    return {
        "classica": _("Classiche"),
        "rapida": _("Rapide"),
        "lampo": _("Lampo"),
        SENZA_CADENZA: _("Senza cadenza dichiarata"),
    }[scelta]


def cadenze_nel_nome(scelte):
    """Le cadenze scelte, almeno una, come si dicono nel nome del file."""
    nomi = {
        "classica": _("classiche"),
        "rapida": _("rapide"),
        "lampo": _("lampo"),
        SENZA_CADENZA: _("senza cadenza"),
    }
    dette = [nomi[scelta] for scelta in scelte]
    if len(dette) == 1:
        return dette[0]
    return _("{a} e {b}").format(a=", ".join(dette[:-1]), b=dette[-1])


# Le partite in flusso.


def testi_del_mese(percorso, fermato=None):
    """Il testo di un mese compresso, a pezzi. I file sono fatti di piu'
    frame in fila: a ogni fine di frame serve un decompressore nuovo, coi
    byte rimasti."""
    lettore = codecs.getincrementaldecoder("utf-8")(errors="replace")
    decompressore = zstd.ZstdDecompressor()
    with open(percorso, "rb") as file:
        while True:
            if fermato is not None and fermato():
                return
            compressi = file.read(BLOCCO)
            if not compressi:
                break
            while compressi:
                pezzo = decompressore.decompress(compressi)
                if pezzo:
                    yield lettore.decode(pezzo)
                if decompressore.eof:
                    compressi = decompressore.unused_data
                    decompressore = zstd.ZstdDecompressor()
                else:
                    compressi = b""
    resto = lettore.decode(b"", final=True)
    if resto:
        yield resto


def partite_del_mese(percorso, fermato=None):
    """Le partite di un mese, una alla volta, come testo; dopo una fermata
    solo quelle lette per intero."""
    # sospeso e' sempre l'inizio di una partita, col suo [Event.
    sospeso = ""
    for pezzo in testi_del_mese(percorso, fermato):
        parti = (sospeso + pezzo).split(SEPARATORE)
        if len(parti) == 1:
            sospeso = parti[0]
            continue
        if parti[0].strip():
            yield parti[0].strip()
        for parte in parti[1:-1]:
            yield "[Event " + parte.strip()
        sospeso = "[Event " + parti[-1]
    # Fermati a meta' del file, sospeso e' un pezzo di partita.
    if sospeso.strip() and not (fermato is not None and fermato()):
        yield sospeso.strip()


def intestazioni(partita):
    fine = partita.find("\n\n")
    return dict(_INTESTAZIONE.findall(partita if fine < 0 else partita[:fine]))


def elo(valore):
    try:
        numero = int(valore)
    except (TypeError, ValueError):
        return None
    return numero if numero > 0 else None


def senza_commenti(partita):
    """La partita senza i commenti delle mosse: valutazioni e orologi."""
    fine = partita.find("\n\n")
    if fine < 0:
        return partita
    mosse = _COMMENTO.sub("", partita[fine + 2:])
    mosse = _NUMERO_RIPETUTO.sub(r"\1. \2 ", mosse)
    return partita[:fine + 2] + mosse.strip() + "\n"


def standard(campi):
    return campi.get("Variant", "Standard").lower() in ("standard", "")


# I conteggi.


def conta(percorso, fermato=None):
    """I conteggi di un mese, per la stima e i contatori: le partite, e per
    le standard coi due Elo, per centinaia dell'Elo minore e per cadenza,
    partite, byte coi commenti e byte senza."""
    totale = 0
    fasce = {}
    for partita in partite_del_mese(percorso, fermato):
        totale += 1
        campi = intestazioni(partita)
        bianco, nero = elo(campi.get("WhiteElo")), elo(campi.get("BlackElo"))
        if bianco is None or nero is None or not standard(campi):
            continue
        fascia = fasce.setdefault(str(min(bianco, nero) // 100 * 100), {})
        conto = fascia.setdefault(cadenza_della_partita(campi), [0, 0, 0])
        conto[0] += 1
        conto[1] += len(partita.encode("utf-8")) + 1
        conto[2] += len(senza_commenti(partita).encode("utf-8")) + 1
    return {"forma": FORMA_DEI_CONTEGGI, "partite": totale, "fasce": fasce}


def contato(voce):
    """Vero se il mese ha i conteggi nella forma di adesso."""
    return voce.get("forma") == FORMA_DEI_CONTEGGI


def partite_della_fascia(conti):
    """Le partite di una fascia, tutte le cadenze insieme. In un mese ancora
    da ricontare la fascia e' una lista, che comincia da queste."""
    if isinstance(conti, dict):
        return sum(conto[0] for conto in conti.values())
    return conti[0]


# Il catalogo.


class CatalogoNonLetto(OSError):
    """stato.json c'e', ma Windows non lo lascia leggere. Il testo e' gia' la
    frase per chi ascolta."""


def carica_lo_stato(dove=None):
    """Lo stato del catalogo, vuoto se manca o e' guasto. Se c'e' ma lo tiene
    un altro programma si riprova per un secondo, e poi CatalogoNonLetto:
    prima passava per vuoto, e il salvataggio dopo lo cancellava, coi mesi
    tutti da riscaricare (issue 101)."""
    percorso = os.path.join(dove or cartella(), FILE_DELLO_STATO)
    try:
        stato = storage.leggi_json(percorso, insisti=True)
    except (FileNotFoundError, ValueError):
        return {"mesi": {}}
    except OSError as guasto:
        raise CatalogoNonLetto(_("Il catalogo di Broadcast in locale non si lascia leggere, forse lo tiene un altro programma: {errore}. Non l'ho cambiato: riprova fra un momento.").format(
            errore=guasto.strerror or guasto)) from guasto
    if not isinstance(stato, dict) or not isinstance(stato.get("mesi"), dict):
        return {"mesi": {}}
    return stato


def salva_lo_stato(stato, dove=None):
    dove = dove or cartella()
    os.makedirs(dove, exist_ok=True)
    provvisorio = os.path.join(dove, FILE_DELLO_STATO + ".nuovo")
    with open(provvisorio, "w", encoding="utf-8") as file:
        json.dump(stato, file, ensure_ascii=False, indent=1, sort_keys=True)
    storage.sposta(provvisorio, os.path.join(dove, FILE_DELLO_STATO))


def mesi_presenti(stato, dove=None):
    """I mesi dello stato col loro file su disco, in ordine."""
    dove = dove or cartella()
    return sorted(mese for mese, voce in stato["mesi"].items() if os.path.isfile(os.path.join(dove, voce.get("file", ""))))


def leggi_l_elenco(leggi=rete.leggi):
    """(mesi, errore): per mese, (indirizzo, impronta) da list.txt e
    sha256sums.txt, senza token."""
    elenco, errore = leggi(ELENCO)
    if errore:
        return None, str(errore)
    impronte_testo, errore = leggi(IMPRONTE)
    if errore:
        return None, str(errore)
    impronte = {}
    for riga in impronte_testo.splitlines():
        parti = riga.split()
        if len(parti) == 2 and re.fullmatch(r"[0-9a-fA-F]{64}", parti[0]):
            impronte[parti[1].lstrip("*")] = parti[0].lower()
    mesi = {}
    for riga in elenco.splitlines():
        indirizzo = riga.strip()
        trovato = NOME_DEL_MESE.search(indirizzo)
        if not trovato or not indirizzo.startswith(BASE):
            continue
        nome = indirizzo.rsplit("/", 1)[1]
        if nome in impronte:
            mesi[trovato.group(1)] = (indirizzo, impronte[nome])
    if not mesi:
        return None, _("L'elenco del Broadcast su Lichess e' vuoto o non si capisce.")
    return mesi, None


def da_scaricare(mesi, stato, dove=None):
    """I mesi dell'elenco che mancano, che hanno un'impronta diversa o che
    sul disco si sono rovinati, dal piu' vecchio."""
    presenti = set(mesi_presenti(stato, dove))
    return sorted(mese for mese, (_indirizzo, impronta) in mesi.items()
                  if mese not in presenti or stato["mesi"][mese].get("sha256") != impronta or stato["mesi"][mese].get("rovinato"))


def byte_dichiarati(indirizzo):
    """I byte del file secondo il server, con una richiesta HEAD; None se
    non si sa."""
    risposta, errore = rete.apri(indirizzo, metodo="HEAD")
    if errore:
        return None
    with risposta:
        try:
            return int(risposta.headers.get("Content-Length"))
        except (TypeError, ValueError):
            return None


def impronta(percorso):
    calcolo = hashlib.sha256()
    with open(percorso, "rb") as file:
        for blocco in iter(lambda: file.read(BLOCCO), b""):
            calcolo.update(blocco)
    return calcolo.hexdigest()


def scarica_il_mese(mese, indirizzo, impronta_attesa, dove=None, avanzamento=None, fermato=None):
    """Un mese nel catalogo: nel file provvisorio, l'impronta, i conteggi e
    solo allora il nome vero. Restituisce (voce dello stato, errore); con
    fermato, (None, None)."""
    dove = dove or cartella()
    os.makedirs(dove, exist_ok=True)
    nome = indirizzo.rsplit("/", 1)[1]
    provvisorio = os.path.join(dove, nome + ".parziale")
    esito = scarica(indirizzo, provvisorio, avanzamento=avanzamento, fermata=fermato, timeout=30,
                    intestazioni={"User-Agent": rete.INTESTAZIONE_AGENTE}, intervallo=0.25)
    if not esito:
        _togli(provvisorio)
        if esito.motivo == "fermato":
            return None, None
        if esito.motivo == "file":
            return None, _("Il mese {mese} non si scrive sul disco.").format(mese=mese)
        return None, _("Il mese {mese} non e' arrivato intero: riprova piu' tardi.").format(mese=mese)
    if impronta(provvisorio) != impronta_attesa:
        _togli(provvisorio)
        return None, _("Il mese {mese} e' arrivato rovinato: l'impronta non corrisponde.").format(mese=mese)
    try:
        conteggi = conta(provvisorio, fermato)
    # Rovinato gia' su Lichess, che ne pubblica l'impronta (issue 105).
    except zstd.ZstdError:
        _togli(provvisorio)
        return None, _("Il mese {mese} e' arrivato intero, ma non si decomprime: e' rovinato su Lichess.").format(mese=mese)
    if fermato is not None and fermato():
        _togli(provvisorio)
        return None, None
    os.replace(provvisorio, os.path.join(dove, nome))
    return {"file": nome, "sha256": impronta_attesa, "byte": esito.arrivati, **conteggi}, None


def _togli(percorso):
    try:
        os.remove(percorso)
    except OSError:
        pass


def aggiorna(mesi, elenco, dove=None, avanzamento=None, fermato=None):
    """I mesi scelti, uno alla volta; lo stato si salva dopo ognuno, e una
    fermata tiene quelli completi. avanzamento(mese, numero, totale,
    arrivati, dichiarati), anche all'inizio di ogni mese, con 0 e None: un
    mese scende spesso in meno di un secondo, e senza questa chiamata la
    finestra non saprebbe niente (Gabriele, 4 dicembre 2026). Un mese che
    sul disco c'e' gia', e che la finestra non ha potuto rileggere, conta e
    non si riscarica (issue 101). Restituisce (mesi scaricati, errore)."""
    dove = dove or cartella()
    stato = carica_lo_stato(dove)
    fatti = 0
    for numero, mese in enumerate(mesi, 1):
        if fermato is not None and fermato():
            break
        if not da_scaricare({mese: elenco[mese]}, stato, dove):
            fatti += 1
            continue
        if avanzamento is not None:
            avanzamento(mese, numero, len(mesi), 0, None)
        indirizzo, attesa = elenco[mese]
        try:
            voce, errore = scarica_il_mese(
                mese, indirizzo, attesa, dove,
                None if avanzamento is None else (lambda arrivati, dichiarati, mese=mese, numero=numero: avanzamento(mese, numero, len(mesi), arrivati, dichiarati)),
                fermato)
            if errore:
                return fatti, errore
            if voce is None:
                break
            vecchia = stato["mesi"].get(mese)
            if vecchia and vecchia.get("file") != voce["file"]:
                _togli(os.path.join(dove, vecchia["file"]))
            stato["mesi"][mese] = voce
            salva_lo_stato(stato, dove)
        # I mesi di prima sono salvati, e si contano (issue 103).
        except OSError:
            return fatti, _("Il mese {mese} non si scrive sul disco.").format(mese=mese)
        fatti += 1
    return fatti, None


def da_ricontare(stato, dove=None):
    """I mesi scaricati coi conteggi di una forma vecchia; quelli rovinati
    sul disco no, si possono solo riscaricare."""
    return [mese for mese in mesi_presenti(stato, dove)
            if not contato(stato["mesi"][mese]) and not stato["mesi"][mese].get("rovinato")]


def riconta(mesi, dove=None, avanzamento=None, fermato=None):
    """I conteggi nella forma di adesso per mesi gia' scaricati, dai file che
    ci sono, senza rete (issue 97). Lo stato si salva dopo ogni mese, e una
    fermata tiene quelli finiti. Un file che non ha piu' l'impronta di quando
    e' arrivato, anche solo troncato, si segna come rovinato: resta coi
    conteggi di prima, e da_scaricare lo ripropone. avanzamento(mese, numero,
    totale) all'inizio di ogni mese. Restituisce (mesi ricontati, mesi
    rovinati, errore)."""
    dove = dove or cartella()
    stato = carica_lo_stato(dove)
    fatti = 0
    rovinati = []
    errore = None
    for numero, mese in enumerate(mesi, 1):
        if fermato is not None and fermato():
            break
        if avanzamento is not None:
            avanzamento(mese, numero, len(mesi))
        voce = stato["mesi"][mese]
        percorso = os.path.join(dove, voce["file"])
        try:
            intero = impronta(percorso) == voce.get("sha256")
            novita = conta(percorso, fermato) if intero else {"rovinato": True}
        # Se un altro programma lo tiene, i mesi dopo si contano lo stesso.
        except (OSError, zstd.ZstdError) as guasto:
            errore = str(guasto)
            continue
        # Fermato a meta' del mese: i conteggi sono di un pezzo solo.
        if fermato is not None and fermato():
            break
        voce.update(novita)
        try:
            salva_lo_stato(stato, dove)
        except OSError as guasto:
            return fatti, rovinati, str(guasto)
        if intero:
            fatti += 1
        else:
            rovinati.append(mese)
    return fatti, rovinati, errore


class MesiRovinati(Exception):
    """Dei mesi del catalogo sul disco si sono rovinati: quali, in mesi."""

    def __init__(self, mesi):
        super().__init__(", ".join(mesi))
        self.mesi = mesi


def rovinati_sul_disco(stato, mesi, dove=None, fermato=None):
    """I mesi che non si possono estrarre, perche' il file non ha piu'
    l'impronta di quando e' arrivato: anche solo troncato darebbe partite a
    meta', senza nessun errore. Si segnano nello stato, come in riconta, e
    da_scaricare li ripropone; a uno tornato buono il segno si toglie. Lo
    stato si salva a ogni segno, cosi' un file occupato non lo fa perdere."""
    dove = dove or cartella()
    trovati = []
    for mese in mesi:
        if fermato is not None and fermato():
            break
        voce = stato["mesi"][mese]
        rovinato = impronta(os.path.join(dove, voce["file"])) != voce.get("sha256")
        if rovinato:
            trovati.append(mese)
        if rovinato != bool(voce.get("rovinato")):
            voce["rovinato"] = rovinato
            salva_lo_stato(stato, dove)
    return trovati


# La ricetta.


@dataclasses.dataclass
class Ricetta:
    """L'estrazione: soglia Elo per tutti e due, le cadenze scelte fra le
    CADENZE, gli anni, senza i commenti. Anni None, tutto il catalogo."""

    soglia: int = SOGLIA_PREIMPOSTATA
    cadenze: tuple = CADENZE_PREIMPOSTATE
    dall_anno: int = None
    all_anno: int = None
    togli_commenti: bool = True

    def anni(self, stato):
        """Gli anni dell'estrazione, dentro quelli del catalogo."""
        presenti = sorted({int(mese[:4]) for mese in stato["mesi"]})
        if not presenti:
            return None, None
        return max(self.dall_anno or presenti[0], presenti[0]), min(self.all_anno or presenti[-1], presenti[-1])

    def mesi(self, stato, dove=None):
        da, a = self.anni(stato)
        if da is None:
            return []
        return [mese for mese in mesi_presenti(stato, dove) if da <= int(mese[:4]) <= a]

    def passa(self, campi):
        """Vero se la partita, dalle sue intestazioni, entra."""
        bianco, nero = elo(campi.get("WhiteElo")), elo(campi.get("BlackElo"))
        if bianco is None or nero is None or min(bianco, nero) < self.soglia or not standard(campi):
            return False
        return cadenza_della_partita(campi) in self.cadenze


def stima(ricetta, stato, dove=None):
    """(partite, byte, mesi senza conteggi) dell'estrazione, dai conteggi
    dello scaricamento. Un mese ancora da ricontare non da' niente: con anche
    uno solo la stima e' per difetto."""
    partite = byte = mancano = 0
    for mese in ricetta.mesi(stato, dove):
        voce = stato["mesi"][mese]
        if not contato(voce):
            mancano += 1
            continue
        for fascia, conti in voce["fasce"].items():
            if int(fascia) < ricetta.soglia // 100 * 100:
                continue
            for scelta, (n, con, senza) in conti.items():
                if scelta in ricetta.cadenze:
                    partite += n
                    byte += senza if ricetta.togli_commenti else con
    return partite, byte, mancano


def nome_del_file(ricetta, stato):
    """Broadcast 2300 2020-2026.pgn con le cadenze di partenza; con altre, o
    coi commenti, lo dice. Le due ricette che c'erano prima della issue 97
    tengono il loro nome, cosi' il file rifatto prende il posto del vecchio."""
    da, a = ricetta.anni(stato)
    periodo = str(da) if da == a else f"{da}-{a}"
    nome = f"Broadcast {ricetta.soglia} {periodo}"
    scelte = tuple(scelta for scelta in CADENZE if scelta in ricetta.cadenze)
    if scelte == CADENZE:
        nome += _(" con lampo")
    elif scelte != CADENZE_PREIMPOSTATE:
        nome += _(" solo {cadenze}").format(cadenze=cadenze_nel_nome(scelte))
    if not ricetta.togli_commenti:
        nome += _(" con commenti")
    return nome + ".pgn"


# I file gia' estratti (Gabriele, 4 dicembre 2026): la stessa ricetta sullo
# stesso catalogo non riparte da capo, ma riapre il file della cartella pgn.
# Lo stato ricorda, per nome, la firma dei mesi da cui il file e' nato, cioe'
# le loro impronte, e il suo peso: un mese nuovo o cambiato nel periodo, un
# file toccato a mano o un'estrazione fermata a meta' la fanno rifare. Anche i
# file fatti quando le cadenze si leggevano in un altro modo, prima della
# 9.27.6, si rifanno, una volta (Gabriele, 28 dicembre 2026).


def firma_della_ricetta(ricetta, stato, dove=None):
    """L'impronta dei mesi che la ricetta legge, e di come si leggono."""
    mesi = ricetta.mesi(stato, dove)
    testo = f"forma {FORMA_DEI_CONTEGGI}\n" + "\n".join(f"{mese} {stato['mesi'][mese].get('sha256', '')}" for mese in mesi)
    return hashlib.sha256(testo.encode("utf-8")).hexdigest()


def gia_estratto(ricetta, stato, dove=None, destinazione=None):
    """(percorso, partite) del file della ricetta, se c'e' ed e' nato dal
    catalogo com'e' adesso; altrimenti None."""
    nome = nome_del_file(ricetta, stato)
    voce = stato.get("estratti", {}).get(nome)
    if not isinstance(voce, dict) or not ricetta.mesi(stato, dove):
        return None
    percorso = os.path.join(destinazione or cartella_dei_pgn(), nome)
    try:
        byte = os.path.getsize(percorso)
    except OSError:
        return None
    if voce.get("firma") != firma_della_ricetta(ricetta, stato, dove) or voce.get("byte") != byte:
        return None
    return percorso, voce.get("partite", 0)


def _ricorda_l_estratto(dove, nome, voce):
    """Scrive, o con voce None toglie, il ricordo di un file estratto. Se lo
    stato non si legge o non si scrive il file e' buono lo stesso: senza
    ricordo si rifa' la volta dopo, e basta."""
    try:
        stato = carica_lo_stato(dove)
        estratti = stato.setdefault("estratti", {})
        if voce is None:
            if estratti.pop(nome, None) is None:
                return
        else:
            estratti[nome] = voce
        salva_lo_stato(stato, dove)
    except OSError:
        return


def estrai(ricetta, dove=None, destinazione=None, avanzamento=None, fermato=None):
    """Il file della ricetta nella cartella pgn: (percorso, partite,
    fermato). Una fermata tiene le partite scritte fino a li'. Con dei mesi
    rovinati sul disco solleva MesiRovinati prima di scrivere, e il file di
    un'estrazione precedente resta com'e'."""
    dove = dove or cartella()
    stato = carica_lo_stato(dove)
    mesi = ricetta.mesi(stato, dove)
    if not mesi or not ricetta.cadenze:
        return None, 0, False
    rovinati = rovinati_sul_disco(stato, mesi, dove, fermato)
    if rovinati:
        raise MesiRovinati(rovinati)
    if fermato is not None and fermato():
        return None, 0, True
    destinazione = destinazione or cartella_dei_pgn()
    os.makedirs(destinazione, exist_ok=True)
    nome = nome_del_file(ricetta, stato)
    percorso = os.path.join(destinazione, nome)
    firma = firma_della_ricetta(ricetta, stato, dove)
    provvisorio = percorso + ".parziale"
    scritte = 0
    interrotta = False
    with open(provvisorio, "w", encoding="utf-8", newline="\n") as file:
        for numero, mese in enumerate(mesi, 1):
            if avanzamento is not None:
                avanzamento(mese, numero, len(mesi), scritte)
            for partita in partite_del_mese(os.path.join(dove, stato["mesi"][mese]["file"]), fermato):
                if not ricetta.passa(intestazioni(partita)):
                    continue
                testo = senza_commenti(partita) if ricetta.togli_commenti else partita.strip() + "\n"
                file.write(testo + "\n")
                scritte += 1
            if fermato is not None and fermato():
                interrotta = True
                break
    if not scritte:
        _togli(provvisorio)
        _ricorda_l_estratto(dove, nome, None)
        return None, 0, interrotta
    os.replace(provvisorio, percorso)
    # Un file fermato a meta' non si riusa: la prossima volta si rifa'.
    _ricorda_l_estratto(dove, nome, None if interrotta else {"firma": firma, "byte": os.path.getsize(percorso), "partite": scritte})
    return percorso, scritte, interrotta


# I contatori e le parole.


def contatori(stato):
    """Partite del catalogo per anno, e per soglia sul piu' debole dei
    due, lampo comprese."""
    per_anno = {}
    per_soglia = dict.fromkeys(SOGLIE_DEI_CONTATORI, 0)
    for mese, voce in stato["mesi"].items():
        anno = mese[:4]
        per_anno[anno] = per_anno.get(anno, 0) + int(voce.get("partite") or 0)
        for fascia, conti in voce.get("fasce", {}).items():
            for soglia in SOGLIE_DEI_CONTATORI:
                if int(fascia) >= soglia:
                    per_soglia[soglia] += partite_della_fascia(conti)
    return dict(sorted(per_anno.items())), per_soglia


def mesi_detti(n):
    return _("1 mese") if n == 1 else _("{n} mesi").format(n=n)


def mb(byte):
    return _("{n} MB").format(n=max(1, round(byte / 1_000_000))) if byte else _("0 MB")


def righe_del_catalogo(stato, dove=None):
    """Il catalogo in parole, per la finestra."""
    mesi = mesi_presenti(stato, dove)
    if not mesi:
        return [_("Il catalogo locale e' vuoto: scarica i mesi da Lichess.")]
    partite = sum(int(stato["mesi"][m].get("partite") or 0) for m in mesi)
    byte = sum(int(stato["mesi"][m].get("byte") or 0) for m in mesi)
    righe = [_("Catalogo locale: {mesi}, da {da} a {a}, {partite} partite, {mb} compressi.").format(
        mesi=mesi_detti(len(mesi)), da=mesi[0], a=mesi[-1], partite=partite, mb=mb(byte))]
    per_anno, per_soglia = contatori(stato)
    righe.append(_("Partite per anno: {elenco}.").format(elenco=", ".join(f"{anno} {n}" for anno, n in per_anno.items())))
    righe.append(_("Coi due giocatori almeno a: {elenco}.").format(elenco=", ".join(f"{soglia} {n}" for soglia, n in per_soglia.items())))
    return righe


# Il giro del nucleo.


@dataclasses.dataclass
class Stato:
    """Quello che resta fra un'apertura e l'altra della finestra: la
    ricetta e l'elenco di Lichess, letto una volta per sessione."""

    ricetta: Ricetta = dataclasses.field(default_factory=Ricetta)
    elenco: dict = None
    errore_dell_elenco: str = None
    byte_da_scaricare: dict = dataclasses.field(default_factory=dict)


def run():
    """La voce Broadcast in locale del menu Lichess, solo nella finestra: il
    file estratto va alla ricerca PGN, e al ritorno la finestra si riapre."""
    from . import pgn_search

    stato = Stato()
    while True:
        uscita = strato.broadcast(stato)
        if uscita is None:
            return
        pgn_search.run(indirizzo=uscita)
