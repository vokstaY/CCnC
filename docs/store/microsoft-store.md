# Microsoft Store: what to fill in

We submit an **MSIX** package, which [Microsoft signs itself](https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/code-signing-options). An EXE or MSI would need a paid certificate.

The name, publisher and `DisplayName` from Partner Center (Product identity) are already in `pc/msix/identity.json`.
The Store [rejects 0.x versions](https://learn.microsoft.com/en-us/windows/apps/publish/publish-your-app/msix/app-package-requirements), so the first release is 1.0.0.
The name is reserved for three months, until the end of March 2027. The app has to be submitted by then.

1. Create a release as described in [docs/release.md](../release.md) and upload its `CCnC.msix` to Partner Center.
   It doesn't need a signature, but for the same reason it can't be installed straight from GitHub.
2. The package declares three languages: English, Spanish and Russian. Partner Center asks for a listing in each of them, the texts are below.

- **Name:** CCnC - CastCast&Cast
- **Category:** Utilities & tools
- **Privacy policy (required for Win32 apps):** https://github.com/vokstaY/CCnC/blob/main/docs/privacy.md
- **Age rating:** the IARC questionnaire. CCnC has no content, communication or purchases.
- **Screenshots:** PNG, at least 1366×768, one or more per language, four or more recommended. Nothing private on the phone's screen.
- **Personal information:** answer yes to the question whether the app accesses it: a phone's screen is personal.
- **Search terms** (at most seven, no names of other products): screen mirroring, cast phone screen, phone screen on PC, mirror phone to PC, phone sound on PC, cast over USB

## Why `runFullTrust` is needed (Submission options)

It is the only restricted capability in the package.

> CCnC is a classic Win32 desktop app (Python and Qt). Full trust is needed to decode video, play sound and run the bundled receiver for iPhone Screen Mirroring (uxplay.exe) as a child process. The app does not run elevated, does not install drivers or services, and does not change Windows settings. The phone's screen is shown only on this PC and is not sent to the developer or to any server.

## Notes for certification

Replace the parts in square brackets. Only a person with a real phone can record the video: starting on the phone, tapping Allow, the picture on the PC, then the same with an iPhone.

> [Date]. CCnC shows the screen of a phone on the PC, with sound.
>
> Without a phone: start CCnC, click "Phone not showing up?", then "See an example without a phone". The main window opens with a built-in sample picture and sound.
> Video of the full flow with real phones: [link]
>
> With an Android phone (Android 10 or later):
> 1. Install CCnC.apk from https://github.com/vokstaY/CCnC/releases/latest on the phone.
> 2. Connect the phone and the PC to the same Wi-Fi network, or use a USB cable and turn on USB tethering on the phone.
> 3. Tap "Start casting" on the phone, click "Show" on the PC, then tap "Allow" on the phone.
>
> With an iPhone or iPad: open the iPhone tab in CCnC, then on the iPhone open Control Center, Screen Mirroring, and choose "CCnC (PC name)".
>
> Network: local network only. The connection to an Android phone uses TLS 1.3 (TCP 27183, the PC connects to the phone; UDP 27184 to find it). An iPhone's stream is encrypted by the iPhone. The package declares firewall rules for uxplay.exe on private and domain networks, so no administrator rights are needed.
> USB debugging, drivers, accounts and purchases: none.

## Descriptions

The dependency on a phone comes first in every description, as [policy 10.2.4](https://learn.microsoft.com/en-us/windows/apps/publish/store-policies) requires, and the limits are named, as 10.1.1 requires.
Don't type angle brackets in Partner Center: the Store cuts them out together with the text between them.

### English

> You need a phone with Android 10 or later and the free CCnC app for it (https://github.com/vokstaY/CCnC/releases), or an iPhone or iPad.
>
> CCnC shows your phone's screen on your computer, with sound.
>
> Android: tap "Start casting" on the phone, click "Show" next to its name on the computer and, the first time, confirm the connection on the phone.
> iPhone and iPad: open the iPhone tab in CCnC, then on the iPhone open Control Center, Screen Mirroring, and choose your computer.
>
> • Over Wi-Fi, and with Android also over a USB cable with USB tethering.
> • Full screen with F11.
> • The connection is encrypted. No accounts, ads or servers.
>
> Good to know: some apps and protected videos don't allow their picture or sound to be captured. You can't control the phone from the computer. Sound keeps playing on an Android phone too.
>
> CCnC is open source (GPL-3.0) and uses Qt, FFmpeg, UxPlay and GStreamer. Android is a trademark of Google LLC. iPhone and iPad are trademarks of Apple Inc. CCnC is not affiliated with Google or Apple.

### Español

> Necesitas un móvil con Android 10 o posterior y la aplicación gratuita CCnC para él (https://github.com/vokstaY/CCnC/releases), o bien un iPhone o iPad.
>
> CCnC muestra la pantalla del móvil en el ordenador, con sonido.
>
> Android: pulsa «Empezar a transmitir» en el móvil, haz clic en «Mostrar» junto a su nombre en el ordenador y, la primera vez, confirma la conexión en el móvil.
> iPhone y iPad: abre la pestaña iPhone en CCnC; después, en el iPhone, abre el Centro de control, pulsa «Duplicar pantalla» y elige tu ordenador.
>
> • Por Wi-Fi y, con Android, también por cable USB compartiendo la conexión por USB.
> • Pantalla completa con F11.
> • La conexión está cifrada. Sin cuentas, anuncios ni servidores.
>
> Conviene saber: algunas aplicaciones y vídeos protegidos no permiten capturar su imagen o su sonido. No se puede controlar el móvil desde el ordenador. En un móvil Android el sonido también sigue sonando en el teléfono.
>
> CCnC es de código abierto (GPL-3.0) y utiliza Qt, FFmpeg, UxPlay y GStreamer. Android es una marca comercial de Google LLC. iPhone y iPad son marcas comerciales de Apple Inc. CCnC no está afiliado a Google ni a Apple.

### Русский

> Для работы нужен телефон с Android 10 или новее с бесплатным приложением CCnC (https://github.com/vokstaY/CCnC/releases) либо iPhone или iPad.
>
> CCnC показывает экран телефона на компьютере вместе со звуком.
>
> Android: нажмите на телефоне «Начать трансляцию», на компьютере нажмите «Показать» рядом с его именем и в первый раз подтвердите подключение на телефоне.
> iPhone и iPad: откройте в CCnC вкладку «iPhone», затем на iPhone откройте «Пункт управления», «Повтор экрана» и выберите компьютер.
>
> • По Wi-Fi, а с Android ещё и по USB-кабелю в режиме «USB-модем».
> • Во весь экран по F11.
> • Соединение шифруется. Без аккаунтов, рекламы и серверов.
>
> Что стоит знать: некоторые приложения и защищённые видео не дают захватить картинку или звук. Управлять телефоном с компьютера нельзя. На телефоне с Android звук продолжает играть и сам телефон.
>
> CCnC — программа с открытым кодом (GPL-3.0), в ней используются Qt, FFmpeg, UxPlay и GStreamer. Android — товарный знак Google LLC. iPhone и iPad — товарные знаки Apple Inc. CCnC не связан с Google и Apple.

## Casting from iPhone

It is included in the Store version. The risk: UxPlay contains code for Apple FairPlay, and
[its authors say](https://github.com/FDH2/UxPlay#disclaimer) the legal status of that code is unclear. Microsoft may reject the app or remove it after a complaint.
Don't use the name AirPlay in the app's name or icon: it is an Apple trademark.
