# Microsoft Store: что заполнять

Подаём пакетом **MSIX**: его [подписывает сам Microsoft](https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/code-signing-options). Для EXE или MSI пришлось бы покупать сертификат.

Как собрать пакет для Store:

1. В [Partner Center](https://partner.microsoft.com/dashboard/apps-and-games/overview) зарезервируйте имя `CCnC - CastCast&Cast`. Приложение нужно отправить в течение трёх месяцев, иначе имя пропадёт.
2. На странице Product identity возьмите три значения и впишите в `pc/msix/identity.json`:
   Package/Identity/Name, Package/Identity/Publisher и Package/Properties/PublisherDisplayName.
3. Поднимите версию до 1.0.0 или выше: [версии 0.x Store не принимает](https://learn.microsoft.com/en-us/windows/apps/publish/publish-your-app/msix/app-package-requirements).
4. Создайте релиз по [docs/release.md](../release.md) и загрузите `CCnC.msix` из него в Partner Center.
   Подписывать его не нужно, но и установить с GitHub без подписи нельзя.

При отправке Partner Center спросит, зачем нужно разрешение `runFullTrust`. Ответ:
> CCnC is a packaged Win32 desktop app (Qt/Python). It decodes video, plays audio and runs its bundled receiver process, which requires full trust.

**Название:** CCnC - CastCast&Cast
**Категория:** Служебные программы

**Описание:**

> Для работы нужен телефон с Android 10 или новее с бесплатным приложением CCnC либо iPhone или iPad.
>
> CCnC показывает экран телефона на компьютере вместе со звуком.
>
> Android: нажмите на телефоне «Начать трансляцию», выберите его в списке на компьютере и подтвердите подключение на телефоне.
> iPhone и iPad: включите приём в CCnC, затем на iPhone откройте «Пункт управления», «Повтор экрана» и выберите компьютер.
>
> • По Wi-Fi, а с Android ещё и по USB-кабелю в режиме «USB-модем».
> • Во весь экран по F11.
> • Без аккаунтов, рекламы и серверов.

Зависимость от телефона стоит первой строкой, этого требует [правило 10.2.4](https://learn.microsoft.com/en-us/windows/apps/publish/store-policies).

**Приём с iPhone** входит в версию для Store. Риск: в UxPlay есть код для Apple FairPlay,
его [авторы пишут](https://github.com/FDH2/UxPlay#disclaimer), что правовой статус этого кода неясен. Microsoft может отказать или снять приложение по жалобе.
Название AirPlay в имени приложения и значке не использовать: это товарный знак Apple.

**Политика конфиденциальности:** обязательна для программ Win32, публичная ссылка на `docs/privacy.md`.
**Возрастной рейтинг:** анкета IARC, у CCnC нет контента, общения и покупок.
**Для проверяющих (Notes for certification):** ссылка на APK, три шага и видео. Без телефона проверить программу нельзя.
