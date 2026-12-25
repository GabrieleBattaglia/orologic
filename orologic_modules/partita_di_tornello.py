# Orologic, la partita di un torneo di Tornello: dall'incarico alla consegna.
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5.6, UltraCode).

"""La partita che arriva da Tornello (issue 115 di Tornello).

Il capo arbitro sceglie una partita del torneo in Tornello, e Orologic la
riceve gia' compilata: i giocatori, il turno, la cadenza. Qui si dice che
partita e', si trova l'orologio, si da' il via, e in fondo, dopo le domande di
sempre, si chiede se salvare in Tornello.

L'incarico arriva per due strade: come argomento, quando Tornello lancia
Orologic, o dallo SPORTELLO, quando Orologic e' gia' aperto e fermo al menu
principale. I file con cui i due si parlano stanno in incarico.py.

Una partita cosi' non tocca il salvataggio automatico, che e' uno solo, ne' i
nomi predefiniti della prossima partita, e il risultato non si perde: se
Orologic si chiude a partita finita, prima della risposta alla domanda, a
Tornello arriva lo stesso, come proposta da confermare.
"""

import ctypes
import sys
import time
import unicodedata

from GBUtils import Acusticator, key, menu

from . import (
    board_utils,
    clock,
    compat_chess,
    config,
    controlli,
    game_flow,
    incarico,
    registro,
    storage,
    strato,
    tempo,
    ui,
    version,
)
from .config import _

SPORTELLO = incarico.Sportello()
# Quanti secondi si aspetta che Tornello dica di avere ricevuto: ci guarda
# ogni secondo, e su un computer lento puo' avere altro da fare.
ATTESA_DELLA_RICEVUTA = 10.0
MUTEX_DI_TORNELLO = "Tornello"
# Il nome piu' lungo che la finestra degli orologi lascia scrivere.
LUNGHEZZA_DEL_NOME = 60
# La scelta di creare un orologio nuovo, fra quelli salvati.
CREA = object()


def nome_ridotto(nome):
    """Il nome di un torneo o di un orologio per il confronto: spazi,
    trattini bassi, maiuscole e accenti non contano, e Primavera2 e Primavera
    2 sono lo stesso nome (Gabriele, 25 dicembre 2026)."""
    lettere = unicodedata.normalize("NFKD", nome).casefold()
    return "".join(c for c in lettere if not c.isspace() and c != "_" and not unicodedata.combining(c))


def _suona_la_consegna():
    """Tre note che salgono: il risultato e' partito ed e' arrivato."""
    Acusticator(["g5", 0.07, -0.5, config.VOLUME, "c6", 0.07, 0, config.VOLUME, "e6", 0.16, 0.5, config.VOLUME], kind=1, adsr=[2, 10, 80, 20])


def porta_davanti(maniglia):
    """Il primo piano alla finestra di un altro programma, che riesce solo
    mentre Orologic e' davanti. Le prove la sostituiscono."""
    if not isinstance(maniglia, int) or maniglia <= 0 or sys.platform != "win32":
        return False
    user32 = ctypes.WinDLL("user32")
    user32.IsWindow.argtypes = user32.SetForegroundWindow.argtypes = [ctypes.c_void_p]
    return bool(user32.IsWindow(maniglia) and user32.SetForegroundWindow(maniglia))


def tornello_aperto():
    """Vero se un Tornello e' aperto: tiene un mutex col suo nome, che qui si
    guarda soltanto. Le prove la sostituiscono."""
    if sys.platform != "win32":
        return True
    kernel32 = ctypes.WinDLL("kernel32")
    kernel32.OpenMutexW.restype = ctypes.c_void_p
    kernel32.OpenMutexW.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_wchar_p]
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    # Il solo diritto di aspettarlo, SYNCHRONIZE.
    maniglia = kernel32.OpenMutexW(0x00100000, False, MUTEX_DI_TORNELLO)
    if not maniglia:
        return False
    kernel32.CloseHandle(maniglia)
    return True


def rifiuta(percorso):
    """La partita arrivata mentre Orologic e' occupato: Tornello lo dice."""
    incarico.rifiuta(percorso, incarico.OCCUPATO, version.VERSION)


def _perche_non_vale(codice):
    return {
        "formato": _("La partita viene da un Tornello di un'altra versione: aggiorna i due programmi."),
        "tempo": _("Il tempo del torneo non sta nei limiti degli orologi di Orologic."),
    }.get(codice, _("La partita mandata da Tornello non si legge."))


def arbitra(percorso):
    """La partita dell'incarico, dall'inizio alla consegna. Torna quando
    Orologic resta aperto, e il menu principale ricomincia; se l'arbitro
    sceglie di chiudere solleva SystemExit."""
    try:
        commissione = Commissione(incarico.leggi(percorso, version.VERSION))
    except incarico.NonValido as errore:
        print(_perche_non_vale(errore.codice))
        incarico.rifiuta(percorso, incarico.NON_VALIDO, version.VERSION)
        return
    if commissione.incarico.annullato:
        print(_("In Tornello questa partita e' stata annullata."))
        return
    try:
        presa = commissione.incarico.prendi(strato.maniglia())
    except OSError as errore:
        print(_("Non riesco a scrivere nella cartella di Tornello: {errore}").format(errore=errore))
        return
    if not presa:
        print(_("Questa partita e' gia' aperta in un altro Orologic."))
        return
    strato.titolo(commissione.titolo())
    try:
        # Una zona sola, dal riepilogo alla consegna, conto alla rovescia
        # compreso: comunque Orologic si chiuda, Tornello ha una risposta.
        # Quella del PGN, dentro la partita, resta di game_flow.
        with strato.salvataggio_d_emergenza(commissione.a_orologic_chiuso):
            orologio = commissione.prepara()
            if orologio is not None:
                game_flow.gioca_per_un_torneo(orologio, commissione.incarico.tag, commissione)
    finally:
        strato.titolo(None)


class Commissione:
    """La partita di Tornello mentre si gioca: game_flow le dice quando
    comincia, con lo stato della partita, e quando e' finita."""

    def __init__(self, commissionata):
        self.incarico = commissionata
        # Lo stato della partita, dal via in poi.
        self.stato = None

    # Prima del via.

    def titolo(self):
        """Il titolo della finestra, che lo screen reader legge quando
        Orologic viene davanti."""
        return _("Scacchiera {scacchiera}, {bianco} contro {nero}, Orologic").format(
            scacchiera=self.incarico.scacchiera, bianco=self.incarico.tag["White"], nero=self.incarico.tag["Black"]
        )

    def tempo_a_parole(self):
        minuti = tempo.parlato(self.incarico.secondi)
        if not self.incarico.incremento:
            return minuti
        return _("{t} piu' {i} di incremento").format(t=minuti, i=tempo.parlato(self.incarico.incremento))

    def _dove(self):
        """Torneo, turno e scacchiera, sulla stessa riga."""
        return _("{torneo}, turno {turno}, scacchiera {scacchiera}").format(
            torneo=self.incarico.torneo, turno=self.incarico.turno, scacchiera=self.incarico.scacchiera
        )

    def riepilogo(self):
        """Che partita e', una cosa per riga."""
        voluta = self.incarico
        righe = [_("Partita di un torneo di Tornello."), self._dove()]
        if voluta.contesto:
            righe.append(voluta.contesto)
        for tag_del_nome, tag_dell_elo, senza, con in (
            ("White", "WhiteElo", _("Bianco: {nome}"), _("Bianco: {nome}, Elo {elo}")),
            ("Black", "BlackElo", _("Nero: {nome}"), _("Nero: {nome}, Elo {elo}")),
        ):
            elo = voluta.tag[tag_dell_elo]
            forma = con if elo not in ("", "-", "?") else senza
            righe.append(forma.format(nome=voluta.tag[tag_del_nome], elo=elo))
        righe.append(_("Tempo: {tempo}").format(tempo=self.tempo_a_parole()))
        data, ora = voluta.programmazione.get("data"), voluta.programmazione.get("ora")
        if data:
            giorno = config.format_date_italian(data, include_time=False)
            righe.append(_("In programma: {giorno}, ore {ora}").format(giorno=giorno, ora=ora) if ora else _("In programma: {giorno}").format(giorno=giorno))
        if voluta.programmazione.get("sala"):
            righe.append(_("Sala: {sala}").format(sala=voluta.programmazione["sala"]))
        if voluta.programmazione.get("arbitro"):
            righe.append(_("Arbitro: {arbitro}").format(arbitro=voluta.programmazione["arbitro"]))
        return righe

    def prepara(self):
        """Il riepilogo, l'orologio e il via: l'orologio con cui si gioca, o
        None se l'arbitro ha rinunciato."""
        print("\n".join(self.riepilogo()))
        orologio = self._scegli_l_orologio()
        if orologio is not None:
            print(_("Orologio: {nome}, {tempo}").format(nome=orologio["name"], tempo=self._sommario(orologio)))
            # Un tasto rimasto da prima, o l'Invio di Tornello ancora giu',
            # non deve far partire gli orologi.
            strato.solo_i_tasti_nuovi()
            if ui.enter_escape(_("\rINVIO fa partire gli orologi, ESC rinuncia alla partita\r")):
                return orologio
        self._chiudi(incarico.RINUNCIA)
        print(_("Partita non cominciata: in Tornello resta da giocare."))
        return None

    # L'orologio.

    @staticmethod
    def _sommario(orologio):
        return ", ".join(controlli.sommario_fase(fase, "white") for fase in orologio["phases"])

    def _differenze(self, orologio):
        """Perche' l'orologio non ha il tempo del torneo; vuoto se ce l'ha."""
        return clock.differenze_dal_tempo(orologio, self.incarico.secondi, self.incarico.incremento)

    def _col_tempo(self, nome):
        """Il nome con la cadenza in coda, per quando quello del torneo e'
        gia' di un orologio con un altro tempo."""
        coda = f" {self.incarico.minuti}+{self.incarico.incremento}"
        return nome[: LUNGHEZZA_DEL_NOME - len(coda)].rstrip() + coda

    def _del_torneo(self, orologi):
        """Fra gli orologi, quello che si chiama come il torneo: prima il nome
        identico, poi quello che lo e' senza guardare spazi e maiuscole, poi
        quello col tempo in coda, che Orologic ha proposto lui."""
        torneo = self.incarico.torneo
        if not torneo:
            return None
        identico = next((o for o in orologi if o["name"] == torneo), None)
        if identico is not None:
            return identico
        # Il nome tagliato e' quello dell'orologio che ha creato Orologic,
        # quando il torneo ne ha uno piu' lungo dei campi.
        for nome in (torneo, self._nome_corto(), self._col_tempo(self._nome_corto())):
            simile = next((o for o in orologi if nome_ridotto(o["name"]) == nome_ridotto(nome)), None)
            if simile is not None:
                return simile
        return None

    def _nome_corto(self):
        """Il nome del torneo come sta nel campo della finestra degli orologi."""
        return self.incarico.torneo[:LUNGHEZZA_DEL_NOME].rstrip()

    def _nome_proposto(self, orologi):
        """Il nome per l'orologio nuovo: quello del torneo, o quello col tempo
        in coda se il primo, o uno che a orecchio e' lo stesso, e' gia' di un
        orologio con un altro tempo, e allora lo si dice."""
        nome = self._nome_corto()
        preso = next((o["name"] for o in orologi if nome_ridotto(o["name"]) == nome_ridotto(nome)), None)
        if preso is None:
            return nome
        proposto = self._col_tempo(nome)
        print(_("L'orologio {nome} ha un altro tempo: ne propongo uno di nome {proposto}.").format(nome=preso, proposto=proposto))
        return proposto

    def _scegli_l_orologio(self):
        """L'orologio salvato col nome del torneo, se il tempo e' lo stesso;
        se no la scelta fra quelli col tempo giusto, o uno nuovo. None se
        l'arbitro rinuncia."""
        orologi = storage.LoadDB().get("clocks", [])
        adatti = [orologio for orologio in orologi if not self._differenze(orologio)]
        suo = self._del_torneo(adatti)
        if suo is not None:
            return suo
        while True:
            if adatti:
                scelto = self._scegli_fra(adatti)
                if scelto is not CREA:
                    return scelto
            else:
                print(_("Nessun orologio salvato ha il tempo del torneo: se ne crea uno."))
            nuovo = strato.orologio_del_torneo(self._nome_proposto(orologi), self.incarico.secondi, self.incarico.incremento, self._differenze)
            if nuovo is not None or not adatti:
                return nuovo

    def _scegli_fra(self, adatti):
        """Un orologio fra quelli col tempo del torneo, CREA per uno nuovo, o
        None con Esc."""
        print(_("Nessun orologio col tempo del torneo si chiama come il torneo: scegline uno."))
        voci = {orologio["name"]: self._sommario(orologio) for orologio in adatti}
        # Un orologio che si chiamasse come la voce vince lui.
        voci.setdefault(_("Crea nuovo"), _("un orologio col tempo del torneo"))
        numerati = storage.LoadDB().get("menu_numerati", False)
        scelta = menu(voci, show=True, keyslist=True, p=_("\nScegli l'orologio: "), numbered=numerati, ordered=False)
        if scelta is None:
            return None
        return next((orologio for orologio in adatti if orologio["name"] == scelta), CREA)

    # Durante e dopo la partita: le chiama game_flow.

    def comincia(self, stato):
        """La partita sta per partire: nel cruscotto, fra le informazioni,
        dice di che torneo e'."""
        self.stato = stato
        stato.righe_in_piu = [riga for riga in (self._dove(), self.incarico.contesto) if riga]

    def _chiudi(self, motivo):
        """L'incarico finisce senza risultato; se il file non si scrive lo si
        dice, e Tornello se ne accorge quando Orologic si chiude."""
        try:
            self.incarico.chiudi(motivo)
        except OSError as errore:
            registro.scrivi(f"Incarico di Tornello, {motivo}: {errore}")
            print(_("Non riesco a scrivere nella cartella di Tornello: {errore}").format(errore=errore))

    @staticmethod
    def _pgn(stato):
        """Il PGN salvato a fine partita, che l'analisi non cambia; se non
        c'e' ancora, la partita com'e' adesso."""
        return getattr(stato, "testo_del_pgn", None) or board_utils.format_pgn_comments(compat_chess.testo_pgn(stato.pgn_game))

    def _consegna(self, stato, confermato):
        # Le mosse giocate, come nel PGN salvato: l'analisi manuale puo'
        # allungare la linea della partita dopo l'ultima mossa.
        return self.incarico.consegna(stato.pgn_game.headers["Result"], self._pgn(stato), len(stato.move_history), confermato)

    def a_orologic_chiuso(self):
        """Orologic si chiude prima della risposta, anche dal filo della
        finestra o con la sessione di Windows: un risultato vero arriva a
        Tornello come proposta non confermata (Gabriele, 25 dicembre 2026), se
        no l'incarico si chiude. Dopo una risposta gia' data non fa niente."""
        if self.stato is not None and self.stato.pgn_game.headers.get("Result") in incarico.RISULTATI:
            self._consegna(self.stato, confermato=False)
        else:
            self.incarico.chiudi(incarico.INTERROTTA)

    def a_partita_finita(self, stato):
        """Dopo le domande di fine partita: vuoi salvare in Tornello?"""
        risultato = stato.pgn_game.headers.get("Result")
        if risultato not in incarico.RISULTATI:
            self._chiudi(incarico.SENZA_RISULTATO)
            print(_("La partita e' senza risultato: a Tornello non arriva niente."))
            return
        while True:
            # Gli Esc premuti per fermare l'analisi non rispondono no.
            strato.solo_i_tasti_nuovi()
            if not ui.enter_escape(_("\rVuoi salvare in Tornello il risultato {risultato}? (INVIO per si', ESC per no)\r").format(risultato=risultato)):
                self._chiudi(incarico.NON_SALVATA)
                print(_("A Tornello non arriva niente: la partita li' resta senza risultato."))
                return
            try:
                self._consegna(stato, confermato=True)
                break
            except OSError as errore:
                registro.scrivi(f"Incarico di Tornello, consegna: {errore}")
                print(_("Non riesco a scrivere nella cartella di Tornello: {errore}").format(errore=errore))
        self._dopo_la_consegna(risultato)

    def _aspetta_la_ricevuta(self):
        """La ricevuta di Tornello, o None se non arriva in tempo. Si aspetta
        leggendo i tasti, che cosi' non restano per la domanda dopo, e la
        chiusura della finestra si sente subito."""
        scadenza = time.monotonic() + ATTESA_DELLA_RICEVUTA
        while time.monotonic() < scadenza and not self.incarico.annullato and tornello_aperto():
            ricevuta = self.incarico.ricevuta()
            if ricevuta is not None:
                return ricevuta
            key(attesa=0.1)
        return self.incarico.ricevuta()

    def _dopo_la_consegna(self, risultato):
        print(_("Consegno il risultato a Tornello."))
        ricevuta = self._aspetta_la_ricevuta()
        if ricevuta is not None:
            _suona_la_consegna()
            print(_("Il risultato {risultato} e' arrivato a Tornello.").format(risultato=risultato))
        elif self.incarico.annullato:
            print(_("In Tornello questa partita e' stata annullata: il risultato li' non entra. Il PGN resta in Orologic."))
        else:
            stato = _("Tornello non risponde") if tornello_aperto() else _("Tornello e' chiuso")
            print(_("{stato}: il risultato e' al sicuro, e lo trovera' quando lo riapri.").format(stato=stato))
        strato.solo_i_tasti_nuovi()
        chiudere = ui.enter_escape(_("\rINVIO chiude Orologic, ESC lo lascia aperto\r"))
        # In Tornello c'e' il risultato da confermare: si torna li' anche se
        # Orologic resta aperto.
        if ricevuta is not None:
            porta_davanti(ricevuta.get("finestra"))
        if chiudere:
            sys.exit(0)
