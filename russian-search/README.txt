## Russian Search Proxy

Прокси добавляет русский вариант названия к поиску Sonarr через Prowlarr. Получает TVDB ID из запроса или библиотеки Sonarr, запрашивает перевод TMDB, кеширует его на 7 дней. На первой странице поиска объединяет результаты и удаляет дубликаты по GUID, ссылке или названию. Если перевод недоступен, сохраняет оригинальные результаты. Sonarr всё равно самостоятельно проверяет соответствие раздач сериалу.

### Установка на ZimaOS

1. Скачайте sonarr-russian-proxy-1.3.1.zip и соответствующий .sha256 из последнего стабильного релиза.
2. Проверьте архив командой `sha256sum -c sonarr-russian-proxy-1.3.1.zip.sha256`.
3. Распакуйте в `/DATA/AppData/sonarr-russian-proxy`, включая скрытый .env.example. Для существующей установки сохраните .env и data/.
4. Выполните по SSH:

```sh
cd /DATA/AppData/sonarr-russian-proxy
sudo mkdir -p data
sudo chown 65534:65534 data
sudo cp -n .env.example .env
sudo chmod 600 .env
sudo nano .env
```

Заполните настройки (адреса ниже — пример конкретной LAN):

```dotenv
PROWLARR_URL=http://192.168.1.94:9696
SONARR_URL=http://192.168.1.94:8989
PROWLARR_KEY=
SONARR_KEY=
TMDB_TOKEN=
PROXY_KEY=
TMDB_PROXY=http://192.168.1.94:9000
```

Ключи Sonarr/Prowlarr находятся в Settings → General → Security. TMDB_TOKEN — API Read Access Token, без префикса Bearer. PROXY_KEY — самостоятельно созданный длинный случайный ключ. Не публикуйте .env. Если LAN отличается, измените также привязку порта в compose.yaml. TMDB_PROXY направляет только запросы TMDB через HTTP-прокси; Sonarr и Prowlarr доступны напрямую.

```sh
sudo docker compose up -d --build
sudo docker compose ps
curl -fsS http://192.168.1.94:8090/health
sudo docker compose logs --tail=50
```

Ответ health: ok. Лимиты контейнера по умолчанию: 128 МБ RAM и 0.5 CPU.

### Подключение Sonarr

В Prowlarr откройте нужный индексатор и определите его числовой ID (например, из Torznab URL). В Sonarr → Settings → Indexers → Add → Torznab → Custom:

| Поле | Значение |
|---|---|
| Name | Russian Search — имя индексатора |
| URL | http://192.168.1.94:8090/ID |
| API Path | /api |
| API Key | PROXY_KEY из .env |
| Categories | Поддерживаемые ТВ-категории индексатора |
| Interactive Search | Включить |
| RSS / Automatic Search | Сначала выключить |

Замените ID реальным номером. Нажмите Test, Save, затем выполните интерактивный поиск сериала. Повторите для нужных индексаторов. Не удаляйте обычные индексаторы до проверки. После успешного теста при необходимости включите автоматический поиск, избегая дублирующих запросов.

### Управление из Dashboard

| Действие | Как использовать |
|---|---|
| Проверка TMDB | Проверяет доступ через VLESS и авторизацию |
| Тест русского названия | Оригинальное название из библиотеки Sonarr |
| Сравнить поиск | ID индексатора Prowlarr, оригинальное название, необязательный сезон |
| Обновить данные | История, статистика индексаторов, кеш, ручные переводы |
| Удалить кеш / обновить перевод | TVDB ID сериала |
| Сохранить ручное название | TVDB ID и русское название |
| Удалить ручное название | TVDB ID |
| Журнал | Последние 100 строк контейнера |

Ручное название имеет приоритет над кешем. Обновление кеша не отменяет ручное название. Сравнение ограничено 100 результатами на язык. История хранит до 1000 записей, обзор показывает последние 50; счётчики в памяти сбрасываются при перезапуске.

### Обновление и откат прокси

Dashboard → Russian Search → Обновления → Проверить → Установить. Рекомендуется сначала проверить вручную. Начиная с Dashboard 6.5.1 исправлены права доступа к proxy.py. Автообновление проверяет релиз каждый час. Менеджер обновляет только proxy.py, пересобирает контейнер и проверяет /health и версию через /stats. При сбое восстанавливает прежний код и образ и отключает автоматику. Откат не заменяет живую базу и .env. Резервные копии находятся в /etc/vless-dashboard/releases/srp/previous.

### Диагностика

- Нет перевода: проверьте TMDB, токен, HTTP-прокси, TVDB ID и наличие сериала в Sonarr.
- Есть перевод, нет результатов: проверьте ID индексатора, категории, доступность Prowlarr и фильтры Sonarr.
- Health недоступен: проверьте docker compose ps и docker compose logs.
- Dashboard не видит контейнер: проверьте host updater и имя sonarr-russian-search.

## Безопасность

Используйте доверенную LAN или HTTPS через настроенный reverse proxy. Не открывайте порты в интернет. HTTP не шифрует ключи и Basic Auth. Не публикуйте токены, VLESS-ссылки, .env, SQLite и резервные копии. SHA256 из того же релиза проверяет целостность, но не является независимой подписью издателя.



## Russian Search Proxy 1.3.1

Объединение выдачи сохраняет порядок оригинального поиска, затем добавляет уникальные результаты русского поиска до лимита. Элементы без GUID, ссылки и названия больше не считаются одним результатом. Метаданные канала сохраняются. Убраны названия поисков и TVDB ID из информационных логов контейнера. Локальная история в SQLite остаётся доступной через авторизованный API. Схема базы, переменные окружения, порты и настройки Docker не меняются.

SRP 2.0: configurable strategies, per-indexer overrides, bounded title cache, CSV analytics, Sonarr/Radarr support. Dashboard source supports opt-in periodic synchronization for one selected target (Sonarr or Radarr); requires a corresponding Dashboard update. Configure RADARR_URL and RADARR_KEY in .env and recreate the proxy before using Radarr. Nonzero offset and incomplete Torznab pages retain upstream pagination rather than merging translated results. Network budgets are best-effort socket timeouts, not hard deadlines. Live installations require local validation.
