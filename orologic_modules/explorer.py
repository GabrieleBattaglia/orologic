# Orologic: Consulta database, l'explorer delle aperture di Lichess.
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5.5, modalita' auto).

"""Consulta database, issue 84, parte A (Gabriele, 3 dicembre 2026): tutto
Lichess in linea, o il database dei maestri, interrogati per posizione con
l'explorer delle aperture di Lichess, host explorer.lichess.org.

Tutto Lichess vuole il token; i Maestri no. L'explorer da' per ogni
posizione i conteggi delle mosse e poche partite d'esempio, mai l'elenco
intero: la raccolta del ramo ne mette insieme un campione, fino a cento
partite, ripetendo la domanda a fette, e lo scarica in un file PGN.

La rete: una richiesta alla volta, dal filo di chi chiama; le risposte
restano in memoria per la sessione, con la chiave di fonte, filtri e mosse;
fra una richiesta e l'altra almeno INTERVALLO secondi, e nelle serie della
raccolta INTERVALLO_DELLE_SERIE. Dopo un 429 il freno di rete.py tiene
fermo un minuto. Il token va solo all'explorer, e solo per Tutto Lichess.

Qui c'e' tutto quello che non e' finestra; la finestra e'
finestra_consulta.py.
"""

import dataclasses
import datetime
import io
import os
import re
import threading
import time
import urllib.parse

import chess
import chess.pgn

from . import board_utils, rapporto_pgn, rete, storage, strato
from .config import _

EXPLORER = "https://explorer.lichess.org"
LICHESS = "https://lichess.org"
FONTI = ("lichess", "masters")
CADENZE = ("ultraBullet", "bullet", "blitz", "rapid", "classical", "correspondence")
FASCE = (0, 1000, 1200, 1400, 1600, 1800, 2000, 2200, 2500)
# I preimpostati scelti da Gabriele il 3 dicembre 2026.
CADENZE_PREIMPOSTATE = ("blitz", "rapid", "classical")
FASCE_PREIMPOSTATE = (2200, 2500)
# L'explorer ha dati fino a 49 semimosse: le posizioni dopo la
# cinquantesima rispondono zero partite e nessuna mossa (prove del 3
# dicembre 2026). Una mossa che arriva a questa profondita' non si apre.
SEMIMOSSE_MASSIME = 50
# Con un numero alto l'explorer da' tutte le mosse giocate nella posizione.
MOSSE_CHIESTE = 100
PARTITE_LICHESS = 4
PARTITE_MAESTRI = 15
# Il limite di frequenza dell'explorer c'e' ma non si conosce: una serie a
# 0,3 secondi ha preso un 429, quelle a 2 secondi sono passate.
INTERVALLO = 1.0
INTERVALLO_DELLE_SERIE = 2.0
# La raccolta del ramo: le partite al massimo, scelte da Gabriele, e le
# richieste al massimo, perche' non diventi lunga senza fine.
PARTITE_DA_RACCOGLIERE = 100
RICHIESTE_DELLA_RACCOLTA = 60
# Gli identificativi a richiesta dell'esportazione in blocco di Lichess.
BLOCCO_DI_ESPORTAZIONE = 300
PRIMO_ANNO = {"lichess": 2013, "masters": 1952}
CHIAVE = "consulta_database"
_MESE = re.compile(r"^(\d{4})-(\d{2})$")
_ANNO = re.compile(r"^\d{4}$")


@dataclasses.dataclass
class Filtri:
    """I filtri della consultazione. dal_mese e al_mese, AAAA-MM, valgono
    per Tutto Lichess; dall_anno e all_anno, AAAA, per i Maestri. Vuoti,
    tutto il periodo."""

    fonte: str = "lichess"
    cadenze: tuple = CADENZE_PREIMPOSTATE
    fasce: tuple = FASCE_PREIMPOSTATE
    dal_mese: str = ""
    al_mese: str = ""
    dall_anno: str = ""
    all_anno: str = ""

    def chiave(self):
        """La parte dei filtri che cambia la risposta."""
        if self.fonte == "masters":
            return ("masters", self.dall_anno, self.all_anno)
        return ("lichess", tuple(sorted(self.cadenze, key=CADENZE.index)), tuple(sorted(self.fasce)), self.dal_mese, self.al_mese)

    def come_dizionario(self):
        valori = dataclasses.asdict(self)
        valori["cadenze"] = list(self.cadenze)
        valori["fasce"] = list(self.fasce)
        return valori

    @classmethod
    def da_dizionario(cls, valori):
        """I filtri salvati; quello che manca o non vale torna al
        preimpostato."""
        filtri = cls()
        if not isinstance(valori, dict):
            return filtri
        if valori.get("fonte") in FONTI:
            filtri.fonte = valori["fonte"]
        cadenze = valori.get("cadenze")
        if isinstance(cadenze, list):
            filtri.cadenze = tuple(c for c in CADENZE if c in cadenze)
        fasce = valori.get("fasce")
        if isinstance(fasce, list):
            filtri.fasce = tuple(f for f in FASCE if f in fasce)
        for campo, forma in (("dal_mese", _MESE), ("al_mese", _MESE), ("dall_anno", _ANNO), ("all_anno", _ANNO)):
            valore = valori.get(campo)
            if isinstance(valore, str) and forma.match(valore):
                setattr(filtri, campo, valore)
        return filtri


def controlla(filtri):
    """Il motivo per cui i filtri non si possono usare, o None."""
    if filtri.fonte == "lichess":
        if not filtri.cadenze:
            return _("Scegli almeno una cadenza.")
        if not filtri.fasce:
            return _("Scegli almeno una fascia Elo.")
        for valore in (filtri.dal_mese, filtri.al_mese):
            corrispondenza = _MESE.match(valore) if valore else None
            if valore and (not corrispondenza or not 1 <= int(corrispondenza.group(2)) <= 12):
                return _("Il mese si scrive con anno e mese, come 2024-03: {valore} non va.").format(valore=valore)
        if filtri.dal_mese and filtri.al_mese and filtri.dal_mese > filtri.al_mese:
            return _("Il periodo finisce prima di cominciare.")
        return None
    for valore in (filtri.dall_anno, filtri.all_anno):
        if valore and not _ANNO.match(valore):
            return _("L'anno si scrive con quattro cifre, come 2020: {valore} non va.").format(valore=valore)
    if filtri.dall_anno and filtri.all_anno and filtri.dall_anno > filtri.all_anno:
        return _("Il periodo finisce prima di cominciare.")
    return None


def nome_della_fonte(fonte):
    return _("Tutto Lichess") if fonte == "lichess" else _("Maestri")


def nome_della_cadenza(cadenza):
    return {
        "ultraBullet": _("UltraBullet"),
        "bullet": _("Bullet"),
        "blitz": _("Blitz"),
        "rapid": _("Rapid"),
        "classical": _("Classica"),
        "correspondence": _("Per corrispondenza"),
    }.get(cadenza, cadenza)


def nome_della_fascia(fascia):
    """0 da 0 a 999, 2500 da 2500 in su."""
    indice = FASCE.index(fascia)
    if indice + 1 < len(FASCE):
        return _("da {da} a {a}").format(da=fascia, a=FASCE[indice + 1] - 1)
    return _("da {da} in su").format(da=fascia)


def descrizione_dei_filtri(filtri):
    """Una riga per il riepilogo: fonte, cadenze, fasce e periodo."""
    parti = [nome_della_fonte(filtri.fonte)]
    if filtri.fonte == "lichess":
        parti.append(_("cadenze {elenco}").format(elenco=", ".join(nome_della_cadenza(c) for c in filtri.cadenze)))
        parti.append(_("fasce Elo {elenco}").format(elenco=", ".join(str(f) for f in filtri.fasce)))
        da, a = filtri.dal_mese, filtri.al_mese
    else:
        da, a = filtri.dall_anno, filtri.all_anno
    if da and a:
        parti.append(_("periodo da {da} a {a}").format(da=da, a=a))
    elif da:
        parti.append(_("periodo da {da}").format(da=da))
    elif a:
        parti.append(_("periodo fino a {a}").format(a=a))
    else:
        parti.append(_("tutto il periodo"))
    return "; ".join(parti)


def parametri(mosse, filtri, partite=True):
    """I parametri della domanda all'explorer; mosse e' la lista UCI dalla
    posizione iniziale."""
    valori = {"play": ",".join(mosse), "moves": MOSSE_CHIESTE}
    if filtri.fonte == "masters":
        valori["topGames"] = PARTITE_MAESTRI if partite else 0
        if filtri.dall_anno:
            valori["since"] = filtri.dall_anno
        if filtri.all_anno:
            valori["until"] = filtri.all_anno
        return valori
    valori.update(
        variant="standard",
        speeds=",".join(filtri.cadenze),
        ratings=",".join(str(f) for f in filtri.fasce),
        topGames=PARTITE_LICHESS if partite else 0,
        recentGames=PARTITE_LICHESS if partite else 0,
    )
    if filtri.dal_mese:
        valori["since"] = filtri.dal_mese
    if filtri.al_mese:
        valori["until"] = filtri.al_mese
    return valori


def indirizzo(mosse, filtri):
    return f"{EXPLORER}/{filtri.fonte}?{urllib.parse.urlencode(parametri(mosse, filtri))}"


class Consultazione:
    """La memoria delle risposte e il passo delle richieste, per la
    sessione. token serve solo a Tutto Lichess; le prove sostituiscono
    leggi_json, leggi e dormi."""

    def __init__(self, token=None):
        self.token = token
        self._memoria = {}
        self._lucchetto = threading.Lock()
        self._ultima = 0.0
        self.posizioni_consultate = 0
        self.partite_aperte = 0
        self.partite_raccolte = 0

    # Le parti che le prove sostituiscono.

    def leggi_json(self, url, token=None):
        return rete.leggi_json(url, token=token)

    def leggi(self, url, metodo="GET", accetta=None, testo=None):
        return rete.leggi(url, metodo=metodo, accetta=accetta, testo=testo)

    def dormi(self, secondi):
        time.sleep(secondi)

    def adesso(self):
        return time.monotonic()

    # La rete.

    def _aspetta_il_turno(self, intervallo, fermato=None):
        """Falso se fermato mentre si aspetta."""
        while True:
            mancano = self._ultima + intervallo - self.adesso()
            if mancano <= 0:
                break
            if fermato is not None and fermato():
                return False
            self.dormi(min(mancano, 0.2))
        self._ultima = self.adesso()
        return True

    def in_memoria(self, mosse, filtri):
        return self._memoria.get((filtri.chiave(), tuple(mosse)))

    def posizione(self, mosse, filtri, intervallo=INTERVALLO, fermato=None):
        """(dati, errore) della posizione dopo le mosse UCI; dalla memoria,
        se la domanda e' gia' stata fatta. Senza token Tutto Lichess non si
        interroga."""
        chiave = (filtri.chiave(), tuple(mosse))
        with self._lucchetto:
            if chiave in self._memoria:
                return self._memoria[chiave], None
            if filtri.fonte == "lichess" and not self.token:
                return None, _("Per Tutto Lichess serve il login a Lichess: senza, si consultano solo i Maestri.")
            if not self._aspetta_il_turno(intervallo, fermato):
                return None, None
            token = self.token if filtri.fonte == "lichess" else None
            dati, errore = self.leggi_json(indirizzo(mosse, filtri), token=token)
            if errore:
                return None, str(errore)
            if not isinstance(dati, dict) or not isinstance(dati.get("moves"), list):
                return None, _("La risposta del server non e' comprensibile.")
            self._memoria[chiave] = dati
            self.posizioni_consultate += 1
            return dati, None

    def pgn_della_partita(self, fonte, identificativo, intervallo=INTERVALLO, fermato=None):
        """(testo PGN, errore) di una partita d'esempio. Senza token: le
        partite dei maestri dall'explorer, quelle di Lichess da lichess.org."""
        if not re.fullmatch(r"[A-Za-z0-9]{1,16}", identificativo or ""):
            return None, _("La partita non ha un identificativo valido.")
        with self._lucchetto:
            if not self._aspetta_il_turno(intervallo, fermato):
                return None, None
            if fonte == "masters":
                url = f"{EXPLORER}/masters/pgn/{identificativo}"
            else:
                url = f"{LICHESS}/game/export/{identificativo}"
            testo, errore = self.leggi(url, accetta="application/x-chess-pgn")
        if errore:
            return None, str(errore)
        if not testo or not testo.strip():
            return None, _("Il server ha risposto senza dati.")
        return testo, None

    def pgn_in_blocco(self, identificativi, fermato=None):
        """(testo PGN, errore) delle partite di Lichess, fino a 300 a
        richiesta, senza token."""
        testi = []
        for inizio in range(0, len(identificativi), BLOCCO_DI_ESPORTAZIONE):
            blocco = identificativi[inizio:inizio + BLOCCO_DI_ESPORTAZIONE]
            with self._lucchetto:
                if not self._aspetta_il_turno(INTERVALLO_DELLE_SERIE, fermato):
                    break
                testo, errore = self.leggi(f"{LICHESS}/api/games/export/_ids", metodo="POST", accetta="application/x-chess-pgn", testo=",".join(blocco))
            if errore:
                return ("\n\n".join(testi) or None), str(errore)
            testi.append(testo.strip())
        return "\n\n".join(t for t in testi if t), None

    def raccogli(self, mosse, filtri, oggi=None, avanzamento=None, fermato=None):
        """Il campione delle partite del ramo: la domanda ripetuta a fette,
        la posizione, le sue mosse, gli anni e i mesi dal piu' recente, fino
        a PARTITE_DA_RACCOGLIERE partite e RICHIESTE_DELLA_RACCOLTA
        richieste, una ogni INTERVALLO_DELLE_SERIE secondi. Restituisce
        (partite, errore): le partite come le da' l'explorer, senza doppioni;
        con un errore, quelle raccolte fino a li'. avanzamento(raccolte,
        richieste) dopo ogni richiesta."""
        raccolte = {}
        richieste = 0
        for fetta_mosse, fetta_filtri in fette(mosse, filtri, self, oggi):
            if len(raccolte) >= PARTITE_DA_RACCOGLIERE or richieste >= RICHIESTE_DELLA_RACCOLTA:
                break
            if fermato is not None and fermato():
                break
            nuova = self.in_memoria(fetta_mosse, fetta_filtri) is None
            dati, errore = self.posizione(fetta_mosse, fetta_filtri, INTERVALLO_DELLE_SERIE, fermato)
            if errore:
                return list(raccolte.values()), errore
            if dati is None:
                break
            if nuova:
                richieste += 1
            for partita in partite_d_esempio(dati):
                if len(raccolte) < PARTITE_DA_RACCOGLIERE:
                    raccolte.setdefault(partita.get("id"), partita)
            if avanzamento is not None:
                avanzamento(len(raccolte), richieste)
        return list(raccolte.values()), None


def fette(mosse, filtri, consultazione, oggi=None):
    """Le domande della raccolta: la posizione, le sue mosse, poi gli anni e
    i mesi del periodo, dal piu' recente. Le mosse si leggono dalla risposta
    della posizione, gia' in memoria quando servono."""
    yield mosse, filtri
    dati = consultazione.in_memoria(mosse, filtri)
    if dati and len(mosse) + 1 < SEMIMOSSE_MASSIME:
        for mossa in dati.get("moves", []):
            if mossa.get("uci"):
                yield [*mosse, mossa["uci"]], filtri
    oggi = oggi or datetime.datetime.now().date()
    if filtri.fonte == "masters":
        primo = int(filtri.dall_anno or PRIMO_ANNO["masters"])
        ultimo = int(filtri.all_anno or oggi.year)
        for anno in range(ultimo, primo - 1, -1):
            yield mosse, dataclasses.replace(filtri, dall_anno=str(anno), all_anno=str(anno))
        return
    primo = filtri.dal_mese or f"{PRIMO_ANNO['lichess']}-01"
    ultimo = filtri.al_mese or f"{oggi.year:04d}-{oggi.month:02d}"
    for anno in range(int(ultimo[:4]), int(primo[:4]) - 1, -1):
        da = max(primo, f"{anno}-01")
        a = min(ultimo, f"{anno}-12")
        yield mosse, dataclasses.replace(filtri, dal_mese=da, al_mese=a)
    anno, mese = int(ultimo[:4]), int(ultimo[5:7])
    while f"{anno:04d}-{mese:02d}" >= primo:
        yield mosse, dataclasses.replace(filtri, dal_mese=f"{anno:04d}-{mese:02d}", al_mese=f"{anno:04d}-{mese:02d}")
        mese -= 1
        if not mese:
            anno, mese = anno - 1, 12


# Le parole delle voci.


def totale(dati):
    return sum(int(dati.get(chiave) or 0) for chiave in ("white", "draws", "black"))


def statistiche(bianco, patte, nero):
    """B:40% P:30% N:30%, le frasi della ricerca PGN."""
    n = bianco + patte + nero
    if not n:
        return _("B:0% P:0% N:0%")
    return _("B:{pw:.0f}% P:{pd:.0f}% N:{pb:.0f}%").format(pw=bianco / n * 100, pd=patte / n * 100, pb=nero / n * 100)


def voce_della_mossa(scacchiera, mossa, somma):
    """La voce di una mossa dell'albero: mossa descritta, SAN, partite,
    percentuale fra le mosse dello stesso punto, statistiche ed Elo
    medio. Alla profondita' massima lo dice."""
    giocata = chess.Move.from_uci(mossa["uci"])
    san = mossa.get("san") or (scacchiera.san(giocata) if scacchiera.is_legal(giocata) else mossa["uci"])
    try:
        descrizione = board_utils.DescribeMove(giocata, scacchiera)
    # La mossa arriva dalla rete: se non si sa descrivere, resta la SAN.
    except Exception:  # noqa: BLE001
        descrizione = san
    bianco, patte, nero = (int(mossa.get(chiave) or 0) for chiave in ("white", "draws", "black"))
    n = bianco + patte + nero
    pct = n / somma * 100 if somma else 0
    voce = _("{descrizione} ({mossa}): {partite}, {pct:.1f}%, {statistiche}").format(
        descrizione=descrizione, mossa=san, partite=rapporto_pgn.partite_dette(n), pct=pct, statistiche=statistiche(bianco, patte, nero))
    elo = mossa.get("averageRating")
    if elo:
        voce += _(", Elo medio {elo}").format(elo=elo)
    if scacchiera.ply() + 1 >= SEMIMOSSE_MASSIME:
        voce += _(". Qui finiscono i dati dell'explorer: per andare avanti apri una partita d'esempio")
    return voce


def scacchiera(mosse):
    """La posizione dopo le mosse UCI."""
    board = chess.Board()
    for mossa in mosse:
        board.push_uci(mossa)
    return board


def linea(mosse):
    """1. e4 c5 2. Nf3, o (radice)."""
    from . import archivio_pgn

    return archivio_pgn.sequenza_del_percorso([chess.Move.from_uci(m) for m in mosse]) if mosse else _("(radice)")


def risultato(partita):
    vincitore = partita.get("winner")
    if vincitore == "white":
        return "1-0"
    if vincitore == "black":
        return "0-1"
    return "1/2-1/2"


def _giocatore(dati):
    dati = dati if isinstance(dati, dict) else {}
    nome = dati.get("name") or "?"
    elo = dati.get("rating")
    return f"{nome} ({elo})" if elo else nome


def voce_della_partita(partita, recente=False):
    """Bianco (Elo) - Nero (Elo), risultato, cadenza, mese; le recenti lo
    dicono."""
    parti = [f"{_giocatore(partita.get('white'))} - {_giocatore(partita.get('black'))}", risultato(partita)]
    if partita.get("speed"):
        parti.append(nome_della_cadenza(partita["speed"]))
    quando = partita.get("month") or partita.get("year")
    if quando:
        parti.append(str(quando))
    voce = ", ".join(parti)
    return _("{partita}, recente").format(partita=voce) if recente else voce


def partite_d_esempio(dati):
    """Le partite della posizione, migliori e recenti, senza doppioni; ogni
    partita col segno recente."""
    viste = set()
    partite = []
    for gruppo, recente in (("topGames", False), ("recentGames", True)):
        for partita in dati.get(gruppo) or []:
            if isinstance(partita, dict) and partita.get("id") and partita["id"] not in viste:
                viste.add(partita["id"])
                partite.append({**partita, "recente": recente})
    return partite


def nome_dell_apertura(dati):
    apertura = dati.get("opening") if isinstance(dati, dict) else None
    if not isinstance(apertura, dict) or not apertura.get("name"):
        return ""
    return f"{apertura.get('eco', '')} {apertura['name']}".strip()


def partita_dal_pgn(testo):
    """La prima partita del testo, o None."""
    try:
        return chess.pgn.read_game(io.StringIO(testo))
    # Il PGN arriva dalla rete.
    except Exception:  # noqa: BLE001
        return None


def nome_del_file(fonte, linea, adesso=None):
    """Consulta database, Maestri, 1. e4 c5, 2026-12-03 21.30.pgn: senza i
    caratteri che Windows non accetta, la linea accorciata."""
    adesso = adesso or datetime.datetime.now()
    linea = re.sub(r'[<>:"/\\|?*]', "", linea).strip() or _("posizione iniziale")
    if len(linea) > 60:
        linea = linea[:60].rstrip() + "..."
    nome = _("Consulta database, {fonte}, {linea}, {quando}").format(fonte=nome_della_fonte(fonte), linea=linea, quando=adesso.strftime("%Y-%m-%d %H.%M"))
    return nome + ".pgn"


def scrivi_il_file(cartella, nome, testo):
    """Il PGN raccolto nella cartella; restituisce il percorso."""
    os.makedirs(cartella, exist_ok=True)
    percorso = os.path.join(cartella, nome)
    with open(percorso, "w", encoding="utf-8", newline="\n") as file:
        file.write(testo.strip() + "\n")
    return percorso


# Le impostazioni: gli ultimi filtri e i contatori.


def filtri_salvati(db=None):
    db = db if db is not None else storage.LoadDB(silenziosa=True)
    return Filtri.da_dizionario((db.get(CHIAVE) or {}).get("filtri"))


def contatori(db=None):
    db = db if db is not None else storage.LoadDB(silenziosa=True)
    voce = db.get(CHIAVE) or {}
    return {nome: int(voce.get(nome) or 0) for nome in ("posizioni", "partite_aperte", "partite_raccolte")}


def salva(filtri, consultazione):
    """Gli ultimi filtri, e i contatori della sessione sommati ai vecchi;
    i contatori della consultazione tornano a zero."""
    aggiunte = {"posizioni": consultazione.posizioni_consultate, "partite_aperte": consultazione.partite_aperte,
                "partite_raccolte": consultazione.partite_raccolte}

    def modifica(db):
        voce = db.get(CHIAVE)
        if not isinstance(voce, dict):
            voce = db[CHIAVE] = {}
        voce["filtri"] = filtri.come_dizionario()
        for nome, n in aggiunte.items():
            voce[nome] = int(voce.get(nome) or 0) + n

    storage.UpdateDB(modifica)
    consultazione.posizioni_consultate = consultazione.partite_aperte = consultazione.partite_raccolte = 0


def riga_dei_contatori(valori):
    return _("Finora: {p} posizioni consultate, {a} partite aperte, {r} partite raccolte.").format(
        p=valori["posizioni"], a=valori["partite_aperte"], r=valori["partite_raccolte"])


# Il giro del nucleo.


@dataclasses.dataclass
class Stato:
    """Quello che resta fra un'apertura e l'altra della finestra: la
    consultazione con la sua memoria, i filtri e la linea scelta."""

    consultazione: Consultazione
    filtri: Filtri
    mosse: list = dataclasses.field(default_factory=list)


def run(token=None):
    """La voce Consulta database del menu Lichess, solo nella finestra: a
    ogni uscita verso l'analisi, Easyfish o la ricerca PGN, al ritorno, di
    nuovo la finestra allo stesso punto."""
    from . import pgn_search

    stato = Stato(Consultazione(token), filtri_salvati())
    while True:
        uscita = strato.consulta_database(stato)
        if uscita is None:
            return
        azione, valore = uscita
        if azione == "ricerca":
            pgn_search.run(indirizzo=valore)
        elif azione == "easyfish":
            from .easyfish import easyfish_app

            easyfish_app.run(partita=board_utils.CopyPgnGame(valore))
        else:
            pgn_search._avvia_analisi(valore, automatica=azione == "automatica")
