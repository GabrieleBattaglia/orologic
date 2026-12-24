# Orologic: la finestra del messaggio ai membri di una squadra di Lichess.
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5.6, UltraCode).

"""Il testo per i membri di una squadra, issue 57, tappa 9. La logica sta in
lichess_organizza.py.

Un campo solo, a piu' righe: Invio va a capo, e per finire si va col Tab su
Continua. La lunghezza si controlla li', e il testo resta. La finestra non
manda niente: la rilettura e la conferma le fa Orologic nell'area. Annulla, o
Esc, rinuncia, e se il testo e' cambiato chiede prima.
"""

import wx
from GBwx import STILE_ADATTABILE, GuardiaInvio, adatta_finestra, pannello_scorrevole

from . import aspetto, lichess_organizza
from .config import _
from .finestra_svizzero import suona


class FinestraMessaggio(wx.Dialog):
    """nome e' quello della squadra, testo quello da mostrare;
    avvisa(genitore, testo) dice che cosa non va, chiedi_conferma(genitore,
    testo) chiede si' o no. partenza e' il testo della prima apertura, se la
    finestra si riapre su uno gia' scritto. Dopo Continua esito e' il testo,
    se no None."""

    def __init__(self, genitore, nome, testo, avvisa, chiedi_conferma, partenza=None):
        super().__init__(genitore, title=_("Messaggio ai membri di {nome}").format(nome=nome), style=STILE_ADATTABILE)
        self._avvisa = avvisa
        self._chiedi_conferma = chiedi_conferma
        self._di_partenza = testo if partenza is None else partenza
        self.esito = None
        pannello = pannello_scorrevole(self)
        sizer = wx.BoxSizer(wx.VERTICAL)
        etichetta = _("Messaggio, da {minimo} a {massimo} caratteri").format(
            minimo=lichess_organizza.MESSAGGIO_MINIMO, massimo=lichess_organizza.MESSAGGIO_MASSIMO
        )
        sizer.Add(wx.StaticText(pannello, label=etichetta), 0, wx.LEFT | wx.RIGHT | wx.TOP, 5)
        self.testo = wx.TextCtrl(pannello, value=testo, style=wx.TE_MULTILINE)
        self.testo.SetName(etichetta)
        sizer.Add(self.testo, 1, wx.EXPAND | wx.ALL, 5)
        pulsanti = wx.StdDialogButtonSizer()
        self.pulsante_continua = wx.Button(pannello, wx.ID_OK, _("&Continua"))
        pulsanti.AddButton(self.pulsante_continua)
        pulsanti.AddButton(wx.Button(pannello, wx.ID_CANCEL, _("&Annulla")))
        pulsanti.Realize()
        sizer.Add(pulsanti, 0, wx.ALL | wx.ALIGN_RIGHT, 5)
        pannello.SetSizer(sizer)
        aspetto.applica_alla_finestra(self)
        self.testo.SetMinSize(wx.Size(-1, self.testo.GetCharHeight() * 10))
        adatta_finestra(self, pannello, (640, 400))
        self.Maximize()
        self.Bind(wx.EVT_CHAR_HOOK, self._tasto)
        self.Bind(wx.EVT_BUTTON, lambda _evento: self.continua(), id=wx.ID_OK)
        self.Bind(wx.EVT_BUTTON, lambda _evento: self.annulla(), id=wx.ID_CANCEL)
        self.Bind(wx.EVT_CLOSE, lambda _evento: self.annulla())
        self.testo.SetFocus()
        self.testo.SetInsertionPoint(0)
        # L'Invio della voce del menu, tenuto giu', metterebbe righe vuote nel
        # testo: finche' non lo si rilascia non vale.
        self.guardia = GuardiaInvio()

    def _tasto(self, evento):
        if evento.GetKeyCode() in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER) and self.guardia is not None and not self.guardia.vale(evento):
            return
        # Dopo un altro tasto un Invio e' un'altra pressione, e vale subito,
        # come nelle caselle di dialoghi (R193).
        self.guardia = None
        evento.Skip()

    def continua(self):
        testo = self.testo.GetValue().strip()
        motivo = lichess_organizza.il_messaggio_non_va(testo)
        if motivo:
            suona("no")
            self._avvisa(self, motivo)
            self.testo.SetFocus()
            # L'Invio che chiude l'avviso non va a capo nel testo.
            self.guardia = GuardiaInvio()
            return
        self.esito = testo
        self.EndModal(wx.ID_OK)

    def annulla(self):
        cambiato = self.testo.GetValue().strip() != self._di_partenza.strip()
        if cambiato and not self._chiedi_conferma(self, _("Il testo che hai scritto si perde. Chiudo lo stesso?")):
            self.testo.SetFocus()
            self.guardia = GuardiaInvio()
            return
        self.EndModal(wx.ID_CANCEL)
