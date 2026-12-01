# Orologic, prove della coda della barra braille, senza finestre.
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5.5, modalita' auto).

"""I metodi veri della barra di Finestra, chiamati su un oggetto che non e'
un wx.Frame, con la Coda vera di GBsintesi, un orologio finto e
wx.CallAfter sostituito: nessuna finestra e nessun tempo vero (R221). Lo
schema viene dalla lettura della finestra della quarta analisi."""

import collections
import heapq
import itertools

import GBsintesi
import pytest

from orologic_modules import finestra as modulo


class Orologio:
    """Tempo finto, con le chiamate pianificate e quelle di CallAfter."""

    def __init__(self):
        self.ora = 0.0
        self.pianificate = []
        self.dopo = collections.deque()
        self.conta = itertools.count()

    def adesso(self):
        return self.ora

    def pianifica(self, secondi, funzione):
        voce = [self.ora + max(0.001, secondi), next(self.conta), funzione, True]
        heapq.heappush(self.pianificate, voce)

        class Attesa:
            def Stop(_self):
                voce[3] = False

        return Attesa()

    def call_after(self, funzione, *argomenti):
        self.dopo.append((funzione, argomenti))

    def pompa(self):
        while self.dopo:
            funzione, argomenti = self.dopo.popleft()
            funzione(*argomenti)

    def avanza(self, secondi):
        fine = self.ora + secondi
        self.pompa()
        while self.pianificate and self.pianificate[0][0] <= fine:
            quando, _numero, funzione, viva = heapq.heappop(self.pianificate)
            self.ora = max(self.ora, quando)
            if viva:
                funzione()
                self.pompa()
        self.ora = fine


class Voce:
    def __init__(self):
        self.alla_barra = []

    def dici(self, testo, _chiave=None, dove="entrambi", interrompi=False):
        if dove == "braille":
            self.alla_barra.append(testo)
        return True


class FinestraFinta:
    _annuncia_le_righe = modulo.Finestra._annuncia_le_righe
    _alla_coda = modulo.Finestra._alla_coda
    _alla_coda_se_c_e = modulo.Finestra._alla_coda_se_c_e
    _svuota_la_coda_della_barra = modulo.Finestra._svuota_la_coda_della_barra
    _dialogo_appena_aperto = modulo.Finestra._dialogo_appena_aperto
    _blocco_alla_barra = modulo.Finestra._blocco_alla_barra
    annuncia = modulo.Finestra.annuncia

    def __init__(self):
        self.orologio = Orologio()
        self.sintesi = Voce()
        self.annunci = {"attivi": True, "destinazione": "braille", "uscita": "nvda"}
        self.coda_del_braille = GBsintesi.Coda(self._blocco_alla_barra, self.orologio.pianifica, self.orologio.adesso)
        self.righe_oltre_la_barra = 0
        self.testi_della_barra = collections.deque()
        self.braille_libero_dal = 0.0
        self.dialoghi_della_barra = frozenset()
        self._annunci_del_dialogo = []
        self._dialoghi_degli_annunci = None
        self._barra_da_liberare = False
        self.aperti = set()


@pytest.fixture
def barra(monkeypatch):
    finta = FinestraFinta()
    monkeypatch.setattr(modulo, "_dialoghi_aperti", lambda: frozenset(finta.aperti))
    monkeypatch.setattr(modulo.wx, "CallAfter", finta.orologio.call_after)
    return finta


def test_una_riga_del_nucleo_non_lascia_indietro_l_annuncio_del_dialogo(barra):
    """R221, primo punto: ogni riga del nucleo azzerava la memoria degli
    annunci del dialogo, e un annuncio di piu' righe restava in fila a due
    secondi l'una anche dopo un annuncio nuovo dello stesso dialogo."""
    barra.aperti.add("dialogo")
    barra.annuncia(["D1.", "D2.", "D3."])
    barra.orologio.avanza(0.3)
    barra._annuncia_le_righe(["Riga del nucleo."], False)
    barra.orologio.avanza(0.3)
    barra.annuncia(["E1."])
    barra.orologio.avanza(60)
    mostrate = barra.sintesi.alla_barra
    assert "D2." not in mostrate and "D3." not in mostrate
    assert mostrate[-1] == "E1."


def test_l_annuncio_sostituito_non_manda_le_righe_vecchie_a_raffica(barra):
    """R221, terzo punto: togliendo in avanti le righe di un annuncio del
    dialogo, la Coda mostrava ogni volta la seguente, e alla barra
    arrivavano a raffica tutte le righe vecchie."""
    barra.aperti.add("dialogo")
    barra.annuncia(["Spiegazione 1.", "Spiegazione 2.", "Spiegazione 3.", "Spiegazione 4."])
    barra.orologio.avanza(0.5)
    prima = len(barra.sintesi.alla_barra)
    barra.annuncia(["Voce nuova."])
    assert barra.sintesi.alla_barra[prima:] == ["Voce nuova."]


def test_i_numeri_in_fila_si_leggono_dalla_coda(barra):
    """R221, secondo punto: il riallineamento guarda i numeri ancora in
    fila, non quanti sono."""
    primo = barra.coda_del_braille.aggiungi("Uno.", minimo=2.0)
    secondo = barra.coda_del_braille.aggiungi("Due.", minimo=2.0)
    assert modulo._numeri_in_fila(barra.coda_del_braille) == {secondo}
    assert primo != secondo
    assert modulo._numeri_in_fila(object()) is None
