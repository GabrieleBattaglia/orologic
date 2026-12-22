# Orologic, prove della rete con l'apertura vera (rilievo R165 della seconda verifica).
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5.6, UltraCode).

"""Le prove di rete sostituivano rete.apri_richiesta, l'apertura di
Orologic, e non la provavano mai (R165). Qui un server finto di Lichess sul
127.0.0.1 della macchina, e l'apertura vera di urllib coi suoi gestori: la
rete fuori non si tocca. Gli indirizzi di Lichess vanno al server finto, che
per rete vale come Lichess. La partita gira col suo ciclo vero e coi tasti
scritti dalla prova: la premossa che non ha la forma di una mossa (R121), e
l'annullamento che passa dalla conferma all'endpoint della Board API, col
motivo del rifiuto (R139)."""

import http.server
import io
import json
import sys
import threading

import pytest

from orologic_modules import board_utils, lichess_board, rete, strato

# La partita vista da Prova, col Bianco: dopo e4 tocca al Nero.
PARTITA = {
    "type": "gameFull",
    "id": "abcd1234",
    "white": {"id": "prova", "name": "Prova", "rating": 1500},
    "black": {"id": "rossi", "name": "Rossi", "rating": 1500},
    "variant": {"key": "standard", "name": "Standard"},
    "clock": {"initial": 600000, "increment": 0},
    "initialFen": "startpos",
    "state": {"type": "gameState", "moves": "e2e4", "wtime": 600000, "btime": 600000, "status": "started"},
}


class _Lichess(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def log_message(self, *_argomenti):
        pass

    def _rispondi(self, codice, dati, intestazioni=()):
        corpo = json.dumps(dati).encode("utf-8")
        self.send_response(codice)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(corpo)))
        for nome, valore in intestazioni:
            self.send_header(nome, valore)
        self.end_headers()
        self.wfile.write(corpo)

    def do_GET(self):
        self.server.ricevute.append(("GET", self.path, self.headers.get("Authorization")))
        if self.path.startswith("/api/board/game/stream/"):
            self.send_response(200)
            self.send_header("Content-Type", "application/x-ndjson")
            self.end_headers()
            self.wfile.write((json.dumps(PARTITA) + "\n").encode("utf-8"))
            self.wfile.flush()
            # Il flusso resta aperto, come quello vero, finche' la prova non
            # finisce.
            self.server.fine.wait(20)
        elif self.path == "/rinvio":
            self.send_response(302)
            self.send_header("Location", f"http://localhost:{self.server.server_port}/arrivo")
            self.send_header("Content-Length", "0")
            self.end_headers()
        elif self.path == "/arrivo":
            self._rispondi(200, {"ok": True})
        elif self.path == "/troppe":
            self._rispondi(429, {"error": "Too many requests"}, [("Retry-After", "7")])
        else:
            self._rispondi(404, {"error": "Not found"})

    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        self.server.ricevute.append(("POST", self.path, self.headers.get("Authorization")))
        if self.path.endswith("/abort"):
            self._rispondi(400, {"error": "This game cannot be aborted"})
        elif "/move/" in self.path:
            self._rispondi(502, {"error": "Bad gateway"})
        else:
            self._rispondi(200, {"ok": True})


@pytest.fixture
def lichess_finto(monkeypatch):
    """Il server finto, e gli indirizzi di Lichess che vanno a lui."""
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Lichess)
    server.daemon_threads = True
    server.ricevute = []
    server.fine = threading.Event()
    threading.Thread(target=server.serve_forever, name="Lichess finto", daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}"
    server.base = base
    vera_prepara, vero_e_di_lichess = rete.prepara, rete.e_di_lichess
    monkeypatch.setattr(rete, "prepara", lambda url, *argomenti, **opzioni: vera_prepara(url.replace("https://lichess.org", base), *argomenti, **opzioni))
    monkeypatch.setattr(rete, "e_di_lichess", lambda indirizzo, solo_https=True: (indirizzo or "").startswith(base) or vero_e_di_lichess(indirizzo, solo_https))
    rete.azzera_limite()
    try:
        yield server
    finally:
        server.fine.set()
        server.shutdown()
        server.server_close()
        rete.azzera_limite()


def test_i_rinvii_veri_non_portano_il_token_fuori_da_lichess(lichess_finto):
    """R137, con l'apertura vera: il rinvio verso un altro host lascia
    indietro il token, che a Lichess arriva."""
    finto = "segreto"
    dati, errore = rete.leggi_json(lichess_finto.base + "/rinvio", token=finto)
    assert errore is None and dati == {"ok": True}
    assert lichess_finto.ricevute == [("GET", "/rinvio", "Bearer segreto"), ("GET", "/arrivo", None)]


def test_il_429_vero_mette_il_freno_col_suo_tempo(lichess_finto):
    """R35, con l'apertura vera: il 429 di Lichess ferma le richieste per i
    secondi del suo Retry-After, e la seguente non parte."""
    dati, errore = rete.leggi_json("https://lichess.org/troppe")
    assert dati is None and errore.codice == 429
    assert 5 < rete.attesa_residua() <= 7
    dati, errore = rete.leggi_json("https://lichess.org/arrivo")
    assert dati is None and "riprova fra" in errore
    assert [percorso for _metodo, percorso, _token in lichess_finto.ricevute] == ["/troppe"]


def test_un_errore_del_server_dopo_una_mossa_dice_che_non_e_arrivata(lichess_finto):
    """R177: ogni errore con un codice era preso per un rifiuto di Lichess,
    e con 429 o 502 dopo una mossa spariva "La mossa non e' arrivata a
    Lichess.": la mossa non era arrivata, e chi giocava non lo sapeva."""
    import queue

    coda = queue.Queue()
    lichess_board.invia_e_riferisci(coda, "abcd1234", "token", "move", "e2e4", fallita="La mossa e4 non e' arrivata a Lichess.")
    esito = coda.get(timeout=10)
    assert not esito["riuscito"] and esito["testo"].startswith("La mossa e4 non e' arrivata a Lichess.")


def test_la_partita_vera_con_la_premossa_e_l_annullamento(lichess_finto, monkeypatch):
    """R121 e R139, col ciclo vero della partita e i tasti scritti: a tratto
    altrui drwa riceve Mossa non valida e Nf3 diventa premossa; abort, dopo
    la conferma, arriva all'endpoint della Board API, e il rifiuto si dice
    col motivo di Lichess. La prova di prima guardava solo la funzione di
    forma e la riga dell'aiuto (R165)."""
    import GBUtils

    uscita = io.StringIO()
    monkeypatch.setattr(sys, "stdout", uscita)
    monkeypatch.setattr(lichess_board, "Acusticator", lambda *_a, **_k: None)
    monkeypatch.setattr(board_utils, "Acusticator", lambda *_a, **_k: None)
    monkeypatch.setattr(lichess_board, "suono_dell_offerta", lambda: None)
    monkeypatch.setattr(GBUtils, "enter_escape", lambda *_a, **_k: True)
    aperta = {}

    def detto(testo):
        return lambda: testo in uscita.getvalue()

    passi = [
        ("drwa\r", lambda: getattr(aperta.get("stato"), "started", False)),
        # Un lancio, fuori da Crazyhouse, non e' una mossa (issue 77).
        ("N@f3\r", detto("Mossa non valida")),
        ("Nf3!\r", lambda: uscita.getvalue().count("Mossa non valida") == 2),
        ("abort\r", detto("Premove impostata: Nf3")),
        (".\r", detto("This game cannot be aborted")),
    ]
    tasti = []

    def kbhit():
        if not tasti and passi and passi[0][1]():
            tasti.extend(passi.pop(0)[0])
        return bool(tasti)

    monkeypatch.setattr(strato, "kbhit", kbhit)
    monkeypatch.setattr(strato, "getwch", lambda: tasti.pop(0))
    filo = threading.Thread(target=lichess_board._gioca_partita, args=("abcd1234", "token", "prova", aperta), daemon=True)
    filo.start()
    try:
        filo.join(20)
        testo = uscita.getvalue()
        assert not filo.is_alive(), testo[-1500:]
    finally:
        # Se la prova cade a meta' il filo della partita esce col punto,
        # prima che la fixture rimetta gli indirizzi veri: restava vivo, e
        # le sue richieste partivano per lichess.org (R179).
        if filo.is_alive():
            passi.clear()
            tasti[:] = list(".\r")
            filo.join(5)
    # La premossa senza i segni: Nf3! si dichiarava poi non piu' valida (R177).
    assert testo.count("Mossa non valida") == 2 and "Premove impostata: Nf3. " in testo
    assert "N@f3." not in testo
    assert "Lichess ha rifiutato la richiesta: This game cannot be aborted" in testo
    assert ("POST", "/api/board/game/abcd1234/abort", "Bearer token") in lichess_finto.ricevute
