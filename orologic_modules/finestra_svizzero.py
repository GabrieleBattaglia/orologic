# Orologic: il modulo per creare o cambiare un torneo svizzero di Lichess.
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5.6, UltraCode).

"""Il modulo di uno svizzero, issue 57, tappe 7 e 8. La logica sta in
lichess_organizza.py.

Il nome, il tempo, l'incremento, i turni e l'intervallo; il giorno, l'ora e i
minuti, scelti come nella programmazione di Tornello, che Gabriele ha indicato
a modello il 24 dicembre 2026; la variante e l'Elo; nel riquadro delle
condizioni chi si puo' iscrivere; la password e la descrizione. Crea il torneo,
o Invio, controlla i valori: se uno non va lo dice, e il fuoco ci torna. Se
vanno bene la finestra si chiude, e la rilettura e la conferma le fa Orologic
nell'area. Annulla, o Esc, rinuncia.

Con la scheda di un torneo gia' creato il modulo lo cambia: parte dai dati di
adesso, e quelli che Lichess non fa rileggere partono dalla voce com'e' adesso,
o da un campo vuoto. Le condizioni di adesso si leggono in un campo loro. A
torneo cominciato il tempo, l'inizio e la variante non ci sono, perche' non si
cambiano piu'.
"""

import dataclasses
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
    fuoco, dopo un rifiuto; avvisa(genitore, testo) dice che cosa non va;
    scheda e' quella di Lichess, per un torneo da cambiare. Dopo OK esito sono
    i dati scritti, se no None."""

    def __init__(self, genitore, torneo, avvisa, campo=None, scheda=None):
        super().__init__(genitore, title=_("Cambia il torneo svizzero") if scheda else _("Nuovo torneo svizzero"), style=STILE_ADATTABILE)
        self._avvisa = avvisa
        self._torneo = torneo
        self._scheda = scheda
        self._nomi = lichess_organizza.nomi_dei_campi(da_cambiare=bool(scheda))
        self.esito = None
        self.campi = {}
        # I valori delle scelte, nell'ordine delle loro voci.
        self._valori = {}
        self.pannello = pannello = pannello_scorrevole(self)
        sizer = wx.BoxSizer(wx.VERTICAL)
        # L'ordine di creazione e' quello del Tab, e ogni controllo prende il
        # nome del testo creato subito prima.
        non_iniziato = not lichess_organizza.iniziato(scheda)
        self._testo(pannello, sizer, "nome", torneo.nome)
        if non_iniziato:
            self._scelta(pannello, sizer, "tempo", lichess_organizza.TEMPI, tempo.parlato, torneo.tempo)
            self._numero(pannello, sizer, "incremento", 0, lichess_organizza.INCREMENTO_MASSIMO, torneo.incremento)
        self._numero(pannello, sizer, "turni", lichess_organizza.turni_minimi(scheda), lichess_organizza.TURNI_MASSIMI, torneo.turni)
        self._scelta(pannello, sizer, "intervallo", self._anche_adesso(lichess_organizza.INTERVALLI), lichess_organizza.nome_dell_intervallo, torneo.intervallo)
        if non_iniziato:
            self._l_inizio(pannello, sizer, torneo.inizio)
            self._scelta(pannello, sizer, "variante", lichess_organizza.VARIANTI, lichess_organizza.nome_della_variante, torneo.variante)
        self._casella(pannello, sizer, "valido", torneo.valido)
        condizioni = wx.StaticBoxSizer(wx.VERTICAL, pannello, _("Condizioni per iscriversi"))
        riquadro = condizioni.GetStaticBox()
        limite = lichess_organizza.nome_del_limite
        self.condizioni_di_adesso = None
        if scheda:
            self._le_condizioni_di_adesso(riquadro, condizioni)
        self._scelta(riquadro, condizioni, "elo_minimo", self._anche_adesso(lichess_organizza.ELO_MINIMI), limite, torneo.elo_minimo)
        self._scelta(riquadro, condizioni, "elo_massimo", self._anche_adesso(lichess_organizza.ELO_MASSIMI), limite, torneo.elo_massimo)
        self._scelta(riquadro, condizioni, "partite", self._anche_adesso(lichess_organizza.PARTITE), limite, torneo.partite)
        self._scelta(riquadro, condizioni, "eta", self._anche_adesso(lichess_organizza.ETA), lichess_organizza.nome_dell_eta, torneo.eta)
        for nome in ("solo_titolati", "gioca_le_tue"):
            if scheda:
                # Una casella avrebbe due stati soli, e qui ne servono tre.
                self._scelta(riquadro, condizioni, nome, (None, True, False), lichess_organizza.si_o_no, getattr(torneo, nome))
            else:
                self._casella(riquadro, condizioni, nome, getattr(torneo, nome))
        sizer.Add(condizioni, 0, wx.EXPAND | wx.ALL, 5)
        self._testo(pannello, sizer, "password", torneo.password or "")
        if scheda and scheda.get("password"):
            self._casella(pannello, sizer, "togli_la_password", torneo.password == "")
        self._testo(pannello, sizer, "descrizione", torneo.descrizione or "", stile=wx.TE_MULTILINE)
        pulsanti = wx.StdDialogButtonSizer()
        self.pulsante_crea = wx.Button(pannello, wx.ID_OK, _("&Cambia il torneo") if scheda else _("&Crea il torneo"))
        self.pulsante_crea.SetDefault()
        pulsanti.AddButton(self.pulsante_crea)
        pulsanti.AddButton(wx.Button(pannello, wx.ID_CANCEL, _("&Annulla")))
        pulsanti.Realize()
        sizer.Add(pulsanti, 0, wx.ALL | wx.ALIGN_RIGHT, 5)
        pannello.SetSizer(sizer)
        aspetto.applica_alla_finestra(self)
        descrizione = self.campi["descrizione"]
        descrizione.SetMinSize(wx.Size(-1, descrizione.GetCharHeight() * 5))
        if self.condizioni_di_adesso is not None:
            self.condizioni_di_adesso.SetMinSize(wx.Size(-1, descrizione.GetCharHeight() * 4))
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

    def _anche_adesso(self, valori):
        """In un torneo da cambiare, davanti ai valori, com'e' adesso."""
        return (None, *valori) if self._scheda else valori

    def _le_condizioni_di_adesso(self, riquadro, sizer):
        nome = _("Condizioni di adesso")
        sizer.Add(wx.StaticText(riquadro, label=nome), 0, wx.LEFT | wx.RIGHT | wx.TOP, 5)
        testo = "\n".join(lichess_organizza._condizioni_nella_scheda(self._scheda)) or _("nessuna")
        self.condizioni_di_adesso = wx.TextCtrl(riquadro, value=testo, style=wx.TE_MULTILINE | wx.TE_READONLY | wx.TE_DONTWRAP)
        self.condizioni_di_adesso.SetName(nome)
        sizer.Add(self.condizioni_di_adesso, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 5)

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
        if valore not in self._valori[campo]:
            # Un torneo creato altrove puo' avere un valore fuori elenco.
            self._valori[campo].append(valore)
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
        proposti = lichess_organizza.giorni_proposti()
        if not self._scheda and inizio.date() < proposti[0]:
            # Un modulo riaperto dopo mezzanotte, con l'inizio gia' passato. La
            # stessa ora di oggi lo sposterebbe avanti di quasi un giorno.
            inizio = lichess_organizza.inizio_proposto()
        # Un torneo creato sul sito puo' essere piu' lontano, o rimandato da
        # Lichess, e a un minuto qualunque: il suo giorno e il suo minuto ci
        # sono sempre, anche quando si torna qui dopo averne scelti altri.
        self._originale = lichess_organizza.dalla_scheda(self._scheda).inizio if self._scheda else inizio
        self.giorni = sorted({*proposti, inizio.date(), self._originale.date()})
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
        self._scelta(pannello, sizer, "minuti", sorted({*range(0, 60, passo), inizio.minute, self._originale.minute}), due_cifre, inizio.minute)

    def _fuoco_sul_campo(self, campo):
        # L'inizio che non va e' quasi sempre un'ora gia' passata. A torneo
        # cominciato alcuni campi non ci sono.
        self.campi.get("ora" if campo == "inizio" else campo, self.campi["nome"]).SetFocus()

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
        """Il torneo scritto nel modulo. In uno da cambiare un campo di testo
        vuoto lascia tutto com'e', e quello che il modulo non mostra resta."""
        scritti = {campo: self._valore(campo) for campo in self.campi if campo not in ("ora", "minuti", "togli_la_password")}
        if "ora" in self.campi:
            inizio = datetime.datetime.combine(self.giorno_scelto(), datetime.time(self._valore("ora"), self._valore("minuti")))
            # I secondi, che il modulo non ha, non sono un cambiamento.
            scritti["inizio"] = self._originale if inizio == self._originale.replace(second=0, microsecond=0) else inizio
        if self._scheda:
            scritti["nome"] = scritti["nome"] or self._scheda.get("name", "")
            scritti["descrizione"] = scritti["descrizione"] or None
            scritti["password"] = scritti["password"] or ("" if self._togli_la_password() else None)
        return dataclasses.replace(self._torneo, **scritti)

    def _togli_la_password(self):
        return "togli_la_password" in self.campi and self._valore("togli_la_password")

    def _numero_che_non_va(self):
        """Un numero scritto fuori dai limiti: (campo, frase), o (None, None).
        GetValue lo cambierebbe nel limite piu' vicino senza dirlo."""
        for campo in ("incremento", "turni"):
            if campo not in self.campi:
                continue
            controllo = self.campi[campo]
            testo = controllo.GetTextValue().strip()
            minimo, massimo = controllo.GetMin(), controllo.GetMax()
            if not (testo.isdecimal() and minimo <= int(testo) <= massimo):
                return campo, _("{campo}: da {minimo} a {massimo}.").format(campo=self._nomi[campo], minimo=minimo, massimo=massimo)
        return None, None

    def conferma(self):
        """Crea o cambia il torneo: chiude soltanto se i valori vanno bene."""
        campo, motivo = self._numero_che_non_va()
        torneo = self.dati()
        if not motivo and torneo.password and self._togli_la_password():
            campo, motivo = "password", _("Hai scritto una password nuova e hai scelto di toglierla: lascia una cosa sola.")
        if not motivo:
            campo, motivo = lichess_organizza.controlla(torneo, scheda=self._scheda)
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
