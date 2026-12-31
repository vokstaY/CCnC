# CCnC Privacy Policy

[Русская версия](#политика-конфиденциальности-ccnc)

Effective 30 December 2026. Covers the CCnC (CastCastandCast) app for Android and the CCnC program for Windows.

**In short:** CCnC does not collect data about you. We have no servers, accounts, ads or analytics. Your screen and sound go straight from your phone to your computer.

## What CCnC processes

| Data | Why | Where it goes |
|---|---|---|
| Your phone's screen, including notifications and anything else visible | To show it on the computer | Only to the connected computer, over your local network or cable |
| Sound played by apps on the phone. The microphone is not recorded | To play it on the computer | Same |
| Names and IP addresses of the phone and the computer | To find each other on the network | Only to devices on your local network |
| Settings: quality, sound and volume, last IP address, chosen network, window position | So you don't have to enter them again | Stored on your device |
| Random keys of the computer and the phone, the list of allowed computers | To encrypt the connection and recognize a computer you have already allowed | The computer's key goes to the phone over the encrypted connection; everything else stays on your device |

CCnC never saves the stream to a file: video and sound exist only in memory while they are being shown. The developer receives none of the above.

Android calls the permission for capturing app sound "Record audio". Without it, casting works but has no sound.

## Good to know

- Casting starts only after you press the button and accept Android's prompt. You can stop it in the app or from the notification.
- The connection between an Android phone and the computer is **encrypted** (TLS 1.3), and an iPhone encrypts its picture and sound itself. Other devices on the same network can't watch them, but they can see that CCnC is on and the name of the phone or computer.
- A new computer can connect to an Android phone only after you tap Allow on the phone. Do that only when you have just chosen your phone on your own computer. To withdraw access, tap "Forget allowed computers" in the app's help.
- The Windows version that can receive an iPhone screen has a "Copy report" button. It copies the computer name, network addresses and the receiver log to the clipboard. CCnC does not send them anywhere; that is up to you.

## Deleting data

Uninstalling the Android app deletes its settings and keys, and so does uninstalling the Windows app from Microsoft Store. If you use the Windows version from GitHub, delete its folder, the registry key `HKEY_CURRENT_USER\Software\CCnC` with the settings and the technical cache in `%LOCALAPPDATA%\CCnC`.

## Children

CCnC does not collect data about anyone, including children.

## Changes and contact

A new version of this policy will appear on this page with a new date. Ask questions in [GitHub Issues](https://github.com/vokstaY/CCnC/issues).

---

# Политика конфиденциальности CCnC

Действует с 30 декабря 2026 г. Относится к приложению CCnC (CastCastandCast) для Android и к программе CCnC для Windows.

**Коротко:** CCnC не собирает данные о вас. У нас нет серверов, аккаунтов, рекламы и аналитики. Экран и звук идут с телефона прямо на ваш компьютер.

## Какие данные обрабатывает CCnC

| Данные | Зачем | Куда попадают |
|---|---|---|
| Изображение экрана телефона, включая уведомления и всё, что на нём видно | Показать его на компьютере | Только на подключённый компьютер, по вашей локальной сети или кабелю |
| Звук, который играют приложения на телефоне. Микрофон не записывается | Воспроизвести его на компьютере | Туда же |
| Имена и IP-адреса телефона и компьютера | Найти друг друга в сети | Только устройствам в вашей локальной сети |
| Настройки: качество, звук и громкость, последний IP-адрес, выбранная сеть, место окна | Не спрашивать каждый раз | Хранятся на вашем устройстве |
| Случайные ключи компьютера и телефона, список разрешённых компьютеров | Шифровать соединение и узнавать компьютер, который вы уже разрешили | Ключ компьютера уходит на телефон по зашифрованному соединению, остальное хранится на вашем устройстве |

CCnC не сохраняет трансляцию в файл: кадры и звук находятся только в памяти, пока идёт показ. Разработчик не получает ничего из перечисленного.

Android называет разрешение на захват звука приложений «Запись аудио». Без него трансляция работает, но без звука.

## О чём важно знать

- Трансляция начинается, только когда вы нажмёте кнопку и подтвердите запрос Android. Остановить её можно в приложении или в уведомлении.
- Соединение между телефоном с Android и компьютером **шифруется** (TLS 1.3), а iPhone сам шифрует картинку и звук. Другие устройства в той же сети не могут их увидеть, но видят, что CCnC включён, и имя телефона или компьютера.
- Новый компьютер подключится к телефону с Android, только если вы нажмёте на телефоне «Разрешить». Нажимайте, только если вы сами сейчас выбрали телефон на своём компьютере. Чтобы отозвать доступ, нажмите в справке приложения «Забыть разрешённые компьютеры».
- В версии для Windows с приёмом экрана iPhone есть кнопка «Скопировать отчёт». Она копирует в буфер обмена имя компьютера, сетевые адреса и журнал приёма. CCnC никуда их не отправляет, решаете вы.

## Удаление данных

Вместе с приложением на телефоне удаляются его настройки и ключи. С программой из Microsoft Store то же самое. Если у вас версия для Windows с GitHub, удалите её папку, раздел реестра `HKEY_CURRENT_USER\Software\CCnC` с настройками и служебный кеш в папке `%LOCALAPPDATA%\CCnC`.

## Дети

CCnC не собирает данные ни о ком, в том числе о детях.

## Изменения и связь

Новая версия политики появится на этой странице с новой датой. Вопросы можно задать в [разделе Issues на GitHub](https://github.com/vokstaY/CCnC/issues).
