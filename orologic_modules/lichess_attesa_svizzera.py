# Orologic, Orolichess: l'attesa fra i turni di un torneo svizzero.
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5.6, UltraCode).

"""L'attesa di uno svizzero di Lichess, da cui si gioca (issue 57, tappa 6).

Solo nella finestra. Finche' si aspetta, l'area centrale di Orologic mostra il
torneo come mostra una partita: righe fisse da percorrere con le frecce, che
si riscrivono da sole ogni tanti secondi quanti ne dice il prompt, col cursore
che resta dov'era (Gabriele, 24 dicembre 2026). Dall'alto: il turno, le
partite ancora in corso, gli orologi dell'ultima quando ne resta una, quanto
manca al turno dopo, il posto e i punti, i vicini in classifica. In fondo la
riga breve, che la voce dice solo quando cambia lo stato del torneo.

Tre parti:
  Torneo         quello che si sa, letto da un filo suo: la rete non ferma mai
                 i tasti. passo() fa una lettura sola, la prima dovuta.
  UltimaPartita  una delle ultime partite del turno, seguita dal suo flusso.
  Schermo        le righe dell'area e la riga in fondo.

Quello che Lichess non dice, e come si rimedia (sorgente di Lichess e tappa 0,
23 e 24 dicembre 2026):
- L'ora del turno dopo c'e' solo a turno finito, e la scheda resta uguale fino
  a un minuto: nel rapid, dove fra due turni passa proprio un minuto, l'ora si
  legge pochi secondi prima. Il flusso dell'ultima partita ne dice subito la
  fine, e da li' si conta l'intervallo, che di serie e' un minuto nel rapid e
  cinque nel classico. Finche' si gioca, quello che manca al massimo e' la
  somma dei due orologi dell'ultima partita piu' l'intervallo. Per lo stesso
  ritardo si seguono le ultime tre: quando ne finiscono due insieme, la scheda
  lo direbbe un minuto dopo.
- Il flusso di una partita arriva con tre semimosse di ritardo: gli orologi
  veri segnano un po' meno di quelli mostrati, e il massimo resta un massimo.
  Con l'incremento e' soltanto una stima.
- La partita nuova la annuncia il flusso degli eventi, ma quando Lichess lo
  chiude l'annuncio arriva anche un minuto dopo: la si cerca anche fra le
  partite in corso.
- Il riposo non ha un evento: chi c'era quando il turno e' cominciato, non e'
  in pausa e non ha una partita, riposa.
- Il turno di una partita non e' scritto da nessuna parte: Lichess le manda in
  ordine di turno, e quelle di un turno nascono tutte insieme.
"""

import contextlib
import json
import math
import os
import sys
import threading
import time
import traceback

from GBUtils import Acusticator, enter_escape, key

from . import (
    config,
    cruscotto,
    lichess_eventi,
    lichess_svizzeri,
    lichess_tornei,
    modello_prompt,
    registro,
    rete,
    strato,
    tempo,
    ui,
)
from .board_utils import LARGHEZZA_BRAILLE
from .config import _

URL_CLASSIFICA = lichess_svizzeri.URL_RISULTATI
URL_PARTITE = "https://lichess.org/api/swiss/{id}/games?moves=false&tags=false&ongoing=true"
URL_DEL_GIOCATORE = "https://lichess.org/api/swiss/{id}/games?player={utente}&moves=false&tags=false"
URL_FLUSSO = "https://lichess.org/api/stream/game/{id}"

# Ogni quanti secondi si rilegge. La scheda viene quasi sempre dalla copia che
# Lichess tiene un minuto. La classifica manda cinquanta giocatori al secondo,
# e nei tornei grandi si chiede piu' di rado.
OGNI_QUANTO = {"in_corso": 10, "scheda": 20, "classifica": 60}
# Quando le letture dovute sono piu' d'una, prima la propria partita.
ORDINE_DELLE_LETTURE = ("in_corso", "scheda", "mie", "ultima", "classifica", "perche")
PAUSA_DELLA_CLASSIFICA = 20
# Attorno all'ora del turno la partita si cerca piu' spesso.
A_RIDOSSO = 3
PRIMA_DEL_TURNO, DOPO_IL_TURNO = 5, 60
# Dopo quanto, da un turno nuovo senza la propria partita, si chiede perche'.
ATTESA_DELL_ABBINAMENTO = 30
# Oltre questi secondi senza una lettura riuscita, si dice che i dati sono
# vecchi.
DATI_VECCHI = 90
# Quante partite si seguono insieme: Lichess ammette otto flussi.
SEGUITE_AL_MASSIMO = 3
# Una partita caduta con la rete si riapre da sola, ma non piu' spesso.
FRA_DUE_RIAPERTURE = 30
# Il torneo che non c'e' piu': Lichess cancella quello annullato prima
# dell'inizio, e quello che non trova due giocatori.
LETTURE_DI_UN_CANCELLATO = 2
# Col prompt statico l'area si aggiorna lo stesso, perche' il conto alla
# rovescia non resti fermo.
INTERVALLO_COL_PROMPT_STATICO = 30
# A torneo finito Lichess ricalcola i punti: si aspetta un po', e si riprova.
ATTESA_DEI_RISULTATI = 5
TENTATIVI_DEI_RISULTATI = 3
# Le partite di un turno nascono insieme, e fra due turni passa almeno un
# minuto: questi millisecondi li separano. Oltre tante partite, l'elenco
# intero durerebbe troppo per sapere in che turno se n'e' giocata una.
FRA_DUE_TURNI = 20000
PARTITE_DA_LEGGERE = 600
# Un flusso senza mosse resta zitto: nel classico una mossa puo' durare molto.
SILENZIO_DEL_FLUSSO = 300
PAUSA_DEL_FLUSSO = 5
# A turno finito la scheda dice l'ora del turno dopo entro un minuto: oltre,
# l'ora la decide chi organizza, e la stima non vale piu'.
ATTESA_DELL_ORA = 80
# L'intervallo automatico di Lichess fra i turni (SwissForm.autoInterval).
INTERVALLO_FRA_I_TURNI = {"rapid": 60, "classical": 300}
# Quanti giocatori sopra e sotto il proprio posto.
VICINI = 2
# Il respiro del ciclo dell'attesa, in secondi: quanto aspetta un tasto.
RESPIRO = 0.2

SUONO_DELL_ULTIMA = "orologic_svizzero_ultima_partita"
SUONO_DI_FINE_TURNO = "orologic_svizzero_fine_turno"
SUONO_DEL_RIPOSO = "orologic_svizzero_riposo"


def _suona(preset):
    Acusticator.play(preset, volume=config.VOLUME)


_istante = lichess_svizzeri.istante


def _nome(giocatore):
    return ((giocatore or {}).get("user") or {}).get("name") or _("Anonimo")


class UltimaPartita:
    """Una delle ultime partite del turno, seguita dal suo flusso."""

    def __init__(self, partita, limite, ora=time.time):
        self.id = partita["id"]
        self.ora = ora
        giocatori = partita.get("players") or {}
        self.nomi = {colore: _nome(giocatori.get(colore)) for colore in ("white", "black")}
        self.tempi = {"white": float(limite), "black": float(limite)}
        # Di chi e' l'orologio che corre, e da quando valgono i tempi.
        self.corre = None
        self.da_quando = ora()
        self.finita = False
        self._viste = 0
        self._della_ripresa = 0
        self._ferma = threading.Event()
        self._risposta = None

    def ripresa(self):
        """Un collegamento nuovo: Lichess rimanda tutto dalla prima mossa."""
        self._della_ripresa = 0

    def riga(self, dati):
        """Una riga del flusso: la descrizione della partita, una posizione
        coi tempi, o la descrizione finale. Le posizioni gia' viste, che
        tornano a ogni ripresa, non si contano: farebbero ripartire l'orologio
        dall'ultima mossa."""
        if not isinstance(dati, dict):
            return
        if dati.get("wc") is not None and dati.get("bc") is not None:
            self._della_ripresa += 1
            if self._della_ripresa <= self._viste:
                return
            self._viste = self._della_ripresa
            self.tempi = {"white": float(dati["wc"]), "black": float(dati["bc"])}
            campi = str(dati.get("fen") or "").split()
            # Il flusso e' indietro di tre semimosse: adesso tocca a chi ha
            # fatto la mossa di questa riga, non a chi deve seguirla.
            self.corre = "black" if campi[1:2] == ["w"] else "white"
            self.da_quando = self.ora()
        elif (dati.get("status") or {}).get("name") not in (None, "created", "started"):
            self.finita = True

    def orologi(self):
        """I tempi di adesso, (bianco, nero): al massimo questi."""
        passati = max(0.0, self.ora() - self.da_quando)
        return tuple(max(0.0, self.tempi[colore] - (passati if colore == self.corre else 0.0)) for colore in ("white", "black"))

    def restano(self):
        """I secondi che la partita puo' ancora durare, senza incremento."""
        return max(0.0, sum(self.tempi.values()) - max(0.0, self.ora() - self.da_quando))

    def segui(self):
        """Il lavoro del filo: il flusso, ripreso quando cade o tace."""
        while not self._ferma.is_set() and not self.finita:
            risposta, errore = rete.apri(URL_FLUSSO.format(id=self.id), timeout=SILENZIO_DEL_FLUSSO, accetta="application/x-ndjson")
            if not errore:
                self._risposta = risposta
                self.ripresa()
                try:
                    with risposta as flusso:
                        for riga in flusso:
                            if self._ferma.is_set() or self.finita:
                                break
                            if riga.strip():
                                self.riga(json.loads(riga))
                # Un flusso caduto o chiuso da smetti non fa cadere il filo:
                # si riprende, se serve ancora.
                except Exception:  # noqa: BLE001, S110
                    pass
                self._risposta = None
            if not self.finita:
                self._ferma.wait(PAUSA_DEL_FLUSSO)

    def parti(self):
        threading.Thread(target=self.segui, daemon=True, name="partita dello svizzero").start()
        return self

    def smetti(self):
        self._ferma.set()
        risposta = self._risposta
        if risposta is not None:
            from .lichess_app import _chiudi_senza_aspettare

            _chiudi_senza_aspettare(risposta)


class Torneo:
    """Quello che si sa del torneo. Le letture stanno in un filo loro; chi
    mostra legge i campi, che si sostituiscono sempre interi."""

    def __init__(self, scheda, token, username, ora=time.time):
        self.scheda = dict(scheda)
        self.id = scheda["id"]
        self.token = token
        self.username = username
        self.ora = ora
        self.classifica = []
        self.mia = None
        # La fase e il turno a cui risale la classifica.
        self.classifica_di = None
        # Le ultime partite del turno, quando sono poche: tutte quelle che
        # restavano.
        self.seguite = ()
        # La propria partita in corso, com'e' fra quelle in corso.
        self.partita = None
        # Quella rimasta aperta: la partita, e se la si e' lasciata apposta.
        self.lasciata = None
        self._riaperta_alle = -math.inf
        self._riviste = set()
        self.cancellato = False
        # Vero se in pausa ci si e' messi da qui: se no, e' stato Lichess.
        self.pausa_scelta = False
        self._non_trovato = 0
        # Il turno di cui si e' vista finire l'ultima partita, e quando.
        self.finito_alle = None
        # Turno per turno: l'identificativo della propria partita, o perche'
        # non si gioca, bye, late o absent, come lo scrive Lichess.
        self.giocate = {}
        self.saltati = {}
        # I file dei pezzi di partita salvati quando e' caduta la rete.
        self.pezzi = {}
        self.perche_senza_classifica = ""
        self.letto = ora()
        # Quello che il ciclo dell'attesa deve dire, in ordine.
        self.novita = []
        self._prossime = {"in_corso": 0.0, "scheda": ora() + OGNI_QUANTO["scheda"], "classifica": 0.0, "mie": 0.0, "ultima": 0.0, "perche": math.inf}
        # Quando il turno e' cominciato sotto gli occhi, e quando si sono
        # lette bene le partite in corso: servono a riconoscere il riposo.
        self._cominciato_alle = None
        self._cercata_alle = -math.inf
        # I punti alla fine di ogni turno.
        self._punti_di_fine = {}
        self._ferma = threading.Event()
        self._sospeso = threading.Event()

    # Quello che se ne ricava.

    @property
    def turno(self):
        return self.scheda.get("round", 0)

    @property
    def turni(self):
        return self.scheda.get("nbRounds", 0)

    @property
    def in_pausa(self):
        return bool((self.mia or {}).get("absent"))

    @property
    def incremento(self):
        return (self.scheda.get("clock") or {}).get("increment", 0)

    def intervallo(self):
        """I secondi fra due turni, se chi organizza non li ha cambiati."""
        return INTERVALLO_FRA_I_TURNI.get(lichess_tornei.cadenza(self.scheda), 60)

    @property
    def in_corso(self):
        """Le partite in corso nel turno: contate dai flussi, quando si
        seguono tutte, se no come le dice la scheda."""
        seguite = self.seguite
        return sum(not p.finita for p in seguite) if seguite else self.scheda.get("nbOngoing", 0)

    @property
    def ultima(self):
        """La sola partita rimasta, se la si segue."""
        rimaste = [p for p in self.seguite if not p.finita]
        return rimaste[0] if len(rimaste) == 1 else None

    def fase(self):
        """iscritto, turno, ultima, intervallo, finito o cancellato."""
        if self.cancellato:
            return "cancellato"
        stato = self.scheda.get("status")
        if stato == "finished":
            return "finito"
        if stato != "started":
            return "iscritto"
        if self.finito_alle and self.finito_alle[0] == self.turno:
            return "intervallo"
        in_corso = self.in_corso
        if not in_corso:
            return "intervallo"
        return "ultima" if in_corso == 1 else "turno"

    def prossimo_turno(self):
        """(secondi, certo) al turno dopo, o None se non si sa: l'ora la da'
        Lichess a turno finito; prima, o finche' la scheda non lo dice, si
        ricava."""
        ora = self.ora()
        fase, ultima = self.fase(), self.ultima
        if fase in ("finito", "cancellato"):
            return None
        quando = _istante((self.scheda.get("nextRound") or {}).get("at"))
        if fase == "iscritto":
            quando = quando or _istante(self.scheda.get("startsAt"))
        if quando is not None and fase in ("iscritto", "intervallo"):
            return max(0.0, quando - ora), True
        if self.turno >= self.turni:
            return None
        if fase == "intervallo" and self.finito_alle and self.finito_alle[0] == self.turno:
            if ora - self.finito_alle[1] > ATTESA_DELL_ORA and not self.scheda.get("nbOngoing"):
                return None
            return max(0.0, self.finito_alle[1] + self.intervallo() - ora), False
        if fase == "ultima" and ultima is not None:
            return ultima.restano() + self.intervallo(), False
        return None

    def turno_della_partita(self, id_partita):
        """Il turno di una propria partita: la scheda puo' essere vecchia di
        un minuto, e dire ancora il turno prima."""
        for turno, nota in self.giocate.items():
            if nota == id_partita:
                return turno
        gia_passato = self.turno in self.giocate or self.turno in self.saltati or self.fase() in ("iscritto", "intervallo")
        return self.turno + 1 if gia_passato else self.turno

    def vecchi(self):
        """Da quanti secondi Lichess non risponde, o 0 se risponde."""
        silenzio = self.ora() - self.letto
        return silenzio if silenzio > DATI_VECCHI else 0

    # Le letture.

    def passo(self):
        """Fa la prima lettura dovuta; falso se non ce n'e'."""
        adesso = self.ora()
        self._guarda_le_seguite()
        for nome in ORDINE_DELLE_LETTURE:
            if self._prossime[nome] <= adesso:
                getattr(self, f"_leggi_{nome}")()
                return True
        return False

    def _fra(self, nome, secondi):
        self._prossime[nome] = self.ora() + secondi

    def _subito(self, *nomi, fra=0.0):
        for nome in nomi:
            self._prossime[nome] = min(self._prossime[nome], self.ora() + fra)

    def _guarda_le_seguite(self):
        """Finite tutte le partite seguite, il turno e' finito, prima che lo
        dica la scheda, che e' in ritardo."""
        if self.seguite and all(p.finita for p in self.seguite):
            self._turno_finito()

    def _turno_finito(self):
        self.finito_alle = (self.turno, self.ora())
        self._lascia_le_seguite()
        self._subito("scheda")
        self._subito("classifica", fra=2)

    def _lascia_le_seguite(self):
        seguite, self.seguite = self.seguite, ()
        for partita in seguite:
            partita.smetti()

    def _leggi_scheda(self):
        self._fra("scheda", OGNI_QUANTO["scheda"])
        nuova, errore = rete.leggi_json(lichess_svizzeri.URL_TORNEO.format(id=self.id))
        # Due volte di fila non trovato: il torneo non c'e' piu', e non e' la
        # rete che manca.
        self._non_trovato = self._non_trovato + 1 if getattr(errore, "codice", None) == 404 else 0
        if self._non_trovato >= LETTURE_DI_UN_CANCELLATO:
            self.cancellato = True
        if errore or not isinstance(nuova, dict):
            return
        self.letto = self.ora()
        # Una copia piu' vecchia di quella che si ha non fa tornare indietro.
        if nuova.get("round", 0) < self.turno and nuova.get("status") != "finished":
            return
        nuova.setdefault("id", self.id)
        if nuova.get("status") == "finished" and self.lasciata is not None:
            # Prima che l'attesa si chiuda si guarda se la partita rimasta
            # aperta e' finita: va detta e salvata anche lei.
            self._leggi_in_corso()
        prima, self.scheda = self.scheda, nuova
        if nuova.get("round", 0) > prima.get("round", 0):
            self._lascia_le_seguite()
            self._cominciato_alle = self.ora()
            self._subito("in_corso")
            self._subito("classifica", fra=2)
            self._fra("perche", ATTESA_DELL_ABBINAMENTO)
            # Appena cominciato, l'elenco delle partite puo' avere ancora solo
            # quelle dei turni prima, e il turno sembrerebbe finito.
            self._fra("ultima", ATTESA_DELL_ABBINAMENTO)
        elif self.seguite and nuova.get("nbOngoing", 0) < self.in_corso:
            # La scheda e' sempre in ritardo sui flussi: se ne conta di meno,
            # un flusso non ha detto la fine.
            self._lascia_le_seguite()
            self._subito("ultima", "classifica")
            if not nuova.get("nbOngoing"):
                self._turno_finito()
        elif prima.get("nbOngoing") and not nuova.get("nbOngoing"):
            self._subito("classifica", fra=2)

    def _attorno_al_turno(self):
        """Vero nei secondi attorno all'inizio previsto di un turno."""
        quando = _istante((self.scheda.get("nextRound") or {}).get("at"))
        if quando is None and self.scheda.get("status") == "created":
            quando = _istante(self.scheda.get("startsAt"))
        if quando is None and self.finito_alle and self.finito_alle[0] == self.turno:
            quando = self.finito_alle[1] + self.intervallo()
        return quando is not None and -PRIMA_DEL_TURNO <= self.ora() - quando <= DOPO_IL_TURNO

    def _leggi_in_corso(self):
        from .lichess_app import leggi_le_partite_attive

        partite, errore = leggi_le_partite_attive(self.token)
        self._fra("in_corso", A_RIDOSSO if self._attorno_al_turno() else OGNI_QUANTO["in_corso"])
        if errore or partite is None or self._sospeso.is_set():
            return
        self._cercata_alle = self.ora()
        self.partita = next((p for p in partite if p.get("swissId") == self.id), None)
        self._guarda_la_lasciata()

    def _guarda_la_lasciata(self):
        """La partita rimasta aperta, a lettura riuscita. Caduta con la rete,
        si riapre appena Lichess la elenca di nuovo: l'orologio corre. Finita
        mentre non la si guardava, si riapre una volta per il risultato e per
        salvarla."""
        if self.lasciata is None:
            return
        partita, apposta = self.lasciata
        if self.partita is None or self.partita["gameId"] != partita["gameId"]:
            self.lasciata = None
            # Una volta sola: se il risultato non si legge, non si insiste.
            if partita["gameId"] not in self._riviste:
                self._riviste.add(partita["gameId"])
                self.novita.append(("lasciata_finita", partita))
        elif not apposta and self.ora() - self._riaperta_alle >= FRA_DUE_RIAPERTURE:
            self._riaperta_alle = self.ora()
            self.lasciata = None
            self.novita.append(("collegamento_tornato", self.partita))

    def _leggi_classifica(self):
        """Vero se la classifica e' arrivata."""
        self._fra("classifica", OGNI_QUANTO["classifica"])
        if self.scheda.get("status") == "created":
            return False
        inizio = self.ora()
        giocatori, errore = rete.leggi_righe_json(URL_CLASSIFICA.format(id=self.id))
        durata = max(0.0, self.ora() - inizio)
        self._fra("classifica", max(OGNI_QUANTO["classifica"], durata * PAUSA_DELLA_CLASSIFICA))
        if errore or not giocatori:
            self.perche_senza_classifica = errore or ""
            return False
        era_in_pausa, prima = self.in_pausa, self.mia
        self.classifica = sorted(giocatori, key=lambda g: g.get("rank", 0))
        self.mia = lichess_svizzeri.il_giocatore(self.classifica, self.username)
        self.classifica_di = (self.fase(), self.turno)
        if self.mia is not None and self.fase() == "intervallo":
            self._punti_di_fine[self.turno] = self.mia.get("points", 0)
        if prima is not None and self.in_pausa and not era_in_pausa and not self.pausa_scelta:
            self.novita.append(("in_pausa", self.turno))
        return True

    def _leggi_mie(self):
        """Le proprie partite gia' giocate, una volta, entrando. Se sono
        tante quanti i turni, ognuna e' di uno."""
        self._fra("mie", math.inf)
        if self.scheda.get("status") == "created":
            return
        partite, errore = rete.leggi_righe_json(URL_DEL_GIOCATORE.format(id=self.id, utente=self.username))
        if errore:
            self._fra("mie", ATTESA_DELL_ABBINAMENTO)
        elif len(partite) == self.turno:
            self.giocate = {turno: partita.get("id") for turno, partita in enumerate(partite, 1)} | self.giocate

    def _leggi_perche(self):
        """Perche' nel turno appena cominciato non si gioca: la pausa, o il
        riposo. Se le partite in corso non si sono potute leggere non si dice
        niente, e si riprova: un riposo falso farebbe perdere la partita."""
        self._fra("perche", math.inf)
        if self.partita is not None or self.lasciata is not None or self.turno in self.giocate or self.fase() not in ("turno", "ultima"):
            return
        if self._cercata_alle < self._cominciato_alle or not self._leggi_classifica() or self.mia is None:
            self._fra("perche", ATTESA_DELL_ABBINAMENTO)
            return
        prima = self._punti_di_fine.get(self.turno - 1, 0 if self.turno == 1 else None)
        if self.in_pausa:
            motivo = "mia_pausa"
        elif prima is None or self.mia.get("points", 0) - prima >= 1:
            motivo = "bye"
        else:
            motivo = "nessuna"
        self.saltati[self.turno] = motivo
        self.novita.append((motivo, self.turno))

    def _leggi_ultima(self):
        """Quando nel turno restano poche partite, e la propria non c'e', le
        trova e comincia a seguirle."""
        self._fra("ultima", OGNI_QUANTO["scheda"])
        poche = self.fase() in ("turno", "ultima") and self.in_corso <= SEGUITE_AL_MASSIMO
        if not poche or self.seguite or self.partita is not None or self.lasciata is not None:
            self._fra("ultima", 1)
            return
        partite, errore = rete.leggi_righe_json(URL_PARTITE.format(id=self.id))
        if errore:
            return
        aperte = [p for p in partite if p.get("status") in ("created", "started")]
        if not aperte:
            # La scheda e' in ritardo: il turno e' gia' finito.
            if partite:
                self._turno_finito()
        elif len(aperte) <= SEGUITE_AL_MASSIMO and not self._non_si_legge():
            limite = (self.scheda.get("clock") or {}).get("limit", 0)
            self.seguite = tuple(UltimaPartita(partita, limite, self.ora).parti() for partita in aperte)
            # L'elenco puo' durare secondi, e chi gioca intanto uscire: i
            # flussi appena partiti resterebbero aperti.
            if self._non_si_legge():
                self._lascia_le_seguite()

    def _non_si_legge(self):
        return self._ferma.is_set() or self._sospeso.is_set()

    # Il filo.

    def _lavora(self):
        while not self._ferma.is_set():
            try:
                fatto = not self._sospeso.is_set() and self.passo()
            # Una risposta di forma diversa non deve lasciare l'attesa senza
            # letture: il motivo va nel registro, e si riprova.
            except Exception:  # noqa: BLE001
                registro.scrivi("Attesa dello svizzero:\n" + traceback.format_exc())
                self._ferma.wait(PAUSA_DEL_FLUSSO)
                fatto = True
            if not fatto:
                self._ferma.wait(RESPIRO)

    def parti(self):
        threading.Thread(target=self._lavora, daemon=True, name="attesa dello svizzero").start()

    def smetti(self):
        self._ferma.set()
        self._lascia_le_seguite()

    def sospendi(self):
        """Durante la propria partita non si legge niente: un freno di
        Lichess fermerebbe anche le mosse."""
        self._sospeso.set()
        self.lasciata = None
        self._lascia_le_seguite()

    def riprendi(self, rimasta=None, apposta=False):
        """Di nuovo nell'attesa. rimasta e' la partita appena chiusa, se non
        e' finita: resta in corso finche' una lettura riuscita non dice il
        contrario, perche' g la riapra anche senza rete."""
        self.partita = rimasta
        self.lasciata = None if rimasta is None else (rimasta, apposta)
        self.letto = self.ora()
        self._subito("in_corso", "scheda", "ultima")
        self._subito("classifica", fra=1)
        self._sospeso.clear()


# Le righe.


def a_blocchi(primo, secondo):
    """Due informazioni sulla stessa riga. Se insieme non stanno nelle
    quaranta celle della barra, la seconda comincia dalla quarantunesima."""
    if len(primo) + 1 + len(secondo) <= LARGHEZZA_BRAILLE:
        return f"{primo} {secondo}"
    celle = math.ceil((len(primo) + 1) / LARGHEZZA_BRAILLE) * LARGHEZZA_BRAILLE
    return primo.ljust(celle) + secondo


def _minuti(secondi):
    """Un tempo massimo a parole, in minuti interi per eccesso: coi secondi
    la riga cambierebbe di continuo per dire la stessa cosa."""
    return tempo.parlato(max(1, math.ceil(secondi / 60)) * 60)


def _col_tempo(frase, t):
    """Una frase col suo tempo in fondo, a blocchi. Dove la traduzione lo
    mette in mezzo, resta com'e'."""
    prima, _segnaposto, dopo = frase.partition("{t}")
    return frase.format(t=t) if dopo.strip() else a_blocchi(prima.rstrip(), t)


def _turno_di(torneo):
    return _("turno {t} di {n}").format(t=torneo.turno, n=torneo.turni)


def _partite_in_corso(n):
    return _("1 partita in corso") if n == 1 else _("{n} partite in corso").format(n=n)


def riga_del_prossimo_turno(torneo):
    """Quanto manca al turno dopo, o alla fine del torneo mentre si gioca
    l'ultima partita dell'ultimo turno; None se non si puo' dire."""
    prossimo = torneo.prossimo_turno()
    ultima = torneo.ultima
    if prossimo is None and ultima is not None and torneo.turno >= torneo.turni:
        frase = _("Fine del torneo: circa fra {t}") if torneo.incremento else _("Fine del torneo: al massimo fra {t}")
        return _col_tempo(frase, _minuti(ultima.restano()))
    if prossimo is None:
        return None
    secondi, certo = prossimo
    if certo:
        return _col_tempo(_("Prossimo turno: fra {t}"), tempo.compatto(secondi))
    if torneo.fase() == "intervallo":
        return _col_tempo(_("Prossimo turno: circa fra {t}"), tempo.compatto(secondi))
    if torneo.incremento:
        return _col_tempo(_("Prossimo turno: circa fra {t}"), _minuti(secondi))
    return _col_tempo(_("Prossimo turno: al massimo fra {t}"), _minuti(secondi))


def riga_del_posto(torneo):
    mia = torneo.mia
    if mia is None:
        return None
    riga = _("Posto {r} di {n}, {punti}").format(
        r=mia.get("rank", "?"), n=len(torneo.classifica), punti=lichess_svizzeri.punti_a_parole(mia.get("points", 0))
    )
    return f"{riga}, {_('in pausa')}" if mia.get("absent") else riga


def righe_del_torneo(torneo):
    """Le righe dello stato, come coppie (sezione, testo): il torneo; il
    turno, con le partite in corso, l'ultima e quanto manca al prossimo; il
    posto. Tre sezioni, perche' quando una riga nasce o sparisce il cursore
    resti sull'informazione che si leggeva."""
    fase, ultima = torneo.fase(), torneo.ultima
    nome = f"{torneo.scheda.get('name', '?')} {lichess_tornei._orologio(torneo.scheda)},"
    righe = []
    if fase == "iscritto":
        righe.append(("torneo", a_blocchi(nome, lichess_svizzeri._turni(torneo.turni))))
        righe.append(("turno", _("Iscritti: {n}").format(n=torneo.scheda.get("nbPlayers", 0))))
        prossimo = torneo.prossimo_turno()
        if prossimo is not None:
            righe.append(("turno", _col_tempo(_("Primo turno: fra {t}"), tempo.compatto(prossimo[0]))))
    else:
        righe.append(("torneo", a_blocchi(nome, _turno_di(torneo))))
        if fase == "intervallo":
            righe.append(("turno", _("Turno {t} finito").format(t=torneo.turno)))
        elif fase not in ("finito", "cancellato"):
            righe.append(("turno", _("Partite in corso: {n}").format(n=torneo.in_corso)))
        if fase == "ultima" and ultima is not None:
            bianco, nero = ultima.orologi()
            orologi = a_blocchi(
                _("Ultima: {nome} {tempo},").format(nome=ultima.nomi["white"], tempo=tempo.compatto(bianco)),
                f"{ultima.nomi['black']} {tempo.compatto(nero)}",
            )
            righe.append(("turno", orologi))
        righe += [(sezione, riga) for sezione, riga in (("turno", riga_del_prossimo_turno(torneo)), ("posto", riga_del_posto(torneo))) if riga]
    if torneo.partita is not None:
        righe.append(("posto", _("La tua partita e' in corso: g la riprende")))
    silenzio = torneo.vecchi()
    if silenzio:
        righe.append(("posto", _("Lichess non risponde da {t}").format(t=_minuti(silenzio))))
    return righe


def _vicini(torneo):
    # Il filo delle letture cambia classifica e posto uno dopo l'altro: si
    # cerca per nome, e si lavora su quello che si e' preso.
    classifica, mia = torneo.classifica, torneo.mia
    if mia is None:
        return []
    posto = next((i for i, g in enumerate(classifica) if g.get("username") == mia.get("username")), None)
    if posto is None:
        return []
    inizio = max(0, min(posto - VICINI, len(classifica) - 2 * VICINI - 1))
    return classifica[inizio : inizio + 2 * VICINI + 1]


def righe_dei_vicini(torneo):
    """La parte di classifica che riguarda chi gioca: lui, e i due sopra e i
    due sotto. Senza lo spareggio, che si legge nella classifica intera: cosi'
    una riga sta quasi sempre in quaranta celle."""
    righe = []
    for giocatore in _vicini(torneo):
        riga = _("{nome}, {punti}, Elo {elo}").format(
            nome=giocatore.get("username", "?"),
            punti=lichess_svizzeri.punti_a_parole(giocatore.get("points", 0)),
            elo=giocatore.get("rating", "?"),
        )
        righe.append(f"{giocatore.get('rank', '?')}. {riga}" + (f", {_('in pausa')}" if giocatore.get("absent") else ""))
    return righe


def righe_della_classifica(torneo):
    """La classifica intera dal primo, fin dove la mostra anche la scheda; i
    propri vicini in fondo, se stanno oltre."""
    prime = torneo.classifica[: lichess_tornei.POSTI_IN_CLASSIFICA]
    da_mostrare = [*prime, *(g for g in _vicini(torneo) if g not in prime)]
    righe = [f"{g.get('rank', '?')}. {lichess_svizzeri.riga_classifica(g)}" for g in da_mostrare]
    return righe or [_("La classifica e' ancora vuota.")]


def comandi():
    """I tasti dell'attesa, come coppie (tasto, riga dell'aiuto)."""
    return [
        ("c", _("c: tutta la classifica, o solo i tuoi vicini")),
        ("s", _("s: la scheda del torneo, o di nuovo la classifica")),
        ("g", _("g: riprendi la tua partita in corso nel torneo")),
        ("?", _("?: l'aiuto dell'attesa, o di nuovo la classifica")),
    ]


def righe_dell_aiuto():
    return [
        _("A ogni turno la partita si apre qui da sola."),
        *[riga for _tasto, riga in comandi()],
        _("INVIO: aggiorna le righe adesso"),
        _("ESC: esci dall'attesa; a torneo iniziato chiede se metterti in pausa"),
        _("Gli orologi dell'ultima partita arrivano con tre semimosse di ritardo: quelli veri segnano un po' meno."),
    ]


def _riga_dell_ultima(torneo, prossimo, davanti):
    """La riga in fondo mentre si gioca l'ultima partita del turno: entro
    quanto comincia il prossimo, o finisce il torneo."""
    ultima = torneo.ultima
    if ultima is None:
        return davanti + _("Turno {t} di {n}, ultima partita").format(t=torneo.turno, n=torneo.turni)
    if prossimo:
        frase = _("turno {t} circa fra {tempo}") if torneo.incremento else _("turno {t} entro {tempo}")
        quando = frase.format(t=torneo.turno + 1, tempo=_minuti(prossimo[0]))
    else:
        frase = _("fine circa fra {tempo}") if torneo.incremento else _("fine entro {tempo}")
        quando = frase.format(tempo=_minuti(ultima.restano()))
    return a_blocchi(davanti + _("Ultima partita:"), quando)


def riga_breve(torneo):
    """La riga in fondo, quella su cui resta il cursore."""
    fase = torneo.fase()
    prossimo = torneo.prossimo_turno()
    in_pausa = torneo.in_pausa and fase not in ("finito", "cancellato")
    if fase == "ultima":
        return _riga_dell_ultima(torneo, prossimo, _("In pausa.") + " " if in_pausa else "")
    if fase == "finito":
        riga = _("Torneo finito.")
    elif fase == "cancellato":
        riga = _("Il torneo non c'e' piu'.")
    elif fase == "iscritto":
        riga = _("Inizia fra {t}").format(t=tempo.compatto(prossimo[0])) if prossimo and prossimo[0] >= 1 else _("Sta per cominciare")
    elif fase == "turno":
        riga = _("Turno {t} di {n}, {partite}").format(t=torneo.turno, n=torneo.turni, partite=_partite_in_corso(torneo.in_corso))
    elif torneo.turno >= torneo.turni:
        riga = _("Ultimo turno finito, aspetto la classifica")
    elif prossimo and prossimo[1] and prossimo[0] < 1:
        riga = _("Turno {t}: sta per cominciare").format(t=torneo.turno + 1)
    elif prossimo and prossimo[1]:
        riga = _("Turno {t} fra {tempo}").format(t=torneo.turno + 1, tempo=tempo.compatto(prossimo[0]))
    elif prossimo and prossimo[0] >= 1:
        riga = _("Turno {t} circa fra {tempo}").format(t=torneo.turno + 1, tempo=tempo.compatto(prossimo[0]))
    else:
        riga = _("Turno {t} finito, aspetto il prossimo").format(t=torneo.turno)
    return _("In pausa. {riga}").format(riga=riga) if in_pausa else riga


class Schermo:
    """L'area centrale durante l'attesa. Le righe si rifanno ogni tanti
    secondi quanti ne chiede il prompt, e subito quando cambia lo stato del
    torneo, quando arriva quello che mancava, o quando si preme un tasto. Col
    prompt statico, ogni mezzo minuto."""

    def __init__(self, torneo, ora=time.monotonic):
        self.torneo = torneo
        self.ora = ora
        self.vista = "vicini"
        self.righe = []
        # La riga in fondo com'e' scritta, e quando la si e' riscritta.
        self.riga = ""
        self._riscritta = 0.0
        self._scritte = None
        self._forma = None
        self._arrivato = None

    def dati(self):
        """Il fornitore del cruscotto: lo chiama la finestra, dal suo filo."""
        return cruscotto.dati_pronti(self.righe)

    def forma(self):
        """Quello per cui la voce dice la riga in fondo. Il conto delle
        partite e i secondi no: cambiano di continuo."""
        torneo = self.torneo
        prossimo = torneo.prossimo_turno()
        return (torneo.fase(), torneo.turno, torneo.in_pausa, bool(prossimo and prossimo[1]))

    def arrivato(self):
        """Quello che arriva dopo un cambio di stato, e che si mostra subito
        ma senza dirlo: la classifica di adesso, l'ultima partita, la propria
        rimasta aperta."""
        torneo = self.torneo
        return (torneo.classifica_di, torneo.ultima is not None, torneo.partita is not None)

    def cambia_vista(self, vista):
        """La parte bassa dell'area: la vista chiesta, o i vicini in
        classifica se c'era gia'. Restituisce quella di adesso."""
        self.vista = "vicini" if self.vista == vista else vista
        return self.vista

    def _righe(self):
        torneo = self.torneo
        righe = righe_del_torneo(torneo)
        if self.vista == "classifica":
            seguono = righe_della_classifica(torneo)
        elif self.vista == "scheda":
            seguono = lichess_svizzeri.righe_scheda(torneo.scheda, io=torneo.mia or lichess_svizzeri.NON_SI_SA, connesso=True, dal_vivo=True)
        elif self.vista == "aiuto":
            seguono = righe_dell_aiuto()
        else:
            seguono = righe_dei_vicini(torneo)
        return [*righe, *((self.vista, riga) for riga in seguono)]

    def _rinfresca(self):
        """La riga in fondo, scritta e mandata al braille ma non annunciata."""
        with strato.rinfresco():
            lichess_tornei._scrivi_riga(self.riga)

    def aggiorna(self, subito=False):
        """Rifa' le righe se e' ora. Vero se lo stato del torneo e' cambiato
        dall'ultima volta. La riga in fondo si riscrive ogni secondo com'e':
        un messaggio, anche di un altro filo, la lascia vuota."""
        adesso = self.ora()
        forma = self.forma()
        cambiata = forma != self._forma
        arrivato = self.arrivato()
        intervallo = modello_prompt.intervallo() or INTERVALLO_COL_PROMPT_STATICO
        scaduto = self._scritte is None or adesso - self._scritte >= intervallo
        if not (subito or cambiata or scaduto or arrivato != self._arrivato):
            if adesso - self._riscritta >= 1:
                self._riscritta = adesso
                self._rinfresca()
            return False
        self.righe = self._righe()
        self.riga = riga_breve(self.torneo)
        self._scritte = self._riscritta = adesso
        self._forma, self._arrivato = forma, arrivato
        if cambiata:
            lichess_tornei._scrivi_riga(self.riga)
        else:
            self._rinfresca()
        return cambiata


# Il ciclo.


def _dici(testo):
    """Una riga sopra quella in fondo: nell'area va fra i messaggi."""
    ui.pulisci_riga()
    sys.stdout.write(testo + "\n")
    sys.stdout.flush()


def _suona_il_cambio(prima, adesso):
    """I due suoni dell'attesa, quando lo stato cambia mentre si aspetta:
    resta una partita sola, il turno e' finito."""
    if prima is None or prima[:2] == adesso[:2]:
        return
    if adesso[0] == "ultima":
        _suona(SUONO_DELL_ULTIMA)
    elif adesso[0] == "intervallo":
        _suona(SUONO_DI_FINE_TURNO)


def _di_le_novita(torneo):
    """Dice quello che i fili hanno scoperto. Restituisce la partita da
    riaprire, se ce n'e' una."""
    rimandate = []
    try:
        return _la_prima_da_riaprire(torneo, rimandate)
    finally:
        torneo.novita[:0] = rimandate


def _la_prima_da_riaprire(torneo, rimandate):
    while torneo.novita:
        cosa, turno = torneo.novita.pop(0)
        if cosa == "lasciata_finita" and torneo.partita is not None:
            # Prima la partita del turno nuovo, che ha l'orologio che corre.
            rimandate.append((cosa, turno))
            continue
        if cosa == "bye":
            _suona(SUONO_DEL_RIPOSO)
            _dici(_("Turno {t}: riposi, e prendi un punto.").format(t=turno))
        elif cosa in ("lasciata_finita", "collegamento_tornato"):
            _dici(
                _("La partita che avevi lasciato e' finita: la riapro per il risultato.")
                if cosa == "lasciata_finita"
                else _("Il collegamento con Lichess e' tornato: riapro la tua partita.")
            )
            # Qui turno e' la partita.
            return turno
        elif cosa == "in_pausa":
            _dici(_("Lichess ti ha messo in pausa. Per rientrare esci, e scegli attesa nella scheda del torneo."))
        elif cosa == "mia_pausa":
            _dici(_("Turno {t}: sei in pausa, e non giochi.").format(t=turno))
        else:
            _dici(_("Turno {t}: Lichess non ti ha abbinato.").format(t=turno))
    return None


def _gioca(torneo, partita, da_rivedere, annunciata):
    """Apre la partita del turno e, quando finisce, la mette da parte per le
    domande sui tempi e il resoconto, che si fanno a torneo finito."""
    from . import lichess_board

    id_partita = partita["gameId"]
    turno = torneo.turno_della_partita(id_partita)
    # Il suono lo fa gia' l'avviso di Lichess, se e' arrivato per primo.
    if not lichess_eventi.gia_vista(id_partita) and not annunciata:
        _suona("orologic_torneo_abbinamento")
    avversario = (partita.get("opponent") or {}).get("username")
    if avversario:
        frase = _("Turno {t}: giochi col Bianco contro {u}.") if partita.get("color") == "white" else _("Turno {t}: giochi col Nero contro {u}.")
        _dici(frase.format(t=turno, u=avversario))
    else:
        _dici(_("Hai una partita in corso nel torneo: la riapro."))
    torneo.giocate[turno] = id_partita
    torneo.sospendi()
    rimasta, apposta = partita, True
    try:
        stato = lichess_board.play_game(id_partita, torneo.token, torneo.username, svizzero=torneo.id, domande=False)
        if getattr(stato, "winner", None) is not None:
            rimasta = None
        else:
            # Quella che Lichess rifiuta, o di una variante che Orologic non
            # conosce, non si riapre da sola, nemmeno per il risultato.
            impossibile = getattr(stato, "rifiutata", False) or getattr(stato, "variante_non_giocabile", False)
            if impossibile:
                torneo._riviste.add(id_partita)
            apposta = getattr(stato, "lasciata", False) or impossibile
    finally:
        torneo.riprendi(rimasta, apposta)
    if rimasta is not None:
        # Il pezzo salvato quando e' caduta la rete, che la partita finita
        # sostituira'.
        if getattr(stato, "percorso_pgn", None):
            torneo.pezzi.setdefault(id_partita, []).append(stato.percorso_pgn)
        _dici(_("La partita continua su Lichess: g la riprende."))
        return
    intera = getattr(stato, "percorso_pgn", None)
    for pezzo in torneo.pezzi.pop(id_partita, []) if intera else ():
        if pezzo != intera:
            with contextlib.suppress(OSError):
                os.remove(pezzo)
    if len(stato.move_history) > lichess_board.SEMIMOSSE_NON_SALVATE:
        da_rivedere[turno] = stato


def _esci(torneo):
    """Le parole e la domanda di chi lascia l'attesa."""
    fase = torneo.fase()
    prossimo = torneo.prossimo_turno()
    if fase == "finito" or torneo.in_pausa:
        return
    # A ora passata il torneo e' cominciato, anche se la scheda non lo dice.
    if fase != "iscritto" or (prossimo and prossimo[0] <= 0):
        ui.svuota_tastiera()
        if enter_escape(_("\rVuoi metterti in pausa? Se resti iscritto, Lichess ti abbina anche quando non ci sei (INVIO pausa, ESC resto iscritto)\r")):
            # Prima della richiesta: il filo legge la classifica per conto
            # suo, e direbbe che la pausa l'ha messa Lichess.
            torneo.pausa_scelta = True
            torneo.pausa_scelta = lichess_svizzeri.ritirati(torneo.scheda, torneo.token, dall_attesa=True)
            return
        _dici(_("Resti iscritto: Lichess ti abbina anche se non sei qui. Se non puoi giocare, mettiti in pausa dalla scheda del torneo."))
        return
    _dici(_("Resti iscritto: Lichess ti abbina anche se non sei qui. Se non puoi giocare, togli l'iscrizione dalla scheda del torneo."))


def _di_la_partita_rimasta(torneo):
    """A chi lascia l'attesa con una partita aperta, dove la ritrova."""
    if torneo.partita is not None:
        _dici(lichess_svizzeri.di_che_la_partita_continua())


def _ciclo(torneo, schermo, da_rivedere, partita=None, detto=None):
    """Aspetta e gioca. Restituisce finito o cancellato, quando lo e' il
    torneo, o uscito, quando chi gioca se ne va."""
    aperte = set()
    annunciata = partita is not None

    def mostra():
        strato.fornisci(schermo.dati, comandi(), esc="\x1b")

    mostra()
    if detto:
        _dici(detto)
    while True:
        if partita is None:
            partita = lichess_eventi.partita_di_torneo()
        if partita is None or partita.get("gameId") in aperte:
            partita = torneo.partita
        if partita is not None and partita.get("gameId") not in aperte:
            aperte.add(partita["gameId"])
            _gioca(torneo, partita, da_rivedere, annunciata)
            annunciata = False
            mostra()
        partita = _di_le_novita(torneo)
        if partita is not None:
            aperte.discard(partita["gameId"])
            annunciata = True
            continue
        prima = schermo._forma
        if schermo.aggiorna():
            _suona_il_cambio(prima, schermo._forma)
        if torneo.fase() in ("finito", "cancellato") and not (torneo.novita and torneo.partita is None):
            _di_la_partita_rimasta(torneo)
            return torneo.fase()
        tasto = key(attesa=RESPIRO).lower()
        if not tasto:
            continue
        if tasto in ("\x1b", "."):
            _esci(torneo)
            # Mentre si rispondeva il turno puo' essere cominciato, e
            # l'orologio corre: la partita si apre lo stesso.
            partita = lichess_eventi.partita_di_torneo() or torneo.partita
            if partita is not None and partita.get("gameId") not in aperte:
                _dici(_("Intanto il turno e' cominciato: apro la tua partita."))
                continue
            # E una caduta con la rete puo' essere tornata, o finita.
            partita = _di_le_novita(torneo)
            if partita is not None:
                aperte.discard(partita["gameId"])
                annunciata = True
                continue
            _di_la_partita_rimasta(torneo)
            return "uscito"
        if tasto == "\r":
            schermo.aggiorna(subito=True)
        elif tasto == "g":
            if torneo.partita is not None:
                aperte.discard(torneo.partita["gameId"])
                annunciata = True
            else:
                _dici(_("Non hai partite in corso nel torneo."))
        elif tasto in ("c", "s", "?"):
            vista = schermo.cambia_vista({"c": "classifica", "s": "scheda", "?": "aiuto"}[tasto])
            _dici(
                {
                    "classifica": _("Nell'area c'e' la classifica, dal primo."),
                    "scheda": _("Nell'area c'e' la scheda del torneo."),
                    "aiuto": _("Nell'area c'e' l'aiuto."),
                    "vicini": _("Nell'area ci sono i tuoi vicini in classifica."),
                }[vista]
            )
            schermo.aggiorna(subito=True)


# La fine del torneo.


def _mio_colore(partita, username):
    """white o black, o None se la partita non e' sua."""
    for colore, giocatore in (partita.get("players") or {}).items():
        if ((giocatore or {}).get("user") or {}).get("id") == username.lower():
            return colore
    return None


def elo_del_torneo(partite, username):
    """L'Elo prima e dopo il torneo, dalle proprie partite, o None se non si
    sa. Dopo e' prima piu' tutte le variazioni: l'Elo scritto nelle partite di
    uno svizzero resta quello dell'iscrizione, finche' non si apre la pagina
    del torneo sul sito (nella tappa 0 era 1645 in tutte e cinque). Una
    partita vinta contro chi non ha mai mosso non porta variazione."""
    miei = [p["players"][colore] for p in partite if (colore := _mio_colore(p, username))]
    miei = [giocatore for giocatore in miei if giocatore.get("rating") is not None]
    if not miei:
        return None
    prima = miei[0]["rating"]
    return prima, prima + sum(giocatore.get("ratingDiff") or 0 for giocatore in miei)


def punti_delle_partite(partite, username):
    """I punti fatti giocando."""
    return sum(0.5 if not p.get("winner") else p["winner"] == _mio_colore(p, username) for p in partite)


def turni_delle_partite(partite):
    """Il turno di ogni partita del torneo, {identificativo: turno}: Lichess
    le manda in ordine di turno, e quelle di un turno nascono insieme."""
    turni, turno, prima = {}, 0, -math.inf
    for partita in partite:
        nata = partita.get("createdAt", prima)
        turno += nata - prima > FRA_DUE_TURNI
        prima = nata
        turni[partita.get("id")] = turno
    return turni


def _turni_delle_mie(torneo, mie):
    """{turno: partita} delle proprie partite. Il turno lo si sa dall'attesa,
    o perche' si sono giocati tutti; se no lo dice l'elenco intero del torneo,
    quando non e' troppo lungo. Una partita senza turno sta in fondo, sotto
    None."""
    if len(mie) == torneo.turno:
        return dict(enumerate(mie, 1)), []
    noti = {identificativo: turno for turno, identificativo in torneo.giocate.items()}
    if any(p.get("id") not in noti for p in mie) and torneo.scheda.get("nbPlayers", 0) * torneo.turno <= 2 * PARTITE_DA_LEGGERE:
        tutte, errore = rete.leggi_righe_json(URL_PARTITE.format(id=torneo.id))
        turni = {} if errore else turni_delle_partite(tutte)
        if turni and max(turni.values()) == torneo.turno:
            noti = turni
    return {noti[p["id"]]: p for p in mie if p.get("id") in noti}, [p for p in mie if p.get("id") not in noti]


def _perche_non_giocati(torneo, mancanti, avanzano):
    """Il motivo dei turni senza una partita, dai punti che non vengono dal
    gioco: mezzo punto per il primo turno saltato, uno per ogni riposo.
    Quello che non si puo' sapere resta senza motivo."""
    motivi = {turno: motivo for turno, motivo in torneo.saltati.items() if turno in mancanti}
    if 1 in mancanti and 1 not in motivi and avanzano % 1:
        motivi[1] = "late"
        avanzano -= 0.5
    avanzano -= sum(motivo == "bye" for motivo in motivi.values())
    incerti = [turno for turno in mancanti if turno not in motivi]
    if incerti and avanzano == len(incerti):
        motivi.update(dict.fromkeys(incerti, "bye"))
    return motivi


def riga_della_partita(turno, partita, username):
    """Com'e' andata una propria partita."""
    colore = _mio_colore(partita, username)
    bianco = colore == "white"
    vincitore = partita.get("winner")
    if not vincitore:
        frase = _("Turno {t}: patta col Bianco contro {u}") if bianco else _("Turno {t}: patta col Nero contro {u}")
    elif vincitore == colore:
        frase = _("Turno {t}: vinta col Bianco contro {u}") if bianco else _("Turno {t}: vinta col Nero contro {u}")
    else:
        frase = _("Turno {t}: persa col Bianco contro {u}") if bianco else _("Turno {t}: persa col Nero contro {u}")
    riga = frase.format(t=turno, u=_nome(partita["players"].get("black" if bianco else "white")))
    variazione = partita["players"][colore].get("ratingDiff") if partita.get("rated", True) else None
    return riga + (_(", Elo {v}").format(v=f"{variazione:+d}") if variazione is not None else "") + "."


def _righe_dei_turni(torneo, partite, con_la_classifica):
    """Una riga per turno, giocato o no."""
    mie = [p for p in partite if _mio_colore(p, torneo.username)]
    per_turno, senza_turno = _turni_delle_mie(torneo, mie)
    mancanti = [turno for turno in range(1, torneo.turno + 1) if turno not in per_turno]
    avanzano = (torneo.mia or {}).get("points", 0) - punti_delle_partite(mie, torneo.username) if con_la_classifica else 0
    motivi = _perche_non_giocati(torneo, mancanti, avanzano)
    frasi = {"bye": _("Turno {t}: riposo, 1 punto."), "late": _("Turno {t}: non c'eri ancora, mezzo punto.")}
    righe = []
    for turno in range(1, torneo.turno + 1):
        if turno in per_turno:
            righe.append(riga_della_partita(turno, per_turno[turno], torneo.username))
        elif turno in torneo.giocate and not senza_turno:
            # Chi organizza ha chiuso il torneo a partita in corso: Lichess
            # l'ha tolta dal turno.
            righe.append(_("Turno {t}: il torneo e' stato chiuso prima della fine della tua partita, che non conta.").format(t=turno))
        elif not senza_turno:
            righe.append(frasi.get(motivi.get(turno), _("Turno {t}: non hai giocato.")).format(t=turno))
    return righe + [riga_della_partita("?", partita, torneo.username) for partita in senza_turno]


def righe_del_riepilogo(torneo, partite, con_la_classifica=True):
    """Il riepilogo di fine torneo: posto e punti sul totale dei turni,
    l'Elo come a fine partita, e una riga per turno. Senza la classifica
    finale il posto e i punti di prima non si dicono: non sono quelli."""
    righe = []
    if torneo.mia is not None and con_la_classifica:
        righe.append(
            _("Il torneo e' finito: posto {r} di {n}, {punti} su {turni}, spareggio {s}.").format(
                r=torneo.mia.get("rank", "?"),
                n=len(torneo.classifica),
                punti=lichess_svizzeri.punti_a_parole(torneo.mia.get("points", 0)),
                turni=torneo.turni,
                s=f"{torneo.mia.get('tieBreak', 0):g}",
            )
        )
    else:
        righe.append(_("Il torneo e' finito."))
    if torneo.scheda.get("rated", True):
        elo = elo_del_torneo(partite or [], torneo.username)
        if elo:
            righe.append(_("Elo: da {prima} a {dopo}, {v}.").format(prima=elo[0], dopo=elo[1], v=f"{elo[1] - elo[0]:+d}"))
    return righe if partite is None else righe + _righe_dei_turni(torneo, partite, con_la_classifica)


def _risultati_finali(torneo):
    """La classifica finale e le proprie partite, con (letta, partite,
    motivo). Lichess dice che il torneo e' finito prima di aver ricalcolato i
    punti: si aspetta, e si riprova finche' ci sono almeno quelli delle
    partite e dei riposi che si sanno."""
    letta, partite, motivo = False, None, ""
    for _volta in range(TENTATIVI_DEI_RISULTATI):
        time.sleep(ATTESA_DEI_RISULTATI)
        letta = torneo._leggi_classifica() or letta
        nuove, motivo = rete.leggi_righe_json(URL_DEL_GIOCATORE.format(id=torneo.id, utente=torneo.username))
        if not motivo:
            partite = nuove
        if letta and partite is not None and torneo.mia is not None:
            riposi = sum(perche == "bye" for perche in torneo.saltati.values())
            if torneo.mia.get("points", 0) >= punti_delle_partite(partite, torneo.username) + riposi:
                break
    return letta, partite, motivo if partite is None else ""


def riepilogo(torneo):
    """Legge i dati finali e stampa il riepilogo, nell'area che scorre."""
    print(_("Leggo i risultati del torneo, aspetta qualche secondo."))
    letta, partite, motivo = _risultati_finali(torneo)
    for riga in righe_del_riepilogo(torneo, partite, letta):
        print(riga)
    if not letta:
        print(_("La classifica finale non e' arrivata. {motivo}").format(motivo=torneo.perche_senza_classifica).strip())
    if motivo:
        print(_("I tuoi turni non sono arrivati. {motivo}").format(motivo=motivo))


def rivedi(da_rivedere, token, username):
    """Le domande di fine partita e il resoconto, partita per partita: fra due
    turni il tempo e' poco, e si rimandano a quando si lascia l'attesa
    (Gabriele, 22 dicembre 2026)."""
    from . import lichess_board

    if not da_rivedere:
        return
    ui.svuota_tastiera()
    if len(da_rivedere) == 1:
        domanda = _("\rVuoi i tempi e il resoconto della tua partita? (INVIO per si', ESC per no)\r")
    else:
        domanda = _("\rVuoi i tempi e il resoconto delle tue {n} partite? (INVIO per si', ESC per no)\r").format(n=len(da_rivedere))
    if not enter_escape(domanda):
        return
    for turno, stato in sorted(da_rivedere.items()):
        print(_("Turno {t}: {bianco} contro {nero}.").format(t=turno, bianco=stato.white_player, nero=stato.black_player))
        lichess_board.domande_di_fine_partita(stato, token, username)
        if getattr(stato, "save_clock_times", False):
            lichess_board.riscrivi_coi_tempi(stato)


def _riletta(scheda):
    """La scheda di adesso: quella del menu puo' avere molti minuti, e
    l'attesa direbbe un turno gia' passato. Se non si legge, resta quella."""
    nuova, errore = rete.leggi_json(lichess_svizzeri.URL_TORNEO.format(id=scheda["id"]))
    if errore or not isinstance(nuova, dict):
        return scheda
    nuova.setdefault("id", scheda["id"])
    return nuova


def attesa(scheda, token, username, db, partita=None, detto=None):
    """L'attesa di uno svizzero, dall'iscrizione alla classifica finale.
    partita e' una propria partita gia' in corso, da riaprire subito; detto,
    una riga da dire entrando."""
    torneo = Torneo(scheda if partita else _riletta(scheda), token, username)
    schermo = Schermo(torneo)
    da_rivedere = {}
    lichess_eventi.avvia(token, username)
    lichess_eventi.entra_in_attesa(torneo.id)
    torneo.parti()
    try:
        with strato.partita():
            esito = _ciclo(torneo, schermo, da_rivedere, partita, detto)
    finally:
        torneo.smetti()
        lichess_eventi.esci_dall_attesa()
    ui.pulisci_riga()
    if esito == "finito":
        _suona("orologic_torneo_finito")
        riepilogo(torneo)
    elif esito == "cancellato":
        print(_("Il torneo non c'e' piu': Lichess o chi lo organizza l'ha cancellato."))
    rivedi(da_rivedere, token, username)


def dalla_partita(id_torneo, id_partita, token, username, db):
    """Riapre una partita di uno svizzero scelta in riprendi, e poi resta
    nell'attesa. Se il torneo non si legge, la partita si riapre da sola:
    l'orologio corre."""
    from . import lichess_board

    scheda, errore = rete.leggi_json(lichess_svizzeri.URL_TORNEO.format(id=id_torneo))
    if errore or not isinstance(scheda, dict):
        lichess_board.play_game(id_partita, token, username, svizzero=id_torneo)
        return
    scheda.setdefault("id", id_torneo)
    attesa(scheda, token, username, db, partita={"gameId": id_partita})
