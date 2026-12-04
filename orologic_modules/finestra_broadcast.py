# Orologic: la finestra del Broadcast in locale.
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5.5, modalita' auto).

"""Broadcast in locale nella finestra, issue 84, parte B, voce del menu
Lichess (Gabriele, 3 dicembre 2026). La logica sta in broadcast.py.

In cima il catalogo: i mesi scaricati, le partite per anno e per soglia, e
quello che c'e' di nuovo su Lichess, che si controlla aprendo la finestra,
una volta per sessione; Scarica i mesi nuovi li porta qui, uno alla volta,
ed Esc ferma tenendo quelli completi. Poi la ricetta: soglia Elo per tutti
e due i giocatori, 2300 di serie, le lampo dichiarate da togliere, gli anni
e i commenti da togliere; la stima delle partite e del peso si rifa' a ogni
cambio. Estrai e apri nella ricerca PGN scrive il file della ricetta nella
cartella pgn e chiude la finestra verso la ricerca PGN; Esc ferma tenendo
le partite scritte. Chiudi, o Esc, torna al menu.
"""

import datetime
import os
import queue
import threading
import time

import wx
from GBUtils import Acusticator
from GBwx import STILE_ADATTABILE, adatta_finestra, pannello_scorrevole

from . import aspetto, broadcast, config, finestra_ricerca, rapporto_pgn
from .config import _

# La barra audio dello scaricamento e dell'estrazione, come quella di NVDA
# (Gabriele, 4 dicembre 2026): un bip ogni tre secondi, che col lavoro fatto
# sale da C3 a C8, cinque ottave; e ogni venti secondi un annuncio.
BIP_OGNI = 3.0
ANNUNCIO_OGNI = 20.0
DO_3 = 130.8128
OTTAVE = 5
DURATA_DEL_BIP = 0.06
# Ingresso e uscita morbidi (Gabriele, 4 dicembre 2026): con l'inviluppo
# predefinito di Acusticator, che sale e scende in pochi microsecondi, il
# bip schioccava. In percentuali della durata: attacco, decadimento,
# livello di sostegno e rilascio.
INVILUPPO_DEL_BIP = [20, 10, 80, 40]


def frequenza_della_barra(frazione):
    """La nota della barra per il lavoro fatto, da 0 a 1."""
    return DO_3 * 2 ** (OTTAVE * min(1.0, max(0.0, frazione)))


def bip(frazione):
    """Il bip della barra, col volume delle impostazioni letto ora; le
    prove lo sostituiscono."""
    Acusticator([frequenza_della_barra(frazione), DURATA_DEL_BIP, 0, config.VOLUME], kind=1, adsr=INVILUPPO_DEL_BIP)


def frazione_fatta(pesi, numero, dentro):
    """Il lavoro fatto, da 0 a 1: pesi sono quelli dei mesi, in byte, numero
    il mese in corso contato da 1, dentro la parte gia' fatta del mese. Se
    un peso manca, ogni mese vale uno."""
    if not pesi or not all(pesi):
        pesi = [1] * max(len(pesi), numero, 1)
    fatto = sum(pesi[:numero - 1]) + pesi[numero - 1] * min(1.0, max(0.0, dentro))
    return fatto / sum(pesi)


def zstd_errore():
    """L'errore di un file compresso rovinato."""
    return broadcast.zstd.ZstdError


def suona(evento):
    """I suoni della finestra, quelli della ricerca PGN; le prove li
    sostituiscono."""
    finestra_ricerca.suona(evento)


class FinestraBroadcast(wx.Dialog):
    """stato e' quello di broadcast.py; chiedi_conferma, avvisa e annuncia
    come nella ricerca PGN. uscita, alla chiusura, e' il percorso del file
    estratto da aprire nella ricerca PGN, o None."""

    def __init__(self, genitore, stato, chiedi_conferma, avvisa, annuncia):
        super().__init__(genitore, title=_("Broadcast in locale"), style=STILE_ADATTABILE)
        self.stato = stato
        self._chiedi_conferma = chiedi_conferma
        self._avvisa = avvisa
        self._annuncia = annuncia
        self.uscita = None
        self._chiusa = False
        self._fermata = None
        # Il filo scrive qui il lavoro fatto e la frase dell'annuncio; il
        # timer della barra li legge.
        self._progresso = (0.0, "")
        self._annunciato = 0.0
        self._barra = wx.Timer(self)
        self.Bind(wx.EVT_TIMER, lambda _evento: self._tic(), self._barra)
        self._controllo_in_corso = False
        self._catalogo = broadcast.carica_lo_stato()
        self._coda = queue.Queue()
        self.filo = threading.Thread(target=self._lavoratore, name="broadcast", daemon=True)
        self.filo.start()
        pannello = pannello_scorrevole(self)
        sizer = wx.BoxSizer(wx.VERTICAL)
        # L'ordine di creazione e' quello del Tab, e ogni controllo prende il
        # nome del testo creato subito prima.
        sizer.Add(wx.StaticText(pannello, label=_("Catalogo")), 0, wx.LEFT | wx.RIGHT | wx.TOP, 5)
        self.catalogo = wx.TextCtrl(pannello, style=wx.TE_MULTILINE | wx.TE_READONLY | wx.TE_RICH2 | wx.TE_DONTWRAP)
        self.catalogo.SetName(_("Catalogo"))
        sizer.Add(self.catalogo, 0, wx.EXPAND | wx.ALL, 5)
        self.pulsante_scarica = wx.Button(pannello, label=_("&Scarica i mesi nuovi"))
        sizer.Add(self.pulsante_scarica, 0, wx.ALL, 5)
        griglia = wx.FlexGridSizer(cols=2, vgap=5, hgap=5)
        griglia.Add(wx.StaticText(pannello, label=_("Soglia Elo, per tutti e due i giocatori")), 0, wx.ALIGN_CENTER_VERTICAL)
        self.soglia = wx.Choice(pannello, choices=[str(s) for s in broadcast.SOGLIE])
        self.soglia.SetName(_("Soglia Elo, per tutti e due i giocatori"))
        griglia.Add(self.soglia, 0)
        anni = [str(a) for a in range(broadcast.PRIMO_ANNO, datetime.datetime.now().year + 1)]
        griglia.Add(wx.StaticText(pannello, label=_("Dall'anno")), 0, wx.ALIGN_CENTER_VERTICAL)
        self.dall_anno = wx.Choice(pannello, choices=anni)
        self.dall_anno.SetName(_("Dall'anno"))
        griglia.Add(self.dall_anno, 0)
        griglia.Add(wx.StaticText(pannello, label=_("All'anno")), 0, wx.ALIGN_CENTER_VERTICAL)
        self.all_anno = wx.Choice(pannello, choices=anni)
        self.all_anno.SetName(_("All'anno"))
        griglia.Add(self.all_anno, 0)
        sizer.Add(griglia, 0, wx.ALL, 5)
        self.togli_lampo = wx.CheckBox(pannello, label=_("Togli le partite lampo dichiarate"))
        sizer.Add(self.togli_lampo, 0, wx.ALL, 5)
        self.togli_commenti = wx.CheckBox(pannello, label=_("Togli i commenti, cioe' valutazioni e orologi"))
        sizer.Add(self.togli_commenti, 0, wx.ALL, 5)
        sizer.Add(wx.StaticText(pannello, label=_("Stima")), 0, wx.LEFT | wx.RIGHT, 5)
        self.stima = wx.TextCtrl(pannello, style=wx.TE_READONLY)
        self.stima.SetName(_("Stima"))
        sizer.Add(self.stima, 0, wx.EXPAND | wx.ALL, 5)
        riga = wx.BoxSizer(wx.HORIZONTAL)
        self.pulsante_estrai = wx.Button(pannello, label=_("&Estrai e apri nella ricerca PGN"))
        chiudi = wx.Button(pannello, wx.ID_CANCEL, _("Chiudi"))
        riga.Add(self.pulsante_estrai, 0, wx.RIGHT, 5)
        riga.Add(chiudi, 0)
        sizer.Add(riga, 0, wx.ALL, 5)
        pannello.SetSizer(sizer)
        aspetto.applica_alla_finestra(self)
        self.catalogo.SetMinSize(wx.Size(-1, self.catalogo.GetCharHeight() * 6))
        adatta_finestra(self, pannello, (800, 600))
        self.Maximize()
        self._metti_la_ricetta(stato.ricetta, anni)
        self.Bind(wx.EVT_CHAR_HOOK, self._tasto)
        self.Bind(wx.EVT_BUTTON, lambda _evento: self.chiudi(), id=wx.ID_CANCEL)
        self.Bind(wx.EVT_CLOSE, lambda _evento: self.chiudi())
        self.pulsante_scarica.Bind(wx.EVT_BUTTON, lambda _evento: self.scarica())
        self.pulsante_estrai.Bind(wx.EVT_BUTTON, lambda _evento: self.estrai())
        for controllo in (self.soglia, self.dall_anno, self.all_anno):
            controllo.Bind(wx.EVT_CHOICE, lambda _evento: self._ricetta_cambiata())
        for controllo in (self.togli_lampo, self.togli_commenti):
            controllo.Bind(wx.EVT_CHECKBOX, lambda _evento: self._ricetta_cambiata())
        self._mostra()
        self.catalogo.SetFocus()
        if stato.elenco is None and stato.errore_dell_elenco is None:
            self.controlla()

    # La ricetta.

    def _metti_la_ricetta(self, ricetta, anni):
        self.soglia.SetSelection(broadcast.SOGLIE.index(ricetta.soglia) if ricetta.soglia in broadcast.SOGLIE else 0)
        self.dall_anno.SetSelection(anni.index(str(ricetta.dall_anno)) if str(ricetta.dall_anno) in anni else 0)
        self.all_anno.SetSelection(anni.index(str(ricetta.all_anno)) if str(ricetta.all_anno) in anni else len(anni) - 1)
        self.togli_lampo.SetValue(ricetta.togli_lampo)
        self.togli_commenti.SetValue(ricetta.togli_commenti)

    def ricetta_scritta(self):
        return broadcast.Ricetta(
            soglia=broadcast.SOGLIE[max(0, self.soglia.GetSelection())],
            togli_lampo=self.togli_lampo.GetValue(),
            dall_anno=int(self.dall_anno.GetStringSelection()),
            all_anno=int(self.all_anno.GetStringSelection()),
            togli_commenti=self.togli_commenti.GetValue(),
        )

    def _ricetta_cambiata(self):
        self.stato.ricetta = self.ricetta_scritta()
        self._mostra_la_stima()

    def testo_della_stima(self):
        ricetta = self.stato.ricetta
        if ricetta.dall_anno and ricetta.all_anno and ricetta.dall_anno > ricetta.all_anno:
            return _("Il periodo finisce prima di cominciare.")
        if not ricetta.mesi(self._catalogo):
            return _("Nel catalogo non ci sono mesi di questo periodo.")
        pronto = broadcast.gia_estratto(ricetta, self._catalogo)
        if pronto:
            percorso, partite = pronto
            return _("Gia' estratto: {partite} partite, {mb}, nel file {nome}").format(
                partite=partite, mb=broadcast.mb(os.path.getsize(percorso)), nome=os.path.basename(percorso))
        partite, byte = broadcast.stima(ricetta, self._catalogo)
        return _("Circa {partite} partite, {mb}, nel file {nome}").format(
            partite=partite, mb=broadcast.mb(byte), nome=broadcast.nome_del_file(ricetta, self._catalogo))

    def _mostra_la_stima(self):
        self.stima.ChangeValue(self.testo_della_stima())

    # Il catalogo.

    def righe(self):
        righe = broadcast.righe_del_catalogo(self._catalogo)
        stato = self.stato
        if self._controllo_in_corso:
            righe.append(_("Controllo gli aggiornamenti su Lichess..."))
        elif stato.errore_dell_elenco:
            righe.append(_("Lichess non risponde, lavoro con i mesi che ci sono: {motivo}").format(motivo=stato.errore_dell_elenco))
        elif stato.elenco is not None:
            mancano = broadcast.da_scaricare(stato.elenco, self._catalogo)
            if mancano:
                byte = sum(stato.byte_da_scaricare.get(mese) or 0 for mese in mancano)
                righe.append(_("Mesi nuovi o cambiati su Lichess: {mesi}, {mb}. Scarica i mesi nuovi li porta qui.").format(
                    mesi=broadcast.mesi_detti(len(mancano)), mb=broadcast.mb(byte)))
            else:
                righe.append(_("Il catalogo e' aggiornato."))
        righe.append(_("Dati: Lichess Broadcast, database.lichess.org, licenza CC BY-SA 4.0."))
        return righe

    def _mostra(self):
        if not self or self._chiusa:
            return
        self.catalogo.ChangeValue("\n".join(self.righe()))
        self.pulsante_scarica.Enable(bool(self.stato.elenco and broadcast.da_scaricare(self.stato.elenco, self._catalogo)))
        self._mostra_la_stima()

    def controlla(self):
        """list.txt e sha256sums.txt, e il peso dei mesi da scaricare."""
        self._controllo_in_corso = True
        stato = self.stato
        catalogo = self._catalogo

        def lavoro():
            try:
                elenco, errore = broadcast.leggi_l_elenco()
                byte = {}
                if elenco:
                    for mese in broadcast.da_scaricare(elenco, catalogo):
                        if self._chiusa:
                            break
                        byte[mese] = broadcast.byte_dichiarati(elenco[mese][0])
            # La rete puo' rispondere di tutto: il filo non deve morire.
            except Exception as guasto:  # noqa: BLE001
                return None, str(guasto), {}
            return elenco, errore, byte

        def finito(risultato):
            elenco, errore, byte = risultato
            self._controllo_in_corso = False
            stato.elenco, stato.errore_dell_elenco, stato.byte_da_scaricare = elenco, errore, byte
            self._mostra()
            self._annuncia([self.righe()[-2]])

        self._in_coda(lavoro, finito)

    def scarica(self):
        """I mesi nuovi o cambiati, uno alla volta."""
        stato = self.stato
        mesi = broadcast.da_scaricare(stato.elenco or {}, self._catalogo)
        if not mesi or self._fermata is not None:
            suona("no")
            return
        fermata = self._fermata = threading.Event()
        pesi = [stato.byte_da_scaricare.get(mese) or 0 for mese in mesi]

        def avanzamento(mese, numero, totale, arrivati, dichiarati):
            frazione = frazione_fatta(pesi, numero, arrivati / dichiarati if dichiarati else 0.0)
            self._progresso = (frazione, _("Mese {mese}, {n} di {t}{pct}").format(
                mese=mese, n=numero, t=totale, pct=f", {int(frazione * 100)}%"))

        def lavoro():
            try:
                return broadcast.aggiorna(mesi, stato.elenco, avanzamento=avanzamento, fermato=fermata.is_set)
            # Il disco puo' rifiutarsi di scrivere, e un mese di leggersi.
            except (OSError, zstd_errore()) as guasto:
                return 0, str(guasto)

        self._annuncia([_("Scaricamento di {mesi} in corso: Esc lo ferma tenendo i mesi completi.").format(mesi=broadcast.mesi_detti(len(mesi)))])
        self._avvia_la_barra()
        self._in_coda(lavoro, lambda risultato: self._scaricati(risultato, len(mesi)))

    def _scaricati(self, risultato, chiesti):
        self._ferma_la_barra()
        fatti, errore = risultato
        self._catalogo = broadcast.carica_lo_stato()
        self._mostra()
        testo = _("Scaricati {fatti} su {mesi}.").format(fatti=fatti, mesi=broadcast.mesi_detti(chiesti))
        if errore:
            suona("no")
            self._avvisa(self, testo + " " + errore)
        else:
            self._annuncia([testo])
        self.catalogo.SetFocus()

    def estrai(self):
        """Il file della ricetta; poi la ricerca PGN."""
        ricetta = self.stato.ricetta = self.ricetta_scritta()
        if self._fermata is not None or (ricetta.dall_anno > ricetta.all_anno) or not ricetta.mesi(self._catalogo):
            suona("no")
            self._annuncia([self.testo_della_stima()])
            return
        # La stessa ricetta sullo stesso catalogo: il file c'e' gia'.
        pronto = broadcast.gia_estratto(ricetta, self._catalogo)
        if pronto:
            percorso, partite = pronto
            self._annuncia([_("Il file {nome} e' gia' pronto, con {partite}: lo apro nella ricerca PGN.").format(
                nome=os.path.basename(percorso), partite=rapporto_pgn.partite_dette(partite))])
            self.uscita = percorso
            self.chiudi(wx.ID_OK)
            return
        fermata = self._fermata = threading.Event()
        catalogo = self._catalogo
        pesi = [catalogo["mesi"][mese].get("byte") or 0 for mese in ricetta.mesi(catalogo)]

        def avanzamento(mese, numero, totale, scritte):
            self._progresso = (frazione_fatta(pesi, numero, 0.0), _("Mese {mese}, {n} di {t}: {partite} partite scritte").format(
                mese=mese, n=numero, t=totale, partite=scritte))

        def lavoro():
            try:
                return broadcast.estrai(ricetta, avanzamento=avanzamento, fermato=fermata.is_set)
            # Il disco puo' rifiutarsi di scrivere, e un mese di leggersi.
            except (OSError, zstd_errore()) as errore:
                return None, 0, str(errore)

        self._annuncia([_("Estrazione in corso: Esc la ferma tenendo le partite scritte.")])
        self._avvia_la_barra()
        self._in_coda(lavoro, self._estratte)

    def _estratte(self, risultato):
        self._ferma_la_barra()
        self._catalogo = broadcast.carica_lo_stato()
        percorso, scritte, fermata = risultato
        if isinstance(fermata, str):
            suona("no")
            self._avvisa(self, fermata)
            return
        if not percorso:
            suona("no")
            self._avvisa(self, _("Nessuna partita passa questa ricetta."))
            return
        testo = _("Ho scritto {partite} nel file {nome}, nella cartella pgn.").format(
            partite=rapporto_pgn.partite_dette(scritte), nome=os.path.basename(percorso))
        if fermata and not self._chiedi_conferma(self, _("Estrazione fermata.") + " " + testo + " " + _("Lo apro nella ricerca PGN?"), si=True):
            return
        if not fermata:
            self._annuncia([testo])
        self.uscita = percorso
        self.chiudi(wx.ID_OK)

    # La barra audio e gli annunci.

    def _avvia_la_barra(self):
        self._progresso = (0.0, "")
        self._annunciato = time.monotonic()
        self._barra.Start(int(BIP_OGNI * 1000))

    def _ferma_la_barra(self):
        self._barra.Stop()
        self._fermata = None

    def _tic(self):
        """Ogni tre secondi il bip; ogni venti l'annuncio, se il filo ha gia'
        detto a che punto e'."""
        if not self or self._chiusa or self._fermata is None:
            self._barra.Stop()
            return
        frazione, testo = self._progresso
        bip(frazione)
        adesso = time.monotonic()
        if testo and adesso - self._annunciato >= ANNUNCIO_OGNI:
            self._annunciato = adesso
            self._annuncia([testo])

    # Il filo, la tastiera e la chiusura.

    def _in_coda(self, lavoro, finito):
        self._coda.put((lavoro, finito))

    def _lavoratore(self):
        while True:
            elemento = self._coda.get()
            if elemento is None:
                return
            lavoro, finito = elemento
            risultato = lavoro()
            wx.CallAfter(self._finito, finito, risultato)

    def _finito(self, finito, risultato):
        if not self or self._chiusa:
            return
        finito(risultato)

    def _tasto(self, evento):
        if evento.GetKeyCode() == wx.WXK_ESCAPE and not evento.HasAnyModifiers() and self._fermata is not None:
            self._fermata.set()
            self._annuncia([_("Mi fermo e tengo quello che e' fatto.")])
            return
        evento.Skip()

    def chiudi(self, codice=wx.ID_CANCEL):
        if self._chiusa:
            return
        self._chiusa = True
        self._barra.Stop()
        if self._fermata is not None:
            self._fermata.set()
        self._coda.put(None)
        finestra_ricerca.finisci(self, codice)
