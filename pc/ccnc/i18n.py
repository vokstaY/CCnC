"""Interface texts in Russian, English and Spanish.

The language follows the system: the first of the user's languages that we have, otherwise English.
Android picks its texts by the same rule (res/values, values-ru, values-es).
"""
import os

from PySide6.QtCore import QLocale

LANGUAGES = ("ru", "en", "es")
DEFAULT = "en"

# key: (Russian, English, Spanish)
TEXTS = {
    # Android: search and connection
    "search_title": ("Откройте CCnC\nна телефоне", "Open CCnC\non your phone", "Abre CCnC\nen el teléfono"),
    "search_step": (
        "Нажмите там <b>«Начать трансляцию»</b>, и телефон сам появится здесь.",
        "Tap <b>Start sharing</b> there, and your phone will show up here.",
        "Toca <b>Compartir pantalla</b> y el teléfono aparecerá aquí."),
    "search_network": (
        "Телефон и компьютер должны быть в одной сети Wi-Fi или соединены кабелем.",
        "The phone and the computer need to be on the same Wi-Fi network or connected with a cable.",
        "El teléfono y el PC deben estar en la misma red Wi-Fi o conectados por cable."),
    "no_phone": ("Телефон не появляется?", "Phone not showing up?", "¿No aparece el teléfono?"),
    "found_one": ("Телефон нашёлся", "Found your phone", "Teléfono encontrado"),
    "found_many": ("Выберите телефон", "Choose a phone", "Elige un teléfono"),
    "found_text": (
        "Экран и звук откроются в этом окне.",
        "Its screen and sound will open in this window.",
        "La pantalla y el sonido se abrirán en esta ventana."),
    "other_phone": ("Нужен другой телефон?", "Need a different phone?", "¿Buscas otro teléfono?"),
    "device_busy": ("Занят другим компьютером", "In use by another computer", "En uso en otro PC"),
    "device_ready": ("Готов к показу", "Ready to show", "Listo para mostrar"),
    "show": ("Показать", "Show", "Mostrar"),
    "show_name": ("Показать {name}", "Show {name}", "Mostrar {name}"),
    "ip_example": ("Например, 192.168.1.23", "For example, 192.168.1.23", "Por ejemplo, 192.168.1.23"),
    "ip_label": ("Адрес телефона", "Phone address", "Dirección del teléfono"),
    "connect": ("Подключить", "Connect", "Conectar"),
    "help_title": ("Если телефон\nне появляется", "If your phone\ndoesn't show up", "Si el teléfono\nno aparece"),
    "help_wifi": (
        "<b>По Wi-Fi.</b> Подключите телефон и компьютер к одной сети. Гостевая сеть обычно не подходит.",
        "<b>Over Wi-Fi.</b> Connect the phone and the computer to the same network. "
        "Guest networks usually don't work.",
        "<b>Por Wi-Fi.</b> Conecta el teléfono y el PC a la misma red. Las redes de invitados no suelen servir."),
    "help_cable": (
        "<b>По кабелю.</b> Подключите телефон и включите в его настройках «USB-модем».",
        "<b>By cable.</b> Plug in the phone and turn on USB tethering in its settings.",
        "<b>Por cable.</b> Conecta el teléfono y activa en sus ajustes la opción de compartir Internet por USB."),
    "help_address": (
        "<b>По адресу.</b> На телефоне нажмите «Компьютер не видит телефон?» и введите адрес оттуда:",
        "<b>By address.</b> On the phone, tap “Computer can't find your phone?” and enter the address shown there:",
        "<b>Por dirección.</b> En el teléfono, toca «¿El PC no ve el teléfono?» y escribe aquí la dirección:"),
    "get_app": ("Скачать CCnC для телефона", "Get CCnC for your phone", "Descargar CCnC para el teléfono"),
    "demo": ("Посмотреть пример без телефона", "See an example without a phone", "Ver un ejemplo sin teléfono"),
    "demo_name": ("Пример", "Example", "Ejemplo"),
    "back": ("Назад", "Back", "Atrás"),
    "failed_title": ("Не получилось подключиться", "Couldn't connect", "No se pudo conectar"),
    "retry": ("Попробовать снова", "Try again", "Reintentar"),
    "ended": ("Трансляция закончилась.", "Sharing has ended.", "La transmisión ha terminado."),
    "ended_locked": (
        "Телефон заблокирован, поэтому Android остановил показ. Разблокируйте его и начните трансляцию снова.",
        "The phone was locked, so Android stopped sharing. Unlock it and start sharing again.",
        "El teléfono se bloqueó y Android detuvo la transmisión. Desbloquéalo y empieza de nuevo."),
    "err_rejected": (
        "Телефон не принял подключение: в нём не нажали «Разрешить» "
        "или он уже показывает экран другому компьютеру.",
        "The phone didn't accept the connection. Either nobody tapped Allow on it, "
        "or it's already sharing with another computer.",
        "El teléfono no aceptó la conexión: nadie tocó «Permitir» o ya está mostrando la pantalla en otro PC."),
    "err_no_answer": (
        "Телефон не отвечает. Проверьте, что на нём нажата кнопка «Начать трансляцию» "
        "и он в одной сети с компьютером.",
        "The phone isn't responding. Check that you tapped Start sharing on it "
        "and that it's on the same network as this computer.",
        "El teléfono no responde. Comprueba que has tocado «Compartir pantalla» "
        "y que está en la misma red que el PC."),
    "err_closed": ("Телефон закрыл соединение", "The phone closed the connection", "El teléfono cerró la conexión"),
    "err_not_ccnc": ("Это не телефон с CCnC", "This isn't a phone running CCnC", "Este no es un teléfono con CCnC"),
    "err_version": (
        "На телефоне и компьютере разные версии CCnC. Обновите обе.",
        "The phone and the computer have different versions of CCnC. Update both.",
        "El teléfono y el PC tienen versiones distintas de CCnC. Actualiza las dos."),
    "err_data": (
        "Телефон прислал непонятные данные. Попробуйте подключиться снова.",
        "The phone sent data CCnC can't read. Try connecting again.",
        "El teléfono envió datos que CCnC no entiende. Intenta conectar de nuevo."),

    # iPhone
    "iphone_off_title": (
        "Приём с iPhone выключен", "iPhone mirroring is off", "La recepción del iPhone está desactivada"),
    "iphone_off_text": (
        "Включите его, и компьютер появится на iPhone в списке «Повтор экрана».",
        "Turn it on, and this computer will appear under Screen Mirroring on your iPhone.",
        "Actívala y este PC aparecerá en el iPhone, en «Duplicar pantalla»."),
    "turn_on": ("Включить", "Turn on", "Activar"),
    "iphone_starting_title": (
        "Включаем приём с iPhone", "Getting ready for your iPhone", "Preparando la recepción del iPhone"),
    "firewall_note": (
        "Если Windows спросит про доступ к сети, разрешите его для частных сетей.",
        "If Windows asks about network access, allow it for private networks.",
        "Si Windows pregunta por el acceso a la red, permítelo en redes privadas."),
    "iphone_ready_title": ("Компьютер ждёт iPhone", "Ready for your iPhone", "Esperando al iPhone"),
    "iphone_step1": ("1.  Откройте Пункт управления", "1.  Open Control Center", "1.  Abre el centro de control"),
    "iphone_step2": ("2.  Нажмите «Повтор экрана»", "2.  Tap Screen Mirroring", "2.  Toca «Duplicar pantalla»"),
    "iphone_step3": (
        "3.&nbsp; Выберите <b>{name}</b>", "3.&nbsp; Choose <b>{name}</b>", "3.&nbsp; Elige <b>{name}</b>"),
    "iphone_no_app": (
        "Ставить приложение на iPhone не нужно.",
        "You don't need to install anything on the iPhone.",
        "No hace falta instalar nada en el iPhone."),
    "iphone_no_pc": ("Компьютера нет в списке?", "Computer not in the list?", "¿El PC no está en la lista?"),
    "client_connected": ("{name} подключён", "{name} is connected", "{name}: conectado"),
    "waiting_picture": ("Ждём картинку…", "Waiting for the picture…", "Esperando la imagen…"),
    "iphone_error_title": (
        "Не получилось включить приём с iPhone",
        "Couldn't turn on iPhone mirroring",
        "No se pudo activar la recepción del iPhone"),
    "iphone_error_text": (
        "Попробуйте ещё раз. Если не поможет, скопируйте отчёт и пришлите его нам: по нему видно, что сломалось.",
        "Try again. If that doesn't help, copy the report and send it to us so we can see what went wrong.",
        "Inténtalo de nuevo. Si no funciona, copia el informe y envíanoslo para ver qué ha fallado."),
    "iphone_error_cpu": (
        "Эта версия CCnC не подходит процессору компьютера. Установите последнюю версию.",
        "This version of CCnC doesn't work with your computer's processor. Install the latest version.",
        "Esta versión de CCnC no es compatible con el procesador del PC. Instala la última versión."),
    "copy_report": ("Скопировать отчёт", "Copy report", "Copiar informe"),
    "collecting": ("Собираем…", "Collecting…", "Preparando…"),
    "report_copied": ("Отчёт скопирован", "Report copied", "Informe copiado"),
    "android_works": (
        "Трансляция с Android работает как обычно.",
        "Sharing from Android still works as usual.",
        "La transmisión desde Android funciona como siempre."),
    "iphone_missing_title": (
        "Приём с iPhone недоступен", "iPhone mirroring isn't available", "La recepción del iPhone no está disponible"),
    "iphone_missing_text": (
        "Не хватает части программы. Скачайте CCnC целиком: рядом с CCnC.exe должна лежать папка uxplay.",
        "Part of the app is missing. Download the full CCnC package: "
        "the uxplay folder should be next to CCnC.exe.",
        "Falta una parte del programa. Descarga CCnC completo: la carpeta uxplay debe estar junto a CCnC.exe."),
    "network": ("Сеть", "Network", "Red"),
    "network_gone": ("{ip} (сейчас нет)", "{ip} (not connected)", "{ip} (no conectada)"),
    "iphone_help_title": (
        "Если компьютера\nнет в списке", "If the computer\nisn't in the list", "Si el PC no está\nen la lista"),
    "iphone_help_wifi": (
        "Подключите iPhone и компьютер к одной сети Wi-Fi. В параметрах Windows сеть должна быть «Частной».",
        "Connect the iPhone and the computer to the same Wi-Fi network. "
        "In Windows settings, it should be set to Private.",
        "Conecta el iPhone y el PC a la misma red Wi-Fi. En la configuración de Windows debe ser una red privada."),
    "iphone_help_networks": (
        "Сетей несколько или включён VPN? Выберите ту, к которой подключён iPhone:",
        "Using a VPN or several networks? Choose the one your iPhone is on:",
        "¿Usas una VPN o varias redes? Elige la del iPhone:"),
    "iphone_disable": ("Выключить приём", "Turn off", "Desactivar"),
    "version": ("Версия {version}", "Version {version}", "Versión {version}"),

    # viewer
    "connecting": ("Подключаемся к телефону…", "Connecting to the phone…", "Conectando con el teléfono…"),
    "tap_allow": (
        "Нажмите «Разрешить» на телефоне", "Tap Allow on your phone", "Toca «Permitir» en el teléfono"),
    "finish": ("Закончить", "Stop", "Terminar"),
    "mute": ("Выключить звук", "Mute", "Silenciar"),
    "unmute": ("Включить звук", "Unmute", "Activar el sonido"),
    "volume": ("Громкость", "Volume", "Volumen"),
    "fullscreen": ("Во весь экран", "Full screen", "Pantalla completa"),
    "sound_off_on_phone": (
        "Звук выключен на телефоне", "Sound is turned off on the phone", "El sonido está desactivado en el teléfono"),
    "sound_unavailable": (
        "Звук недоступен: {reason}", "Sound isn't available: {reason}", "El sonido no está disponible: {reason}"),
    "stats": ("{fps:.0f} к/с · {mbps:.1f} Мбит/с", "{fps:.0f} fps · {mbps:.1f} Mbps", "{fps:.0f} fps · {mbps:.1f} Mbps"),
    "stats_delay": (" · сглаживание {ms:.0f} мс", " · smoothing {ms:.0f} ms", " · suavizado {ms:.0f} ms"),
    "stats_phone": ("Телефон: {fps} к/с, до {mbps:.1f} Мбит/с, ждёт сеть {busy}%",
                    "Phone: {fps} fps, up to {mbps:.1f} Mbps, waiting for network {busy}%",
                    "Teléfono: {fps} fps, hasta {mbps:.1f} Mbps, espera a la red {busy}%"),
}


def pick(preferred: list[str]) -> str:
    """The first language from the user's list that we have a translation for."""
    for tag in preferred:
        code = tag.replace("_", "-").split("-")[0].lower()
        if code in LANGUAGES:
            return code
    return DEFAULT


def system_language() -> str:
    forced = os.environ.get("CCNC_LANG")  # for tests and screenshots
    return pick([forced] if forced else QLocale.system().uiLanguages())


language = system_language()


def set_language(code: str):
    """Affects texts requested after the call; an open window is not redrawn."""
    global language
    language = code


def tr(key: str, **values) -> str:
    text = TEXTS[key][LANGUAGES.index(language)]
    return text.format(**values) if values else text
