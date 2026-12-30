# Microsoft Store: what to fill in

We submit an **MSIX** package, which [Microsoft signs itself](https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/code-signing-options). An EXE or MSI would need a paid certificate.

The name, publisher and `DisplayName` from Partner Center (Product identity) are already in `pc/msix/identity.json`.
The Store [rejects 0.x versions](https://learn.microsoft.com/en-us/windows/apps/publish/publish-your-app/msix/app-package-requirements), so the first release is 1.0.0.
The name is reserved for three months, until the end of March 2027. The app has to be submitted by then.

1. Create a release as described in [docs/release.md](../release.md) and upload its `CCnC.msix` to Partner Center.
   It doesn't need a signature, but for the same reason it can't be installed straight from GitHub.
2. The package declares three languages: English, Spanish and Russian. Partner Center asks for a listing in each of them, the texts are below.

**Name:** CCnC - CastCast&Cast
**Category:** Utilities & tools
**Privacy policy (required for Win32 apps):** https://github.com/vokstaY/CCnC/blob/main/docs/privacy.md
**Age rating:** the IARC questionnaire. CCnC has no content, communication or purchases.
**Screenshots:** at least one per language, four or more recommended.

**Why `runFullTrust` is needed** (Submission options):
> CCnC is a packaged Win32 desktop app (Qt/Python). It decodes video, plays audio and runs its bundled receiver process, which requires full trust.

**Notes for certification:** add a link to the APK and to a video, because the app can't be tested without a phone.
> CCnC needs a phone. Android: install CCnC.apk (Android 10+) from the link below, connect the phone and the PC to the same Wi-Fi network, tap "Start casting" on the phone, click "Show" on the PC, then tap "Allow" on the phone. iPhone: open the iPhone tab in CCnC, then on the iPhone open Control Center > Screen Mirroring and choose the PC.

The dependency on a phone comes first in every description, as [policy 10.2.4](https://learn.microsoft.com/en-us/windows/apps/publish/store-policies) requires.

## English

> You need a phone with Android 10 or later and the free CCnC app, or an iPhone or iPad.
>
> CCnC shows your phone's screen on your computer, with sound.
>
> Android: tap "Start casting" on the phone, click "Show" next to its name on the computer and, the first time, confirm the connection on the phone.
> iPhone and iPad: open the iPhone tab in CCnC, then on the iPhone open Control Center, Screen Mirroring, and choose your computer.
>
> • Over Wi-Fi, and with Android also over a USB cable with USB tethering.
> • Full screen with F11.
> • No accounts, ads or servers.

## Español

> Necesitas un móvil con Android 10 o posterior y la aplicación gratuita CCnC, o bien un iPhone o iPad.
>
> CCnC muestra la pantalla del móvil en el ordenador, con sonido.
>
> Android: pulsa «Empezar a transmitir» en el móvil, haz clic en «Mostrar» junto a su nombre en el ordenador y, la primera vez, confirma la conexión en el móvil.
> iPhone y iPad: abre la pestaña iPhone en CCnC; después, en el iPhone, abre el Centro de control, pulsa «Duplicar pantalla» y elige tu ordenador.
>
> • Por Wi-Fi y, con Android, también por cable USB compartiendo la conexión por USB.
> • Pantalla completa con F11.
> • Sin cuentas, anuncios ni servidores.

## Русский

> Для работы нужен телефон с Android 10 или новее с бесплатным приложением CCnC либо iPhone или iPad.
>
> CCnC показывает экран телефона на компьютере вместе со звуком.
>
> Android: нажмите на телефоне «Начать трансляцию», на компьютере нажмите «Показать» рядом с его именем и в первый раз подтвердите подключение на телефоне.
> iPhone и iPad: откройте в CCnC вкладку «iPhone», затем на iPhone откройте «Пункт управления», «Повтор экрана» и выберите компьютер.
>
> • По Wi-Fi, а с Android ещё и по USB-кабелю в режиме «USB-модем».
> • Во весь экран по F11.
> • Без аккаунтов, рекламы и серверов.

## Casting from iPhone

It is included in the Store version. The risk: UxPlay contains code for Apple FairPlay, and
[its authors say](https://github.com/FDH2/UxPlay#disclaimer) the legal status of that code is unclear. Microsoft may reject the app or remove it after a complaint.
Don't use the name AirPlay in the app's name or icon: it is an Apple trademark.
