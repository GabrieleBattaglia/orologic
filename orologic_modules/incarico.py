# Orologic, l'incarico di Tornello: i file con cui i due programmi si parlano.
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5.6, UltraCode).

"""L'incarico, dal lato di Orologic (issue 115 di Tornello).

Tornello e Orologic sono due processi separati, e nessuno dei due apre i dati
dell'altro: si parlano con file JSON in una cartella di scambio, che e' di
Tornello. Ogni incarico, cioe' una partita del torneo da arbitrare qui, ha un
identificativo, e un file per ogni passo:

  ID.incarico.json   Tornello: la partita, coi nomi e la cadenza
  ID.presa.json      Orologic: la partita e' in mano a questo processo
  ID.esito.json      Orologic: il risultato e il PGN
  ID.chiuso.json     Orologic: la partita non ha un risultato per Tornello, e
                     il motivo
  ID.ricevuto.json   Tornello: l'esito e' arrivato
  ID.annullato.json  Tornello: l'incarico non vale piu'

Ogni file si scrive una volta sola e non si sostituisce mai: cosi' nessuno
dei due tocca un file che l'altro puo' avere aperto, e un esito non puo'
essere coperto da una chiusura arrivata dopo.

Il formato e' un contratto fra due programmi che si rilasciano separati:
l'esempio sta in tests/contratto_tornello_orologic.json, uguale nei due
repository, e le prove di tutti e due lo leggono e lo scrivono. Chi cambia il
formato cambia FORMATO, l'esempio e l'altro programma.

Qui non ci sono frasi per l'utente, ne' wx, ne' il database: le parole stanno
in partita_di_tornello.py. Per questo avvio.py puo' importarlo prima della
lingua.
"""

import contextlib
import datetime
import json
import os
import tempfile
import threading
import time

FORMATO = 1
PROGRAMMA = "Orologic"
SEGNO_DELL_INCARICO = ".incarico.json"
ARGOMENTO = "--incarico"
RISULTATI = ("1-0", "0-1", "1/2-1/2")
# Perche' una partita si chiude senza un esito per Tornello.
OCCUPATO = "occupato"
RINUNCIA = "rinuncia"
INTERROTTA = "interrotta"
NON_SALVATA = "non_salvata"
SENZA_RISULTATO = "senza_risultato"
NON_VALIDO = "non_valido"
MOTIVI = (OCCUPATO, RINUNCIA, INTERROTTA, NON_SALVATA, SENZA_RISULTATO, NON_VALIDO)
# I limiti della finestra degli orologi: un tempo fuori di qui non si
# potrebbe creare, e la creazione non finirebbe mai.
MINUTI_MASSIMI = 23 * 60 + 59
INCREMENTO_MASSIMO = 300
TAG = ("Event", "Site", "Round", "White", "Black", "WhiteElo", "BlackElo")
# Per quanti secondi si riprova una scrittura che Windows rifiuta, di solito
# per l'antivirus che guarda il file appena nato.
ATTESA_DELLA_SCRITTURA = 2.0
PAUSA_DELLA_SCRITTURA = 0.05


class NonValido(Exception):
    """L'incarico non si puo' usare. codice dice perche': illeggibile,
    formato, per un formato che questo Orologic non conosce, o tempo, per una
    cadenza che i suoi orologi non sanno segnare."""

    def __init__(self, codice):
        super().__init__(codice)
        self.codice = codice


def dagli_argomenti(argomenti):
    """Il percorso dopo --incarico nella riga di comando, o None."""
    argomenti = list(argomenti)
    if ARGOMENTO not in argomenti:
        return None
    posto = argomenti.index(ARGOMENTO) + 1
    return argomenti[posto] if posto < len(argomenti) else None


def _adesso():
    return datetime.datetime.now().isoformat(timespec="seconds")


def leggi_json(percorso):
    """Il dizionario nel file, o None se il file non c'e', non si legge o non
    contiene un dizionario."""
    try:
        with open(percorso, encoding="utf-8") as file:
            dati = json.load(file)
    except (OSError, ValueError):
        return None
    return dati if isinstance(dati, dict) else None


def scrivi_una_volta(percorso, dati):
    """Scrive il JSON tutto intero e solo se il file non c'e' ancora: vero se
    l'ha scritto, falso se c'era gia'. Solleva OSError se non si scrive.

    Il testo nasce in un file provvisorio, che poi prende il suo nome con
    os.rename: su Windows, a differenza di os.replace di storage.scrivi_json,
    non sostituisce mai un file che c'e'."""
    descrittore, provvisorio = tempfile.mkstemp(prefix=".scambio_", suffix=".tmp", dir=os.path.dirname(percorso))
    try:
        with os.fdopen(descrittore, "w", encoding="utf-8") as file:
            json.dump(dati, file, indent=1, ensure_ascii=False)
            file.flush()
            os.fsync(file.fileno())
        scadenza = time.monotonic() + ATTESA_DELLA_SCRITTURA
        while True:
            try:
                os.rename(provvisorio, percorso)
                return True
            except FileExistsError:
                return False
            except PermissionError:
                if time.monotonic() >= scadenza:
                    raise
            time.sleep(PAUSA_DELLA_SCRITTURA)
    finally:
        with contextlib.suppress(OSError):
            os.remove(provvisorio)


def _testo(valore):
    """Un testo su una riga sola: un a capo in un tag fermerebbe la partita
    dopo il via, quando si scrivono le intestazioni del PGN."""
    return " ".join(str(valore).split()) if isinstance(valore, (str, int, float)) and not isinstance(valore, bool) else ""


def _intero(valore):
    return valore if isinstance(valore, int) and not isinstance(valore, bool) else None


class Incarico:
    """Una partita del torneo da arbitrare qui, e la strada per rispondere.

    La risposta e' una sola, esito o chiuso, da qualunque strada arrivi: la
    domanda di fine partita, la finestra che si chiude, la sessione di
    Windows che finisce, anche da un filo diverso da quello del nucleo."""

    def __init__(self, percorso, dati, versione=""):
        """Solleva NonValido se i dati non bastano per arbitrare."""
        self.percorso = percorso
        self.versione = versione
        self._lucchetto = threading.RLock()
        self._risposta = None
        if not isinstance(dati, dict) or dati.get("tipo") != "incarico":
            raise NonValido("illeggibile")
        if dati.get("formato") != FORMATO:
            raise NonValido("formato")
        self.id = dati.get("id")
        if not isinstance(self.id, str) or os.path.basename(percorso) != self.id + SEGNO_DELL_INCARICO:
            raise NonValido("illeggibile")
        partita, tag, cadenza = dati.get("partita"), dati.get("tag"), dati.get("cadenza")
        if not all(isinstance(parte, dict) for parte in (partita, tag, cadenza)):
            raise NonValido("illeggibile")
        # L'identita' della partita torna a Tornello com'e' arrivata: qui non
        # la usa nessuno.
        self.partita = partita
        self.tag = {nome: _testo(tag.get(nome)) for nome in TAG}
        if not self.tag["White"] or not self.tag["Black"]:
            raise NonValido("illeggibile")
        self.minuti, self.incremento = _intero(cadenza.get("minuti")), _intero(cadenza.get("incremento"))
        if self.minuti is None or self.incremento is None:
            raise NonValido("illeggibile")
        if not 1 <= self.minuti <= MINUTI_MASSIMI or not 0 <= self.incremento <= INCREMENTO_MASSIMO:
            raise NonValido("tempo")
        self.scacchiera = _testo(dati.get("scacchiera"))
        self.contesto = _testo(dati.get("contesto"))
        programmazione = dati.get("programmazione")
        self.programmazione = {chiave: _testo(programmazione.get(chiave)) for chiave in ("data", "ora", "sala", "arbitro")} if isinstance(programmazione, dict) else {}

    @property
    def torneo(self):
        return self.tag["Event"]

    @property
    def turno(self):
        return self.tag["Round"]

    @property
    def secondi(self):
        return self.minuti * 60

    def _file(self, tipo):
        return risposta_accanto(self.percorso, tipo)

    def _dati(self, tipo):
        return {"formato": FORMATO, "tipo": tipo, "id": self.id, "programma": {"nome": PROGRAMMA, "versione": self.versione}, "quando": _adesso()}

    @property
    def risposto(self):
        """Il tipo della risposta gia' scritta, esito o chiuso, o None."""
        return self._risposta

    def prendi(self, finestra=None):
        """La partita passa a questo Orologic: falso se l'ha gia' presa un
        altro. finestra e' la maniglia della finestra, per il primo piano."""
        return scrivi_una_volta(self._file("presa"), {**self._dati("presa"), "processo": os.getpid(), "finestra": finestra or 0})

    def _rispondi(self, tipo, altri):
        with self._lucchetto:
            if self._risposta is not None:
                return False
            scritto = scrivi_una_volta(self._file(tipo), {**self._dati(tipo), "partita": self.partita, **altri})
            self._risposta = tipo
            return scritto

    def consegna(self, risultato, pgn, semimosse, confermato):
        """L'esito a Tornello. confermato e' falso quando Orologic si e'
        chiuso prima della risposta alla domanda. Vero se l'ha scritto adesso,
        falso se una risposta c'era gia'; solleva OSError se non si scrive, e
        allora si puo' riprovare."""
        if risultato not in RISULTATI:
            raise ValueError(risultato)
        return self._rispondi("esito", {"risultato": risultato, "pgn": pgn, "semimosse": semimosse, "confermato": bool(confermato)})

    def chiudi(self, motivo):
        """L'incarico finisce senza un esito. Vero, falso e OSError come in
        consegna."""
        if motivo not in MOTIVI:
            raise ValueError(motivo)
        return self._rispondi("chiuso", {"motivo": motivo})

    def ricevuta(self):
        """La ricevuta di Tornello, quando l'esito gli e' arrivato, o None."""
        return leggi_json(self._file("ricevuto"))

    @property
    def annullato(self):
        """Vero se Tornello ha lasciato perdere questo incarico."""
        return os.path.exists(self._file("annullato"))


def risposta_accanto(percorso, tipo):
    """Il file di tipo accanto all'incarico in percorso."""
    if not percorso.endswith(SEGNO_DELL_INCARICO):
        raise NonValido("illeggibile")
    return f"{percorso[: -len(SEGNO_DELL_INCARICO)]}.{tipo}.json"


def leggi(percorso, versione=""):
    """L'incarico nel file; solleva NonValido se non si puo' usare."""
    dati = leggi_json(percorso)
    if dati is None:
        raise NonValido("illeggibile")
    return Incarico(percorso, dati, versione)


def rifiuta(percorso, motivo, versione=""):
    """La risposta a un incarico che qui non si apre nemmeno, perche'
    Orologic e' occupato o perche' non e' valido. Non solleva mai: senza la
    risposta Tornello aspetta e poi lo dice da se'."""
    try:
        dati = leggi_json(percorso) or {}
        identificativo = dati.get("id") or os.path.basename(percorso)[: -len(SEGNO_DELL_INCARICO)]
        testo = {
            "formato": FORMATO,
            "tipo": "chiuso",
            "id": identificativo,
            "programma": {"nome": PROGRAMMA, "versione": versione},
            "quando": _adesso(),
            "partita": dati.get("partita"),
            "motivo": motivo,
        }
        return scrivi_una_volta(risposta_accanto(percorso, "chiuso"), testo)
    except (OSError, NonValido, TypeError, ValueError):
        return False


class Sportello:
    """Dove arriva la partita per un Orologic gia' aperto. Il nucleo lo tiene
    aperto solo mentre aspetta una scelta al menu principale; la finestra ci
    mette l'incarico, e l'evento sveglia il menu, come fa Orolichess con le
    sfide. Chiuso, Orologic e' occupato, e Tornello lo dice."""

    def __init__(self):
        self.arrivata = threading.Event()
        self._lucchetto = threading.Lock()
        self._percorso = None
        self._aperto = False

    def apri(self):
        """Dal nucleo, prima del menu principale."""
        with self._lucchetto:
            self._aperto = True

    def offri(self, percorso):
        """Dalla finestra: vero se il nucleo e' al menu e la partita e' sua."""
        with self._lucchetto:
            if not self._aperto or self._percorso is not None:
                return False
            self._percorso = percorso
            self.arrivata.set()
            return True

    def chiudi(self):
        """Dal nucleo, appena il menu ha risposto: il percorso arrivato, o
        None. Se intanto l'arbitro aveva scelto una voce, chi chiama rifiuta
        l'incarico, invece di farlo partire piu' tardi al ritorno al menu."""
        with self._lucchetto:
            percorso, self._percorso = self._percorso, None
            self._aperto = False
            self.arrivata.clear()
            return percorso
