# Orologic: la finestra Consulta database.
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5.5, modalita' auto).

"""Consulta database nella finestra, issue 84 (Gabriele, 3 dicembre 2026):
una sorella della ricerca PGN che interroga in linea l'explorer di Lichess,
tutto Lichess coi filtri o il database dei maestri. La logica e la rete
stanno in explorer.py.

Due schede. Partite: in cima il riepilogo, con fonte, filtri, partite e
apertura della posizione scelta e i contatori; poi l'albero nativo a
selezione singola; poi Inizio, Percorso, Scarica le partite del ramo e
Chiudi. Ogni voce e' una mossa: mossa descritta, SAN, partite, percentuale
fra le mosse dello stesso punto, statistiche ed Elo medio. Un ramo si
riempie quando arriva la risposta, che si chiede aprendolo; sotto ogni
posizione il ramo Partite d'esempio, e Invio su una partita la scarica e la
mostra, coi pulsanti Passa a Easyfish, Analisi automatica e Analisi
manuale. Alla cinquantesima semimossa l'explorer non ha piu' dati, e la
voce lo dice.

Filtri: la fonte, per Tutto Lichess le cadenze, le fasce Elo e il periodo
in mesi, per i Maestri il periodo in anni; Applica i filtri e Azzera i
filtri. Senza login Tutto Lichess non c'e', e la scheda lo dice. Gli ultimi
filtri e i contatori si salvano alla chiusura.

Scarica le partite del ramo raccoglie fino a cento partite della posizione,
con una richiesta ogni due secondi; Esc la ferma tenendo quelle raccolte.
Il file va nella cartella pgn, e si apre nella ricerca PGN, se lo si vuole.
"""

import os
import queue
import re
import threading
import time

import wx
from GBwx import STILE_ADATTABILE, adatta_finestra, pannello_scorrevole

from . import aspetto, config, dialoghi, explorer, finestra_ricerca, rapporto_pgn
from .config import _

# Ogni quanti secondi la raccolta dice a che punto e'.
AVANZAMENTO_OGNI = 5.0


def suona(evento):
    """I suoni della finestra, quelli della ricerca PGN; le prove li
    sostituiscono."""
    finestra_ricerca.suona(evento)


def mostra_la_partita(genitore, testo, chiedi_conferma, avvisa):
    """La partita scaricata, da leggere, coi suoi pulsanti: l'azione scelta
    o None. Senza archivio, niente domanda di salvataggio. Le prove la
    sostituiscono."""
    azione, _nuovo = finestra_ricerca.mostra_la_partita(genitore, testo, chiedi_conferma, avvisa, modificabile=False)
    return azione


def salva(stato):
    """Gli ultimi filtri e i contatori nelle impostazioni; le prove la
    sostituiscono."""
    explorer.salva(stato.filtri, stato.consultazione)


def contatori_salvati():
    """I contatori delle sessioni di prima; le prove la sostituiscono."""
    return explorer.contatori()


def cartella_dei_pgn():
    """Dove va il file raccolto; le prove la sostituiscono."""
    return config.percorso_salvataggio("pgn")


class Voce:
    """I dati di una voce dell'albero. tipo: mossa, con mosse fino alla
    posizione dopo la mossa, la radice compresa; esempi, il ramo delle
    partite d'esempio della posizione; partita, una partita d'esempio;
    attesa, vuota e riprova, le voci che dicono la consultazione in corso,
    che non c'e' niente o l'errore, da riprovare con Invio. stato, per le
    mosse: None, caricamento o fatto."""

    def __init__(self, tipo, mosse=(), partita=None, conteggio=None):
        self.tipo = tipo
        self.mosse = list(mosse)
        self.partita = partita
        self.conteggio = conteggio
        self.stato = None


class FinestraConsulta(wx.Dialog):
    """stato e' quello di explorer.py; chiedi_conferma(genitore, testo,
    si=False), avvisa(genitore, testo) e annuncia(righe) come nella ricerca
    PGN. uscita, alla chiusura, e' (azione, partita) per Easyfish o
    l'analisi, (ricerca, percorso) per la ricerca PGN, o None."""

    def __init__(self, genitore, stato, chiedi_conferma, avvisa, annuncia):
        super().__init__(genitore, title=_("Consulta database"), style=STILE_ADATTABILE)
        self.stato = stato
        self.consultazione = stato.consultazione
        self._chiedi_conferma = chiedi_conferma
        self._avvisa = avvisa
        self._annuncia = annuncia
        self.uscita = None
        self.con_token = bool(self.consultazione.token)
        if not self.con_token and stato.filtri.fonte == "lichess":
            stato.filtri.fonte = "masters"
        self._contatori = contatori_salvati()
        self._generazione = 0
        self._fonte = stato.filtri.fonte
        self._chiusa = False
        self._raccolta = None
        self._coda = queue.Queue()
        self.filo = threading.Thread(target=self._lavoratore, name="consulta_database", daemon=True)
        self.filo.start()
        pannello = pannello_scorrevole(self)
        sizer = wx.BoxSizer(wx.VERTICAL)
        self.schede = wx.Notebook(pannello)
        self.pagina_partite = wx.Panel(self.schede)
        self.pagina_filtri = wx.Panel(self.schede)
        self.schede.AddPage(self.pagina_partite, _("Partite"))
        self.schede.AddPage(self.pagina_filtri, _("Filtri"))
        self._pagina_delle_partite(self.pagina_partite)
        self._pagina_dei_filtri(self.pagina_filtri)
        sizer.Add(self.schede, 1, wx.EXPAND | wx.ALL, 5)
        pannello.SetSizer(sizer)
        aspetto.applica_alla_finestra(self)
        self.riepilogo.SetMinSize(wx.Size(-1, self.riepilogo.GetCharHeight() * 5))
        self.albero.SetMinSize(wx.Size(-1, self.albero.GetCharHeight() * 12))
        adatta_finestra(self, pannello, (800, 600))
        self.Maximize()
        self.Bind(wx.EVT_CHAR_HOOK, self._tasto)
        self.Bind(wx.EVT_BUTTON, lambda _evento: self.chiudi(), id=wx.ID_CANCEL)
        self.Bind(wx.EVT_CLOSE, lambda _evento: self.chiudi())
        self.pulsante_inizio.Bind(wx.EVT_BUTTON, lambda _evento: self.inizio())
        self.pulsante_percorso.Bind(wx.EVT_BUTTON, lambda _evento: self.percorso())
        self.pulsante_scarica.Bind(wx.EVT_BUTTON, lambda _evento: self.scarica())
        self.pulsante_applica.Bind(wx.EVT_BUTTON, lambda _evento: self.applica())
        self.pulsante_azzera.Bind(wx.EVT_BUTTON, lambda _evento: self.azzera())
        self.fonte.Bind(wx.EVT_CHOICE, lambda _evento: self._accendi_i_filtri())
        self.albero.Bind(wx.EVT_TREE_ITEM_EXPANDING, lambda evento: self._popola(evento.GetItem()))
        self.albero.Bind(wx.EVT_TREE_ITEM_ACTIVATED, lambda evento: self.attiva(evento.GetItem()))
        self.albero.Bind(wx.EVT_TREE_SEL_CHANGED, lambda _evento: self._mostra_il_riepilogo())
        self._metti_i_filtri(stato.filtri)
        self._costruisci()
        self.albero.SetFocus()

    # Le schede.

    def _pagina_delle_partite(self, pagina):
        # L'ordine di creazione e' quello del Tab, e ogni controllo prende
        # il nome del testo creato subito prima.
        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(wx.StaticText(pagina, label=_("Riepilogo")), 0, wx.LEFT | wx.RIGHT | wx.TOP, 5)
        self.riepilogo = wx.TextCtrl(pagina, style=wx.TE_MULTILINE | wx.TE_READONLY | wx.TE_RICH2 | wx.TE_DONTWRAP)
        self.riepilogo.SetName(_("Riepilogo"))
        sizer.Add(self.riepilogo, 0, wx.EXPAND | wx.ALL, 5)
        sizer.Add(wx.StaticText(pagina, label=_("Mosse")), 0, wx.LEFT | wx.RIGHT, 5)
        self.albero = wx.TreeCtrl(pagina, style=wx.TR_HAS_BUTTONS | wx.TR_SINGLE | wx.TR_HIDE_ROOT)
        self.albero.SetName(_("Mosse"))
        sizer.Add(self.albero, 1, wx.EXPAND | wx.ALL, 5)
        riga = wx.BoxSizer(wx.HORIZONTAL)
        self.pulsante_inizio = wx.Button(pagina, label=_("&Inizio"))
        self.pulsante_percorso = wx.Button(pagina, label=_("&Percorso"))
        self.pulsante_scarica = wx.Button(pagina, label=_("&Scarica le partite del ramo"))
        chiudi = wx.Button(pagina, wx.ID_CANCEL, _("Chiudi"))
        for pulsante in (self.pulsante_inizio, self.pulsante_percorso, self.pulsante_scarica, chiudi):
            riga.Add(pulsante, 0, wx.RIGHT, 5)
        sizer.Add(riga, 0, wx.ALL, 5)
        pagina.SetSizer(sizer)

    def _pagina_dei_filtri(self, pagina):
        sizer = wx.BoxSizer(wx.VERTICAL)
        if not self.con_token:
            sizer.Add(wx.StaticText(pagina, label=_("Senza login a Lichess si consultano solo i Maestri: per Tutto Lichess fai il login dal menu Lichess.")),
                      0, wx.ALL, 5)
        sizer.Add(wx.StaticText(pagina, label=_("Fonte")), 0, wx.LEFT | wx.RIGHT | wx.TOP, 5)
        self.fonti = [fonte for fonte in explorer.FONTI if fonte != "lichess" or self.con_token]
        self.fonte = wx.Choice(pagina, choices=[explorer.nome_della_fonte(fonte) for fonte in self.fonti])
        self.fonte.SetName(_("Fonte"))
        sizer.Add(self.fonte, 0, wx.ALL, 5)
        scatola = wx.StaticBoxSizer(wx.VERTICAL, pagina, _("Cadenze, per Tutto Lichess"))
        self.cadenze = {}
        for cadenza in explorer.CADENZE:
            casella = wx.CheckBox(scatola.GetStaticBox(), label=explorer.nome_della_cadenza(cadenza))
            self.cadenze[cadenza] = casella
            scatola.Add(casella, 0, wx.ALL, 2)
        sizer.Add(scatola, 0, wx.EXPAND | wx.ALL, 5)
        scatola = wx.StaticBoxSizer(wx.VERTICAL, pagina, _("Fasce Elo, media dei due giocatori, per Tutto Lichess"))
        self.fasce = {}
        for fascia in explorer.FASCE:
            casella = wx.CheckBox(scatola.GetStaticBox(), label=explorer.nome_della_fascia(fascia))
            self.fasce[fascia] = casella
            scatola.Add(casella, 0, wx.ALL, 2)
        sizer.Add(scatola, 0, wx.EXPAND | wx.ALL, 5)
        self.campi = {}
        for chiave, etichetta in (
            ("dal_mese", _("Dal mese, per Tutto Lichess, anno e mese come 2024-03, vuoto per dall'inizio")),
            ("al_mese", _("Al mese, per Tutto Lichess, vuoto per fino a oggi")),
            ("dall_anno", _("Dall'anno, per i Maestri, vuoto per dal 1952")),
            ("all_anno", _("All'anno, per i Maestri, vuoto per fino a oggi")),
        ):
            sizer.Add(wx.StaticText(pagina, label=etichetta), 0, wx.LEFT | wx.RIGHT | wx.TOP, 5)
            campo = wx.TextCtrl(pagina)
            campo.SetName(etichetta)
            self.campi[chiave] = campo
            sizer.Add(campo, 0, wx.EXPAND | wx.ALL, 5)
        riga = wx.BoxSizer(wx.HORIZONTAL)
        self.pulsante_applica = wx.Button(pagina, label=_("&Applica i filtri"))
        self.pulsante_azzera = wx.Button(pagina, label=_("A&zzera i filtri"))
        riga.Add(self.pulsante_applica, 0, wx.RIGHT, 5)
        riga.Add(self.pulsante_azzera, 0)
        sizer.Add(riga, 0, wx.ALL, 5)
        pagina.SetSizer(sizer)

    def _metti_i_filtri(self, filtri):
        """I controlli della scheda Filtri dai filtri."""
        self.fonte.SetSelection(self.fonti.index(filtri.fonte) if filtri.fonte in self.fonti else 0)
        for cadenza, casella in self.cadenze.items():
            casella.SetValue(cadenza in filtri.cadenze)
        for fascia, casella in self.fasce.items():
            casella.SetValue(fascia in filtri.fasce)
        for chiave, campo in self.campi.items():
            campo.ChangeValue(getattr(filtri, chiave))
        self._accendi_i_filtri()

    def filtri_scritti(self):
        """I filtri come sono nella scheda."""
        return explorer.Filtri(
            fonte=self.fonti[max(0, self.fonte.GetSelection())],
            cadenze=tuple(c for c, casella in self.cadenze.items() if casella.GetValue()),
            fasce=tuple(f for f, casella in self.fasce.items() if casella.GetValue()),
            **{chiave: campo.GetValue().strip() for chiave, campo in self.campi.items()},
        )

    def _accendi_i_filtri(self):
        """Accesi solo i filtri della fonte scelta: gli altri, spenti, il Tab
        li salta."""
        lichess = self.fonti[max(0, self.fonte.GetSelection())] == "lichess"
        for casella in (*self.cadenze.values(), *self.fasce.values()):
            casella.Enable(lichess)
        for chiave, campo in self.campi.items():
            campo.Enable(lichess == chiave.endswith("mese"))

    def applica(self):
        """I filtri della scheda: se vanno, l'albero riparte dalla radice."""
        filtri = self.filtri_scritti()
        motivo = explorer.controlla(filtri)
        if motivo:
            suona("no")
            self._avvisa(self, motivo)
            return
        self.stato.filtri = filtri
        self.stato.mosse = []
        self._costruisci()
        self.schede.SetSelection(0)
        self.albero.SetFocus()
        self._annuncia([_("Filtri applicati: {filtri}").format(filtri=explorer.descrizione_dei_filtri(filtri))])

    def azzera(self):
        """I filtri preimpostati, subito applicati."""
        filtri = explorer.Filtri()
        if not self.con_token:
            filtri.fonte = "masters"
        self._metti_i_filtri(filtri)
        self.applica()

    # L'albero.

    def _costruisci(self):
        """L'albero dei filtri in uso, dalla radice; la linea scelta si
        ritrova finche' le risposte sono in memoria."""
        self._generazione += 1
        self._fonte = self.stato.filtri.fonte
        self.albero.DeleteAllItems()
        radice = self.albero.AddRoot("", data=Voce("mossa"))
        self._popola(radice)
        self._vai_alla_linea(self.stato.mosse)
        self._mostra_il_riepilogo()

    def _popola(self, voce):
        """I figli della posizione, la prima volta che servono: dalla
        memoria subito, altrimenti dalla rete, con una voce che lo dice."""
        if not voce.IsOk():
            return
        dati_voce = self.albero.GetItemData(voce)
        if dati_voce is None or dati_voce.tipo != "mossa" or dati_voce.stato is not None:
            return
        if len(dati_voce.mosse) >= explorer.SEMIMOSSE_MASSIME:
            return
        dati = self.consultazione.in_memoria(dati_voce.mosse, self.stato.filtri)
        if dati is not None:
            self._riempi(voce, dati)
            return
        dati_voce.stato = "caricamento"
        self.albero.DeleteChildren(voce)
        self.albero.AppendItem(voce, _("Consultazione in corso..."), data=Voce("attesa"))
        generazione, filtri, mosse = self._generazione, self.stato.filtri, list(dati_voce.mosse)
        self._in_coda(lambda: self.consultazione.posizione(mosse, filtri),
                      lambda risultato: self._arrivata(generazione, voce, dati_voce, risultato))

    def _arrivata(self, generazione, voce, dati_voce, risultato):
        if generazione != self._generazione:
            return
        dati, errore = risultato
        if dati is None:
            dati_voce.stato = None
            figlio, _cookie = self.albero.GetFirstChild(voce)
            testo = errore or _("Consultazione fermata.")
            if figlio.IsOk():
                self.albero.SetItemText(figlio, testo + " " + _("Invio per riprovare."))
                self.albero.SetItemData(figlio, Voce("riprova"))
            suona("no")
            self._annuncia([testo])
            return
        selezionata = self.albero.GetSelection()
        nella_voce = selezionata.IsOk() and selezionata != voce and self.albero.GetItemParent(selezionata) == voce
        self._riempi(voce, dati)
        if voce == self.albero.GetRootItem():
            primo, _cookie = self.albero.GetFirstChild(voce)
            if primo.IsOk() and (nella_voce or not self.albero.GetSelection().IsOk()):
                self.albero.SelectItem(primo)
        elif nella_voce:
            self.albero.SelectItem(voce)
        self._mostra_il_riepilogo()

    def _riempi(self, voce, dati):
        """Le mosse della posizione, poi le sue partite d'esempio."""
        dati_voce = self.albero.GetItemData(voce)
        self.albero.DeleteChildren(voce)
        dati_voce.stato = "fatto"
        board = explorer.scacchiera(dati_voce.mosse)
        mosse = [mossa for mossa in dati.get("moves", []) if isinstance(mossa, dict) and mossa.get("uci")]
        somma = sum(explorer.totale(mossa) for mossa in mosse)
        for mossa in mosse:
            try:
                testo = explorer.voce_della_mossa(board, mossa, somma)
            # La mossa arriva dalla rete: una che non si capisce si salta.
            except ValueError:
                continue
            figlio = self.albero.AppendItem(voce, testo, data=Voce("mossa", [*dati_voce.mosse, mossa["uci"]], conteggio=explorer.totale(mossa)))
            if len(dati_voce.mosse) + 1 < explorer.SEMIMOSSE_MASSIME:
                self.albero.SetItemHasChildren(figlio, True)
        esempi = explorer.partite_d_esempio(dati)
        if esempi:
            ramo = self.albero.AppendItem(voce, _("Partite d'esempio: {n}").format(n=len(esempi)), data=Voce("esempi", dati_voce.mosse))
            for partita in esempi:
                self.albero.AppendItem(ramo, explorer.voce_della_partita(partita, partita["recente"]), data=Voce("partita", dati_voce.mosse, partita))
        if not mosse and not esempi:
            self.albero.AppendItem(voce, _("Nessuna partita con questi filtri."), data=Voce("vuota"))

    def _figlio(self, voce, mosse):
        figlio, cookie = self.albero.GetFirstChild(voce)
        while figlio.IsOk():
            dati = self.albero.GetItemData(figlio)
            if dati is not None and dati.tipo == "mossa" and dati.mosse == mosse:
                return figlio
            figlio, cookie = self.albero.GetNextChild(voce, cookie)
        return None

    def _vai_alla_linea(self, mosse):
        """La voce in fondo alle mosse, aprendo i rami sopra, finche' le
        risposte sono in memoria; senza, la prima voce."""
        voce = self.albero.GetRootItem()
        for n in range(1, len(mosse) + 1):
            self._popola(voce)
            figlio = self._figlio(voce, mosse[:n])
            if figlio is None:
                break
            if voce != self.albero.GetRootItem():
                self.albero.Expand(voce)
            voce = figlio
        if voce == self.albero.GetRootItem():
            voce, _cookie = self.albero.GetFirstChild(voce)
        if voce.IsOk():
            self.albero.SelectItem(voce)
            self.albero.EnsureVisible(voce)

    def selezionata(self):
        """La voce scelta e i suoi dati, o (None, None)."""
        voce = self.albero.GetSelection()
        if not voce.IsOk() or voce == self.albero.GetRootItem():
            return None, None
        return voce, self.albero.GetItemData(voce)

    def _posizione_scelta(self):
        """Le mosse della posizione della voce scelta, o None."""
        _voce, dati = self.selezionata()
        if dati is None or dati.tipo not in ("mossa", "esempi", "partita"):
            return None
        return dati.mosse

    def righe_del_riepilogo(self):
        righe = [explorer.descrizione_dei_filtri(self.stato.filtri)]
        if not self.con_token:
            righe.append(_("Senza login a Lichess si consultano solo i Maestri."))
        mosse = self._posizione_scelta()
        if mosse is not None:
            _voce, dati_voce = self.selezionata()
            dati = self.consultazione.in_memoria(mosse, self.stato.filtri)
            n = explorer.totale(dati) if dati is not None else dati_voce.conteggio
            riga = _("Posizione: {linea}").format(linea=explorer.linea(mosse))
            if n is not None:
                riga += ", " + rapporto_pgn.partite_dette(n)
            apertura = explorer.nome_dell_apertura(dati)
            if apertura:
                riga += ", " + apertura
            righe.append(riga)
        valori = {nome: n for nome, n in self._contatori.items()}
        valori["posizioni"] += self.consultazione.posizioni_consultate
        valori["partite_aperte"] += self.consultazione.partite_aperte
        valori["partite_raccolte"] += self.consultazione.partite_raccolte
        righe.append(explorer.riga_dei_contatori(valori))
        return righe

    def _mostra_il_riepilogo(self):
        # Mentre la finestra si chiude l'albero toglie le voci, e la scelta
        # cambia su un controllo che se ne sta andando.
        if not self or self.IsBeingDeleted() or not self.albero or self.albero.IsBeingDeleted():
            return
        mosse = self._posizione_scelta()
        if mosse is not None:
            self.stato.mosse = mosse
        self.riepilogo.ChangeValue("\n".join(self.righe_del_riepilogo()))

    def attiva(self, voce=None):
        """Invio: un ramo si apre o si chiude, una partita si scarica e si
        mostra; alla fine dell'explorer lo si dice."""
        if voce is None or not voce.IsOk():
            voce, dati = self.selezionata()
        else:
            dati = self.albero.GetItemData(voce)
        if dati is None:
            return
        if dati.tipo == "partita":
            self.apri_la_partita(dati)
            return
        if dati.tipo == "riprova":
            sopra = self.albero.GetItemParent(voce)
            self._popola(sopra)
            if sopra != self.albero.GetRootItem():
                self.albero.SelectItem(sopra)
            return
        if dati.tipo == "mossa" and len(dati.mosse) >= explorer.SEMIMOSSE_MASSIME:
            suona("no")
            self._annuncia([_("Qui finiscono i dati dell'explorer: per andare avanti apri una partita d'esempio.")])
            return
        if dati.tipo not in ("mossa", "esempi"):
            return
        if self.albero.IsExpanded(voce):
            self.albero.Collapse(voce)
        else:
            self._popola(voce)
            self.albero.Expand(voce)

    def apri_la_partita(self, dati):
        """Il PGN della partita d'esempio, dal filo; poi la vista, e con un
        pulsante la finestra si chiude con la partita in uscita."""
        fonte, generazione = self._fonte, self._generazione
        identificativo = dati.partita.get("id")
        self._annuncia([_("Scarico la partita...")])
        self._in_coda(lambda: self.consultazione.pgn_della_partita(fonte, identificativo),
                      lambda risultato: self._partita_arrivata(generazione, dati, risultato))

    def _partita_arrivata(self, generazione, dati, risultato):
        if generazione != self._generazione or self._raccolta is not None:
            return
        testo, errore = risultato
        if testo is None:
            suona("no")
            self._avvisa(self, errore or _("Il server ha risposto senza dati."))
            return
        self.consultazione.partite_aperte += 1
        self._mostra_il_riepilogo()
        azione = mostra_la_partita(self, testo, self._chiedi_conferma, self._avvisa)
        if not azione:
            self.albero.SetFocus()
            return
        game = explorer.partita_dal_pgn(testo)
        if game is None:
            suona("no")
            self._avvisa(self, _("La partita scaricata non si legge."))
            return
        self.stato.mosse = dati.mosse
        self.uscita = (azione, game)
        self.chiudi(wx.ID_OK)

    # I pulsanti.

    def inizio(self):
        primo, _cookie = self.albero.GetFirstChild(self.albero.GetRootItem())
        if primo.IsOk():
            self.albero.SelectItem(primo)
            self.albero.EnsureVisible(primo)
        self.albero.SetFocus()

    def percorso(self):
        """La linea fino alla voce scelta, con l'apertura, alla voce."""
        mosse = self._posizione_scelta()
        if mosse is None:
            suona("no")
            return
        riga = explorer.linea(mosse)
        apertura = explorer.nome_dell_apertura(self.consultazione.in_memoria(mosse, self.stato.filtri))
        self._annuncia([f"{riga}, {apertura}" if apertura else riga])

    def scarica(self):
        """Scarica le partite del ramo: fino a cento partite della
        posizione scelta, raccolte a fette, in un file della cartella pgn,
        da aprire nella ricerca PGN."""
        mosse = self._posizione_scelta()
        if mosse is None or self._raccolta is not None:
            suona("no")
            return
        domanda = _("Raccolgo fino a {n} partite che passano da questa posizione, una richiesta ogni {s} secondi: "
                    "ci vuole da mezzo minuto a qualche minuto, ed Esc ferma tenendo quelle raccolte. Procedo?").format(
            n=explorer.PARTITE_DA_RACCOGLIERE, s=int(explorer.INTERVALLO_DELLE_SERIE))
        if not self._chiedi_conferma(self, domanda, si=True):
            return
        # Due fermate: la prima Esc chiude la raccolta e scarica le partite
        # raccolte, la seconda ferma anche lo scaricamento dei Maestri, una
        # partita alla volta, e tiene quelle scaricate.
        fermate = self._raccolta = (threading.Event(), threading.Event())
        filtri, fonte = self.stato.filtri, self._fonte
        ultimo = [0.0]

        def dillo(testo):
            adesso = time.monotonic()
            if adesso - ultimo[0] >= AVANZAMENTO_OGNI:
                ultimo[0] = adesso
                wx.CallAfter(self._avanzamento, testo)

        def lavoro():
            try:
                return raccogli_e_scrivi(self.consultazione, mosse, filtri, fonte, dillo, fermate[0].is_set, fermate[1].is_set)
            # Il disco puo' rifiutarsi di scrivere.
            except OSError as errore:
                return None, 0, str(errore)

        self._annuncia([_("Raccolta delle partite in corso...")])
        self._in_coda(lavoro, self._raccolte)

    def _avanzamento(self, testo):
        if not self or self._raccolta is None:
            return
        self._annuncia([testo])

    def _raccolte(self, risultato):
        self._raccolta = None
        percorso, n, errore = risultato
        self.consultazione.partite_raccolte += n
        self._mostra_il_riepilogo()
        if not percorso:
            suona("no")
            self._avvisa(self, errore or _("Nessuna partita raccolta."))
            return
        testo = _("Ho scritto {partite} nel file {nome}, nella cartella pgn.").format(
            partite=rapporto_pgn.partite_dette(n), nome=os.path.basename(percorso))
        if errore:
            testo += " " + _("La raccolta si e' interrotta: {motivo}").format(motivo=errore)
        if self._chiedi_conferma(self, testo + " " + _("Lo apro nella ricerca PGN?"), si=True):
            self.uscita = ("ricerca", percorso)
            self.chiudi(wx.ID_OK)

    # Il filo, la tastiera e la chiusura.

    def _in_coda(self, lavoro, finito):
        """lavoro() nel filo, una richiesta alla volta; finito(risultato)
        nella finestra."""
        self._coda.put((lavoro, finito))

    def _lavoratore(self):
        while True:
            elemento = self._coda.get()
            if elemento is None:
                return
            lavoro, finito = elemento
            try:
                risultato = lavoro()
            # La rete e il disco possono rispondere di tutto: il filo non
            # deve morire in silenzio.
            except Exception as errore:  # noqa: BLE001
                risultato = (None, 0, str(errore)) if finito == self._raccolte else (None, str(errore))
            wx.CallAfter(self._finito, finito, risultato)

    def _finito(self, finito, risultato):
        if not self or self._chiusa:
            return
        finito(risultato)

    def _tasto(self, evento):
        if evento.GetKeyCode() == wx.WXK_ESCAPE and not evento.HasAnyModifiers() and self._raccolta is not None:
            prima, seconda = self._raccolta
            if not prima.is_set():
                prima.set()
                self._annuncia([_("Fermo la raccolta: tengo le partite raccolte.")])
            else:
                seconda.set()
                self._annuncia([_("Fermo lo scaricamento: tengo le partite scaricate.")])
            return
        if dialoghi.premuto_invio(evento):
            oggetto = evento.GetEventObject()
            if oggetto is self.albero:
                self.attiva()
                return
            if oggetto in self.campi.values():
                self.applica()
                return
        evento.Skip()

    def chiudi(self, codice=wx.ID_CANCEL):
        """Esc, Chiudi o un'uscita: il filo si ferma, filtri e contatori si
        salvano."""
        if self._chiusa:
            return
        self._chiusa = True
        if self._raccolta is not None:
            for fermata in self._raccolta:
                fermata.set()
        self._coda.put(None)
        salva(self.stato)
        finestra_ricerca.finisci(self, codice)


def raccogli_e_scrivi(consultazione, mosse, filtri, fonte, avanzamento, fermato, scarico_fermato, cartella=None):
    """Nel filo: il campione delle partite del ramo, i loro PGN e il file.
    fermato chiude la raccolta, scarico_fermato lo scaricamento delle
    partite dei maestri. Restituisce (percorso o None, partite scritte,
    errore o None)."""

    def a_che_punto(raccolte, richieste):
        avanzamento(_("Raccolte {n} partite con {r} richieste.").format(n=raccolte, r=richieste))

    partite, errore = consultazione.raccogli(mosse, filtri, avanzamento=a_che_punto, fermato=fermato)
    identificativi = [p["id"] for p in partite if p.get("id")]
    if not identificativi:
        return None, 0, errore
    if fonte == "masters":
        testi = []
        for numero, identificativo in enumerate(identificativi, 1):
            if scarico_fermato():
                break
            testo, errore_pgn = consultazione.pgn_della_partita(fonte, identificativo, explorer.INTERVALLO_DELLE_SERIE, scarico_fermato)
            if errore_pgn:
                errore = errore or errore_pgn
                break
            if testo:
                testi.append(testo.strip())
            avanzamento(_("Scaricate {n} partite su {t}.").format(n=numero, t=len(identificativi)))
        testo = "\n\n".join(testi)
    else:
        avanzamento(_("Scarico {n} partite da Lichess...").format(n=len(identificativi)))
        testo, errore_pgn = consultazione.pgn_in_blocco(identificativi)
        errore = errore or errore_pgn
    if not testo or not testo.strip():
        return None, 0, errore
    n = len(re.findall(r"^\[Event ", testo, re.MULTILINE))
    nome = explorer.nome_del_file(fonte, explorer.linea(mosse) if mosse else "")
    percorso = explorer.scrivi_il_file(cartella or cartella_dei_pgn(), nome, testo)
    return percorso, n, errore
