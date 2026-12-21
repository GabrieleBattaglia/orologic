# Orologic, prove della guardia delle varianti in Easyfish (issue 91).
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5.5, UltraCode).

"""Easyfish sa giocare solo gli scacchi e gli scacchi 960: una partita di
Crazyhouse, Atomic o di un'altra variante non si apre, lo si dice, e resta
aperta la partita di prima. Prima la scacchiera degli scacchi si costruiva
dal FEN della variante: con Crazyhouse cadeva, con Atomic aveva le regole
sbagliate."""

import io

import chess.pgn
import pytest
from conftest import pompa
from test_easyfish_finestra import _premi, partita

from orologic_modules import compat_chess
from orologic_modules import engine as orologic_engine
from orologic_modules.easyfish import easyfish_app, posizione

MOSSE = "1. e4 e5 2. Nf3 Nc6 *"


def _di(variante):
    intestazione = f'[Variant "{variante}"]\n\n' if variante is not None else ""
    return chess.pgn.read_game(io.StringIO(intestazione + MOSSE))


@pytest.mark.parametrize("variante", [None, "Standard", "standard", "Chess", "From Position", "Chess960", "Fischerandom"])
def test_gli_scacchi_e_i_960_si_aprono(variante):
    assert posizione.variante_da_non_aprire(_di(variante)) is None


@pytest.mark.parametrize("variante", ["Crazyhouse", "Atomic", "Antichess", "Three-check", "King of the Hill", "Racing Kings", "Horde"])
def test_le_varianti_non_si_aprono(variante):
    assert posizione.variante_da_non_aprire(_di(variante)) == variante


def test_una_variante_sconosciuta_non_si_apre():
    """Un nome che python-chess non conosce, come Bughouse: anche lui e' una
    variante, e il nome resta quello dell'intestazione."""
    game = chess.pgn.Game()
    game.headers["Variant"] = "Bughouse"
    assert posizione.variante_da_non_aprire(game) == "Bughouse"
    game.headers["Variant"] = " Crazyhouse "
    assert posizione.variante_da_non_aprire(game) == "Crazyhouse"


def _avviso(variante):
    return f"Questa partita e' di {variante}. Easyfish apre solo partite di scacchi e di Chess960: non la apro."


def test_dal_profilo_la_variante_non_apre_easyfish(finestra, monkeypatch):
    """Come una partita di Crazyhouse scelta nel profilo di Lichess: Easyfish
    non parte, e si torna da dove si e' venuti."""
    monkeypatch.setattr(orologic_engine, "ENGINE", object())
    finestra.avvia_il_nucleo(lambda: easyfish_app.run(partita=_di("Crazyhouse")))
    assert pompa(lambda: not finestra.nucleo.is_alive())
    testo = finestra.area.GetValue()
    assert _avviso("Crazyhouse") in testo
    assert "Benvenuto in Easyfish" not in testo


@pytest.mark.parametrize("comando", [".pa", ".pg"])
def test_pa_e_pg_con_una_variante_lasciano_la_partita_aperta(finestra, monkeypatch, comando):
    """La partita aperta, cambiata, non si salva e non si chiude: la
    variante si rifiuta prima di tutto."""
    game = partita()
    monkeypatch.setattr(orologic_engine, "ENGINE", object())
    salvate = []
    monkeypatch.setattr(easyfish_app, "SaveGameToFile", lambda g: salvate.append(g) or True)
    atomic = _di("Atomic")
    monkeypatch.setattr(easyfish_app, "ScegliPartitaDallaCartella", lambda: atomic)
    monkeypatch.setattr(easyfish_app, "PastePGNFromClipboard", lambda: (atomic, False))
    finestra.avvia_il_nucleo(lambda: easyfish_app.run(partita=game))
    assert pompa(lambda: finestra.attesa.tipo == "area" and finestra.attesa.gioco)
    _premi(finestra, "_Bella\r")
    assert pompa(lambda: compat_chess.leggi_commento(game.end()) == "Bella")
    _premi(finestra, comando + "\r")
    assert pompa(lambda: _avviso("Atomic") in finestra.area.GetValue())
    assert pompa(lambda: finestra.attesa.tipo == "area" and finestra.attesa.gioco)
    assert salvate == []
    assert len(finestra.fornitore()["board"].move_stack) == 5
    assert "Nuova partita caricata." not in finestra.area.GetValue().split(_avviso("Atomic"))[-1]
    # Si esce: la partita cambiata, quella di prima, si salva.
    _premi(finestra, ".\r")
    assert pompa(lambda: not finestra.nucleo.is_alive())
    assert salvate == [game]
