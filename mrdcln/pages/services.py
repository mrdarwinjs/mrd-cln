"""Services page: Windows background services. READ-ONLY.

Everything is information: the list, the start type and running state of each service, and a plain sentence
for the well-known ones. Nothing is changed here (see mrdcln/services_mgr.py). A button opens the Windows
Services console, where the user can change a service themselves.
"""
from __future__ import annotations

import customtkinter as ctk

from .. import services_mgr as sm
from .. import system
from ..i18n import N_, t
from ..widgets import Item

NAME = N_("Services")
GLYPH = "\ue9f5"

# One plain sentence for each well-known service
EXPLAIN = {
    "DiagTrack": N_("Sends usage and diagnostic data to Microsoft."),
    "dmwappushservice": N_("Routes push messages for telemetry; not needed on a PC."),
    "Fax": N_("Lets this PC send and receive faxes."),
    "RemoteRegistry": N_("Lets other computers change this PC's registry."),
    "XblAuthManager": N_("Xbox Live sign-in; only needed for Xbox games and apps."),
    "XblGameSave": N_("Xbox cloud game saves; only needed for Xbox games."),
    "XboxNetApiSvc": N_("Xbox Live networking; only needed for Xbox games."),
    "MapsBroker": N_("Downloads offline maps; only needed if you use the Maps app."),
    "WMPNetworkSvc": N_("Shares Windows Media Player libraries over the network."),
    "RetailDemo": N_("Demo mode for shop display PCs."),
    "lfsvc": N_("Location service; apps can't read this PC's location without it."),
    "WerSvc": N_("Sends error reports to Microsoft after a crash."),
}

START_LABEL = {"auto": N_("Automatic"), "auto_delayed": N_("Automatic (delayed)"), "demand": N_("Manual"),
               "disabled": N_("Disabled"), "boot": N_("Boot"), "system": N_("System")}


def _clip(text: str, n: int = 140) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= n else text[:n - 1] + "…"


class _Page:
    def __init__(self, app, f):
        self.app = app
        self.services: list[sm.Service] = []
        self.show_all = False
        app.page_header(f, t(NAME), t("The Windows background services and what the well-known ones do. "
                                      "Read-only: to change a service, use the Windows Services console."))
        top = app.card(f)
        top.grid(row=1, column=0, sticky="ew")
        top.grid_columnconfigure(1, weight=1)
        self.count = app.stat(top, "Services")
        self.count.grid(row=0, column=0, rowspan=2, padx=(20, 14), pady=12, sticky="w")
        self.title = app.label(top, t("Not scanned yet"), size=16, weight="bold")
        self.title.grid(row=0, column=1, sticky="sw", pady=(14, 0))
        self.sub = app._auto_wrap(app.label(top, t("Click «Scan» to list the services."), role="sub", size=12,
                                            wraplength=430))
        self.sub.grid(row=1, column=1, sticky="ew", pady=(0, 14))
        btns = ctk.CTkFrame(top, fg_color="transparent")
        btns.grid(row=0, column=2, rowspan=2, padx=14, pady=12, sticky="e")
        self.btn_console = app.button(btns, t("Open Services console"), self.open_console, kind="secondary",
                                      width=230)
        self.btn_console.pack(side="right", padx=(8, 0))
        self.btn_scan = app.button(btns, t("Scan"), self.scan, width=120)
        self.btn_scan.pack(side="right")

        self.list = app.make_list(f)
        self.list.grid(row=2, column=0, sticky="nsew", pady=10)
        self.list.set_items([Item("hint", "text", t("Click «Scan» to see the services on this PC."), tone="muted")])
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
            self.out(t("» Reading the services…"))
            holder["services"] = sm.list_services()

        self.btn_scan.configure(state="disabled")
        self._status("…", t("Scanning…"), t("Reading the Windows service list."))
        app.run_bg(work, done=lambda: self._scanned(holder))

    def _scanned(self, holder: dict):
        self.btn_scan.configure(state="normal")
        self.services = holder.get("services") or []
        self.out(t("{n} services found.", n=len(self.services)))
        self.refresh()

    def _status(self, count: str, title: str, sub: str, tone: str = "accent"):
        p = self.app.pal
        self.count.configure(text=count, text_color={"good": p["good"], "warn": p["warn"]}.get(tone, p["accent_text"]))
        self.title.configure(text=title)
        self.sub.configure(text=sub)

    # ------------------------------------------------------------------ list
    @staticmethod
    def _label(svc: sm.Service) -> str:
        text = t(START_LABEL.get(svc.start_id, START_LABEL["demand"]))
        if svc.state == "RUNNING":
            text += "  ·  " + t("running")
        elif svc.state == "STOPPED":
            text += "  ·  " + t("stopped")
        return text

    def refresh(self):
        """Rebuilds the list and the summary from the services already read (no new scan)."""
        if not self.services:
            self._status("0", t("No services found"), t("The service list could not be read."), "warn")
            self.list.set_items([Item("none", "text", t("The service list could not be read."), tone="warn")])
            return
        known = [s for s in self.services if s.name in sm.KNOWN]
        others = [s for s in self.services if s.name not in sm.KNOWN and (self.show_all or s.third_party)]
        n_third = sum(1 for s in self.services if s.third_party)
        n_running = sum(1 for s in self.services if s.state == "RUNNING")
        self._status(str(len(self.services)), t("{n} services in total", n=len(self.services)),
                     t("{k} added by other software  ·  {r} running", k=n_third, r=n_running))
        items = [Item("showall", "toggle", t("Show Windows' own services too"),
                      sub=t("Read-only information. To change a service, open the Services console."),
                      checked=self.show_all, callback=self._toggle_all)]
        if known:
            items.append(Item("hdr_known", "header", t("Well-known services you may not need")))
        for s in known:
            items.append(Item(f"svc:{s.name}", "text", s.display,
                              sub=_clip(f"{t(EXPLAIN[s.name])}  ·  {s.name}  ·  {self._label(s)}")))
        if others:
            head = t("Windows services ({n})", n=len(others)) if self.show_all else \
                t("Added by other software ({n})", n=len(others))
            items.append(Item("hdr_other", "header", head))
        for s in others:
            parts = [self._label(s), s.name] + ([s.description] if s.description else [])
            items.append(Item(f"other:{s.name}", "text", s.display, sub=_clip("  ·  ".join(parts)), tone="muted"))
        if not others:
            items.append(Item("none_other", "text", t("No services added by other software."), tone="muted"))
        self.list.set_items(items)

    def _toggle_all(self, it, new):
        self.show_all = bool(new)
        it.checked = bool(new)
        self.refresh()
        return False

    def open_console(self):
        try:
            system.open_target("services.msc")
        except Exception as exc:
            self.out(t("[ERROR] Couldn't open the Services console: {msg}", msg=str(exc)))


def build(app, f):
    app._services_page = _Page(app, f)


# --------------------------------------------------------------------------- translations
_L = ("tr", "de", "fr", "es", "pt", "it", "ru", "pl", "ja", "zh", "ko")


def _tr(*texts: str) -> dict:
    return dict(zip(_L, texts))


def _core(*keys: str) -> dict:
    """Texts the main catalogs already translate (kept identical, so no page can disagree with another)."""
    import importlib
    cat = {c: importlib.import_module(f"{__package__.rsplit('.', 1)[0]}.locales.{c}").STRINGS for c in _L}
    return {k: {c: cat[c][k] for c in _L} for k in keys}


STRINGS = {
    **_core("Scan", "Not scanned yet", "Scanning…", "Another task is still running, please wait."),
    "Services": _tr("Hizmetler", "Dienste", "Services", "Servicios", "Serviços", "Servizi", "Службы", "Usługi",
                    "サービス", "服务", "서비스"),
    "Click «Scan» to list the services.": _tr(
        "Hizmetleri listelemek için «Tara»'ya tıkla.", "Klicke auf «Scannen», um die Dienste aufzulisten.",
        "Cliquez sur «Scanner» pour lister les services.", "Haz clic en «Escanear» para ver los servicios.",
        "Clique em «Examinar» para listar os serviços.", "Fai clic su «Scansiona» per elencare i servizi.",
        "Нажмите «Сканировать», чтобы увидеть службы.", "Kliknij «Skanuj», aby wyświetlić usługi.",
        "「スキャン」をクリックすると、サービスが一覧表示されます。", "点击“扫描”，列出服务。",
        "‘검사’를 눌러 서비스를 확인하세요."),
    "Click «Scan» to see the services on this PC.": _tr(
        "Bu bilgisayardaki hizmetleri görmek için «Tara»'ya tıkla.",
        "Klicke auf «Scannen», um die Dienste dieses PCs zu sehen.",
        "Cliquez sur «Scanner» pour voir les services de ce PC.",
        "Haz clic en «Escanear» para ver los servicios de este PC.",
        "Clique em «Examinar» para ver os serviços deste PC.",
        "Fai clic su «Scansiona» per vedere i servizi di questo PC.",
        "Нажмите «Сканировать», чтобы увидеть службы этого компьютера.",
        "Kliknij «Skanuj», aby zobaczyć usługi na tym komputerze.",
        "「スキャン」をクリックして、この PC のサービスを確認します。", "点击“扫描”，查看此电脑上的服务。",
        "‘검사’를 눌러 이 PC의 서비스를 확인하세요."),
    "Reading the Windows service list.": _tr(
        "Windows hizmet listesi okunuyor.", "Die Windows-Dienstliste wird gelesen.",
        "Lecture de la liste des services Windows.", "Leyendo la lista de servicios de Windows.",
        "Lendo a lista de serviços do Windows.", "Lettura dell'elenco dei servizi di Windows.",
        "Чтение списка служб Windows.", "Odczyt listy usług Windows.", "Windows のサービス一覧を読み込んでいます。",
        "正在读取 Windows 服务列表。", "Windows 서비스 목록을 읽는 중입니다."),
    "» Reading the services…": _tr(
        "» Hizmetler okunuyor…", "» Dienste werden gelesen…", "» Lecture des services…", "» Leyendo los servicios…",
        "» Lendo os serviços…", "» Lettura dei servizi…", "» Чтение служб…", "» Odczyt usług…",
        "» サービスを読み込んでいます…", "» 正在读取服务…", "» 서비스를 읽는 중…"),
    "{n} services found.": _tr(
        "{n} hizmet bulundu.", "{n} Dienste gefunden.", "{n} services trouvés.", "Se encontraron {n} servicios.",
        "{n} serviços encontrados.", "Trovati {n} servizi.", "Найдено служб: {n}.", "Znaleziono usług: {n}.",
        "サービスが {n} 件見つかりました。", "找到 {n} 个服务。", "서비스 {n}개를 찾았습니다."),
    "No services found": _tr(
        "Hizmet bulunamadı", "Keine Dienste gefunden", "Aucun service trouvé", "No se encontraron servicios",
        "Nenhum serviço encontrado", "Nessun servizio trovato", "Службы не найдены", "Nie znaleziono usług",
        "サービスが見つかりません", "未找到服务", "서비스를 찾을 수 없습니다"),
    "The service list could not be read.": _tr(
        "Hizmet listesi okunamadı.", "Die Dienstliste konnte nicht gelesen werden.",
        "La liste des services n'a pas pu être lue.", "No se pudo leer la lista de servicios.",
        "Não foi possível ler a lista de serviços.", "Impossibile leggere l'elenco dei servizi.",
        "Не удалось прочитать список служб.", "Nie udało się odczytać listy usług.",
        "サービス一覧を読み取れませんでした。", "无法读取服务列表。", "서비스 목록을 읽을 수 없습니다."),
    "Show Windows' own services too": _tr(
        "Windows'un kendi hizmetlerini de göster", "Auch Windows-eigene Dienste anzeigen",
        "Afficher aussi les services de Windows", "Mostrar también los servicios propios de Windows",
        "Mostrar também os serviços do próprio Windows", "Mostra anche i servizi di Windows",
        "Показывать и собственные службы Windows", "Pokaż także usługi samego Windows",
        "Windows 自体のサービスも表示", "同时显示 Windows 自带服务", "Windows 자체 서비스도 표시"),
    "Added by other software ({n})": _tr(
        "Başka yazılımların eklediği ({n})", "Von anderer Software hinzugefügt ({n})",
        "Ajoutés par d'autres logiciels ({n})", "Añadidos por otro software ({n})",
        "Adicionados por outros programas ({n})", "Aggiunti da altro software ({n})",
        "Добавлены другим ПО ({n})", "Dodane przez inne programy ({n})", "他のソフトウェアが追加 ({n})",
        "其他软件添加的 ({n})", "다른 소프트웨어가 추가 ({n})"),
    "Windows services ({n})": _tr(
        "Windows hizmetleri ({n})", "Windows-Dienste ({n})", "Services Windows ({n})", "Servicios de Windows ({n})",
        "Serviços do Windows ({n})", "Servizi di Windows ({n})", "Службы Windows ({n})", "Usługi Windows ({n})",
        "Windows のサービス ({n})", "Windows 服务 ({n})", "Windows 서비스 ({n})"),
    "No services added by other software.": _tr(
        "Başka yazılımların eklediği hizmet yok.", "Keine von anderer Software hinzugefügten Dienste.",
        "Aucun service ajouté par d'autres logiciels.", "No hay servicios añadidos por otro software.",
        "Nenhum serviço adicionado por outros programas.", "Nessun servizio aggiunto da altro software.",
        "Служб, добавленных другим ПО, нет.", "Brak usług dodanych przez inne programy.",
        "他のソフトウェアが追加したサービスはありません。", "没有其他软件添加的服务。",
        "다른 소프트웨어가 추가한 서비스가 없습니다."),
    "Automatic": _tr("Otomatik", "Automatisch", "Automatique", "Automático", "Automático", "Automatico",
                     "Автоматически", "Automatyczny", "自動", "自动", "자동"),
    "Automatic (delayed)": _tr(
        "Otomatik (gecikmeli)", "Automatisch (verzögert)", "Automatique (différé)", "Automático (retrasado)",
        "Automático (atrasado)", "Automatico (ritardato)", "Автоматически (отложенный запуск)",
        "Automatyczny (opóźniony)", "自動 (遅延開始)", "自动 (延迟启动)", "자동 (지연된 시작)"),
    "Manual": _tr("El ile", "Manuell", "Manuel", "Manual", "Manual", "Manuale", "Вручную", "Ręczny", "手動",
                  "手动", "수동"),
    "Disabled": _tr("Devre dışı", "Deaktiviert", "Désactivé", "Deshabilitado", "Desabilitado", "Disabilitato",
                    "Отключена", "Wyłączony", "無効", "已禁用", "사용 안 함"),
    "Boot": _tr("Önyükleme", "Start", "Démarrage", "Arranque", "Inicialização", "Avvio", "Загрузка", "Rozruch",
                "ブート", "引导", "부팅"),
    "System": _tr("Sistem", "System", "Système", "Sistema", "Sistema", "Sistema", "Системная", "System",
                  "システム", "系统", "시스템"),
    "running": _tr("çalışıyor", "läuft", "en cours", "en ejecución", "em execução", "in esecuzione", "работает",
                   "działa", "実行中", "正在运行", "실행 중"),
    "stopped": _tr("durdu", "angehalten", "arrêté", "detenido", "parado", "arrestato", "остановлена",
                   "zatrzymana", "停止中", "已停止", "중지됨"),
    # what each changeable service does
    "Sends usage and diagnostic data to Microsoft.": _tr(
        "Kullanım ve tanılama verilerini Microsoft'a gönderir.", "Sendet Nutzungs- und Diagnosedaten an Microsoft.",
        "Envoie des données d'utilisation et de diagnostic à Microsoft.",
        "Envía datos de uso y de diagnóstico a Microsoft.", "Envia dados de uso e de diagnóstico para a Microsoft.",
        "Invia dati di utilizzo e diagnostica a Microsoft.", "Отправляет данные об использовании и диагностике в Microsoft.",
        "Wysyła dane o użyciu i diagnostyczne do firmy Microsoft.", "使用状況と診断データを Microsoft に送信します。",
        "向 Microsoft 发送使用情况和诊断数据。", "사용 및 진단 데이터를 Microsoft로 보냅니다."),
    "Routes push messages for telemetry; not needed on a PC.": _tr(
        "Telemetri için anlık iletileri yönlendirir; bilgisayarda gerekmez.",
        "Leitet Push-Nachrichten für Telemetrie weiter; am PC nicht nötig.",
        "Achemine des messages push pour la télémétrie ; inutile sur un PC.",
        "Enruta mensajes push de telemetría; no hace falta en un PC.",
        "Encaminha mensagens push de telemetria; desnecessário em um PC.",
        "Instrada messaggi push per la telemetria; non serve su un PC.",
        "Передаёт push-сообщения для телеметрии; на ПК не нужна.",
        "Przekazuje komunikaty push na potrzeby telemetrii; na komputerze zbędna.",
        "テレメトリ用のプッシュ メッセージを中継します。PC では不要です。", "为遥测转发推送消息；电脑上不需要。",
        "원격 분석용 푸시 메시지를 전달합니다. PC에서는 필요하지 않습니다."),
    "Lets this PC send and receive faxes.": _tr(
        "Bu bilgisayarın faks göndermesini ve almasını sağlar.",
        "Ermöglicht diesem PC das Senden und Empfangen von Faxen.",
        "Permet à ce PC d'envoyer et de recevoir des télécopies.", "Permite que este PC envíe y reciba faxes.",
        "Permite que este PC envie e receba faxes.", "Consente a questo PC di inviare e ricevere fax.",
        "Позволяет этому компьютеру отправлять и принимать факсы.",
        "Umożliwia temu komputerowi wysyłanie i odbieranie faksów.", "この PC でファックスの送受信ができるようにします。",
        "让此电脑收发传真。", "이 PC에서 팩스를 보내고 받을 수 있게 합니다."),
    "Lets other computers change this PC's registry.": _tr(
        "Başka bilgisayarların bu bilgisayarın kayıt defterini değiştirmesine izin verir.",
        "Erlaubt anderen Computern, die Registrierung dieses PCs zu ändern.",
        "Permet à d'autres ordinateurs de modifier le registre de ce PC.",
        "Permite que otros equipos cambien el registro de este PC.",
        "Permite que outros computadores alterem o registro deste PC.",
        "Consente ad altri computer di modificare il registro di questo PC.",
        "Позволяет другим компьютерам изменять реестр этого ПК.",
        "Pozwala innym komputerom zmieniać rejestr tego komputera.",
        "他のコンピューターがこの PC のレジストリを変更できるようにします。", "允许其他电脑修改此电脑的注册表。",
        "다른 컴퓨터가 이 PC의 레지스트리를 변경할 수 있게 합니다."),
    "Xbox Live sign-in; only needed for Xbox games and apps.": _tr(
        "Xbox Live oturum açma; yalnızca Xbox oyunları ve uygulamaları için gerekir.",
        "Xbox-Live-Anmeldung; nur für Xbox-Spiele und -Apps nötig.",
        "Connexion Xbox Live ; nécessaire uniquement pour les jeux et applications Xbox.",
        "Inicio de sesión de Xbox Live; solo hace falta para juegos y apps de Xbox.",
        "Login do Xbox Live; necessário apenas para jogos e aplicativos Xbox.",
        "Accesso a Xbox Live; serve solo per giochi e app Xbox.",
        "Вход в Xbox Live; нужна только для игр и приложений Xbox.",
        "Logowanie do Xbox Live; potrzebne tylko do gier i aplikacji Xbox.",
        "Xbox Live のサインイン。Xbox のゲームとアプリでのみ必要です。", "Xbox Live 登录；仅 Xbox 游戏和应用需要。",
        "Xbox Live 로그인입니다. Xbox 게임과 앱에만 필요합니다."),
    "Xbox cloud game saves; only needed for Xbox games.": _tr(
        "Xbox bulut oyun kayıtları; yalnızca Xbox oyunları için gerekir.",
        "Xbox-Cloud-Spielstände; nur für Xbox-Spiele nötig.",
        "Sauvegardes cloud Xbox ; nécessaires uniquement pour les jeux Xbox.",
        "Partidas guardadas en la nube de Xbox; solo hacen falta para juegos de Xbox.",
        "Jogos salvos na nuvem do Xbox; necessário apenas para jogos Xbox.",
        "Salvataggi cloud di Xbox; servono solo per i giochi Xbox.",
        "Облачные сохранения Xbox; нужны только для игр Xbox.",
        "Zapisy gier Xbox w chmurze; potrzebne tylko do gier Xbox.",
        "Xbox のクラウド セーブ。Xbox のゲームでのみ必要です。", "Xbox 云存档；仅 Xbox 游戏需要。",
        "Xbox 클라우드 게임 저장입니다. Xbox 게임에만 필요합니다."),
    "Xbox Live networking; only needed for Xbox games.": _tr(
        "Xbox Live ağ bağlantısı; yalnızca Xbox oyunları için gerekir.",
        "Xbox-Live-Netzwerk; nur für Xbox-Spiele nötig.",
        "Réseau Xbox Live ; nécessaire uniquement pour les jeux Xbox.",
        "Red de Xbox Live; solo hace falta para juegos de Xbox.",
        "Rede do Xbox Live; necessária apenas para jogos Xbox.",
        "Rete di Xbox Live; serve solo per i giochi Xbox.", "Сеть Xbox Live; нужна только для игр Xbox.",
        "Sieć Xbox Live; potrzebna tylko do gier Xbox.", "Xbox Live のネットワーク。Xbox のゲームでのみ必要です。",
        "Xbox Live 网络；仅 Xbox 游戏需要。", "Xbox Live 네트워킹입니다. Xbox 게임에만 필요합니다."),
    "Downloads offline maps; only needed if you use the Maps app.": _tr(
        "Çevrimdışı haritaları indirir; yalnızca Haritalar uygulamasını kullanıyorsan gerekir.",
        "Lädt Offlinekarten herunter; nur nötig, wenn du die Karten-App nutzt.",
        "Télécharge des cartes hors ligne ; utile seulement si vous utilisez l'app Cartes.",
        "Descarga mapas sin conexión; solo hace falta si usas la app Mapas.",
        "Baixa mapas offline; necessário apenas se você usa o app Mapas.",
        "Scarica mappe offline; serve solo se usi l'app Mappe.",
        "Скачивает офлайн-карты; нужна, только если вы пользуетесь приложением «Карты».",
        "Pobiera mapy offline; potrzebne tylko, jeśli używasz aplikacji Mapy.",
        "オフライン マップをダウンロードします。マップ アプリを使う場合のみ必要です。",
        "下载离线地图；仅在使用“地图”应用时需要。", "오프라인 지도를 다운로드합니다. 지도 앱을 쓸 때만 필요합니다."),
    "Shares Windows Media Player libraries over the network.": _tr(
        "Windows Media Player kitaplıklarını ağ üzerinden paylaşır.",
        "Gibt Windows-Media-Player-Bibliotheken im Netzwerk frei.",
        "Partage les bibliothèques de Windows Media Player sur le réseau.",
        "Comparte las bibliotecas de Windows Media Player en la red.",
        "Compartilha bibliotecas do Windows Media Player na rede.",
        "Condivide le raccolte di Windows Media Player in rete.",
        "Предоставляет общий доступ к библиотекам проигрывателя Windows Media по сети.",
        "Udostępnia biblioteki programu Windows Media Player w sieci.",
        "Windows Media Player のライブラリをネットワークで共有します。",
        "通过网络共享 Windows Media Player 媒体库。", "Windows Media Player 라이브러리를 네트워크로 공유합니다."),
    "Demo mode for shop display PCs.": _tr(
        "Mağaza vitrin bilgisayarları için tanıtım modu.", "Demomodus für Vorführ-PCs im Laden.",
        "Mode démo pour les PC d'exposition en magasin.", "Modo de demostración para PC de exposición en tiendas.",
        "Modo de demonstração para PCs de vitrine em lojas.", "Modalità demo per i PC esposti nei negozi.",
        "Демонстрационный режим для витринных ПК в магазинах.",
        "Tryb demonstracyjny dla komputerów wystawowych w sklepach.", "店頭展示 PC 向けのデモ モードです。",
        "用于商店展示电脑的演示模式。", "매장 전시용 PC를 위한 데모 모드입니다."),
    "Location service; apps can't read this PC's location without it.": _tr(
        "Konum hizmeti; bu olmadan uygulamalar bilgisayarın konumunu okuyamaz.",
        "Ortungsdienst; ohne ihn können Apps den Standort dieses PCs nicht lesen.",
        "Service de localisation ; sans lui, les applications ne peuvent pas lire la position de ce PC.",
        "Servicio de ubicación; sin él, las apps no pueden leer la ubicación de este PC.",
        "Serviço de localização; sem ele, os aplicativos não conseguem ler a localização deste PC.",
        "Servizio di localizzazione; senza di esso le app non possono leggere la posizione di questo PC.",
        "Служба определения местоположения; без неё приложения не узнают местоположение ПК.",
        "Usługa lokalizacji; bez niej aplikacje nie odczytają lokalizacji tego komputera.",
        "位置情報サービス。無効にすると、アプリはこの PC の位置を取得できません。",
        "位置服务；没有它，应用无法读取此电脑的位置。", "위치 서비스입니다. 없으면 앱이 이 PC의 위치를 읽을 수 없습니다."),
    "Sends error reports to Microsoft after a crash.": _tr(
        "Çökmeden sonra Microsoft'a hata raporları gönderir.", "Sendet nach einem Absturz Fehlerberichte an Microsoft.",
        "Envoie des rapports d'erreur à Microsoft après un plantage.",
        "Envía informes de errores a Microsoft tras un bloqueo.",
        "Envia relatórios de erros para a Microsoft após uma falha.",
        "Invia segnalazioni di errore a Microsoft dopo un arresto anomalo.",
        "Отправляет в Microsoft отчёты об ошибках после сбоя.", "Wysyła raporty o błędach do firmy Microsoft po awarii.",
        "クラッシュ後にエラー レポートを Microsoft に送信します。", "崩溃后向 Microsoft 发送错误报告。",
        "충돌 후 오류 보고서를 Microsoft로 보냅니다."),
    'The Windows background services and what the well-known ones do. Read-only: to change a service, use the Windows Services console.': _tr(
        'Windows arka plan hizmetleri ve bilinenlerin ne yaptığı. Salt okunur: bir hizmeti değiştirmek için Windows Hizmetler konsolunu kullan.',
        'Die Windows-Hintergrunddienste und was die bekannten tun. Nur zur Ansicht: Zum Ändern eines Dienstes die Windows-Dienstekonsole verwenden.',
        "Les services d'arrière-plan de Windows et le rôle des plus connus. Lecture seule : pour modifier un service, utilisez la console Services de Windows.",
        'Los servicios en segundo plano de Windows y lo que hacen los más conocidos. Solo lectura: para cambiar un servicio, usa la consola de servicios de Windows.',
        'Os serviços em segundo plano do Windows e o que os mais conhecidos fazem. Somente leitura: para alterar um serviço, use o console de Serviços do Windows.',
        'I servizi in background di Windows e cosa fanno quelli più noti. Sola lettura: per modificare un servizio usa la console Servizi di Windows.',
        'Фоновые службы Windows и назначение самых известных. Только для чтения: чтобы изменить службу, используйте консоль «Службы» Windows.',
        'Usługi Windows działające w tle i działanie tych najbardziej znanych. Tylko do odczytu: aby zmienić usługę, użyj konsoli Usługi systemu Windows.',
        'Windows のバックグラウンド サービスと、よく知られたサービスの役割です。読み取り専用です。サービスを変更するには Windows の「サービス」コンソールを使ってください。',
        'Windows 后台服务及常见服务的作用。仅供查看：如需更改服务，请使用 Windows 服务控制台。',
        'Windows 백그라운드 서비스와 잘 알려진 서비스의 역할입니다. 읽기 전용이며, 서비스를 변경하려면 Windows 서비스 콘솔을 사용하세요.'),
    'Open Services console': _tr(
        'Hizmetler konsolunu aç',
        'Dienstekonsole öffnen',
        'Ouvrir la console Services',
        'Abrir consola de servicios',
        'Abrir console de Serviços',
        'Apri console Servizi',
        'Открыть консоль служб',
        'Otwórz konsolę usług',
        'サービス コンソールを開く',
        '打开服务控制台',
        '서비스 콘솔 열기'),
    'Read-only information. To change a service, open the Services console.': _tr(
        'Salt okunur bilgi. Bir hizmeti değiştirmek için Hizmetler konsolunu aç.',
        'Nur zur Ansicht. Zum Ändern eines Dienstes die Dienstekonsole öffnen.',
        'Informations en lecture seule. Pour modifier un service, ouvrez la console Services.',
        'Información de solo lectura. Para cambiar un servicio, abre la consola de servicios.',
        'Informação somente leitura. Para alterar um serviço, abra o console de Serviços.',
        'Informazioni di sola lettura. Per modificare un servizio apri la console Servizi.',
        'Только для чтения. Чтобы изменить службу, откройте консоль служб.',
        'Informacje tylko do odczytu. Aby zmienić usługę, otwórz konsolę usług.',
        '読み取り専用の情報です。サービスを変更するにはサービス コンソールを開いてください。',
        '仅供查看。如需更改服务，请打开服务控制台。',
        '읽기 전용 정보입니다. 서비스를 변경하려면 서비스 콘솔을 여세요.'),
    'Well-known services you may not need': _tr(
        'İhtiyacın olmayabilecek bilinen hizmetler',
        'Bekannte Dienste, die du vielleicht nicht brauchst',
        "Services connus dont vous n'avez peut-être pas besoin",
        'Servicios conocidos que quizá no necesites',
        'Serviços conhecidos que você talvez não precise',
        'Servizi noti di cui forse non hai bisogno',
        'Известные службы, которые могут быть не нужны',
        'Znane usługi, które mogą być zbędne',
        '不要かもしれないよく知られたサービス',
        '你可能用不到的常见服务',
        '필요하지 않을 수 있는 잘 알려진 서비스'),
    '{n} services in total': _tr(
        'Toplam {n} hizmet',
        'Insgesamt {n} Dienste',
        '{n} services au total',
        '{n} servicios en total',
        '{n} serviços no total',
        '{n} servizi in totale',
        'Всего служб: {n}',
        'Usług łącznie: {n}',
        'サービス合計: {n} 個',
        '共 {n} 个服务',
        '전체 서비스 {n}개'),
    '{k} added by other software  ·  {r} running': _tr(
        '{k} hizmet başka yazılımlar tarafından eklendi  ·  {r} çalışıyor',
        '{k} von anderer Software hinzugefügt  ·  {r} laufen',
        "{k} ajoutés par d'autres logiciels  ·  {r} en cours",
        '{k} añadidos por otro software  ·  {r} en ejecución',
        '{k} adicionados por outros programas  ·  {r} em execução',
        '{k} aggiunti da altro software  ·  {r} in esecuzione',
        '{k} добавлено другим ПО  ·  работает: {r}',
        '{k} dodanych przez inne programy  ·  działa: {r}',
        '他のソフトウェアが追加: {k} 個  ·  実行中: {r} 個',
        '{k} 个由其他软件添加  ·  {r} 个正在运行',
        '다른 소프트웨어가 추가: {k}개  ·  실행 중 {r}개'),
    "[ERROR] Couldn't open the Services console: {msg}": _tr(
        '[HATA] Hizmetler konsolu açılamadı: {msg}',
        '[FEHLER] Dienstekonsole konnte nicht geöffnet werden: {msg}',
        "[ERREUR] Impossible d'ouvrir la console Services : {msg}",
        '[ERROR] No se pudo abrir la consola de servicios: {msg}',
        '[ERRO] Não foi possível abrir o console de Serviços: {msg}',
        '[ERRORE] Impossibile aprire la console Servizi: {msg}',
        '[ОШИБКА] Не удалось открыть консоль служб: {msg}',
        '[BŁĄD] Nie udało się otworzyć konsoli usług: {msg}',
        '[エラー] サービス コンソールを開けませんでした: {msg}',
        '[错误] 无法打开服务控制台：{msg}',
        '[오류] 서비스 콘솔을 열 수 없습니다: {msg}'),
}
