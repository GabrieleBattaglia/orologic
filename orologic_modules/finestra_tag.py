# Orologic: la finestra dei tag PGN di Easyfish.
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5.5, modalita' auto).

"""La finestra Tag PGN, come l'ha chiesta Gabriele il 30 novembre 2026, al
posto delle domande di .pt, che restano per il terminale: li' un valore si
poteva solo riscrivere da capo, e l'elenco dei tag era quello di sette.

Un elenco con le caselle native di Windows, per cui NVDA dice selezionato e
non selezionato: prima i sette tag obbligatori del PGN, poi Elo, titoli,
FIDE ID, squadre, TimeControl, Annotator e gli altri dello standard, poi i
tag in piu' che la partita ha gia'. Spazio mette e toglie un tag, ma non gli
obbligatori, che lo standard vuole; Invio chiede il valore in una casella
col valore di adesso, e su un tag non inserito prima lo inserisce. Risultato,
date ed Elo si controllano. OK salva, Annulla ed Esc lasciano tutto com'era.

ECO, Opening, Variation e SubVariation non ci sono: li calcola Easyfish,
quando salva, con le aperture di Lichess (issue 78), e toglie NIC, che era
dell'apertura di prima; FEN, SetUp e Variant li tiene Orologic, e PlyCount,
se la partita lo ha, si conta al salvataggio (R194).
"""

import dataclasses

import wx
from GBUtils import Acusticator
from GBwx import STILE_ADATTABILE, GuardiaInvio, adatta_finestra, pannello_scorrevole

from . import aspetto, board_utils, config
from .config import _
from .lettura_pgn import VIETATI_NEI_TAG, data_valida, elo_valido

TAG_OBBLIGATORI = ("Event", "Site", "Date", "Round", "White", "Black", "Result")
# L'ordine della proposta scelta da Gabriele: gli obbligatori, poi quelli
# che servono di piu', poi gli altri dello standard.
TAG_DELL_ELENCO = (
    *TAG_OBBLIGATORI,
    "WhiteElo", "BlackElo", "WhiteTitle", "BlackTitle", "WhiteFideId", "BlackFideId", "WhiteTeam", "BlackTeam",
    "TimeControl", "Annotator", "EventDate", "Board", "Termination",
    "EventSponsor", "Section", "Stage", "Time", "UTCDate", "UTCTime", "Mode",
    "WhiteUSCF", "BlackUSCF", "WhiteNA", "BlackNA", "WhiteType", "BlackType",
)
# Fuori dall'elenco, e lasciati come sono: quelli che Orologic calcola o
# tiene da se'.
TAG_DI_OROLOGIC = ("SetUp", "FEN", "Variant", "PlyCount", "ECO", "Opening", "Variation", "SubVariation", "NIC")
RISULTATI = ("1-0", "0-1", "1/2-1/2", "*")
# Le fini che chiudono da sole la partita, e la ragione del no per un
# Result diverso (R192); le frasi si traducono quando servono.
FINI_CHE_DECIDONO = {
    "matto": lambda: _("La partita finisce col matto: il risultato e' {risultato}."),
    "stallo": lambda: _("La partita finisce con lo stallo: il risultato e' {risultato}."),
    "materiale": lambda: _("La partita finisce per materiale insufficiente: il risultato e' {risultato}."),
    "75": lambda: _("La partita finisce con la regola delle 75 mosse: il risultato e' {risultato}."),
    "quintupla": lambda: _("La partita finisce con la quintupla ripetizione: il risultato e' {risultato}."),
}
TAG_DELLE_DATE = ("Date", "EventDate", "UTCDate")
TAG_DEGLI_ELO = ("WhiteElo", "BlackElo")
TAG_DEI_NOMI = ("White", "Black")

SUONI = {
    # Come il no della finestra dei disegni: adesso non si puo'.
    "no": lambda: Acusticator(["e3", 0.2, 0, config.VOLUME], kind=2),
}


def suona(evento):
    """I suoni della finestra; le prove li sostituiscono."""
    SUONI[evento]()


@dataclasses.dataclass
class Voce:
    """Un tag dell'elenco: il nome, il valore e se va nella partita. Un tag
    tolto tiene il valore, e rimesso lo ritrova."""

    tag: str
    valore: str
    inserita: bool


def predefinito(tag):
    """Il valore di sconosciuto del PGN."""
    if tag in TAG_DELLE_DATE:
        return "????.??.??"
    if tag == "Result":
        return "*"
    return "?"


def voci_della_partita(intestazioni):
    """Le voci dell'elenco per le intestazioni di una partita: quelle di
    TAG_DELL_ELENCO, poi i tag in piu' della partita, tranne quelli di
    Orologic."""
    voci = [Voce(tag, intestazioni.get(tag, ""), tag in intestazioni) for tag in TAG_DELL_ELENCO]
    voci += [Voce(tag, valore, True) for tag, valore in intestazioni.items() if tag not in TAG_DELL_ELENCO and tag not in TAG_DI_OROLOGIC]
    for voce in voci:
        if voce.tag in TAG_OBBLIGATORI:
            voce.inserita = True
            voce.valore = voce.valore or predefinito(voce.tag)
    return voci


def riga(voce):
    """Event: Rapid Roma; il nome solo, se il tag non ha un valore."""
    return f"{voce.tag}: {voce.valore}" if voce.valore else voce.tag


def controlla(tag, testo):
    """(valore, None) se il testo va bene per il tag, (None, motivo) se no.
    Vuoto vale sconosciuto; i nomi dei giocatori prendono le maiuscole come
    nelle domande del terminale."""
    valore = " ".join(testo.split())
    if not valore:
        return predefinito(tag), None
    # Virgolette, barra rovesciata e graffe rompevano il file salvato
    # (R182, Gabriele, 1 dicembre 2026).
    if VIETATI_NEI_TAG.intersection(valore):
        return None, _("Nel valore non possono stare le virgolette doppie, la barra rovesciata e le parentesi graffe.")
    if tag == "Result" and valore not in RISULTATI:
        return None, _("Il risultato si scrive 1-0, 0-1, 1/2-1/2 o con l'asterisco.")
    # Le regole di date ed Elo sono quelle della ricerca PGN, in
    # lettura_pgn: prima la finestra ne aveva di sue (R189).
    if tag in TAG_DELLE_DATE and not data_valida(valore):
        return None, _("La data si scrive AAAA.MM.GG, coi punti di domanda per le parti che non si sanno.")
    # Il punto di domanda, che la finestra stessa propone, e il trattino
    # sono l'Elo sconosciuto (R188).
    if tag in TAG_DEGLI_ELO and not elo_valido(valore):
        return None, _("L'Elo si scrive solo con le cifre.")
    if tag in TAG_DEI_NOMI:
        valore = config.maiuscole_nomi(valore)
    return valore, None


def applica(intestazioni, voci):
    """Le voci nelle intestazioni: le inserite col loro valore, le altre
    tolte. Vero se qualcosa e' cambiato."""
    prima = dict(intestazioni)
    for voce in voci:
        if voce.inserita:
            # Un tag facoltativo col valore vuoto resta vuoto: prima diventava
            # il punto di domanda, e OK senza toccare niente segnava la
            # partita come cambiata (R191). Un valore scritto nella casella
            # non e' mai vuoto: controlla da' lo sconosciuto.
            obbligatorio = voce.tag in TAG_OBBLIGATORI
            intestazioni[voce.tag] = voce.valore or predefinito(voce.tag) if obbligatorio else voce.valore
        elif voce.tag in intestazioni:
            del intestazioni[voce.tag]
    return dict(intestazioni) != prima


class FinestraTag(wx.Dialog):
    """game e' la partita, i cui tag cambiano solo con applica, dopo OK.
    chiedi_valore(genitore, titolo, domanda, valore) restituisce il testo
    scritto, o None se si annulla; annuncia(righe) dice le ragioni dei no.
    risultato_confermato dice se si e' scritto il risultato: da li' e' di
    chi usa Easyfish, come con le domande del terminale (R173)."""

    def __init__(self, genitore, game, chiedi_valore, annuncia):
        super().__init__(genitore, title=_("Tag PGN"), style=STILE_ADATTABILE)
        self.game = game
        self.voci = voci_della_partita(game.headers)
        self.risultato_confermato = False
        self._chiedi_valore = chiedi_valore
        self._annuncia = annuncia
        # Vero mentre la finestra stessa mette o toglie una casella: gli
        # eventi che ne nascono non sono di chi usa la finestra.
        self._da_qui = False
        pannello = pannello_scorrevole(self)
        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(wx.StaticText(pannello, label=_("Tag della partita")), 0, wx.LEFT | wx.RIGHT | wx.TOP, 5)
        self.elenco = wx.ListCtrl(pannello, style=wx.LC_REPORT | wx.LC_SINGLE_SEL | wx.LC_NO_HEADER)
        self.elenco.SetName(_("Tag della partita"))
        self.elenco.EnableCheckBoxes(True)
        self.elenco.InsertColumn(0, _("Tag della partita"))
        sizer.Add(self.elenco, 1, wx.EXPAND | wx.ALL, 5)
        # Nessun pulsante predefinito: Invio nell'elenco chiede il valore, e
        # non deve chiudere la finestra.
        pulsanti = wx.StdDialogButtonSizer()
        pulsanti.AddButton(wx.Button(pannello, wx.ID_OK, _("&OK")))
        pulsanti.AddButton(wx.Button(pannello, wx.ID_CANCEL, _("&Annulla")))
        pulsanti.Realize()
        sizer.Add(pulsanti, 0, wx.ALL | wx.ALIGN_RIGHT, 5)
        pannello.SetSizer(sizer)
        self.elenco.Bind(wx.EVT_LIST_ITEM_CHECKED, self._messa)
        self.elenco.Bind(wx.EVT_LIST_ITEM_UNCHECKED, self._tolta)
        # Invio lo prende l'elenco, che non lo passa a Windows; il doppio
        # clic resta l'attivazione di Windows.
        self.elenco.Bind(wx.EVT_KEY_DOWN, self._tasto_dell_elenco)
        self.elenco.Bind(wx.EVT_LIST_ITEM_ACTIVATED, lambda evento: self.attiva(evento.GetIndex()))
        self.elenco.Bind(wx.EVT_SIZE, self._larghezza)
        aspetto.applica_alla_finestra(self)
        self.elenco.SetMinSize(wx.Size(-1, self.elenco.GetCharHeight() * 12))
        adatta_finestra(self, pannello, (640, 520))
        self.Maximize()
        self._riempi()
        self.elenco.SetFocus()
        # L'Invio di .pt, tenuto giu', non apre la casella del primo tag (R88).
        self.guardia = GuardiaInvio()

    def _tasto_dell_elenco(self, evento):
        if evento.GetKeyCode() in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER) and not evento.HasAnyModifiers():
            if self.guardia.vale(evento):
                # La riga col fuoco, quella che NVDA legge e dove Spazio
                # mette la casella: con Ctrl e le frecce il fuoco si sposta
                # senza la selezione, e Invio apriva un altro tag (R195).
                scelto = self.elenco.GetFocusedItem()
                if scelto == wx.NOT_FOUND:
                    scelto = self.elenco.GetFirstSelected()
                if scelto != wx.NOT_FOUND:
                    self.attiva(scelto)
            return
        evento.Skip()

    def _riempi(self):
        self._da_qui = True
        try:
            for indice, voce in enumerate(self.voci):
                self.elenco.InsertItem(indice, riga(voce))
                self.elenco.CheckItem(indice, voce.inserita)
        finally:
            self._da_qui = False
        if self.voci:
            self.elenco.Select(0)
            self.elenco.Focus(0)

    def _larghezza(self, evento):
        """La colonna sola prende tutta la larghezza dell'elenco."""
        self.elenco.SetColumnWidth(0, max(self.elenco.GetClientSize().width - 4, 100))
        evento.Skip()

    def _spunta(self, indice, inserita):
        self._da_qui = True
        try:
            self.elenco.CheckItem(indice, inserita)
        finally:
            self._da_qui = False

    def _rinfresca(self, indice):
        self.elenco.SetItemText(indice, riga(self.voci[indice]))

    def _messa(self, evento):
        if self._da_qui:
            return
        indice = evento.GetIndex()
        voce = self.voci[indice]
        voce.inserita = True
        voce.valore = voce.valore or predefinito(voce.tag)
        self._rinfresca(indice)

    def _tolta(self, evento):
        if self._da_qui:
            return
        indice = evento.GetIndex()
        voce = self.voci[indice]
        if voce.tag in TAG_OBBLIGATORI:
            # La casella torna dopo che Windows ha finito di toglierla.
            suona("no")
            self._annuncia([_("{tag} e' obbligatorio nel PGN: il valore si cambia con Invio.").format(tag=voce.tag)])
            wx.CallAfter(self._spunta, indice, True)
            return
        voce.inserita = False

    def attiva(self, indice):
        """Invio: il valore del tag, nella casella, finche' non va bene o si
        annulla. Su un tag non inserito prima lo inserisce, e Annulla lo
        rimette fuori."""
        voce = self.voci[indice]
        era_fuori, valore_di_prima = not voce.inserita, voce.valore
        if era_fuori:
            voce.inserita = True
            voce.valore = voce.valore or predefinito(voce.tag)
            self._spunta(indice, True)
            self._rinfresca(indice)
        testo, motivo = voce.valore, None
        while True:
            # Dopo un valore sbagliato la ragione sta nell'etichetta della
            # casella, che NVDA legge sempre, anche con gli annunci spenti.
            domanda = f"{voce.tag}: " if motivo is None else f"{motivo} {voce.tag}: "
            scritto = self._chiedi_valore(self, _("Tag PGN"), domanda, testo)
            if scritto is None:
                if era_fuori:
                    voce.inserita, voce.valore = False, valore_di_prima
                    self._spunta(indice, False)
                break
            valore, motivo = controlla(voce.tag, scritto)
            if motivo is None and voce.tag == "Result":
                motivo = self._contro_la_fine(valore)
            if motivo is None:
                voce.valore = valore
                if voce.tag == "Result":
                    self.risultato_confermato = True
                break
            suona("no")
            testo = scritto
        self._rinfresca(indice)
        self.elenco.SetFocus()

    def _contro_la_fine(self, risultato):
        """La ragione del no per un Result che contraddice una fine che chiude
        da sola la linea principale, o None. Prima la finestra lo accettava,
        e al giro dopo Easyfish lo rimetteva in silenzio (R192, Gabriele, 1
        dicembre 2026). La triplice e le 50 mosse non correggono un
        risultato deciso, e non contano."""
        fine = board_utils.fine_della_partita(self.game.end().board())
        if fine is None or fine.motivo not in FINI_CHE_DECIDONO or risultato == fine.risultato:
            return None
        return FINI_CHE_DECIDONO[fine.motivo]().format(risultato=fine.risultato)

    def applica(self):
        """Dopo OK: i tag nella partita. (cambiata, risultato confermato)."""
        return applica(self.game.headers, self.voci), self.risultato_confermato


def modifica(genitore, game, chiedi_valore, annuncia):
    """Apre la finestra e aspetta che si chiuda: (partita cambiata,
    risultato confermato); con Annulla (False, False)."""
    with FinestraTag(genitore, game, chiedi_valore, annuncia) as dialogo:
        if dialogo.ShowModal() != wx.ID_OK:
            return False, False
        return dialogo.applica()
