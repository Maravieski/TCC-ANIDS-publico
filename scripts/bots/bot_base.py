"""bot_base.py: aquisição, cliente HTTP do bot (login e navegação do quiz)

MoodleBot: login + navegação de quiz para coleta de tráfego A-NIDS.

Usa apenas stdlib + requests (sem Selenium/BeautifulSoup).
Depende de: requests  (só isso; sorteios via stdlib `random` em run_bot.py)

Convenção de nomeação das sessões de bot:
  bot_<variante>_<NN>_<PROVA>   ex: bot_constante_01_A
Os pcaps gerados pela VPS serão recortados usando t_start/t_end do JSONL de log.
"""

import json
import logging
import re
import time
from datetime import datetime, timezone

import requests

MOODLE_URL = "http://198.18.0.2/moodle"
_UA = "Mozilla/5.0 (X11; Linux x86_64; rv:120.0) Gecko/20100101 Firefox/120.0"


class MoodleBot:
    def __init__(self, base_url: str, username: str, password: str):
        self.base_url = base_url.rstrip("/")
        self.username = username
        self.password = password
        self.sesskey: str | None = None

        self._http = requests.Session()
        self._http.headers["User-Agent"] = _UA
        # Sem keep-alive: o Apache da VPS fecha conexões ociosas em ~5s, e os
        # sleeps entre páginas (5-180s) sempre excedem isso → reusar o socket
        # morto dava RemoteDisconnected. Conexão nova por requisição evita o reset
        # na origem (sem isso o retry+backoff contaminaria o IAT do bot).
        self._http.headers["Connection"] = "close"
        self.log = logging.getLogger(username)

    # ── HTTP com retry (VPS de 1GB derruba conexão sob carga) ──────────────────

    def _do(self, method: str, url: str, **kwargs):
        """GET/POST com retry+backoff em falha de conexão (RemoteDisconnected,
        timeout, ChunkedEncoding). Não re-tenta erros HTTP (4xx/5xx)."""
        kwargs.setdefault("timeout", 30)
        retriable = (
            requests.exceptions.ConnectionError,
            requests.exceptions.Timeout,
            requests.exceptions.ChunkedEncodingError,
        )
        last = None
        for i in range(4):  # 1 tentativa + 3 retries
            try:
                return self._http.request(method, url, **kwargs)
            except retriable as e:
                last = e
                wait = 3 * (i + 1)  # 3s, 6s, 9s
                self.log.warning(
                    "Conexão falhou (%s) — retry %d/3 em %ds  [%s]",
                    type(e).__name__, i + 1, wait, url.rsplit("/", 1)[-1],
                )
                time.sleep(wait)
        raise last

    # ── autenticação ──────────────────────────────────────────────────────────

    def login(self) -> None:
        r = self._do("GET", f"{self.base_url}/login/index.php", timeout=30)
        r.raise_for_status()
        token = re.search(r'name="logintoken"\s+value="([^"]+)"', r.text)
        if not token:
            raise RuntimeError("logintoken não encontrado na página de login")
        r = self._do(
            "POST",
            f"{self.base_url}/login/index.php",
            data={
                "username": self.username,
                "password": self.password,
                "logintoken": token.group(1),
                "anchor": "",
            },
            timeout=30,
        )
        r.raise_for_status()
        if "loginerrormessage" in r.text or "logout" not in r.text.lower():
            raise RuntimeError(f"Login falhou para {self.username!r}")
        self.sesskey = self._sesskey(r.text)
        self.log.info("Login OK  sesskey=%s", self.sesskey)

    # ── navegação de quiz ─────────────────────────────────────────────────────

    def start_attempt(self, cmid: int) -> tuple[int, str]:
        """Abre o quiz e inicia uma tentativa NOVA. Retorna (attempt_id, html_pág0).

        Se houver tentativa em andamento sobrando (ex.: run abortada), finaliza-a
        primeiro — senão o Moodle reabriria a tentativa presa numa página ≠ 0 e a
        navegação descasaria (causa do RemoteDisconnected na página ~3).
        """
        r = self._do(
            "GET", f"{self.base_url}/mod/quiz/view.php", params={"id": cmid}, timeout=30
        )
        r.raise_for_status()

        # limpa tentativas em andamento presas (no máx. algumas iterações)
        for _ in range(5):
            stuck = self._inprogress_attempt(r.text)
            if stuck is None:
                break
            self.log.warning("Tentativa em andamento presa (attempt_id=%d) — finalizando", stuck)
            self._finish_attempt(stuck, cmid)
            r = self._do(
                "GET", f"{self.base_url}/mod/quiz/view.php", params={"id": cmid}, timeout=30
            )
            r.raise_for_status()

        sk = self._sesskey(r.text) or self.sesskey
        r = self._do(
            "POST",
            f"{self.base_url}/mod/quiz/startattempt.php",
            data={"cmid": cmid, "sesskey": sk, "forcenew": "1"},
            timeout=30,
            allow_redirects=True,
        )
        r.raise_for_status()
        sk2 = self._sesskey(r.text)
        if sk2:
            self.sesskey = sk2
        attempt_id = self._attempt_id(r)
        self.log.info("Tentativa iniciada  attempt_id=%d  cmid=%d", attempt_id, cmid)
        return attempt_id, r.text

    def _finish_attempt(self, attempt_id: int, cmid: int) -> None:
        """Finaliza uma tentativa em andamento via summary.php → processattempt.php."""
        r = self._do(
            "GET",
            f"{self.base_url}/mod/quiz/summary.php",
            params={"attempt": attempt_id, "cmid": cmid},
            timeout=30,
        )
        r.raise_for_status()
        sk = self._sesskey(r.text) or self.sesskey
        fields = self._form_fields(r.text)
        fields.update(
            {
                "attempt": str(attempt_id),
                "cmid": str(cmid),
                "finishattempt": "1",
                "timeup": "0",
                "sesskey": sk or "",
                "scrollpos": "",
            }
        )
        r = self._do(
            "POST",
            f"{self.base_url}/mod/quiz/processattempt.php",
            data=fields,
            timeout=60,
            allow_redirects=True,
        )
        r.raise_for_status()

    def fetch_page(self, attempt_id: int, cmid: int, page: int) -> str:
        r = self._do(
            "GET",
            f"{self.base_url}/mod/quiz/attempt.php",
            params={"attempt": attempt_id, "cmid": cmid, "page": page},
            timeout=30,
        )
        r.raise_for_status()
        sk = self._sesskey(r.text)
        if sk:
            self.sesskey = sk
        return r.text

    def submit_page(
        self, attempt_id: int, cmid: int, page: int, html: str, next_page: int
    ) -> str:
        """Submete a página `page` e avança para `next_page` (-1 = finalizar)."""
        fields = self._form_fields(html)
        fields.update(
            {
                "attempt": str(attempt_id),
                "cmid": str(cmid),
                "page": str(page),
                "sesskey": self.sesskey or "",
                "scrollpos": "",
            }
        )
        if next_page == -1:
            fields["finishattempt"] = "1"
            fields["timeup"] = "0"
        else:
            fields["nextpage"] = str(next_page)
        r = self._do(
            "POST",
            f"{self.base_url}/mod/quiz/processattempt.php",
            data=fields,
            timeout=60,
            allow_redirects=True,
        )
        r.raise_for_status()
        sk = self._sesskey(r.text)
        if sk:
            self.sesskey = sk
        return r.text

    # ── sessão completa ───────────────────────────────────────────────────────

    def run_session(
        self,
        cmid: int,
        sleep_fn,
        log_path: str | None = None,
        variante: str = "",
        prova: str = "",
    ) -> dict:
        """
        Executa uma tentativa completa do quiz identificado por `cmid`.
        sleep_fn() → float  (segundos de espera antes de submeter cada página)
        Retorna metadados da sessão (dict); appenda ao log_path se fornecido.
        """
        t_start = datetime.now(timezone.utc)
        self.log.info("Sessão start  cmid=%d  variante=%s  prova=%s", cmid, variante, prova)

        self.login()
        attempt_id, html = self.start_attempt(cmid)
        n_pages = self._count_pages(html)
        self.log.info("Quiz: %d página(s)", n_pages)

        delays: list[float] = []
        for page in range(n_pages):
            if page > 0:
                html = self.fetch_page(attempt_id, cmid, page)
            delay = sleep_fn()
            delays.append(delay)
            self.log.info("  página %d/%d — sleep %.2fs", page + 1, n_pages, delay)
            time.sleep(delay)
            next_page = page + 1 if page < n_pages - 1 else -1
            self.submit_page(attempt_id, cmid, page, html, next_page)

        t_end = datetime.now(timezone.utc)
        meta = {
            "username": self.username,
            "variante": variante,
            "prova": prova,
            "cmid": cmid,
            "attempt_id": attempt_id,
            "t_start": t_start.isoformat(),
            "t_end": t_end.isoformat(),
            "duration_s": round((t_end - t_start).total_seconds(), 1),
            "n_pages": n_pages,
            "delays": [round(d, 3) for d in delays],
            "delay_mean": round(sum(delays) / len(delays), 3) if delays else 0,
        }
        self.log.info(
            "Sessão fim  attempt=%d  dur=%.0fs  delay_mean=%.2fs",
            attempt_id,
            meta["duration_s"],
            meta["delay_mean"],
        )
        if log_path:
            with open(log_path, "a") as f:
                f.write(json.dumps(meta, ensure_ascii=False) + "\n")
        return meta

    # ── helpers privados ──────────────────────────────────────────────────────

    @staticmethod
    def _sesskey(html: str) -> str | None:
        for pat in (
            r'"sesskey"\s*:\s*"([^"]+)"',
            r'name="sesskey"\s+value="([^"]+)"',
            r'[?&]sesskey=([A-Za-z0-9]{10,})',
        ):
            m = re.search(pat, html)
            if m:
                return m.group(1)
        return None

    @staticmethod
    def _inprogress_attempt(html: str) -> int | None:
        """Detecta tentativa EM ANDAMENTO na página view.php do quiz.

        Tentativa em andamento gera link para `attempt.php?attempt=N` (continuar);
        tentativa finalizada gera link para `review.php` — logo só casa quando há
        uma presa. Locale-independent (não depende de texto 'Continuar'/'Continue').
        """
        m = re.search(r'attempt\.php\?attempt=(\d+)', html)
        return int(m.group(1)) if m else None

    @staticmethod
    def _attempt_id(response) -> int:
        m = re.search(r'[?&]attempt=(\d+)', response.url)
        if not m:
            m = re.search(r'[?&]attempt=(\d+)', response.text)
        if not m:
            m = re.search(r'"attempt"\s*:\s*(\d+)', response.text)
        if not m:
            raise RuntimeError(f"attempt_id não encontrado  url={response.url}")
        return int(m.group(1))

    @staticmethod
    def _count_pages(html: str) -> int:
        """Conta páginas do quiz pela navegação lateral.

        Moodle renderiza um <a class="qnbutton"> por questão/página.
        Não usa page=N em hrefs (navegação via JS), então regex de URL não funciona.
        """
        btns = re.findall(r'class="[^"]*qnbutton[^"]*"', html, re.IGNORECASE)
        if btns:
            return len(btns)
        # fallback: page= em URLs (caso alguma versão use href direto)
        pages = {int(p) for p in re.findall(r'[?&]page=(\d+)', html)}
        return max(pages) + 1 if pages else 1

    @staticmethod
    def _form_fields(html: str) -> dict:
        """Extrai todos os campos do #responseform (hidden + visible)."""
        form_m = re.search(
            r'<form[^>]+id="responseform"[^>]*>(.*?)</form>',
            html,
            re.DOTALL | re.IGNORECASE,
        )
        if not form_m:
            form_m = re.search(
                r'<form[^>]+processattempt[^>]*>(.*?)</form>',
                html,
                re.DOTALL | re.IGNORECASE,
            )
        content = form_m.group(1) if form_m else html

        fields: dict[str, str] = {}
        # hidden + text inputs
        for m in re.finditer(
            r'<input[^>]+name="([^"]+)"[^>]*(?:value="([^"]*)")?',
            content,
            re.IGNORECASE,
        ):
            fields[m.group(1)] = m.group(2) or ""
        # selects (first option)
        for m in re.finditer(
            r'<select[^>]+name="([^"]+)"[^>]*>.*?<option[^>]*value="([^"]*)"',
            content,
            re.DOTALL | re.IGNORECASE,
        ):
            if m.group(1) not in fields:
                fields[m.group(1)] = m.group(2)
        return fields
