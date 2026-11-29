"""Startup page: the apps that start with Windows, each with its icon and its on/off state. READ-ONLY.

Nothing is changed here (see mrdcln/startup_apps.py). A button opens Task Manager, where the user can turn
apps on or off themselves.
"""
from __future__ import annotations

import customtkinter as ctk

from .. import icons
from .. import startup_apps as sa
from .. import system
from ..i18n import N_, t
from ..widgets import CanvasList, Item, _rounded

NAME = N_("Startup")
GLYPH = "\ue7e8"

LOCATION_LABEL = {
    "hkcu_run": N_("Run key (current user)"),
    "hklm_run": N_("Run key (all users)"),
    "hklm_run32": N_("Run key (all users, 32-bit)"),
    "folder_user": N_("Startup folder (current user)"),
    "folder_common": N_("Startup folder (all users)"),
}


class IconList(CanvasList):
    """A CanvasList whose "text" rows may carry an icon at the left and a short status at the right.

    After the normal render the row's text is moved right and the icon (or a quiet placeholder tile with
    the first letter) is drawn in the gap; `right` is drawn at the right edge (colored by data["right_tone"],
    else the row tone). Rows without `icon` (None) keep their text where it is."""

    def render(self):
        super().render()
        c, p = self.canvas, self.palette()
        shift = self.ICON + 12
        for y0, y1, it, _box in self.rows:
            x, mid = self.PAD_X, (y0 + y1) // 2
            if it.kind == "text" and it.right:
                tone = it.data.get("right_tone", it.tone)
                color = {"warn": p["warn"], "good": p["good"]}.get(tone, p["subtext"])
                c.create_text(self._row_w - x - 4, mid, text=it.right, anchor="e", font=self.fonts["small_b"],
                              fill=color)
            if it.icon is None:
                continue
            for iid in c.find_overlapping(x - 1, y0 + 1, x + 2, y1 - 1):
                if c.type(iid) == "text" and c.itemcget(iid, "anchor") == "nw":
                    c.move(iid, shift, 0)
            top = mid - self.ICON // 2
            if it.icon:
                c.create_image(x, top, image=it.icon, anchor="nw")
            else:
                _rounded(c, x, top, x + self.ICON, top + self.ICON, 6, fill=p["card2"], outline="")
                c.create_text(x + self.ICON // 2, mid, text=(it.text[:1] or "?").upper(), font=self.fonts["small_b"],
                              fill=p["subtext"])


def _clip(text: str, n: int = 90) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= n else text[:n - 1] + "…"


class _Page:
    def __init__(self, app, f):
        self.app = app
        self.items: list[sa.StartupItem] = []
        app.page_header(f, t(NAME), t("The apps that start together with Windows and whether each one is on or off. "
                                      "This page only shows them; use Task Manager to change them."))
        top = app.card(f)
        top.grid(row=1, column=0, sticky="ew")
        top.grid_columnconfigure(1, weight=1)
        self.count = app.stat(top, "Startup")
        self.count.grid(row=0, column=0, rowspan=2, padx=(20, 14), pady=12, sticky="w")
        self.title = app.label(top, t("Not scanned yet"), size=16, weight="bold")
        self.title.grid(row=0, column=1, sticky="sw", pady=(14, 0))
        self.sub = app._auto_wrap(app.label(top, t("Click «Scan» to list the apps that start with Windows."),
                                            role="sub", size=12, wraplength=430))
        self.sub.grid(row=1, column=1, sticky="ew", pady=(0, 14))
        btns = ctk.CTkFrame(top, fg_color="transparent")
        btns.grid(row=0, column=2, rowspan=2, padx=14, pady=12, sticky="e")
        self.btn_taskmgr = app.button(btns, t("Open Task Manager"), self.open_taskmgr, kind="secondary", width=210)
        self.btn_taskmgr.pack(side="right", padx=(8, 0))
        self.btn_scan = app.button(btns, t("Scan"), self.scan, width=120)
        self.btn_scan.pack(side="right")

        self.list = IconList(f, palette=lambda: app.pal, fonts=app.fonts, **app._style("card"))
        app.reg(self.list, "card")
        app.reg(self.list.scroll, "scroll")
        app.lists.append(self.list)
        self.list.grid(row=2, column=0, sticky="nsew", pady=10)
        self.list.set_items([Item("hint", "text", t("Click «Scan» to see what starts with Windows."), tone="muted")])
        log, self.log_box, self.out = app.make_log(f, height=110)
        log.grid(row=3, column=0, sticky="nsew")
        f.grid_rowconfigure(2, weight=4)
        f.grid_rowconfigure(3, weight=1)

    # ------------------------------------------------------------------ scan
    def scan(self):
        app = self.app
        if app.busy:
            app.warn(t("Another task is still running, please wait."))
            return
        holder: dict = {}

        def work():
            self.out(t("» Reading the startup entries…"))
            items = sa.scan()
            sa.fill_publishers(items)
            holder["items"] = items
            holder["png"] = {i.key: icons.png_for(f'"{i.exe}",0') for i in items if i.exe}

        self.btn_scan.configure(state="disabled")
        self._status("…", t("Scanning…"), t("Reading the Run keys and the Startup folders."))
        app.run_bg(work, done=lambda: self.show(holder))

    def _status(self, count: str, title: str, sub: str, tone: str = "accent"):
        p = self.app.pal
        self.count.configure(text=count, text_color={"good": p["good"], "warn": p["warn"]}.get(tone, p["accent_text"]))
        self.title.configure(text=title)
        self.sub.configure(text=sub)

    def show(self, holder: dict):
        app = self.app
        self.btn_scan.configure(state="normal")
        self.items = holder.get("items") or []
        pngs = holder.get("png") or {}
        if not self.items:
            self._status("0", t("No startup apps found"), t("Nothing starts automatically with Windows on this PC."),
                         "good")
            self.list.set_items([Item("none", "text", t("Nothing starts automatically with Windows on this PC."),
                                      tone="muted")])
            self.out(t("{n} startup entries found.", n=0))
            return
        rows = [Item("hint", "text", t("To turn an app on or off: open Task Manager and go to «Startup apps»."),
                     tone="muted")]
        for si in self.items:
            rows.append(Item(si.key, "text", si.name, sub=self._sub(si), right=t("On") if si.enabled else t("Off"),
                             tone="normal" if si.enabled else "muted",
                             data={"item": si, "right_tone": "good" if si.enabled else "muted"},
                             icon=app._png_image(pngs.get(si.key))))
        self.list.set_items(rows)
        n, off = len(self.items), sum(1 for i in self.items if not i.enabled)
        self._status(str(n), t("{n} apps start with Windows", n=n),
                     t("{m} of them are turned off.", m=off) if off else t("None of them is turned off."))
        self.out(t("{n} startup entries found.", n=n))

    @staticmethod
    def _sub(si: sa.StartupItem) -> str:
        where = t(LOCATION_LABEL[si.location])
        return _clip(f"{si.publisher}  ·  {where}" if si.publisher else f"{where}  ·  {si.command}")

    def open_taskmgr(self):
        try:
            system.open_target("taskmgr.exe")
        except Exception as exc:
            self.out(t("[ERROR] Couldn't open Task Manager: {msg}", msg=str(exc)))


def build(app, f):
    app._startup_page = _Page(app, f)


# --------------------------------------------------------------------------- translations
_L = ("tr", "de", "fr", "es", "pt", "it", "ru", "pl", "ja", "zh", "ko")


def _tr(*texts: str) -> dict:
    return dict(zip(_L, texts))


STRINGS = {
    "Startup": _tr("Başlangıç", "Autostart", "Démarrage", "Inicio", "Inicialização", "Avvio", "Автозагрузка",
                   "Autostart", "スタートアップ", "启动项", "시작 프로그램"),
    "Run key (current user)": _tr("Çalıştırma anahtarı (geçerli kullanıcı)", "Run-Schlüssel (aktueller Benutzer)",
                                  "Clé Run (utilisateur actuel)", "Clave Run (usuario actual)",
                                  "Chave Run (usuário atual)", "Chiave Run (utente corrente)",
                                  "Ключ Run (текущий пользователь)", "Klucz Run (bieżący użytkownik)",
                                  "Run キー (現在のユーザー)", "Run 注册表项 (当前用户)", "Run 키 (현재 사용자)"),
    "Run key (all users)": _tr("Çalıştırma anahtarı (tüm kullanıcılar)", "Run-Schlüssel (alle Benutzer)",
                               "Clé Run (tous les utilisateurs)", "Clave Run (todos los usuarios)",
                               "Chave Run (todos os usuários)", "Chiave Run (tutti gli utenti)",
                               "Ключ Run (все пользователи)", "Klucz Run (wszyscy użytkownicy)",
                               "Run キー (すべてのユーザー)", "Run 注册表项 (所有用户)", "Run 키 (모든 사용자)"),
    "Run key (all users, 32-bit)": _tr("Çalıştırma anahtarı (tüm kullanıcılar, 32 bit)",
                                       "Run-Schlüssel (alle Benutzer, 32 Bit)",
                                       "Clé Run (tous les utilisateurs, 32 bits)",
                                       "Clave Run (todos los usuarios, 32 bits)",
                                       "Chave Run (todos os usuários, 32 bits)",
                                       "Chiave Run (tutti gli utenti, 32 bit)",
                                       "Ключ Run (все пользователи, 32 бита)",
                                       "Klucz Run (wszyscy użytkownicy, 32 bity)",
                                       "Run キー (すべてのユーザー、32 ビット)", "Run 注册表项 (所有用户，32 位)",
                                       "Run 키 (모든 사용자, 32비트)"),
    "Startup folder (current user)": _tr("Başlangıç klasörü (geçerli kullanıcı)", "Autostart-Ordner (aktueller Benutzer)",
                                         "Dossier Démarrage (utilisateur actuel)", "Carpeta Inicio (usuario actual)",
                                         "Pasta Inicializar (usuário atual)", "Cartella Esecuzione automatica (utente corrente)",
                                         "Папка автозагрузки (текущий пользователь)",
                                         "Folder Autostart (bieżący użytkownik)",
                                         "スタートアップ フォルダー (現在のユーザー)", "启动文件夹 (当前用户)",
                                         "시작 폴더 (현재 사용자)"),
    "Startup folder (all users)": _tr("Başlangıç klasörü (tüm kullanıcılar)", "Autostart-Ordner (alle Benutzer)",
                                      "Dossier Démarrage (tous les utilisateurs)", "Carpeta Inicio (todos los usuarios)",
                                      "Pasta Inicializar (todos os usuários)",
                                      "Cartella Esecuzione automatica (tutti gli utenti)",
                                      "Папка автозагрузки (все пользователи)", "Folder Autostart (wszyscy użytkownicy)",
                                      "スタートアップ フォルダー (すべてのユーザー)", "启动文件夹 (所有用户)",
                                      "시작 폴더 (모든 사용자)"),
    "Not scanned yet": _tr("Henüz taranmadı", "Noch nicht gescannt", "Pas encore scanné", "Aún sin escanear",
                           "Ainda não examinado", "Non ancora scansionato", "Ещё не сканировалось",
                           "Jeszcze nie przeskanowano", "まだスキャンされていません", "尚未扫描", "아직 검사하지 않음"),
    "Click «Scan» to list the apps that start with Windows.": _tr(
        "Windows ile açılan uygulamaları listelemek için «Tara»'ya tıkla.",
        "Klicke auf «Scannen», um die Apps aufzulisten, die mit Windows starten.",
        "Cliquez sur «Scanner» pour lister les applications lancées avec Windows.",
        "Haz clic en «Escanear» para ver las aplicaciones que se inician con Windows.",
        "Clique em «Examinar» para listar os aplicativos que iniciam com o Windows.",
        "Fai clic su «Scansiona» per elencare le app che si avviano con Windows.",
        "Нажмите «Сканировать», чтобы увидеть приложения, запускающиеся с Windows.",
        "Kliknij «Skanuj», aby zobaczyć aplikacje uruchamiane z Windows.",
        "「スキャン」をクリックすると、Windows と同時に起動するアプリが一覧表示されます。",
        "点击“扫描”，列出随 Windows 启动的应用。",
        "‘검사’를 눌러 Windows와 함께 시작하는 앱을 확인하세요."),
    "Scan": _tr("Tara", "Scannen", "Scanner", "Escanear", "Examinar", "Scansiona", "Сканировать", "Skanuj",
                "スキャン", "扫描", "검사"),
    "Click «Scan» to see what starts with Windows.": _tr(
        "Windows ile nelerin açıldığını görmek için «Tara»'ya tıkla.",
        "Klicke auf «Scannen», um zu sehen, was mit Windows startet.",
        "Cliquez sur «Scanner» pour voir ce qui démarre avec Windows.",
        "Haz clic en «Escanear» para ver qué se inicia con Windows.",
        "Clique em «Examinar» para ver o que inicia com o Windows.",
        "Fai clic su «Scansiona» per vedere cosa si avvia con Windows.",
        "Нажмите «Сканировать», чтобы увидеть, что запускается с Windows.",
        "Kliknij «Skanuj», aby zobaczyć, co uruchamia się z Windows.",
        "「スキャン」をクリックして、Windows と同時に起動するものを確認します。",
        "点击“扫描”，查看随 Windows 启动的内容。",
        "‘검사’를 눌러 Windows와 함께 시작되는 항목을 확인하세요."),
    "Scanning…": _tr("Taranıyor…", "Scanne…", "Scan en cours…", "Escaneando…", "Examinando…", "Scansione…",
                     "Сканирование…", "Skanowanie…", "スキャン中…", "正在扫描…", "검사하는 중…"),
    "Reading the Run keys and the Startup folders.": _tr(
        "Çalıştırma anahtarları ve Başlangıç klasörleri okunuyor.",
        "Run-Schlüssel und Autostart-Ordner werden gelesen.",
        "Lecture des clés Run et des dossiers Démarrage.",
        "Leyendo las claves Run y las carpetas de inicio.",
        "Lendo as chaves Run e as pastas de inicialização.",
        "Lettura delle chiavi Run e delle cartelle di avvio.",
        "Чтение ключей Run и папок автозагрузки.",
        "Odczyt kluczy Run i folderów autostartu.",
        "Run キーとスタートアップ フォルダーを読み込んでいます。",
        "正在读取 Run 注册表项和启动文件夹。",
        "Run 키와 시작 폴더를 읽는 중입니다."),
    "» Reading the startup entries…": _tr(
        "» Başlangıç girdileri okunuyor…", "» Autostart-Einträge werden gelesen…",
        "» Lecture des entrées de démarrage…", "» Leyendo las entradas de inicio…",
        "» Lendo as entradas de inicialização…", "» Lettura delle voci di avvio…",
        "» Чтение записей автозагрузки…", "» Odczyt wpisów autostartu…",
        "» スタートアップ項目を読み込んでいます…", "» 正在读取启动项…", "» 시작 항목을 읽는 중…"),
    "No startup apps found": _tr("Başlangıç uygulaması bulunamadı", "Keine Autostart-Apps gefunden",
                                 "Aucune application de démarrage trouvée", "No se encontraron apps de inicio",
                                 "Nenhum aplicativo de inicialização encontrado", "Nessuna app di avvio trovata",
                                 "Приложения автозагрузки не найдены", "Nie znaleziono aplikacji autostartu",
                                 "スタートアップ アプリは見つかりません", "未找到启动应用", "시작 프로그램이 없습니다"),
    "Nothing starts automatically with Windows on this PC.": _tr(
        "Bu bilgisayarda Windows ile otomatik açılan bir şey yok.",
        "Auf diesem PC startet nichts automatisch mit Windows.",
        "Rien ne démarre automatiquement avec Windows sur ce PC.",
        "En este PC no se inicia nada automáticamente con Windows.",
        "Nada inicia automaticamente com o Windows neste PC.",
        "Su questo PC nulla si avvia automaticamente con Windows.",
        "На этом компьютере ничего не запускается автоматически вместе с Windows.",
        "Na tym komputerze nic nie uruchamia się automatycznie z Windows.",
        "この PC では Windows と同時に自動起動するものはありません。",
        "此电脑上没有随 Windows 自动启动的内容。",
        "이 PC에는 Windows와 함께 자동으로 시작되는 항목이 없습니다."),
    "{n} startup entries found.": _tr(
        "{n} başlangıç girdisi bulundu.", "{n} Autostart-Einträge gefunden.", "{n} entrées de démarrage trouvées.",
        "Se encontraron {n} entradas de inicio.", "{n} entradas de inicialização encontradas.",
        "Trovate {n} voci di avvio.", "Найдено записей автозагрузки: {n}.", "Znaleziono wpisów autostartu: {n}.",
        "スタートアップ項目が {n} 件見つかりました。", "找到 {n} 个启动项。", "시작 항목 {n}개를 찾았습니다."),
    "{n} apps start with Windows": _tr(
        "{n} uygulama Windows ile açılıyor", "{n} Apps starten mit Windows", "{n} applications démarrent avec Windows",
        "{n} aplicaciones se inician con Windows", "{n} aplicativos iniciam com o Windows",
        "{n} app si avviano con Windows", "С Windows запускаются приложений: {n}",
        "Z Windows uruchamia się aplikacji: {n}", "Windows と同時に起動するアプリ: {n} 個",
        "{n} 个应用随 Windows 启动", "Windows와 함께 시작하는 앱 {n}개"),
    "{m} of them are turned off.": _tr(
        "Bunların {m} tanesi kapalı.", "{m} davon sind ausgeschaltet.", "{m} d'entre elles sont désactivées.",
        "{m} de ellas están desactivadas.", "{m} deles estão desligados.", "{m} di queste sono disattivate.",
        "Из них отключено: {m}.", "Wyłączonych: {m}.", "そのうち {m} 個はオフです。",
        "其中 {m} 个已关闭。", "그중 {m}개는 꺼져 있습니다."),
    "None of them is turned off.": _tr(
        "Hiçbiri kapalı değil.", "Keine davon ist ausgeschaltet.", "Aucune n'est désactivée.",
        "Ninguna está desactivada.", "Nenhum está desligado.", "Nessuna è disattivata.", "Ни одно не отключено.",
        "Żadna nie jest wyłączona.", "オフになっているものはありません。", "没有已关闭的项目。", "꺼진 항목이 없습니다."),
    "Another task is still running, please wait.": _tr(
        'Başka bir görev hâlâ çalışıyor, lütfen bekleyin.',
        'Eine andere Aufgabe läuft noch, bitte warten.',
        'Une autre tâche est en cours, veuillez patienter.',
        'Otra tarea sigue en ejecución, espere.',
        'Outra tarefa ainda está em execução, aguarde.',
        "Un'altra attività è ancora in esecuzione, attendi.",
        'Другая задача ещё выполняется, подождите.',
        'Inne zadanie jest nadal uruchomione, poczekaj.',
        '別のタスクを実行中です。しばらくお待ちください。',
        '另一项任务仍在运行,请稍候。',
        '다른 작업이 아직 실행 중입니다. 잠시 기다려 주세요.'),
    'The apps that start together with Windows and whether each one is on or off. This page only shows them; use Task Manager to change them.': _tr(
        "Windows ile birlikte açılan uygulamalar ve her birinin açık mı kapalı mı olduğu. Bu sayfa yalnızca gösterir; değiştirmek için Görev Yöneticisi'ni kullan.",
        'Die Apps, die mit Windows starten, und ob sie jeweils ein- oder ausgeschaltet sind. Diese Seite zeigt sie nur an; ändere sie im Task-Manager.',
        'Les applications lancées avec Windows et leur état (activé ou désactivé). Cette page les affiche seulement ; utilisez le Gestionnaire des tâches pour les modifier.',
        'Las aplicaciones que se inician con Windows y si cada una está activada o desactivada. Esta página solo las muestra; usa el Administrador de tareas para cambiarlas.',
        'Os aplicativos que iniciam com o Windows e se cada um está ligado ou desligado. Esta página apenas os mostra; use o Gerenciador de Tarefas para alterá-los.',
        'Le app che si avviano con Windows e se ciascuna è attiva o disattiva. Questa pagina le mostra soltanto; usa Gestione attività per modificarle.',
        'Приложения, запускающиеся вместе с Windows, и их состояние (включено или выключено). Эта страница только показывает их; изменять нужно в диспетчере задач.',
        'Aplikacje uruchamiane z Windows i informacja, czy każda jest włączona czy wyłączona. Ta strona tylko je pokazuje; zmieniaj je w Menedżerze zadań.',
        'Windows と同時に起動するアプリと、それぞれのオン/オフの状態です。このページは表示のみです。変更にはタスク マネージャーを使ってください。',
        '随 Windows 启动的应用及其开关状态。本页仅供查看；如需更改，请使用任务管理器。',
        'Windows와 함께 시작하는 앱과 각 앱의 켜짐/꺼짐 상태입니다. 이 페이지는 보기만 가능하며, 변경은 작업 관리자에서 하세요.'),
    'Open Task Manager': _tr(
        "Görev Yöneticisi'ni aç",
        'Task-Manager öffnen',
        'Ouvrir le Gestionnaire des tâches',
        'Abrir Administrador de tareas',
        'Abrir Gerenciador de Tarefas',
        'Apri Gestione attività',
        'Открыть диспетчер задач',
        'Otwórz Menedżera zadań',
        'タスク マネージャーを開く',
        '打开任务管理器',
        '작업 관리자 열기'),
    'To turn an app on or off: open Task Manager and go to «Startup apps».': _tr(
        "Bir uygulamayı açmak veya kapatmak için: Görev Yöneticisi'ni açıp «Başlangıç uygulamaları»'na git.",
        'So schaltest du eine App ein oder aus: Task-Manager öffnen und zu «Autostart-Apps» wechseln.',
        'Pour activer ou désactiver une application : ouvrez le Gestionnaire des tâches puis «Applications de démarrage».',
        'Para activar o desactivar una app: abre el Administrador de tareas y ve a «Aplicaciones de arranque».',
        'Para ligar ou desligar um aplicativo: abra o Gerenciador de Tarefas e vá em «Aplicativos de inicialização».',
        "Per attivare o disattivare un'app: apri Gestione attività e vai su «App di avvio».",
        'Чтобы включить или выключить приложение: откройте диспетчер задач и перейдите в «Автозагрузка приложений».',
        'Aby włączyć lub wyłączyć aplikację: otwórz Menedżera zadań i przejdź do «Aplikacje startowe».',
        'アプリのオン/オフを切り替えるには、タスク マネージャーを開き「スタートアップ アプリ」に移動します。',
        '要打开或关闭某个应用：打开任务管理器并转到“启动应用”。',
        '앱을 켜거나 끄려면 작업 관리자를 열고 ‘시작 앱’으로 이동하세요.'),
    'On': _tr(
        'Açık',
        'An',
        'Activé',
        'Activado',
        'Ligado',
        'Attivo',
        'Вкл',
        'Wł.',
        'オン',
        '开',
        '켜짐'),
    'Off': _tr(
        'Kapalı',
        'Aus',
        'Désactivé',
        'Desactivado',
        'Desligado',
        'Disattivo',
        'Выкл',
        'Wył.',
        'オフ',
        '关',
        '꺼짐'),
    "[ERROR] Couldn't open Task Manager: {msg}": _tr(
        '[HATA] Görev Yöneticisi açılamadı: {msg}',
        '[FEHLER] Task-Manager konnte nicht geöffnet werden: {msg}',
        "[ERREUR] Impossible d'ouvrir le Gestionnaire des tâches : {msg}",
        '[ERROR] No se pudo abrir el Administrador de tareas: {msg}',
        '[ERRO] Não foi possível abrir o Gerenciador de Tarefas: {msg}',
        '[ERRORE] Impossibile aprire Gestione attività: {msg}',
        '[ОШИБКА] Не удалось открыть диспетчер задач: {msg}',
        '[BŁĄD] Nie udało się otworzyć Menedżera zadań: {msg}',
        '[エラー] タスク マネージャーを開けませんでした: {msg}',
        '[错误] 无法打开任务管理器：{msg}',
        '[오류] 작업 관리자를 열 수 없습니다: {msg}'),
}
