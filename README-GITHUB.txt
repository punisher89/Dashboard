Dashboard 7.0 — обновления существующей установки
Полная инструкция: https://github.com/punisher89/Dashboard#readme
Релизы: https://github.com/punisher89/Dashboard/releases
Настройки root-only /etc/vless-dashboard/releases/github.json (600):
{"repo":"punisher89/Dashboard","interval":3600,"auto_download":true}
Для существующей установки с host-agent: при необходимости распакуйте ZIP в отдельный каталог, проверьте SHA256, затем sudo sh install-updater.sh. Не перезаписывайте .env, токены или базы. Установщик updater не является установщиком всего Dashboard.
Обновление через веб-интерфейс; начиная с 5.8 обновляются также updater.py и github_updates.py. Автоустановка опциональна. Откат и резервные копии хранятся на хосте. SHA256 не является независимой подписью издателя. Используйте доверенный репозиторий и LAN/HTTPS.
Russian Search Proxy: https://github.com/punisher89/Dashboard#russian-search-proxy
