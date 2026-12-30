# Google Play: what to fill in

The default language of the listing is English. Add Spanish and Russian under "Manage translations".
Limits: 30 characters for the name, 80 for the short description.

**Category:** Tools

## English

**Name:** CCnC: Phone Screen on PC

**Short description:** Your phone's screen and sound on your PC. Wi-Fi or cable, no USB debugging.

**Full description:**

> CCnC shows your phone's screen on your computer, with sound. Watch photos and videos on a big screen, or show someone an app or a game.
>
> How to start:
> 1. Open CCnC on your Windows PC.
> 2. On your phone, tap "Start casting" and allow screen sharing.
> 3. Choose your phone in the list on the PC and confirm the PC on your phone.
>
> • Works over Wi-Fi or a USB cable with USB tethering.
> • No need to turn on USB debugging.
> • No accounts, ads or servers: the picture goes straight to your computer.
>
> You need the free CCnC app for Windows: https://github.com/vokstaY/CCnC/releases
>
> Good to know: some apps don't allow their screen or sound to be captured. You can't control the phone from the computer. The connection is not encrypted, so don't cast on public networks.

## Español

**Name:** CCnC: pantalla móvil en el PC

**Short description:** La pantalla y el sonido del móvil en tu PC. Por Wi-Fi o cable.

**Full description:**

> CCnC muestra la pantalla del móvil en el ordenador, con sonido. Mira fotos y vídeos en una pantalla grande o enseña una aplicación o un juego.
>
> Cómo empezar:
> 1. Abre CCnC en tu ordenador con Windows.
> 2. En el móvil, pulsa «Empezar a transmitir» y permite compartir la pantalla.
> 3. Elige el móvil en la lista del ordenador y confirma el ordenador en el móvil.
>
> • Funciona por Wi-Fi o por cable USB, compartiendo la conexión por USB.
> • No hace falta activar la depuración USB.
> • Sin cuentas, anuncios ni servidores: la imagen va directamente a tu ordenador.
>
> Necesitas el programa gratuito CCnC para Windows: https://github.com/vokstaY/CCnC/releases
>
> Conviene saber: algunas aplicaciones no permiten capturar su pantalla o su sonido. No se puede controlar el móvil desde el ordenador. La conexión no está cifrada, así que no transmitas en redes públicas.

## Русский

**Name:** CCnC: экран телефона на ПК

**Short description:** Экран и звук телефона на компьютере. По Wi-Fi или кабелю, без отладки по USB.

**Full description:**

> CCnC показывает экран телефона на компьютере вместе со звуком. Удобно смотреть фото и видео на большом экране, показывать приложение или игру.
>
> Как начать:
> 1. Откройте CCnC на компьютере с Windows.
> 2. На телефоне нажмите «Начать трансляцию» и разрешите показ экрана.
> 3. Выберите телефон в списке на компьютере и подтвердите его на телефоне.
>
> • Работает по Wi-Fi или по USB-кабелю в режиме «USB-модем».
> • Отладку по USB включать не нужно.
> • Без аккаунтов, рекламы и серверов: картинка идёт прямо на ваш компьютер.
>
> Нужна бесплатная программа CCnC для Windows: https://github.com/vokstaY/CCnC/releases
>
> Что стоит знать: некоторые приложения запрещают записывать свой экран или звук. Управлять телефоном с компьютера нельзя. Соединение не шифруется, поэтому не включайте трансляцию в общественных сетях.

## Graphics

A 512×512 icon, a 1024×500 feature graphic and at least two phone screenshots. Screenshots can differ per language.

## Foreground service declaration (App content)

- **Type:** Media projection. **Use case:** streaming or recording with MediaProjection API.
- **Description:** The user taps "Start casting" and accepts the system screen capture prompt. The app then streams the phone screen and app audio to the user's own Windows PC on the local network until the user stops it.
- **If interrupted:** The picture and sound on the PC stop immediately, in the middle of what the user is showing.
- **Video:** record casting being started on the phone and appearing on the PC, and upload it to YouTube as unlisted.

## Data safety

Answer: no data is collected or shared with third parties. Why: the developer receives nothing; the stream goes to the user's own PC at the user's command and exists only in memory ([form rules](https://support.google.com/googleplay/android-developer/answer/10787469)). The rules don't cover the "to your own PC" case separately, so this is our reading of them.

## App access for reviewers

There is no login, but a PC is needed: give a link to the Windows app, the three steps from the description and the same video.

## Other

- Privacy policy: https://github.com/vokstaY/CCnC/blob/main/docs/privacy.md. Google can open it only once the repository is public.
- The application ID `com.ccnc.mirror` can't be changed after the first upload.
