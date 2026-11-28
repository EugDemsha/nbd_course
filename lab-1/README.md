# Лабораторная работа №1. Установка, настройка и мониторинг MongoDB

## Среда

Работа выполнялась на виртуальной машине с Debian 12. Использовались MongoDB Community Server 8.0.38, `mongosh`, MongoDB Database Tools, Ansible, Percona MongoDB Exporter, Prometheus и Grafana. Все компоненты устанавливались непосредственно в систему.

Команды ниже запускаются из каталога `lab-1`. Плейбуки с повышением прав спрашивают пароль sudo через `--ask-become-pass`.

## Часть 1. Установка и управление MongoDB

После нескольких неудачных попыток установки был подготовлен отдельный Ansible playbook для удаления MongoDB перед повторной установкой.

```bash
ansible-playbook part1-installation/uninstall_mongodb.yml --ask-become-pass
```

![Удаление предыдущей установки MongoDB](screenshots/1_delete.png)

Затем MongoDB Community Server был установлен из официального APT-репозитория.

```bash
ansible-playbook part1-installation/install_mongodb.yml --ask-become-pass
```

Остановка службы:

```bash
ansible-playbook part1-installation/manage_service.yml -e mongodb_service_state=stopped --ask-become-pass
```

![Остановка службы MongoDB](screenshots/4_stop.png)

Для управления уже установленной MongoDB использовался отдельный Ansible playbook. Он запускался локально на виртуальной машине и позволял задавать желаемое состояние службы через переменную `mongodb_service_state`: например, `started`, `stopped` или `restarted`. Переменная `mongodb_service_enabled` отвечала за автозапуск службы вместе с системой. Модуль `systemd_service` применял эти настройки к службе `mongod`.

```bash
ansible-playbook part1-installation/manage_service.yml -e mongodb_service_state=started --ask-become-pass
ansible-playbook part1-installation/manage_service.yml -e mongodb_service_state=restarted --ask-become-pass
ansible-playbook part1-installation/manage_service.yml -e mongodb_service_enabled=true --ask-become-pass
ansible-playbook part1-installation/manage_service.yml -e mongodb_service_enabled=false --ask-become-pass
```

После команды `sudo reboot` проверили, что MongoDB запускается автоматически вместе с системой. Для этого сравнили время запуска службы и время работы виртуальной машины.

```bash
ansible-playbook part1-installation/check_only.yml
```

![Проверка запуска MongoDB после перезагрузки](screenshots/5_after_reboot.png)

## Часть 2. Авторизация, роли и пользователи

Для выполнения лабораторной работы было решено использовать готовые тестовые базы данных, предоставляемые MongoDB. После скачивания архива данные были импортированы в локальный экземпляр MongoDB:

```bash
curl https://atlas-education.s3.amazonaws.com/sampledata.archive -o sampledata.archive
mongorestore --archive=sampledata.archive
```

- sample_mflix — данные о фильмах, кинотеатрах, пользователях и комментариях.
- sample_training — информация об авиакомпаниях и маршрутах полетов.

Сначала был создан первый административный пользователь `lab_admin`. На этом этапе авторизация еще не была включена: в MongoDB контроль доступа по умолчанию отключен. После создания администратора в конфигурации MongoDB был включен механизм RBAC (`security.authorization: enabled`), затем служба `mongod` была перезапущена. Такой порядок позволил создать административную учетную запись до включения обязательной проверки прав доступа. Пароль администратора лежит в `part2-roles/vars/mongodb_admin.yml`.

```bash
ansible-playbook part2-roles/bootstrap_mongodb_auth.yml --ask-become-pass
```

![Включение авторизации MongoDB](screenshots/6_authorization.png)

Для учебной базы `sample_mflix` были созданы роли `mflixReader` — права на чтение всех коллекций, `mflixEditor` — права на чтение и изменение данных, и `moviesOnlyReader` — чтение только разрешенной коллекции. Также были созданы пользователи `movie_reader`, `movie_editor` и `movie_viewer`. Плейбук один, сценарий выбирается тегом. Ниже пример роли только на чтение и пользователя с этой ролью. Остальные роли и пользователи создаются так же: меняются имя, права и пароль. Перед первым запуском нужна коллекция `community.mongodb`.

```bash
ansible-galaxy collection install -r requirements.yml

ansible-playbook part2-roles/mongodb_access.yml --tags create_role -e '{
  "role_name": "mflixReader",
  "role_database": "sample_mflix",
  "role_privileges": [
    {"resource": {"db": "sample_mflix", "collection": ""}, "actions": ["find"]}
  ]
}'

ansible-playbook part2-roles/mongodb_access.yml --tags create_user -e '{
  "target_user": "movie_reader",
  "target_user_password": "MovieReader123!",
  "target_user_auth_db": "sample_mflix",
  "user_roles": [{"db": "sample_mflix", "role": "mflixReader"}]
}'
```

![Созданные пользователи и роли](screenshots/7_users.png)

Под пользователем `movie_reader` выполнили попытку добавить документ — MongoDB отклонила операцию из-за отсутствия прав на запись. Затем этому пользователю назначили роль `mflixEditor`, после чего вставка документа прошла успешно. Плейбук записывает переданный список ролей целиком, поэтому в нём оставлен и `mflixReader`.

```bash
ansible-playbook part2-roles/mongodb_access.yml --tags assign_role -e '{
  "target_user": "movie_reader",
  "target_user_auth_db": "sample_mflix",
  "user_roles": [
    {"db": "sample_mflix", "role": "mflixReader"},
    {"db": "sample_mflix", "role": "mflixEditor"}
  ]
}'
```

![Отказ во вставке документа для пользователя без прав на запись](screenshots/8_try_insert.png)

![Назначение роли редактора](screenshots/9_add_role.png)

Также под пользователем `movie_viewer` проверили ограничение доступа: он мог читать данные разрешенной коллекции с фильмами, но не мог просматривать остальные коллекции базы.

![Проверка ограничения доступа пользователя movie_viewer](screenshots/10_only_read_movies.png)

## Часть 3. Резервное копирование и восстановление

Для резервного копирования и восстановления использовались `mongodump` и `mongorestore` из MongoDB Database Tools. В Ansible playbook настроено создание архивов учебных баз `sample_mflix` и `sample_training`, а также восстановление отдельной коллекции из выбранного архива.

Изначально к имени архива добавлялись дата и время создания. Затем схема именования была упрощена: в имени оставили название базы. Это позволило проверить поведение playbook при повторном применении к одной бд: если архив с таким именем уже существует, он пропускается и не перезаписывается.

```bash
ansible-playbook part3-backup/mongodb_backup.yml --tags backup_one -e backup_database=sample_mflix
ansible-playbook part3-backup/mongodb_backup.yml --tags backup_all
```

![Создание резервных копий учебных баз](screenshots/11_backups.png)

Восстановление выполнялось для отдельной коллекции с использованием фильтра по namespace и заменой существующих данных этой коллекции. Остальные коллекции базы при этом не затрагивались. Архивы лежат в `~/mongodb-backups`.

```bash
ansible-playbook part3-backup/mongodb_backup.yml --tags restore_collection \
  -e restore_file="$HOME/mongodb-backups/sample_mflix.archive.gz" \
  -e restore_database=sample_mflix \
  -e restore_collection=movies
```

![Восстановление коллекции из резервной копии](screenshots/12_restore.png)

## Часть 4. Мониторинг MongoDB

Для мониторинга была настроена связка Percona MongoDB Exporter, Prometheus и Grafana. Для exporter создан отдельный пользователь `prometheus_exporter`. Ему назначены права `clusterMonitor` и `readAnyDatabase`.

```bash
export MONGODB_USER="prometheus_exporter"
export MONGODB_PASSWORD="<пароль пользователя>"

mongodb_exporter \
  --mongodb.uri="mongodb://127.0.0.1:27017/admin" \
  --collector.diagnosticdata \
  --collector.dbstats \
  --collector.topmetrics \
  --collector.currentopmetrics
```

В exporter включены collectors диагностической статистики, статистики баз данных, верхнеуровневой активности и текущих операций. Exporter запускался вручную из терминала с переменными окружения для имени и пароля пользователя MongoDB. Он слушает порт `9216` и публикует метрики по адресу `http://localhost:9216/metrics`.

Prometheus настроен на опрос exporter каждые 5 секунд.

Для запуска служб использовались команды:

```bash
sudo systemctl enable --now prometheus
sudo systemctl enable --now grafana-server
```

В Grafana был добавлен источник данных Prometheus с URL `http://localhost:9090`, после чего из JSON-файла импортирован дашборд MongoDB Monitoring.

Для демонстрации влияния нагрузки использовался отдельный сценарий для базы `sample_mflix`. Он создает коллекцию `monitoring_load_lab`, добавляет тестовые документы, а затем многократно выполняет поиск, агрегации, обновление документов и подсчет записей. Тестовые данные размещаются в отдельной коллекции, поэтому исходные учебные коллекции не изменяются. После эксперимента тестовую коллекцию можно удалить.

### Панели Grafana

Dashboard обновляется с интервалом 5 секунд. На нем представлены следующие показатели:

- **Доступность MongoDB** — показывает, может ли exporter подключиться к серверу (`mongodb_up`). Значение `1` означает, что MongoDB доступна.
- **MongoDB Uptime** — время работы экземпляра MongoDB с момента последнего запуска.
- **Текущие подключения** — сколько соединений с MongoDB открыто сейчас.
- **Активные подключения** — сколько из них в данный момент выполняют запрос.
- **Объём данных sample_mflix** — отображает размер данных учебной базы.
- **Количество коллекций sample_mflix** — позволяет увидеть изменение числа коллекций, в том числе появление тестовой коллекции для нагрузки.
- **Операции в секунду по типам** — скорость операций MongoDB по типам: чтение, вставка, обновление, удаление и другие команды. Для накопительных счетчиков используется `rate`, поэтому график показывает операции в секунду.
- **Входящий и исходящий трафик** — сетевой обмен MongoDB в байтах в секунду.
- **Среднее время выполнения операций (latency)** — среднее время выполнения операций. Оно рассчитывается как отношение скорости накопления суммарной задержки к скорости накопления количества операций; результат переводится из микросекунд в миллисекунды.
- **Скорость создания подключений** — скорость появления новых соединений с MongoDB.

![Dashboard мониторинга MongoDB в Grafana](screenshots/13_dashboard.png)

Во время нагрузочного сценария на дашборде заметнее всего меняются **Операции в секунду по типам**, **Входящий и исходящий трафик** и **Среднее время выполнения операций (latency)**: по ним видно, что MongoDB принимает запросы и тратит на них время, а не просто остаётся доступной. Рост **Объёма данных sample_mflix** и скачок в **Количестве коллекций sample_mflix** совпадают с появлением коллекции `monitoring_load_lab`, что помогает отделить подготовку теста от самой двухминутной нагрузки. **Скорость создания подключений** при этом почти не реагирует: сценарий идёт из одного `mongosh`, а не из множества новых клиентов.

