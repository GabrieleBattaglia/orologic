# Orologic: il modulo per creare un torneo svizzero di Lichess.
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5.6, UltraCode).

"""Il modulo di uno svizzero, issue 57, tappa 7. La logica sta in
lichess_organizza.py.

Il nome, il tempo, l'incremento, i turni e l'intervallo; il giorno, l'ora e i
minuti, scelti come nella programmazione di Tornello, che Gabriele ha indicato
a modello il 24 dicembre 2026; la variante e l'Elo; nel riquadro delle
condizioni chi si puo' iscrivere; la password e la descrizione. Crea il torneo,
o Invio, controlla i valori: se uno non va lo dice, e il fuoco ci torna. Se
vanno bene la finestra si chiude, e la rilettura e la conferma le fa Orologic
nell'area. Annulla, o Esc, rinuncia.
"""

import datetime

import wx
from GBUtils import Acusticator
from GBwx import STILE_ADATTABILE, GuardiaInvio, adatta_finestra, pannello_scorrevole

from . import aspetto, config, lichess_organizza, tempo
from .config import _

SUONI = {
    # Come il no della finestra dei tag.
    "no": lambda: Acusticator(["e3", 0.2, 0, config.VOLUME], kind=2),
}


def suona(evento):
    """I suoni della finestra; le prove li sostituiscono."""
    SUONI[evento]()


def frecce_in_tondo(riquadro, pulsanti):
    """Le frecce fra i pulsanti di scelta di un riquadro: portano alla voce
    prima o dopo e la scelgono, e dagli estremi girano. Senza, wxMSW tratta le
    frecce di un gruppo che ha il riquadro per genitore come il tabulatore, e
    dall'ultimo giorno la freccia giu' uscirebbe dal gruppo. Come in Tornello,
    result_dialog.py: la scelta viene prima del fuoco, e NVDA dice la voce gia'
    selezionata."""

    def alla_freccia(evento):
        fuoco = wx.Window.FindFocus()
        if evento.GetEventObject() is not riquadro or evento.IsFromTab() or evento.IsWindowChange() or fuoco not in pulsanti:
            evento.Skip()
            return
        passo = 1 if evento.GetDirection() else -1
        arrivo = pulsanti[(pulsanti.index(fuoco) + passo) % len(pulsanti)]
        arrivo.SetValue(True)
        arrivo.SetFocus()

    riquadro.Bind(wx.EVT_NAVIGATION_KEY, alla_freccia)


class FinestraSvizzero(wx.Dialog):
    """torneo sono i dati da cui partire, campo quello su cui mettere il
    fuoco, dopo un rifiuto; avvisa(genitore, testo) dice che cosa non va. Dopo
    OK esito sono i dati scritti, se no None."""

    def __init__(self, genitore, torneo, avvisa, campo=None):
        super().__init__(genitore, title=_("Nuovo torneo svizzero"), style=STILE_ADATTABILE)
        self._avvisa = avvisa
        self._nomi = lichess_organizza.nomi_dei_campi()
        self.esito = None
        self.campi = {}
        # I valori delle scelte, nell'ordine delle loro voci.
        self._valori = {}
        self.pannello = pannello = pannello_scorrevole(self)
        sizer = wx.BoxSizer(wx.VERTICAL)
        # L'ordine di creazione e' quello del Tab, e ogni controllo prende il
        # nome del testo creato subito prima.
        self._testo(pannello, sizer, "nome", torneo.nome)
        self._scelta(pannello, sizer, "tempo", lichess_organizza.TEMPI, tempo.parlato, torneo.tempo)
        self._numero(pannello, sizer, "incremento", 0, lichess_organizza.INCREMENTO_MASSIMO, torneo.incremento)
        self._numero(pannello, sizer, "turni", lichess_organizza.TURNI_MINIMI, lichess_organizza.TURNI_MASSIMI, torneo.turni)
        self._scelta(pannello, sizer, "intervallo", lichess_organizza.INTERVALLI, lichess_organizza.nome_dell_intervallo, torneo.intervallo)
        self._l_inizio(pannello, sizer, torneo.inizio)
        self._scelta(pannello, sizer, "variante", lichess_organizza.VARIANTI, lichess_organizza.nome_della_variante, torneo.variante)
        self._casella(pannello, sizer, "valido", torneo.valido)
        condizioni = wx.StaticBoxSizer(wx.VERTICAL, pannello, _("Condizioni per iscriversi"))
        riquadro = condizioni.GetStaticBox()
        limite = lichess_organizza.nome_del_limite
        self._scelta(riquadro, condizioni, "elo_minimo", lichess_organizza.ELO_MINIMI, limite, torneo.elo_minimo)
        self._scelta(riquadro, condizioni, "elo_massimo", lichess_organizza.ELO_MASSIMI, limite, torneo.elo_massimo)
        self._scelta(riquadro, condizioni, "partite", lichess_organizza.PARTITE, limite, torneo.partite)
        self._scelta(riquadro, condizioni, "eta", lichess_organizza.ETA, lichess_organizza.nome_dell_eta, torneo.eta)
        self._casella(riquadro, condizioni, "solo_titolati", torneo.solo_titolati)
        self._casella(riquadro, condizioni, "gioca_le_tue", torneo.gioca_le_tue)
        sizer.Add(condizioni, 0, wx.EXPAND | wx.ALL, 5)
        self._testo(pannello, sizer, "password", torneo.password)
        self._testo(pannello, sizer, "descrizione", torneo.descrizione, stile=wx.TE_MULTILINE)
        pulsanti = wx.StdDialogButtonSizer()
        self.pulsante_crea = wx.Button(pannello, wx.ID_OK, _("&Crea il torneo"))
        self.pulsante_crea.SetDefault()
        pulsanti.AddButton(self.pulsante_crea)
        pulsanti.AddButton(wx.Button(pannello, wx.ID_CANCEL, _("&Annulla")))
        pulsanti.Realize()
        sizer.Add(pulsanti, 0, wx.ALL | wx.ALIGN_RIGHT, 5)
        pannello.SetSizer(sizer)
        aspetto.applica_alla_finestra(self)
        descrizione = self.campi["descrizione"]
        descrizione.SetMinSize(wx.Size(-1, descrizione.GetCharHeight() * 5))
        adatta_finestra(self, pannello, (640, 520))
        self.Maximize()
        self.Bind(wx.EVT_CHAR_HOOK, self._tasto)
        self.Bind(wx.EVT_BUTTON, lambda _evento: self.conferma(), id=wx.ID_OK)
        self._fuoco_sul_campo(campo or "nome")
        # L'Invio della voce crea, tenuto giu', non preme il pulsante. Dopo un
        # altro tasto un Invio e' un'altra pressione, e vale subito, come
        # nelle caselle di dialoghi (R193).
        self.guardia = GuardiaInvio()
        self._altro_tasto = False

    # I controlli.

    def _etichetta(self, genitore, sizer, campo):
        sizer.Add(wx.StaticText(genitore, label=self._nomi[campo]), 0, wx.LEFT | wx.RIGHT | wx.TOP, 5)

    def _metti(self, sizer, campo, controllo, opzioni=0):
        controllo.SetName(self._nomi[campo])
        self.campi[campo] = controllo
        sizer.Add(controllo, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM | opzioni, 5)

    def _testo(self, genitore, sizer, campo, valore, stile=0):
        self._etichetta(genitore, sizer, campo)
        self._metti(sizer, campo, wx.TextCtrl(genitore, value=valore, style=stile), wx.EXPAND)

    def _numero(self, genitore, sizer, campo, minimo, massimo, valore):
        self._etichetta(genitore, sizer, campo)
        self._metti(sizer, campo, wx.SpinCtrl(genitore, min=minimo, max=massimo, initial=valore))

    def _scelta(self, genitore, sizer, campo, valori, nome, valore):
        self._etichetta(genitore, sizer, campo)
        self._valori[campo] = list(valori)
        controllo = wx.Choice(genitore, choices=[nome(v) for v in self._valori[campo]])
        controllo.SetSelection(self._valori[campo].index(valore))
        self._metti(sizer, campo, controllo)

    def _casella(self, genitore, sizer, campo, valore):
        controllo = wx.CheckBox(genitore, label=self._nomi[campo])
        controllo.SetValue(valore)
        sizer.AddSpacer(5)
        self._metti(sizer, campo, controllo)

    def _l_inizio(self, pannello, sizer, inizio):
        """Un gruppo di pulsanti coi giorni, poi l'ora e i minuti. I pulsanti
        sono figli del riquadro, da cui NVDA prende il nome del gruppo."""
        gruppo = wx.StaticBoxSizer(wx.VERTICAL, pannello, self._nomi["inizio"])
        riquadro = gruppo.GetStaticBox()
        self.giorni = lichess_organizza.giorni_proposti()
        if inizio.date() not in self.giorni:
            # Un modulo riaperto dopo mezzanotte, con l'inizio gia' passato. La
            # stessa ora di oggi lo sposterebbe avanti di quasi un giorno.
            inizio = lichess_organizza.inizio_proposto()
        self.pulsanti_dei_giorni = []
        for numero, giorno in enumerate(self.giorni):
            pulsante = wx.RadioButton(riquadro, label=lichess_organizza.nome_del_giorno(giorno), style=0 if numero else wx.RB_GROUP)
            pulsante.SetValue(giorno == inizio.date())
            gruppo.Add(pulsante, 0, wx.ALL, 2)
            self.pulsanti_dei_giorni.append(pulsante)
        frecce_in_tondo(riquadro, self.pulsanti_dei_giorni)
        sizer.Add(gruppo, 0, wx.EXPAND | wx.ALL, 5)

        def due_cifre(numero):
            return f"{numero:02d}"

        self._scelta(pannello, sizer, "ora", range(24), due_cifre, inizio.hour)
        passo = lichess_organizza.PASSO_DEI_MINUTI
        self._scelta(pannello, sizer, "minuti", range(0, 60, passo), due_cifre, inizio.minute // passo * passo)

    def _fuoco_sul_campo(self, campo):
        # L'inizio che non va e' quasi sempre un'ora gia' passata.
        self.campi["ora" if campo == "inizio" else campo].SetFocus()

    def _tasto(self, evento):
        """Ogni Invio passa dalla guardia; nella descrizione va a capo."""
        if evento.GetKeyCode() in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER):
            vale = self.guardia.vale(evento) or (self._altro_tasto and not evento.IsAutoRepeat())
            self._altro_tasto = False
            if not vale and wx.Window.FindFocus() is not self.campi["descrizione"]:
                return
        else:
            self._altro_tasto = True
        evento.Skip()

    # I dati.

    def _valore(self, campo):
        controllo = self.campi[campo]
        if campo in self._valori:
            return self._valori[campo][controllo.GetSelection()]
        valore = controllo.GetValue()
        return valore.strip() if isinstance(valore, str) else valore

    def giorno_scelto(self):
        return next(giorno for giorno, pulsante in zip(self.giorni, self.pulsanti_dei_giorni, strict=True) if pulsante.GetValue())

    def dati(self):
        """Il torneo scritto nel modulo."""
        inizio = datetime.datetime.combine(self.giorno_scelto(), datetime.time(self._valore("ora"), self._valore("minuti")))
        altri = {campo: self._valore(campo) for campo in self.campi if campo not in ("ora", "minuti")}
        return lichess_organizza.Torneo(inizio=inizio, **altri)

    def _numero_che_non_va(self):
        """Un numero scritto fuori dai limiti: (campo, frase), o (None, None).
        GetValue lo cambierebbe nel limite piu' vicino senza dirlo."""
        for campo in ("incremento", "turni"):
            controllo = self.campi[campo]
            testo = controllo.GetTextValue().strip()
            minimo, massimo = controllo.GetMin(), controllo.GetMax()
            if not (testo.isdecimal() and minimo <= int(testo) <= massimo):
                return campo, _("{campo}: da {minimo} a {massimo}.").format(campo=self._nomi[campo], minimo=minimo, massimo=massimo)
        return None, None

    def conferma(self):
        """Crea il torneo: chiude soltanto se i valori vanno bene."""
        campo, motivo = self._numero_che_non_va()
        torneo = self.dati()
        if not motivo:
            campo, motivo = lichess_organizza.controlla(torneo)
        if motivo:
            suona("no")
            self._avvisa(self, motivo)
            self._fuoco_sul_campo(campo)
            # L'Invio che chiude l'avviso non preme di nuovo il pulsante.
            self.guardia.riparti()
            self._altro_tasto = False
            return
        self.esito = torneo
        self.EndModal(wx.ID_OK)
