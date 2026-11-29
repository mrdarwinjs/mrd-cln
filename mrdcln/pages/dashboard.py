"""Dashboard: the app's home page. Read-only overview of this PC.

* a summary card (Windows version, uptime, privileges, dry-run badge)
* live gauges for memory, CPU and the system drive, refreshed every ~2 s ONLY while this tab is the
  active one (the loop stops by itself on another tab, when the window is destroyed or when the UI is
  rebuilt for a language change; gui.switch_tab starts it again through the `_tab_hooks` entry)
* "at a glance" tiles fed by what the other pages remembered in the settings (last cleanup, last speed
  analysis, last update check) plus the number of startup entries
* quick-action buttons that only switch to another tab

Nothing on this page changes the system.
"""
from __future__ import annotations

import time
from typing import Optional

import customtkinter as ctk

from .. import sysinfo
from ..i18n import N_, t

NAME = N_("Dashboard")
GLYPH = "\ue80f"
REFRESH_MS = 2000
WARN_AT = 85          # gauge turns to the warning color from this percentage


# ------------------------------------------------------------------ what the other pages remember
def record_clean(settings, rep) -> None:
    """Called by the Cleanup page after a real (non dry-run) cleanup."""
    try:
        if getattr(rep, "dry_run", False):
            return
        settings["last_clean"] = {"time": time.time(), "bytes": int(rep.bytes), "files": int(rep.files)}
    except Exception:
        pass


def record_speed(settings, score: int) -> None:
    """Called by the Speed up page after an analysis."""
    try:
        settings["last_speed"] = {"time": time.time(), "score": int(score)}
    except Exception:
        pass


def record_updates(settings, count: int) -> None:
    """Called by the Updates page after a successful check."""
    try:
        settings["last_update_check"] = {"time": time.time(), "count": int(count)}
    except Exception:
        pass


# ------------------------------------------------------------------ formatting
def human_bytes(n: Optional[float]) -> str:
    if n is None:
        return "—"
    for unit, decimals in (("B", 0), ("KB", 1), ("MB", 1), ("GB", 1)):
        if abs(n) < 1024:
            return f"{n:.{decimals}f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


def ago(ts: float, now: Optional[float] = None) -> str:
    secs = max(0, (time.time() if now is None else now) - ts)
    if secs < 90:
        return t("just now")
    if secs < 3600:
        return t("{n} min ago", n=int(secs // 60))
    if secs < 86400:
        return t("{n} h ago", n=int(secs // 3600))
    return t("{n} d ago", n=int(secs // 86400))


def uptime_text(seconds: Optional[float]) -> str:
    if seconds is None:
        return "—"
    d, h, m = sysinfo.split_uptime(seconds)
    if d:
        return t("{d} d {h} h", d=d, h=h)
    if h:
        return t("{h} h {m} min", h=h, m=m)
    return t("{m} min", m=m)


def _entry(settings, key: str) -> Optional[dict]:
    v = settings.get(key)
    return v if isinstance(v, dict) and isinstance(v.get("time"), (int, float)) else None


# ------------------------------------------------------------------ the page
class _Dash:
    def __init__(self, app, frame):
        self.app, self.frame = app, frame
        self.meter = sysinfo.CpuMeter()
        self.job = None
        self.startup: Optional[int] = None
        self.gauges: dict[str, tuple] = {}
        self.tiles: dict[str, tuple] = {}
        self.quick: list[tuple[str, object]] = []        # (tab, button) of the quick actions

    def open(self, tab: str) -> None:
        """Tiles and quick actions only switch to the page that handles the thing."""
        if self.alive():
            self.app.switch_tab(tab)

    # --- lifecycle
    def alive(self) -> bool:
        try:
            return bool(self.frame.winfo_exists())
        except Exception:
            return False

    def stop(self) -> None:
        if self.job is not None:
            try:
                self.app.after_cancel(self.job)
            except Exception:
                pass
            self.job = None

    def start(self) -> None:
        """The Dashboard became the active tab: refresh everything and run the 2 s loop."""
        self.stop()
        if not self.alive():
            return
        self.startup = sysinfo.startup_count()
        self.refresh_tiles()
        self.refresh_gauges()
        self.job = self.app.after(REFRESH_MS, self._tick)

    def _tick(self) -> None:
        self.job = None
        if not self.alive() or self.app.active_tab != NAME:
            return                                    # another tab, or the widgets are gone: the loop ends
        try:
            minimized = self.app.state() == "iconic"
        except Exception:
            minimized = False
        if not minimized:
            self.refresh_gauges()
        self.job = self.app.after(REFRESH_MS, self._tick)

    # --- content
    def build(self) -> None:
        app, f = self.app, self.frame
        app.page_header(f, t(NAME), t("Your PC at a glance. Read-only: nothing on this page changes your system."))
        f.grid_columnconfigure(0, weight=1)
        self._summary_card(f).grid(row=1, column=0, sticky="ew")
        self._gauge_card(f).grid(row=2, column=0, sticky="ew", pady=(10, 0))
        self._tile_row(f).grid(row=3, column=0, sticky="ew", pady=(10, 0))
        self._actions_card(f).grid(row=4, column=0, sticky="ew", pady=(10, 0))
        f.grid_rowconfigure(5, weight=1)
        self.frame.bind("<Destroy>", lambda e: self.stop(), add="+")      # also fires for the frame's own canvas only
        hooks = app.__dict__.setdefault("_tab_hooks", {})
        hooks[NAME] = self.start

    def _summary_card(self, f):
        from .. import gui
        app = self.app
        card = app.card(f)
        card.grid_columnconfigure(0, weight=1)
        name, build = sysinfo.windows_name()
        title = t("Windows {name} · build {build}", name=name, build=build) if name else t("Windows (version unknown)")
        app.label(card, title, size=20, weight="bold", family=gui.FONT_DISPLAY).grid(
            row=0, column=0, sticky="sw", padx=20, pady=(16, 0))
        self.uptime_lbl = app.label(card, "", role="sub", size=12)
        self.uptime_lbl.grid(row=1, column=0, sticky="nw", padx=20, pady=(2, 16))
        badges = ctk.CTkFrame(card, fg_color="transparent")
        badges.grid(row=0, column=1, rowspan=2, padx=20, sticky="e")
        who = t("Administrator") if app.is_admin else t("Standard user")
        app.label(badges, who, role="good" if app.is_admin else "sub", size=12, weight="bold").pack(side="right")
        self.dry_badge = ctk.CTkLabel(badges, text=t("Dry run mode"), font=(gui.FONT_TEXT, 10, "bold"),
                                      corner_radius=6, height=22, fg_color=app.pal["warn"],
                                      text_color=app.pal["card"])
        if app.settings["dry_run"]:
            self.dry_badge.pack(side="right", padx=(0, 10))
        return card

    def _gauge_card(self, f):
        from .. import gui
        app = self.app
        card = app.card(f)
        for col, (key, caption) in enumerate((("ram", t("Memory")), ("cpu", t("Processor")),
                                              ("disk", t("System drive {drive}", drive=sysinfo.drive_label())))):
            card.grid_columnconfigure(col, weight=1, uniform="gauge")
            box = ctk.CTkFrame(card, fg_color="transparent")
            box.grid(row=0, column=col, sticky="ew", padx=(18 if col == 0 else 9, 18 if col == 2 else 9), pady=14)
            app.label(box, caption, role="sub", size=12).pack(anchor="w")
            value = app.label(box, "—", size=28, weight="bold", family=gui.FONT_DISPLAY)
            value.pack(anchor="w", pady=(2, 6))
            bar = app.styled(ctk.CTkProgressBar, box, "progress", height=8, corner_radius=4)
            bar.set(0)
            bar.pack(fill="x")
            detail = app.label(box, " ", role="sub", size=11)
            detail.pack(anchor="w", pady=(6, 0))
            self.gauges[key] = (value, bar, detail)
        return card

    def _tile_row(self, f):
        from .. import gui
        app = self.app
        row = ctk.CTkFrame(f, fg_color="transparent")
        specs = (("clean", N_("Last cleanup"), "Cleanup"), ("speed", N_("Speed score"), "Speed up"),
                 ("updates", N_("Pending updates"), "Updates"), ("startup", N_("Startup apps"), "Startup"))
        for col, (key, caption, tab) in enumerate(specs):
            row.grid_columnconfigure(col, weight=1, uniform="tile")
            tile = app.card(row)
            tile.grid(row=0, column=col, sticky="nsew", padx=(0 if col == 0 else 5, 0 if col == 3 else 5))
            cap = app.label(tile, t(caption), role="sub", size=11)
            cap.pack(anchor="w", padx=14, pady=(10, 0))
            val = app.label(tile, "—", size=24, weight="bold", family=gui.FONT_DISPLAY)
            val.pack(anchor="w", padx=14)
            sub = app.label(tile, " ", role="sub", size=11)
            sub.pack(anchor="w", padx=14, pady=(0, 10))
            for w in (tile, cap, val, sub):
                w.configure(cursor="hand2")
                w.bind("<Button-1>", lambda e, n=tab: self.open(n))
            self.tiles[key] = (val, sub)
        return row

    def _actions_card(self, f):
        app = self.app
        card = app.card(f)
        app.label(card, t("Quick actions"), role="sub", size=12, weight="bold").pack(anchor="w", padx=18, pady=(12, 6))
        btns = ctk.CTkFrame(card, fg_color="transparent")
        btns.pack(fill="x", padx=14, pady=(0, 10))
        for col in range(3):                       # 3 per row: long labels (ru, de, pl) never get clipped
            btns.grid_columnconfigure(col, weight=1, uniform="quick")
        for i, (label, tab) in enumerate(((t("Clean up"), "Cleanup"), (t("Analyze PC"), "Speed up"),
                                          (t("Check for updates"), "Updates"), (t("Startup apps"), "Startup"),
                                          (t("Disk usage"), "Disk"))):
            btn = app.button(btns, label, lambda n=tab: self.open(n), kind="primary" if i == 0 else "secondary")
            btn.grid(row=i // 3, column=i % 3, sticky="ew", padx=4, pady=4)
            self.quick.append((tab, btn))
        return card

    # --- refresh
    def _set_gauge(self, key: str, percent: Optional[float], detail: str) -> None:
        value, bar, det = self.gauges[key]
        p = self.app.pal
        if percent is None:
            value.configure(text="—", text_color=p["subtext"])
            bar.set(0)
            det.configure(text=detail)
            return
        value.configure(text=f"{percent:.0f}%", text_color=p["warn"] if percent >= WARN_AT else p["text"])
        bar.configure(progress_color=p["warn"] if percent >= WARN_AT else p["accent"])
        bar.set(max(0.0, min(1.0, percent / 100)))
        det.configure(text=detail)

    def refresh_gauges(self) -> None:
        if not self.alive():
            return
        mem = sysinfo.memory_status()
        self._set_gauge("ram", mem.percent if mem else None,
                        t("{used} of {total}", used=human_bytes(mem.used), total=human_bytes(mem.total)) if mem else " ")
        cpu = self.meter.sample()
        if cpu is not None or self.gauges["cpu"][0].cget("text") == "—":
            self._set_gauge("cpu", cpu, " ")
        du = sysinfo.drive_usage()
        self._set_gauge("disk", 100.0 * du[0] / du[1] if du and du[1] else None,
                        t("{used} of {total}", used=human_bytes(du[0]), total=human_bytes(du[1])) if du else " ")
        self.uptime_lbl.configure(text=t("Up {time}", time=uptime_text(sysinfo.uptime_seconds())))

    def refresh_tiles(self) -> None:
        if not self.alive():
            return
        p, s = self.app.pal, self.app.settings
        val, sub = self.tiles["clean"]
        c = _entry(s, "last_clean")
        if c:
            val.configure(text=human_bytes(c.get("bytes", 0)), text_color=p["good"])
            sub.configure(text=t("{when} · {files} files", when=ago(c["time"]), files=c.get("files", 0)))
        else:
            val.configure(text=t("Never"), text_color=p["subtext"])
            sub.configure(text=" ")
        val, sub = self.tiles["speed"]
        sp = _entry(s, "last_speed")
        if sp:
            score = int(sp.get("score", 0))
            val.configure(text=str(score), text_color=p["good"] if score >= 80 else
                          (p["warn"] if score < 50 else p["accent_text"]))
            sub.configure(text=t("out of 100 · {when}", when=ago(sp["time"])))
        else:
            val.configure(text="—", text_color=p["subtext"])
            sub.configure(text=t("Not analyzed yet"))
        val, sub = self.tiles["updates"]
        up = _entry(s, "last_update_check")
        if up:
            n = int(up.get("count", 0))
            val.configure(text=str(n) if n else "✔", text_color=p["warn"] if n else p["good"])
            sub.configure(text=t("Checked {when}", when=ago(up["time"])) if n
                          else t("All apps are up to date · {when}", when=ago(up["time"])))
        else:
            val.configure(text="—", text_color=p["subtext"])
            sub.configure(text=t("Not checked yet"))
        val, sub = self.tiles["startup"]
        if self.startup is None:
            val.configure(text="—", text_color=p["subtext"])
            sub.configure(text=" ")
        else:
            val.configure(text=str(self.startup), text_color=p["accent_text"])
            sub.configure(text=t("Start with Windows"))


def build(app, f):
    _Dash(app, f).build()


# ------------------------------------------------------------------ translations: {english: {code: text}}
def _tr(*texts: str) -> dict[str, str]:
    return dict(zip(("tr", "de", "fr", "es", "pt", "it", "ru", "pl", "ja", "zh", "ko"), texts))


STRINGS = {
    "Dashboard": _tr("Panel", "Übersicht", "Tableau de bord", "Panel", "Painel", "Panoramica", "Главная",
                     "Pulpit", "ダッシュボード", "仪表板", "대시보드"),
    "Your PC at a glance. Read-only: nothing on this page changes your system.": _tr(
        "Bilgisayarına tek bakışta. Salt okunur: bu sayfa sisteminde hiçbir şeyi değiştirmez.",
        "Ihr PC auf einen Blick. Nur lesend: Diese Seite ändert nichts an Ihrem System.",
        "Votre PC en un coup d'œil. Lecture seule : rien sur cette page ne modifie votre système.",
        "Tu PC de un vistazo. Solo lectura: nada en esta página modifica tu sistema.",
        "Seu PC num relance. Somente leitura: nada nesta página altera o sistema.",
        "Il tuo PC a colpo d'occhio. Sola lettura: nulla in questa pagina modifica il sistema.",
        "Ваш ПК с одного взгляда. Только чтение: ничего на этой странице не меняет систему.",
        "Twój komputer w skrócie. Tylko odczyt: nic na tej stronie nie zmienia systemu.",
        "PCの状態をひと目で確認。読み取り専用で、このページはシステムを変更しません。",
        "一览您的电脑状态。只读：此页面不会更改您的系统。",
        "내 PC를 한눈에. 읽기 전용: 이 페이지는 시스템을 변경하지 않습니다."),
    "Windows {name} · build {build}": _tr(
        "Windows {name} · derleme {build}", "Windows {name} · Build {build}", "Windows {name} · build {build}",
        "Windows {name} · compilación {build}", "Windows {name} · build {build}", "Windows {name} · build {build}",
        "Windows {name} · сборка {build}", "Windows {name} · kompilacja {build}", "Windows {name} · ビルド {build}",
        "Windows {name} · 版本号 {build}", "Windows {name} · 빌드 {build}"),
    "Windows (version unknown)": _tr(
        "Windows (sürüm bilinmiyor)", "Windows (Version unbekannt)", "Windows (version inconnue)",
        "Windows (versión desconocida)", "Windows (versão desconhecida)", "Windows (versione sconosciuta)",
        "Windows (версия неизвестна)", "Windows (wersja nieznana)", "Windows(バージョン不明)",
        "Windows（版本未知）", "Windows(버전 알 수 없음)"),
    "Up {time}": _tr("Çalışma süresi {time}", "Laufzeit {time}", "Allumé depuis {time}", "Activo {time}",
                     "Ligado há {time}", "Attivo da {time}", "Работает {time}", "Działa {time}", "稼働 {time}",
                     "已运行 {time}", "가동 {time}"),
    "{d} d {h} h": _tr("{d} g {h} sa", "{d} T {h} Std", "{d} j {h} h", "{d} d {h} h", "{d} d {h} h", "{d} g {h} h",
                       "{d} д {h} ч", "{d} d {h} godz.", "{d}日{h}時間", "{d} 天 {h} 小时", "{d}일 {h}시간"),
    "{h} h {m} min": _tr("{h} sa {m} dk", "{h} Std {m} Min", "{h} h {m} min", "{h} h {m} min", "{h} h {m} min",
                         "{h} h {m} min", "{h} ч {m} мин", "{h} godz. {m} min", "{h}時間{m}分",
                         "{h} 小时 {m} 分钟", "{h}시간 {m}분"),
    "{m} min": _tr("{m} dk", "{m} Min", "{m} min", "{m} min", "{m} min", "{m} min", "{m} мин", "{m} min",
                   "{m}分", "{m} 分钟", "{m}분"),
    "Administrator": _tr("Yönetici", "Administrator", "Administrateur", "Administrador", "Administrador",
                         "Amministratore", "Администратор", "Administrator", "管理者", "管理员", "관리자"),
    "Standard user": _tr("Standart kullanıcı", "Standardbenutzer", "Utilisateur standard", "Usuario estándar",
                         "Usuário padrão", "Utente standard", "Обычный пользователь", "Użytkownik standardowy",
                         "標準ユーザー", "标准用户", "표준 사용자"),
    "Dry run mode": _tr("Simülasyon modu", "Testlaufmodus", "Mode simulation", "Modo simulación",
                        "Modo de simulação", "Modalità simulazione", "Пробный режим", "Tryb symulacji",
                        "ドライランモード", "试运行模式", "시험 실행 모드"),
    "Memory": _tr("Bellek", "Arbeitsspeicher", "Mémoire", "Memoria", "Memória", "Memoria", "Память", "Pamięć",
                  "メモリ", "内存", "메모리"),
    "Processor": _tr("İşlemci", "Prozessor", "Processeur", "Procesador", "Processador", "Processore",
                     "Процессор", "Procesor", "プロセッサ", "处理器", "프로세서"),
    "System drive {drive}": _tr("Sistem sürücüsü {drive}", "Systemlaufwerk {drive}", "Lecteur système {drive}",
                                "Unidad del sistema {drive}", "Unidade do sistema {drive}",
                                "Unità di sistema {drive}", "Системный диск {drive}", "Dysk systemowy {drive}",
                                "システムドライブ {drive}", "系统盘 {drive}", "시스템 드라이브 {drive}"),
    "{used} of {total}": _tr("{total} içinde {used}", "{used} von {total}", "{used} sur {total}",
                             "{used} de {total}", "{used} de {total}", "{used} su {total}", "{used} из {total}",
                             "{used} z {total}", "{used} / {total}", "{used} / {total}", "{used} / {total}"),
    "Last cleanup": _tr("Son temizlik", "Letzte Bereinigung", "Dernier nettoyage", "Última limpieza",
                        "Última limpeza", "Ultima pulizia", "Последняя очистка", "Ostatnie czyszczenie",
                        "前回のクリーンアップ", "上次清理", "마지막 정리"),
    "Speed score": _tr("Hız puanı", "Geschwindigkeitswert", "Score de vitesse", "Puntuación de velocidad",
                       "Pontuação de velocidade", "Punteggio velocità", "Оценка скорости", "Wynik szybkości",
                       "速度スコア", "速度评分", "속도 점수"),
    "Pending updates": _tr("Bekleyen güncellemeler", "Ausstehende Updates", "Mises à jour en attente",
                           "Actualizaciones pendientes", "Atualizações pendentes", "Aggiornamenti in sospeso",
                           "Ожидающие обновления", "Oczekujące aktualizacje", "保留中の更新", "待处理更新",
                           "대기 중인 업데이트"),
    "Startup apps": _tr("Başlangıç uygulamaları", "Autostart-Apps", "Apps au démarrage", "Apps de inicio",
                        "Apps de inicialização", "App all'avvio", "Автозапуск", "Aplikacje startowe",
                        "スタートアップアプリ", "启动项", "시작 프로그램"),
    "just now": _tr("az önce", "gerade eben", "à l'instant", "justo ahora", "agora mesmo", "proprio ora",
                    "только что", "przed chwilą", "たった今", "刚刚", "방금"),
    "{n} min ago": _tr("{n} dk önce", "vor {n} Min.", "il y a {n} min", "hace {n} min", "há {n} min",
                       "{n} min fa", "{n} мин назад", "{n} min temu", "{n}分前", "{n} 分钟前", "{n}분 전"),
    "{n} h ago": _tr("{n} sa önce", "vor {n} Std.", "il y a {n} h", "hace {n} h", "há {n} h", "{n} h fa",
                     "{n} ч назад", "{n} godz. temu", "{n}時間前", "{n} 小时前", "{n}시간 전"),
    "{n} d ago": _tr("{n} gün önce", "vor {n} T.", "il y a {n} j", "hace {n} d", "há {n} d", "{n} g fa",
                     "{n} д назад", "{n} d temu", "{n}日前", "{n} 天前", "{n}일 전"),
    "Never": _tr("Hiç", "Nie", "Jamais", "Nunca", "Nunca", "Mai", "Никогда", "Nigdy", "なし", "从未", "없음"),
    "{when} · {files} files": _tr("{when} · {files} dosya", "{when} · {files} Dateien", "{when} · {files} fichiers",
                                  "{when} · {files} archivos", "{when} · {files} arquivos", "{when} · {files} file",
                                  "{when} · файлов: {files}", "{when} · plików: {files}", "{when} · {files} ファイル",
                                  "{when} · {files} 个文件", "{when} · 파일 {files}개"),
    "Not analyzed yet": _tr("Henüz analiz edilmedi", "Noch nicht analysiert", "Pas encore analysé",
                            "Aún sin analizar", "Ainda não analisado", "Non ancora analizzato",
                            "Ещё не анализировалось", "Jeszcze nie przeanalizowano", "未分析", "尚未分析",
                            "아직 분석 안 됨"),
    "out of 100 · {when}": _tr("100 üzerinden · {when}", "von 100 · {when}", "sur 100 · {when}", "de 100 · {when}",
                               "de 100 · {when}", "su 100 · {when}", "из 100 · {when}", "na 100 · {when}",
                               "100点中 · {when}", "满分 100 · {when}", "100점 만점 · {when}"),
    "Not checked yet": _tr("Henüz denetlenmedi", "Noch nicht geprüft", "Pas encore vérifié", "Aún sin comprobar",
                           "Ainda não verificado", "Non ancora controllato", "Ещё не проверялось",
                           "Jeszcze nie sprawdzono", "未確認", "尚未检查", "아직 확인 안 됨"),
    "Checked {when}": _tr("Denetlendi: {when}", "Geprüft {when}", "Vérifié {when}", "Comprobado {when}",
                          "Verificado {when}", "Controllato {when}", "Проверено {when}", "Sprawdzono {when}",
                          "確認 {when}", "检查于 {when}", "확인 {when}"),
    "All apps are up to date · {when}": _tr(
        "Tüm uygulamalar güncel · {when}", "Alle Apps aktuell · {when}", "Toutes les apps sont à jour · {when}",
        "Todas las apps al día · {when}", "Todos os apps atualizados · {when}", "Tutte le app aggiornate · {when}",
        "Все приложения обновлены · {when}", "Wszystkie aplikacje aktualne · {when}", "すべて最新 · {when}",
        "所有应用均为最新 · {when}", "모든 앱이 최신 · {when}"),
    "Start with Windows": _tr("Windows ile açılır", "Starten mit Windows", "Démarrent avec Windows",
                              "Inician con Windows", "Iniciam com o Windows", "Si avviano con Windows",
                              "Запускаются с Windows", "Uruchamiane z Windows", "Windowsと同時に起動",
                              "随 Windows 启动", "Windows와 함께 시작"),
    "Quick actions": _tr("Hızlı işlemler", "Schnellaktionen", "Actions rapides", "Acciones rápidas",
                         "Ações rápidas", "Azioni rapide", "Быстрые действия", "Szybkie akcje", "クイック操作",
                         "快速操作", "빠른 작업"),
    "Clean up": _tr("Temizle", "Bereinigen", "Nettoyer", "Limpiar", "Limpar", "Pulisci", "Очистить", "Wyczyść",
                    "クリーンアップ", "清理", "정리"),
    "Analyze PC": _tr("PC'yi analiz et", "PC analysieren", "Analyser le PC", "Analizar PC", "Analisar PC",
                      "Analizza PC", "Анализ ПК", "Analizuj komputer", "PCを分析", "分析电脑", "PC 분석"),
    "Check for updates": _tr("Güncellemeleri denetle", "Nach Updates suchen", "Rechercher des mises à jour",
                             "Buscar actualizaciones", "Buscar atualizações", "Cerca aggiornamenti",
                             "Проверить обновления", "Sprawdź aktualizacje", "更新を確認", "检查更新",
                             "업데이트 확인"),
    "Disk usage": _tr("Disk kullanımı", "Speicherbelegung", "Utilisation du disque", "Uso del disco",
                      "Uso do disco", "Utilizzo disco", "Использование диска", "Zajęcie dysku", "ディスク使用量",
                      "磁盘占用", "디스크 사용량"),
}
