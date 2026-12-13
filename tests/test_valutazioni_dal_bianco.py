# Orologic, prove delle valutazioni dal lato del Bianco.
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5.5, modalita' auto).

"""Gabriele, collaudo del 30 novembre 2026: in tutta Orologic la
valutazione si da' dal lato del Bianco, positiva quando sta meglio il
Bianco e negativa quando sta meglio il Nero. L'analisi di s in Easyfish, e
con lei quella della finestra e della partita contro il motore, e i comandi
e, w, t, q e x dell'analisi manuale la davano dal lato di chi ha il tratto:
col Nero a muovere i segni si capovolgevano. Il comando e mostrava anche i
centesimi grezzi del motore, +50 e #+2, e r il matto come -299.98.

Nello stesso collaudo, la linea di matto nelle analisi di Easyfish come
nell'analisi automatica (9.9.2): a parole il matto dice chi lo da', e .ac
scrive intera la linea che porta al matto, invece di tagliarla a dieci
semimosse prima del matto. Poi anche q e x dell'analisi manuale (9.9.3)."""

import chess
import chess.engine
import chess.pgn

from orologic_modules import board_utils, compat_chess, engine
from orologic_modules.easyfish import analysis_utils, easyfish_app, posizione

# Il Nero ha il tratto, dopo 1. e4: il motore da' punteggi e probabilita'
# dal suo lato.
NERO_AL_TRATTO = chess.Board("rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1")
MOSSA_DEL_NERO = chess.Move.from_uci("e7e5")


def linea(punteggio, wdl=None):
    """Una linea del motore col Nero al tratto, dal lato del Nero."""
    info = {"pv": [MOSSA_DEL_NERO], "score": chess.engine.PovScore(punteggio, chess.BLACK)}
    if wdl:
        info["wdl"] = chess.engine.PovWdl(chess.engine.Wdl(*wdl), chess.BLACK)
    return info


# Il Nero meglio di mezzo pedone, con 60% di vittorie sue; il Nero che da'
# matto in due; il Bianco meglio di un pedone e venti; il Bianco che da'
# matto in tre.
NERO_MEGLIO = linea(chess.engine.Cp(50), (600, 300, 100))
NERO_DA_MATTO = linea(chess.engine.Mate(2))
BIANCO_MEGLIO = linea(chess.engine.Cp(-120))
BIANCO_DA_MATTO = linea(chess.engine.Mate(-3))


class MotoreFinto:
    def __init__(self, linee):
        self.linee = linee
        self.id = {"name": "Finto"}
        self.options = {}

    def analyse(self, _board, _limite, multipv=1):
        return self.linee[:multipv]


def partita_col_nero_al_tratto():
    return chess.pgn.Game.from_board(NERO_AL_TRATTO)


def motore_che_risponde(monkeypatch, linee):
    monkeypatch.setattr(engine, "ENGINE", object())
    monkeypatch.setattr(engine, "Acusticator", lambda *_a, **_k: None)
    monkeypatch.setattr(engine, "_analizza_con_cache", lambda _board, _linee: linee)


def test_le_righe_di_s_sono_dal_lato_del_bianco():
    righe = posizione.righe_dell_analisi(NERO_AL_TRATTO, [NERO_MEGLIO, NERO_DA_MATTO, BIANCO_MEGLIO, BIANCO_DA_MATTO])
    assert righe == ["1. -0.50 (10.0/30.0/60.0) e5", "2. -M2 e5", "3. +1.20 e5", "4. M3 e5"]


def test_la_forma_verbosa_di_s_e_dal_lato_del_bianco():
    righe = analysis_utils.forma_verbosa(NERO_AL_TRATTO, [NERO_MEGLIO, NERO_DA_MATTO, BIANCO_DA_MATTO])
    teste = [riga for riga in righe if riga.startswith("Linea ")]
    assert teste == ["Linea 1: -0.50, vittoria 10%, patta 30%, sconfitta 60%", "Linea 2: il Nero dà matto in 2", "Linea 3: il Bianco dà matto in 3"]


def test_l_analisi_di_s_col_motore_e_dal_lato_del_bianco():
    """Il percorso intero di s nell'esploratore, di .a nella partita contro
    il motore e di Analizza nel navigatore della finestra."""
    _analisi, righe = analysis_utils.analizza(NERO_AL_TRATTO, MotoreFinto([NERO_MEGLIO, BIANCO_DA_MATTO]), 1, 2)
    assert righe[-3:] == ["Le linee:", "1. -0.50 (10.0/30.0/60.0) e5", "2. M3 e5"]


def test_le_linee_di_e_sono_dal_lato_del_bianco(monkeypatch, capsys):
    motore_che_risponde(monkeypatch, [NERO_MEGLIO, NERO_DA_MATTO])
    monkeypatch.setattr(engine.ui, "enter_escape", lambda *_a: False)
    engine._comandi_informativi("e", partita_col_nero_al_tratto())
    uscita = capsys.readouterr().out
    assert "Linea 1 (-0.50): e5" in uscita and "Linea 2 (-M2): e5" in uscita


def test_le_linee_migliori_di_w_sono_dal_lato_del_bianco(monkeypatch, capsys):
    motore_che_risponde(monkeypatch, [NERO_MEGLIO, BIANCO_DA_MATTO])
    risposta = engine._comandi_valutazione("w", partita_col_nero_al_tratto())
    uscita = capsys.readouterr().out
    assert "Linea 1 (-0.50):" in uscita and "Linea 2 (M3):" in uscita
    assert risposta == " BM: -0.50 e5 "


def test_r_dice_il_matto_come_gli_altri(monkeypatch):
    motore_che_risponde(monkeypatch, [NERO_MEGLIO])
    assert engine._comandi_valutazione("r", partita_col_nero_al_tratto()) == " CP: -0.50 "
    motore_che_risponde(monkeypatch, [NERO_DA_MATTO])
    assert engine._comandi_valutazione("r", partita_col_nero_al_tratto()) == " CP: -M2 "


def test_il_matto_gia_dato_ha_il_segno_di_chi_l_ha_dato():
    """R196: sulla posizione gia' di matto mate() vale zero dai due lati, e
    il matto del Bianco e quello del Nero uscivano tutti e due M0. Dal
    lettore UCI arriva PovScore(Mate(0), chi ha il tratto), cioe' chi e'
    mattato (decisione di Gabriele, 1 dicembre 2026)."""
    # Ha il tratto il Bianco, ed e' mattato: il matto e' del Nero.
    assert board_utils.testo_valutazione(chess.engine.PovScore(chess.engine.Mate(0), chess.WHITE)) == "-M0"
    assert board_utils.testo_valutazione(chess.engine.PovScore(chess.engine.Mate(0), chess.BLACK)) == "M0"
    assert board_utils.testo_valutazione(chess.engine.PovScore(chess.engine.MateGiven, chess.WHITE)) == "M0"
    # I matti in piu' mosse e i centesimi non cambiano.
    assert board_utils.testo_valutazione(chess.engine.PovScore(chess.engine.Mate(3), chess.WHITE)) == "M3"
    assert board_utils.testo_valutazione(chess.engine.PovScore(chess.engine.Mate(-3), chess.WHITE)) == "-M3"
    assert board_utils.testo_valutazione(chess.engine.PovScore(chess.engine.Mate(2), chess.BLACK)) == "-M2"
    assert board_utils.testo_valutazione(chess.engine.PovScore(chess.engine.Cp(-35), chess.WHITE)) == "-0.35"


def test_le_probabilita_di_t_sono_quelle_del_motore_dal_lato_del_bianco(monkeypatch):
    """Issue 87: t le prende dal motore, come le linee e Rendi verbosa; il
    Nero che vince 60 volte su 100 e' la sconfitta del Bianco."""
    motore_che_risponde(monkeypatch, [NERO_MEGLIO])
    assert engine._comandi_valutazione("t", partita_col_nero_al_tratto()) == " W:10.0% D:30.0% L:60.0% "
    # Gli stessi numeri della riga di s, che li ha sempre presi dal motore.
    assert "(10.0/30.0/60.0)" in posizione.righe_dell_analisi(NERO_AL_TRATTO, [NERO_MEGLIO])[0]


def test_le_probabilita_di_t_senza_quelle_del_motore_vengono_dal_modello(monkeypatch):
    """La riserva per i motori senza UCI_ShowWDL, sempre dal lato del Bianco."""
    motore_che_risponde(monkeypatch, [linea(chess.engine.Cp(150))])
    del_nero = chess.engine.PovScore(chess.engine.Cp(150), chess.BLACK)
    bianco = compat_chess.probabilita_dal_modello(del_nero, NERO_AL_TRATTO).white()
    assert bianco.wins < bianco.losses
    atteso = f" W:{bianco.wins / 10:.1f}% D:{bianco.draws / 10:.1f}% L:{bianco.losses / 10:.1f}% "
    assert engine._comandi_valutazione("t", partita_col_nero_al_tratto()) == atteso


def test_il_matto_a_parole():
    assert board_utils.matto_a_parole(NERO_DA_MATTO["score"]) == "il Nero dà matto in 2"
    assert board_utils.matto_a_parole(BIANCO_DA_MATTO["score"]) == "il Bianco dà matto in 3"
    assert board_utils.matto_a_parole(chess.engine.PovScore(chess.engine.MateGiven, chess.WHITE)) == "scacco matto"
    assert board_utils.matto_a_parole(NERO_MEGLIO["score"]) is None


def test_il_matto_della_mossa_migliore_dice_chi_lo_da(monkeypatch):
    """q e x come l'analisi automatica (9.9.3): il matto dice chi lo da',
    dal lato del Bianco. Nella 9.9.1 Matto subito in 2 era il matto del
    Nero, prima ancora quello subito da chi aveva il tratto."""
    motore_che_risponde(monkeypatch, [NERO_DA_MATTO])
    assert engine._comandi_valutazione("q", partita_col_nero_al_tratto()).startswith(" BM: Il Nero dà matto in 2, ")
    assert engine.CalculateBest(NERO_AL_TRATTO, bestmove=False, as_san=True)[0] == "Il Nero dà matto in 2:"
    motore_che_risponde(monkeypatch, [BIANCO_DA_MATTO])
    partita = partita_col_nero_al_tratto()
    assert engine._comandi_annotazione("x", partita)
    assert compat_chess.leggi_commento(partita).startswith("[BM: Il Bianco dà matto in 3, ")


# Donna contro re, il Bianco da' matto in sette: la linea di Stockfish,
# tredici semimosse fino al matto.
DONNA_CONTRO_RE = chess.Board("8/8/8/4k3/8/8/8/3QK3 w - - 0 1")
LINEA_DI_MATTO = "Qd7 Kf6 Ke2 Kg5 Qe6 Kh5 Ke3 Kg5 Kf3 Kh5 Kf4 Kh4 Qh6#"


def commento_di_ac(punteggio):
    prova = DONNA_CONTRO_RE.copy()
    pv = []
    for san in LINEA_DI_MATTO.split():
        pv.append(prova.parse_san(san))
        prova.push(pv[-1])
    partita = chess.pgn.Game()
    partita.setup(DONNA_CONTRO_RE)
    motore = MotoreFinto([{"pv": pv, "score": chess.engine.PovScore(punteggio, chess.WHITE)}])
    easyfish_app._analisi_nel_commento(DONNA_CONTRO_RE.copy(), partita, motore, 1, None, None)
    return compat_chess.leggi_commento(partita)


def test_ac_scrive_intera_la_linea_di_matto():
    """Come l'analisi automatica: troncata, la linea si fermava prima del
    matto. Senza matto restano le prime dieci semimosse."""
    assert commento_di_ac(chess.engine.Mate(7)).endswith("[Linea: 1. Qd7 Kf6 2. Ke2 Kg5 3. Qe6 Kh5 4. Ke3 Kg5 5. Kf3 Kh5 6. Kf4 Kh4 7. Qh6#]")
    assert commento_di_ac(chess.engine.Cp(900)).endswith("[Linea: 1. Qd7 Kf6 2. Ke2 Kg5 3. Qe6 Kh5 4. Ke3 Kg5 5. Kf3 Kh5]")
