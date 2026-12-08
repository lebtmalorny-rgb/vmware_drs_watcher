# Метрики для DRS на OpenStack Epoxy и KVM

На compute-узлах для первого расчёта достаточно трёх источников. `prometheus-libvirt-exporter` даёт исполнение и ожидание каждого vCPU, счётчики виртуальных интерфейсов и память ВМ. `node_exporter` показывает давление на ресурсы хоста и загрузку физических интерфейсов. Nova и Placement связывают наблюдения с UUID ВМ, размещением и допустимой ёмкостью. Этого хватает, чтобы оценить дисбаланс CPU и обнаружить ВМ, у которых есть очередь на CPU. Для отдельной ВМ остаются неизвестными точное рабочее множество страниц, часть причин задержек и результат переноса на другой хост. Ниже указано, как учитывать эти пробелы. [Основное исследование OpenStack](OpenStack-Epoxy-DRS-исследование.ru.md) · [Исходная модель vSphere 6.x](VMware-DRS-vSphere-6-research.ru.md)

## Что поставляет Kolla 2025.1

Проверены теги Kolla `20.0.0` и `20.2.0`, Kolla-Ansible `20.2.0`, исходники конкретных версий экспортёров и Nova `31.0.0`. Единого состава метрик для любой установки Epoxy нет. Например, обновление образов до Kolla 20.2.0 меняет набор метрик libvirt. Версия Kolla-Ansible сама по себе не определяет бинарник работающего контейнера. [Источники образов 20.0.0][kolla-ga] · [источники 20.2.0][kolla-202] · [release notes][kolla-rn]

| Сервис | Версия в образе 20.0.0 → 20.2.0 | Размещение, job и доступные данные |
|---|---|---|
| `prometheus_libvirt_exporter` | `inovex/prometheus-libvirt-exporter` **v1.6.0 → v2.2.0** | Группа `compute`, порт `9177`, job `libvirt_exporter`. В Kolla примонтирован `/run/libvirt`, бинарник `/opt/libvirt-exporter`. Для v2.2.0 стандартный Unix-сокет — `/var/run/libvirt/libvirt-sock-ro`. Здесь появляются данные отдельных доменов. |
| `prometheus_node_exporter` | `prometheus/node_exporter` **v1.8.2** | Группы monitoring, control, compute, network, storage, порт `9100`, job `node`. В контейнер переданы пути host procfs/sysfs/rootfs. Для DRS выбирают узлы compute и интерфейсы нужной сети. |
| `prometheus_openstack_exporter` | `openstack-exporter/openstack-exporter` **v1.7.0** | Группа `monitoring`, порт `9198`, job `openstack_exporter`. Обращается к API сервисов с учётной записью из `clouds.yml`. Серверы, имена гипервизоров и статусы доступны в пределах прав этой учётной записи. |

В upstream `enable_prometheus`, `enable_ceilometer`, `enable_gnocchi` по умолчанию выключены. При `enable_prometheus: yes` включаются node и OpenStack exporter. Libvirt exporter дополнительно требует `enable_nova` и `nova_compute_virt_type` из `kvm`, `qemu`. Базовый и libvirt scrape interval равны 60 с. Имя образа для стандартных registry, namespace и Rocky — `quay.io/openstack.kolla/prometheus-libvirt-exporter:2025.1-rocky-9`. В собственном registry и при overrides следует смотреть фактический образ и digest. [Переменные][ka-vars] · [inventory][ka-inv] · [роль Prometheus][ka-role] · [jobs][ka-prom] · [сокет экспортёра][lib-main]

**Отличия локальных поставок.** В предоставленных ранее исходниках `kolla-ansible-pvs_19.10` значение `enable_prometheus` следует `enable_security_audit`, у которого default `yes`. Job `libvirt_exporter` и порт `9177` сохранены. Для `sberlinux` шаблон выбирает `prometheus-libvirt-exporter` из `PATH`. В шаблонах KeyStack `ks2025.2.2` и `ks2026.2` у этого сервиса есть условный `--web.config.file` для внутреннего mTLS. В извлечённом коде `adminui-hypervisor-exporter` из `ks2026.2` описаны `processes`, `packages`, `system`, `containers`. Ни один из этих фактов не устанавливает схему счётчиков `libvirt_domain_*` на конкретном хосте. PVS, defaults — `ansible/group_vars/all.yml:1250` · PVS, команда — `ansible/roles/prometheus/templates/prometheus-libvirt-exporter.json.j2:2` · KeyStack 2025.2.2 — `ansible/roles/prometheus/templates/prometheus-libvirt-exporter.json.j2:2` · KeyStack 2026.2 — `ansible/roles/prometheus/templates/prometheus-libvirt-exporter.json.j2:2` · код AdminUI exporter — `hypervisor_exporter/exporter.py:18`

## Соответствие измерений входам DRS

| Вход | Практический источник | Как использовать и где проходит граница |
|---|---|---|
| 6.x и 7.x, исполнение и очередь CPU | libvirt `vcpu.N.time`, `vcpu.N.delay`, при проверенной поддержке `vcpu.N.wait`. Экспортёр отдаёт секунды и метки `domain,vcpu`. | Производная исполнения по времени — число занятых логических CPU. Производная суммарной очереди в тех же единицах даёт оценку неудовлетворённого спроса. Доля времени, которое ВМ спала добровольно, и ESXi co-stop остаются отдельными неизвестными. |
| 6.x, ёмкость CPU и entitlement | Placement `VCPU`, `PCPU`, inventory/usage, Nova shared/dedicated CPU sets, flavor `quota:cpu_shares`, `quota:cpu_quota`, `quota:cpu_period` при наличии, физическая топология. | `(total − reserved) × allocation_ratio` ограничивает размещение по inventory. Для производительности берут доступные для данной группы логические CPU, учитывают SMT, неоднородность хостов и фон эмулятора. Кластерное распределение прав по спросу и весам рассчитывает политика. Tenant quota ограничивает создание ресурсов. |
| 6.x, память ВМ и хоста | Libvirt `balloon.current`, `.rss`, `.available`, `.usable`, `.last-update`, host `node_memory_MemAvailable_bytes`, PSI. | Текущий размер balloon, RSS процесса QEMU, видимая гостю и доступная для возврата память имеют разный смысл. Свежая `available − usable` даёт приближение занятой гостем памяти, в которое входят некоторые кеши. Для варианта consumed можно явно выбрать RSS с учётом overhead и общих страниц. Рабочее множество по обращениям и ESXi idle tax этими счётчиками не восстанавливаются. |
| 7.x, CPU contention, cache | Per-vCPU delay, host CPU PSI и топология общего LLC/SMT. При поддержке оборудования и конфигурации — PMU/perf cache references, misses, cycles, instructions, resctrl. | Рост delay на нескольких ВМ при росте host PSI указывает на очередь. Кеш-промахи зависят от workload и микроархитектуры. Для выделения влияния соседей нужны сравнимые замеры нагрузки. Ceilometer 24.0.0 удалил `cpu_l3_cache_usage`, `memory_bandwidth_local`, `memory_bandwidth_total`. |
| 7.x, granted, запас и reclamation RAM | Размер памяти из flavor/domain XML, `balloon.current`, RSS, свежие swap-in/out и major faults гостя, host swap и memory PSI, свободные huge pages по NUMA. | Спрос может вырасти до гостевого лимита. Отдельно оценивать текущую физическую ёмкость, зарезервированный объём, reclaim и последствия для гостя. Из swap хоста нельзя вывести swap определённой ВМ. |
| 7.x, спрос сети и загрузка назначения | Libvirt per-vNIC RX/TX bytes/drops, при наличии данных. На хосте node per-pNIC RX/TX, speed, errors, drops. Neutron port binding, physnet и карта OVS/OVN или Linux bridge ведут от ВМ к uplink. | Считать направления раздельно для full-duplex. Bond и его slave, VLAN, bridge и tap могут учитывать одни и те же байты. Для SR-IOV, DPDK и аппаратного offload нужны доступные счётчики PF/VF, OVS/DPDK или коммутатора и проверенное соответствие порта. Загрузка линка не измеряет сетевую задержку приложения. |
| Оба поколения, стоимость миграции | При активном live migration — `virDomainGetJobStats`, объёмы и скорость RAM, грязные страницы, downtime, отдельно диск для block migration. До переноса — история сопоставимых миграций и остаточная полоса migration network. | Выигрыш относится к ВМ, стоимость — к источнику, назначению и соединению между ними. Повторно переданные страницы входят в переданные байты. Межсайтовая сеть, TLS, компрессия и CPU копирования меняют достижимую скорость. |
| Оба поколения, NUMA и совместимость | `virsh capabilities`, domain XML `vcpupin`, `emulatorpin`, `numatune`, hugepages, `lscpu -e`, sysfs `node*/hugepages`, состояние Nova/Placement, traits и запрос ВМ. | Сопоставить доступные CPU, RAM и страницы **в каждой нужной ячейке**, привязку PCI и совместимость host CPU. Свободная RAM хоста не гарантирует возможность размещения ВМ в одной ячейке. Linux cgroup v2 `memory.numa_stat` показывает размещение учтённых страниц, а доля удалённых обращений требует отдельных измерений. |

Источники для сопоставления — [поля libvirt][virsh], [счётчики inovex v2.2.0][lib-src], [Linux PSI][psi], [cgroup v2][cgroup], [Placement][placement], [CPU/NUMA в Nova][numa], [flavor extra specs][flavor], [изменения Ceilometer в Epoxy][ceil-rn].

## CPU и RAM на одной ВМ

Для QEMU/KVM два счётчика очереди имеют разные пути получения. В проверенном коде libvirt v10.0.0 `delay` берётся из второго поля `/proc/<pid>/task/<tid>/schedstat` в ns, `wait` — из `se.statistics.wait_sum` или `se.wait_sum` в `/proc/<pid>/task/<tid>/sched` и преобразуется в ns. При недоступной статистике одна из величин может остаться нулевой. Сложение `wait + delay` даёт двойной учёт. В старых `virsh` man pages для `wait` встречается ошибочное описание I/O wait и единиц. Проверять поддержку на узле по raw-дельтам. В обоих проверенных тегах inovex все три `vcpu` времени делятся на `1e9` при публикации. [Драйвер QEMU][qemu-src] · [libvirt virprocess][virproc] · [исправление документации][vir-fix] · [код v1.6.0][lib-ga] · [код v2.2.0][lib-src]

При 4 онлайн-vCPU за 60 с накопилось 144 с исполнения и 24 с delay по всем потокам. Получаем 2,4 занятых CPU и 0,4 CPU ожидания. Очередь занимает `0,4 / 4 = 10%` суммарного времени онлайн-vCPU. Доля ожидания в сумме исполнения и очереди равна `0,4 / 2,8 = 14,3%`. Эти величины отвечают на разные вопросы. Оценку runnable demand для KVM можно взять как 2,8 CPU, если допущения проверены на workload. Точная формула классического DRS дополнительно учитывает run/sleep. Высокий `halt_poll_ns`, ограничение CFS quota, pinning и изменение vCPU меняют интерпретацию. Для CPU-bound нагрузки с quota полезно отдельно наблюдать `cpu.stat` в cgroup ВМ.

Для RAM важно время **обновления статистики гостем**. Nova 31.0.0 по умолчанию задаёт `mem_stats_period_seconds=10` и при положительном значении добавляет `virtio` balloon для QEMU/KVM. Гостю нужен работающий balloon-драйвер. Успешный scrape Prometheus не гарантирует свежести ответа гостя. QEMU сохраняет прошлые значения после отключения polling. `last-update=0` означает, что ещё не было отчёта. На v1.6.0 отдельная метрика времени обновления отсутствует. Его можно прочитать из libvirt, а при недоступности указать низкое доверие к оценке памяти. В рабочем расчёте пропуск, stale и нулевое потребление должны иметь разные значения. [Nova, настройка][nova-conf] · [создание balloon][nova-src] · [QEMU balloon stats][balloon]

## Готовые выражения PromQL

Шесть запросов ниже можно воспроизвести из корня каталога исследования командой `promtool test rules sources/openstack-drs-promql-tests.yml`. В наборе есть также отрицательный пример с устаревшей статистикой balloon. Проверено с promtool 3.2.1 на синтетических рядах. [Входы и ожидаемые результаты](sources/openstack-drs-promql-tests.yml)

Выражения рассчитаны на **один кластер и один набор scrape-реплик**, Kolla-Ansible 20.2.0 и inovex v2.2.0. Интервал 5 мин при scrape 60 с сглаживает шум. Собственный ключ `cluster`/`region` нужно сохранять в `by`/`on`, если в одном Prometheus лежат несколько облаков. Имена `instance-000…` могут повторяться даже внутри региона с несколькими cells. Сначала связываем `domain` с `instance` **экспортёра**, затем получаем `instance_id` ВМ, т.е. UUID Nova. Join между jobs по голому `instance` даёт ошибку при `host:9100` и `host:9177`. Для межсервисной связи нужна проверенная карта targets → compute host или общая метка `compute_host`. [Шаблон scrape jobs][ka-prom] · [семантика `rate`][prom-fn]

**1. Занятые логические CPU по ВМ с UUID Nova.** Значение 2,4 означает 2,4 с исполнения vCPU на секунду настенных часов. CPU времени домена целиком (`libvirt_domain_info_cpu_time_seconds_total`) может включать работу вне vCPU.

```promql
sum by (instance, domain) (
  rate(libvirt_domain_vcpu_time_seconds_total{job="libvirt_exporter"}[5m])
)
* on (instance, domain) group_left (instance_id)
  libvirt_domain_openstack_info{job="libvirt_exporter",instance_id!=""}
```

**2. Процент времени онлайн-vCPU в очереди хоста по ВМ.** Для примера выше получится 10. Интервал с hotplug vCPU, сменой хоста или неполным набором per-vCPU рядов пропускают. Для проверки отдельных перегруженных потоков полезен также `rate()` по каждой метке `vcpu`.

```promql
100 * sum by (instance, domain) (
  rate(libvirt_domain_vcpu_delay_seconds_total{job="libvirt_exporter"}[5m])
)
/ on (instance, domain)
  (libvirt_domain_vcpu_current{job="libvirt_exporter"} > 0)
```

**3. Приближённая занятая память гостя, байты, только при свежей balloon-статистике.** Здесь допустимый возраст 120 с — пример для 60-секундного scrape и исправного опроса гостя. Для сервиса нужно привязать границу к измеренным интервалам и сверить часы compute и Prometheus. Если `usable` отсутствует, результат пуст. Проверить `0 ≤ usable ≤ available` и `available > 0` до принятия решения.

```promql
(
  libvirt_domain_memory_stats_available_bytes{job="libvirt_exporter"}
  - libvirt_domain_memory_stats_usable_bytes{job="libvirt_exporter"}
)
and on (instance, domain)
  (time() - libvirt_domain_memory_stats_last_update_timestamp_seconds{job="libvirt_exporter"} < 120)
and on (instance, domain)
  (libvirt_domain_memory_stats_last_update_timestamp_seconds{job="libvirt_exporter"} <= time())
```

**4. Давление на память хоста, % времени.** Условие PSI `some` означает, что хотя бы одна задача задержана из-за нехватки памяти. Для `full` используют `node_pressure_memory_stalled_seconds_total`. Хостовый PSI помогает определить источник и назначения с дефицитом. Для атрибуции одной ВМ нужен PSI её cgroup. [Linux PSI][psi] · [образцы node_exporter][node-fixture]

```promql
100 * rate(node_pressure_memory_waiting_seconds_total{job="node"}[5m])
```

**5. Полоса на приём одного uplink в % линейной скорости.** `enp3s0f0` заменяют фактическим интерфейсом нужной сети. `node_network_speed_bytes` уже выражается в байтах за секунду. Положительная известная скорость обязательна. На transmit заменить `receive` на `transmit`. Спрос отдельной ВМ виден в `libvirt_domain_interface_stats_{receive,transmit}_bytes_total{domain,target_device}`. [node_exporter fixture][node-fixture] · [интерфейсы домена][lib-src]

```promql
100 * rate(node_network_receive_bytes_total{job="node",device="enp3s0f0"}[5m])
/ on (instance, device)
  (node_network_speed_bytes{job="node",device="enp3s0f0"} > 0)
```

**6. Подсчёт активных ВМ по гипервизору для сверки с Nova.** Считать надо число рядов с нужной строковой меткой. В этой версии числовой код `ACTIVE` равен `0`, поэтому сумма сырых значений вернула бы ноль. `instance_libvirt` и `uuid` позволяют перепроверить соответствие XML и Nova при доступных extended attributes. [Реализация][os-nova] · [fixture v1.7.0][os-test]

```promql
count by (hypervisor_hostname) (
  openstack_nova_server_status{job="openstack_exporter",status="ACTIVE",hypervisor_hostname!=""}
)
```

По этим же исходникам доступны `node_memory_MemAvailable_bytes`, `node_pressure_cpu_waiting_seconds_total`, `node_pressure_io_stalled_seconds_total` и `node_network_receive_drop_total`. В node_exporter v1.8.2 сборщик `pressure` включён при поддержке ядром. `meminfo_numa` выключен по умолчанию. При включённом сборщике `node_memory_numa_MemFree{node="0"}` содержит байты, хотя в имени нет суффикса `_bytes`. `MemFree` отдельной ячейки и `MemAvailable` всего хоста имеют разный смысл. [Коллектор NUMA][node-numa] · [эталонные серии][node-fixture]

## Ceilometer, Gnocchi и две интеграции с Prometheus

Когда Ceilometer уже развёрнут, его compute polling agent опрашивает libvirt на compute. В Epoxy `memory` — выделенная RAM из notification, `memory.usage` — вычисление по guest balloon (`available − usable`, с fallback `available − unused`), `memory.resident` — RSS QEMU. Для последних двух инспектор переводит KiB в MiB; историческая маркировка в таблице — `MB`. Пакетный `polling.yaml` задаёт 300 с для `cpu`, `memory.usage`, счётчиков диска и сети. Наличие pollster в коде не означает включение в конкретный `polling.yaml`. [Метры][ceil-measures] · [инспектор 24.0.0][ceil-insp] · [набор по умолчанию][ceil-poll]

Особенность **`cpu` Ceilometer 24.0.0** видна в `inspect_instance`. Когда имеются данные всех ожидаемых vCPU, код суммирует `vcpu.i.time + vcpu.i.wait` в наносекундах. Если данных не хватает, использует `cpu.time`, что меняет состав счётчика. Поэтому этот ряд нельзя одновременно использовать как чистое исполнение и отдельно прибавлять ready. В условиях непостоянной доступности полей возможны скачки. Раздельные метрики inovex пригоднее для калибровки. [Код расчёта][ceil-insp]

| Маршрут | Что читает потребитель |
|---|---|
| Ceilometer → publisher `gnocchi://` → Gnocchi | По UUID ресурса находят метрики и measures с временем, granularity и aggregation method. Archive policy определяет интервалы и методы. Историческое среднее за 5 мин не позволяет восстановить минутный всплеск. |
| Ceilometer polling → встроенный Prometheus exporter → scrape | В Epoxy опция `[polling] enable_prometheus_exporter` по умолчанию `false`, listen по умолчанию `127.0.0.1:9101`. В v24.0.0 код публикует gauges `ceilometer_` + имя meter с заменой точек. Например, `ceilometer_memory_usage` с меткой `resource` для resource ID. Scrape может повторять одну выборку polling. |
| Ceilometer → Prometheus publisher → Pushgateway → scrape | Адрес publisher указывают в pipeline. Его схема имён и меток отличается от встроенного pull exporter. Надо проверить давность фактической выборки и очистку уже удалённых ВМ, поскольку Pushgateway может сохранять последнюю серию. |

Источники реализации — [Ceilometer pipelines][ceil-pipeline], [конфигурация polling][ceil-conf], [pull exporter][ceil-pull], [Gnocchi API][gnocchi]. Один сигнал из двух маршрутов нельзя прибавлять к самому себе. Cloud-инвентарь и allocations также учитываются отдельно от runtime: две ВМ с одинаковыми flavor могут иметь противоположные значения CPU delay.

## Что должен делать дополнительный сборщик

**CPU и память.** Для штатного `inovex` начинать со сверки уже имеющихся рядов. Когда на узле нет полноценного exporter, локальный read-only collector может через `virConnectOpenReadOnly` и `virConnectGetAllDomainStats` читать сразу активные домены и нужные группы. `NOWAIT` ограничивает ожидание занятого domain job, при этом набор полей может быть неполон. Хранить `VM UUID`, host, epoch/reset, timestamp источника и признак поддержки каждого входа. Для cgroup v2 при наличии прав добавить `cpu.stat` (`nr_throttled`, `throttled_usec`), `cpu.pressure`, `memory.pressure`, `memory.events`, `memory.numa_stat`. Связывать актуальную cgroup с процессом конкретного domain UUID при каждом старте ВМ. Проверять, что она включает vCPU/emulator и нужные дочерние cgroup. [API libvirt][vir-api] · [cgroup v2][cgroup] · [Linux PSI][psi]

**Сеть и NUMA.** Добавочный сборщик хранит согласованную карту `uuid ВМ → vNIC MAC/Neutron port → datapath → uplink/physnet`, MTU, speed и топологию bond, сведения о CPU siblings и LLC, hugepage pool по NUMA/размеру. Наиболее дешёвые источники — libvirt XML, OpenStack API и чтение `/sys`. Данные perf/resctrl допустимы как отдельный профиль с поддерживаемой архитектурой и учтёнными накладными расходами. Точную конкуренцию за LLC и ожидаемую эффективность альтернативного хоста выводят из истории или контрольных экспериментов. Это компоненты прогноза собственной реализации.

**Миграция.** В v2.2.0 есть, например, `libvirt_domain_job_info_memory_{total,processed,remaining}_bytes{domain}`. Это gauges текущей операции. При калибровке времени важно, что конкретный тег публикует `libvirt_domain_job_info_time_elapsed_seconds` и `…_time_remaining_seconds` непосредственно из старого `DomainGetJobInfo`, у которого оба времени в **миллисекундах**. Суффикс `_seconds` в этом коде вводит в заблуждение. Для длительности использовать timestamps начала/окончания либо явную конверсию с привязкой к проверенной версии. Для скорости загрязнения страниц этот экспортёр не вызывает расширенный `virDomainGetJobStats`. [CollectDomainJobInfo][lib-src] · [контракт `virDomainJobInfo`][job-header]

| Когда доступны данные | Поля и их применение |
|---|---|
| До миграции | `virsh domstats --dirtyrate` читает результат последнего замера, если он уже выполнен. Проверяют `calc_status`, `calc_start_time`, `calc_period`, `megabytes_per_second` (MiB/s). Инициация нового окна через `domdirtyrate-calc` — отдельная активная операция. В read-only сбор её не включают. При отсутствии свежих замеров используют диапазон из истории либо оставляют стоимость неопределённой. |
| Во время миграции | `virDomainGetJobStats`/`virsh domjobinfo --rawstats` на источнике могут вернуть `memory_bps` (B/s), `memory_dirty_rate` (страницы/s), `memory_page_size` (B), `memory_remaining` (B), `downtime` (ожидание, ms). Для dirty B/s умножают скорость страниц на фактически отданный размер страницы операции. Длинный интервал между scrape может пропустить короткую операцию, особенно при cluster-wide polling. |
| После | При доступном завершённом job `downtime` — уже наблюдавшаяся пауза (ms). `--completed --keep-completed` сохраняет запись для другого потребителя, если libvirt поддерживает флаг. Ретенция и последующие job ограничивают доступность. Для обучения сохраняют обе стороны, тип переноса, размер RAM/диска, переданные байты, длительность, отсутствие сходимости и изменившуюся нагрузку ВМ. |

Пусть в примере pre-copy с устойчивой нагрузкой объём равен 8 GiB, эффективная скорость передачи 1 GiB/s, dirty rate 0,25 GiB/s. Упрощённая оценка `8 / (1 − 0,25) ≈ 10,7 с` не включает handshake, финальную паузу, TLS/компрессию и перенос диска. При dirty rate не меньше эффективной скорости модель не прогнозирует сходимость. Для оценки стоимости до переноса текущие job stats будущей миграции недоступны. [Поля live migration][job-header] · [virsh][virsh]

**Гостевые данные.** Для виртуальных интерфейсов, per-vCPU wait/delay, host PSI и статистики job агент внутри гостя не требуется. Balloon-метрики зависят от virtio-драйвера. Установка `qemu-guest-agent` сама по себе не поставляет Linux PSI, рабочее множество приложения или SLO в Prometheus. Если оптимизация обещает приложение-ориентированный результат, его проверяют доступными гостевыми или уже существующими прикладными метриками — RPS при той же нагрузке, p95/p99 задержки, ошибки, длина очереди. Установку guest exporter или Windows-агента согласуют с владельцем ВМ. Перенос, который снизил CPU delay и увеличил p99, требует отдельного разбора.

## Проверка на стенде без изменения конфигурации

1. **Уточнить реальный источник.** На compute с Docker команды ниже показывают только идентификаторы образа и версию. Для Podman использовать соответствующий runtime, для PVS на `sberlinux` взять имя бинарника из шаблона своей поставки. Проверить реальные jobs и targets в Prometheus с существующим профилем доступа.

   ```sh
   docker inspect --format '{{.Config.Image}} {{.Image}}' prometheus_libvirt_exporter
   docker image inspect --format '{{json .RepoDigests}}' "$(docker inspect --format '{{.Image}}' prometheus_libvirt_exporter)"
   docker exec prometheus_libvirt_exporter /opt/libvirt-exporter --version
   ```

2. **Сверить физический хост и ВМ.** В авторизованной оболочке выбрать одну активную тестовую ВМ, известную по UUID. `OS-EXT-SRV-ATTR:*` требуют соответствующего чтения Nova. Команды `virsh` выполняются в окружении с доступом к read-only сокету libvirt на нужном compute, например в существующем контейнере `nova_libvirt` при контейнерном libvirt.

   ```sh
   openstack server show "$VM_UUID" -c id -c status -c OS-EXT-SRV-ATTR:host -c OS-EXT-SRV-ATTR:hypervisor_hostname -c OS-EXT-SRV-ATTR:instance_name
   virsh --readonly -c qemu:///system domname "$VM_UUID"
   virsh --readonly -c qemu:///system domstats --raw --vcpu --cpu-total --balloon --interface --block "$VM_UUID"
   virsh --readonly -c qemu:///system dommemstat "$VM_UUID"
   virsh --readonly -c qemu:///system vcpupin "$VM_UUID"
   ```

3. **Проверить счётчики на двух моментах.** Повторить `domstats` через 60–120 с с записью времени обоих снимков. Для неизменной ВМ и `N` онлайн-vCPU нормальная сумма `Δvcpu.time / (10⁹ × Δt)` лежит около диапазона `0…N`. Сопоставить `Δdelay` и `Δwait` с очередью, `last-update` — с текущим временем. Для уже идущей операторской миграции прочитать `virsh --readonly -c qemu:///system domjobinfo "$VM_UUID" --rawstats`, если это разрешено ACL. Проверить, как меняются `domain`, `instance` и единый UUID при переносе.

4. **Сверить покрытие каждого входа.** В Prometheus проверить `up{job="libvirt_exporter"}`, `libvirt_up`, `libvirt_domain_timed_out` при наличии в версии и количество `vcpu` с валидными дельтами относительно числа онлайн-vCPU. HTTP 200 и `up=1` означают успешный scrape. `libvirt_up=1` также подтверждает подключение к libvirt. Частичная ошибка опроса отдельного домена всё ещё возможна. Для сети проверить MAC/порт и знак RX/TX по одностороннему трафику тестовой ВМ. Для памяти отличить отсутствие `usable` от реально малого остатка.

5. **Проверить решение на исходных временных рядах.** Для каждой рекомендации фиксировать UUID, источник/назначение, окно, возраст и покрытие обязательных полей, модель demand, поколение/статус размещения, исходное значение и прогноз, cost и причину пропуска. Сравнить расчёт с тем же окном после ранее проведённых переносов и с интервалом без переноса. Пропуски, сбросы счётчика, смена состава ВМ и одновременная видимость одной ВМ на двух compute требуют отбраковки интервала или явной обработки. Рост давления всего хоста при стабильной ВМ сам по себе не идентифицирует кандидата.

Шесть выражений PromQL выше проверены локально через `promtool test rules` 3.2.1 на синтетических рядах с шагом 60 с. Получены 2,4 занятых CPU, 10% времени в очереди, 300 байт оценки памяти, 10% memory PSI, 50% RX и одна активная ВМ на хосте. В дополнительном случае с возрастом balloon-данных ровно 120 с третье выражение исключило ВМ. Операции в этом разделе даны для последующей проверки на стенде. Исследование использует помеченные версии исходников и локальные копии шаблонов. Снимков работающего облака, замеров гостевых приложений и результатов миграции в нём нет.

[kolla-ga]: https://raw.githubusercontent.com/openstack/kolla/20.0.0/kolla/common/sources.py
[kolla-202]: https://raw.githubusercontent.com/openstack/kolla/20.2.0/kolla/common/sources.py
[kolla-rn]: https://docs.openstack.org/releasenotes/kolla/2025.1.html
[ka-vars]: https://raw.githubusercontent.com/openstack/kolla-ansible/20.2.0/ansible/group_vars/all.yml
[ka-inv]: https://raw.githubusercontent.com/openstack/kolla-ansible/20.2.0/ansible/inventory/multinode
[ka-role]: https://raw.githubusercontent.com/openstack/kolla-ansible/20.2.0/ansible/roles/prometheus/defaults/main.yml
[ka-prom]: https://raw.githubusercontent.com/openstack/kolla-ansible/20.2.0/ansible/roles/prometheus/templates/prometheus.yml.j2
[lib-main]: https://raw.githubusercontent.com/inovex/prometheus-libvirt-exporter/v2.2.0/main.go
[lib-src]: https://raw.githubusercontent.com/inovex/prometheus-libvirt-exporter/v2.2.0/pkg/exporter/prometheus-libvirt-exporter.go
[lib-ga]: https://raw.githubusercontent.com/inovex/prometheus-libvirt-exporter/v1.6.0/pkg/exporter/prometheus-libvirt-exporter.go
[os-nova]: https://github.com/openstack-exporter/openstack-exporter/blob/v1.7.0/exporters/nova.go
[os-test]: https://raw.githubusercontent.com/openstack-exporter/openstack-exporter/v1.7.0/exporters/nova_test.go
[node-fixture]: https://raw.githubusercontent.com/prometheus/node_exporter/v1.8.2/collector/fixtures/e2e-output.txt
[node-numa]: https://raw.githubusercontent.com/prometheus/node_exporter/v1.8.2/collector/meminfo_numa_linux.go
[virsh]: https://www.libvirt.org/manpages/virsh.html
[vir-api]: https://www.libvirt.org/html/libvirt-libvirt-domain.html
[job-header]: https://raw.githubusercontent.com/libvirt/libvirt/v10.0.0/include/libvirt/libvirt-domain.h
[qemu-src]: https://raw.githubusercontent.com/libvirt/libvirt/v10.0.0/src/qemu/qemu_driver.c
[virproc]: https://raw.githubusercontent.com/libvirt/libvirt/v10.0.0/src/util/virprocess.c
[vir-fix]: https://lists.libvirt.org/archives/list/devel%40lists.libvirt.org/thread/RV5PZZTAWCERPNEYL653GQ3HKQXJYMUV/
[balloon]: https://www.qemu.org/docs/master/interop/virtio-balloon-stats.html
[psi]: https://www.kernel.org/doc/html/latest/accounting/psi.html
[cgroup]: https://www.kernel.org/doc/html/latest/admin-guide/cgroup-v2.html
[placement]: https://docs.openstack.org/placement/2025.1/user/provider-tree.html
[numa]: https://docs.openstack.org/nova/2025.1/admin/cpu-topologies.html
[flavor]: https://docs.openstack.org/nova/2025.1/configuration/extra-specs.html
[nova-conf]: https://raw.githubusercontent.com/openstack/nova/31.0.0/nova/conf/libvirt.py
[nova-src]: https://raw.githubusercontent.com/openstack/nova/31.0.0/nova/virt/libvirt/driver.py
[ceil-rn]: https://docs.openstack.org/releasenotes/ceilometer/2025.1.html
[ceil-measures]: https://docs.openstack.org/ceilometer/2025.1/admin/telemetry-measurements.html
[ceil-insp]: https://raw.githubusercontent.com/openstack/ceilometer/24.0.0/ceilometer/compute/virt/libvirt/inspector.py
[ceil-poll]: https://raw.githubusercontent.com/openstack/ceilometer/24.0.0/etc/ceilometer/polling.yaml
[ceil-conf]: https://docs.openstack.org/ceilometer/2025.1/configuration/
[ceil-pipeline]: https://docs.openstack.org/ceilometer/2025.1/admin/telemetry-data-pipelines.html
[ceil-pull]: https://raw.githubusercontent.com/openstack/ceilometer/24.0.0/ceilometer/polling/prom_exporter.py
[gnocchi]: https://gnocchi.osci.io/rest.html
[prom-fn]: https://prometheus.io/docs/prometheus/latest/querying/functions/
